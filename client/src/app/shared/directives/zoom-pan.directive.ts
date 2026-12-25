import { DestroyRef, Directive, ElementRef, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { KeyboardMappingService } from '../../core/services/keyboard-mapping.service';
import { measureBox, sameBox } from '../utils/canvas-box';
import { Size, actualPixelsScale, contentRatio, fitFactor, maximumScale, panToPoint, pointAt } from './zoom-math';

const MIN_SCALE = 0.5;
const WHEEL_FACTOR = 1.15;
/** Where double-click lands when the image has no more pixels than Fit already shows. */
const SMALL_IMAGE_SCALE = 2;
/** Scales closer than this share look the same. */
const SAME_SCALE = 0.005;
/** A cursor this close (px) to where a wheel zoom began has not moved on to another point. */
const SAME_POINT = 4;

/** The image point a wheel or pinch zooms around, and the view its last step left. */
interface Grip { x: number; y: number; pointX: number; pointY: number; scale: number; panX: number; panY: number }

/**
 * Wheel / pinch zoom and drag-to-pan for an image panel; double-click switches
 * between Fit and actual pixels. The wheel, a pinch and a double-click keep the
 * point under the cursor still.
 * The host is the panel, and the images inside bind `[style.transform]` to
 * `transform()` through the `zoomPan` export. A change of the optional
 * `appZoomPan` value resets the view, for a panel whose image is swapped
 * in place. `imageSize` is the pixel size of the image on screen: it sets how
 * deep the zoom goes, where actual pixels are and how far the view can move.
 */
@Directive({
  selector: '[appZoomPan]',
  exportAs: 'zoomPan',
  host: {
    // A press must start a pan: not a text selection, nor the browser's drag of one.
    class: 'select-none',
    '(dragstart)': '$event.preventDefault()',
    '[class.cursor-grabbing]': 'isPanning()',
    '[class.touch-none]': 'scale() > 1',
    '(dblclick)': 'toggleActualPixels($event)',
    '(keydown)': 'onKeydown($event)',
    '(pointerdown)': 'onPanStart($event)',
    '(pointermove)': 'onPanMove($event)',
    '(pointerup)': 'onPanEnd($event)',
    '(pointercancel)': 'onPanEnd($event)',
    '(touchstart)': 'onTouchStart($event)',
    '(touchend)': 'onTouchEnd()',
  },
})
export class ZoomPanDirective {
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly keymap = inject(KeyboardMappingService);

  readonly resetKey = input<unknown>(undefined, { alias: 'appZoomPan' });

  /** Pixel size of the image on screen, for a panel that stacks images of different shapes; without it, the first image gives the shape. */
  readonly imageSize = input<Size | null>(null);

  /** The panel as of the last gesture or `measure()`, which a host calls when the panel changes size. */
  private readonly box = signal({ width: 0, height: 0, dpr: 1 }, { equal: sameBox });
  private readonly actualScale = computed(() => actualPixelsScale(this.imageSize(), this.box(), this.box().dpr));
  readonly maximumScale = computed(() => maximumScale(this.imageSize(), this.box(), this.box().dpr));
  /** The view was sent to actual pixels, and stays there when the image or panel size becomes known or changes. */
  private readonly followsActualPixels = signal(false);
  readonly scale = signal(1);
  readonly panX = signal(0);
  readonly panY = signal(0);
  readonly isPanning = signal(false);
  /** Whether one image pixel covers one screen pixel right now. */
  readonly atActualPixels = computed(() => {
    const actual = this.actualScale();
    // Fit is not a zoom: its button stays unlit even where Fit already is one to one.
    return this.scale() !== 1 && actual !== null && Math.abs(this.scale() / actual - 1) < SAME_SCALE;
  });
  readonly transform = computed(() => {
    const s = this.scale();
    const x = this.panX();
    const y = this.panY();
    return s === 1 && x === 0 && y === 0 ? '' : `scale(${s}) translate(${x}px, ${y}px)`;
  });
  private panStartX = 0;
  private panStartY = 0;
  private panOriginX = 0;
  private panOriginY = 0;
  private lastPinchDist = 0;
  private grip: Grip | null = null;
  /** Last known position of every pointer that is down; a pinch puts two here. */
  private readonly pointers = new Map<number, { x: number; y: number }>();
  private panPointerId: number | null = null;

  constructor() {
    // Non-passive, so preventDefault() keeps the page from scrolling or zooming.
    const el = this.host.nativeElement;
    const wheelHandler = (e: WheelEvent) => this.onWheel(e);
    const touchMoveHandler = (e: TouchEvent) => this.onTouchMove(e);
    el.addEventListener('wheel', wheelHandler, { passive: false });
    el.addEventListener('touchmove', touchMoveHandler, { passive: false });
    inject(DestroyRef).onDestroy(() => {
      el.removeEventListener('wheel', wheelHandler);
      el.removeEventListener('touchmove', touchMoveHandler);
    });
    effect(() => {
      this.resetKey();
      untracked(() => this.reset());
    });
    let shown: Size | null = null;
    effect(() => {
      const size = this.imageSize();
      this.box();
      untracked(() => {
        this.keepContentInView(shown, size);
        shown = size;
        const actual = this.actualScale();
        if (this.followsActualPixels() && actual !== null) {
          // The 2x stood in for an unknown size, and the image turns out to have no more pixels than Fit shows.
          if (this.scale() === SMALL_IMAGE_SCALE && actual <= 1 + SAME_SCALE) this.followsActualPixels.set(false);
          // Never below Fit: a panel that outgrew the image keeps the view as it is.
          else if (actual > 1) { this.zoomToActualPixels(actual); return; }
        }
        if (this.scale() <= 1) return;
        // Another shape has other edges: bring the view back inside them.
        this.applyPan(this.panX(), this.panY());
        this.carryDragOn();
      });
    });
  }

  /** One press of a zoom button or key: 0.25 near Fit, larger the deeper the zoom already is. */
  zoomStep(direction: number): void {
    this.stepTo(this.scale() + direction * 0.25 * Math.max(1, Math.floor(this.scale())));
  }

  /** Actual pixels at the cursor, or back to Fit when the view is zoomed in already. */
  toggleActualPixels(at?: MouseEvent): void {
    if (this.scale() <= 1) this.showActualPixels(at);
    else this.reset();
  }

  /** One image pixel per screen pixel, or 2x for an image Fit already shows in full. */
  showActualPixels(at?: MouseEvent): void {
    this.measure();
    const actual = this.actualScale();
    this.zoomToActualPixels(actual && actual > 1 + SAME_SCALE ? actual : SMALL_IMAGE_SCALE, at);
  }

  private zoomToActualPixels(scale: number, at?: MouseEvent): void {
    this.applyZoom(scale, at?.clientX, at?.clientY);
    // Without a size the 2x is a stand-in for the actual pixels asked for.
    this.followsActualPixels.set(!this.imageSize() || this.atActualPixels());
  }

  measure(): void {
    const box = measureBox(this.host.nativeElement);
    if (box.width !== this.box().width || box.height !== this.box().height) this.grip = null;
    this.box.set(box);
  }

  reset(): void {
    this.isPanning.set(false);
    this.panPointerId = null;
    this.pointers.clear();
    this.lastPinchDist = 0;
    this.followsActualPixels.set(false);
    this.scale.set(1);
    this.panX.set(0);
    this.panY.set(0);
  }

  /** A step of a wheel, pinch, button or key: one that would jump over Fit stops there. */
  private stepTo(raw: number, clientX?: number, clientY?: number, pinch = false): void {
    // Multiplied steps can also miss Fit by a rounding error.
    const overFit = (this.scale() - 1) * (raw - 1) < 0 || Math.abs(raw - 1) < Math.min(0.001, Math.abs(this.scale() - 1));
    this.applyZoom(overFit ? 1 : raw, clientX, clientY, pinch);
  }

  /**
   * Zooms to `raw`, keeping the point at `clientX/Y` (the panel's centre by default) still.
   * An axis on which the image still fits stays centred, so the point drifts there at first. The point is
   * therefore remembered from step to step, and is back under the cursor once the image reaches that far.
   */
  private applyZoom(raw: number, clientX?: number, clientY?: number, pinch = false): void {
    this.followsActualPixels.set(false);
    this.measure();
    const old = this.scale();
    // A panel that grew lowered the limit: a step in must not then zoom out.
    const clamped = Math.min(Math.max(this.maximumScale(), old), Math.max(MIN_SCALE, raw));
    this.scale.set(clamped);
    if (clamped <= 1) {
      this.panX.set(0);
      this.panY.set(0);
      this.grip = null;
    } else {
      const rect = this.host.nativeElement.getBoundingClientRect();
      const centreX = rect.left + rect.width / 2, centreY = rect.top + rect.height / 2;
      let x = clientX ?? centreX, y = clientY ?? centreY;
      const last = this.grip;
      const goesOn = !!last && last.scale === old && last.panX === this.panX() && last.panY === this.panY()
        && (pinch || Math.hypot(x - last.x, y - last.y) <= SAME_POINT);
      // Fingers carry the point along; a cursor that only trembled still means the first place.
      if (goesOn && !pinch) ({ x, y } = last);
      const pointX = goesOn ? last.pointX : pointAt(x - centreX, old, this.panX());
      const pointY = goesOn ? last.pointY : pointAt(y - centreY, old, this.panY());
      this.applyPan(panToPoint(pointX, x - centreX, clamped), panToPoint(pointY, y - centreY, clamped));
      this.grip = { x, y, pointX, pointY, scale: clamped, panX: this.panX(), panY: this.panY() };
    }
    this.carryDragOn();
  }

  /** The panel centre stays on the same part of the picture when another image of it, cropped or not, takes over. */
  private keepContentInView(from: Size | null, to: Size | null): void {
    const ratio = contentRatio(from, to, this.box());
    if (ratio === 1) return;
    this.grip = null;
    this.panX.update(x => x * ratio);
    this.panY.update(y => y * ratio);
  }

  /** A drag in progress carries on from the new view, not from where it started. */
  private carryDragOn(): void {
    const held = this.panPointerId === null ? undefined : this.pointers.get(this.panPointerId);
    if (held) this.anchorPan(this.panPointerId!, held.x, held.y);
  }

  private onWheel(e: WheelEvent): void {
    e.preventDefault();
    this.stepTo(this.scale() * (e.deltaY > 0 ? 1 / WHEEL_FACTOR : WHEEL_FACTOR), e.clientX, e.clientY);
  }

  /** Only the focused canvas owns these keys; nested navigation buttons keep theirs. */
  protected onKeydown(event: KeyboardEvent): void {
    if (event.target !== this.host.nativeElement || event.defaultPrevented
      || event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
    const zoom = this.zoomDirection(event);
    if (event.key === 'Home') {
      this.reset();
    } else if (zoom) {
      this.zoomStep(zoom);
    } else {
      if (this.scale() <= 1) return;
      const step = 40 / this.scale();
      const directions: Record<string, [number, number]> = {
        ArrowLeft: [step, 0], ArrowRight: [-step, 0],
        ArrowUp: [0, step], ArrowDown: [0, -step],
      };
      const delta = directions[event.key];
      if (!delta) return;
      this.applyPan(this.panX() + delta[0], this.panY() + delta[1]);
    }
    event.preventDefault();
    event.stopPropagation();
  }

  /** 1 for the zoom-in key, -1 for the zoom-out key, 0 for another. `+`, `=` and `-` zoom too, unless the user gave the key to another action of the photo page. */
  private zoomDirection(event: KeyboardEvent): number {
    const action = this.keymap.actionOf(event, 'photo');
    if (action) return action === 'zoomIn' ? 1 : action === 'zoomOut' ? -1 : 0;
    return event.key === '+' || event.key === '=' ? 1 : event.key === '-' ? -1 : 0;
  }

  private applyPan(x: number, y: number): void {
    const el = this.host.nativeElement;
    const width = el.clientWidth, height = el.clientHeight;
    if (!width || !height) { this.panX.set(0); this.panY.set(0); return; }
    const image = el.querySelector('img');
    const natural = image?.naturalWidth && image.naturalHeight
      ? { width: image.naturalWidth, height: image.naturalHeight } : { width, height };
    const shown = this.imageSize() ?? natural;
    // The image is object-contain, so letterboxing contributes no pannable pixels.
    const fit = fitFactor(shown, { width, height });
    const fittedWidth = shown.width * fit;
    const fittedHeight = shown.height * fit;
    const scale = this.scale();
    const limitX = Math.max(0, (fittedWidth * scale - width) / (2 * scale));
    const limitY = Math.max(0, (fittedHeight * scale - height) / (2 * scale));
    this.panX.set(limitX ? Math.max(-limitX, Math.min(limitX, x)) : 0);
    this.panY.set(limitY ? Math.max(-limitY, Math.min(limitY, y)) : 0);
  }

  protected onPanStart(e: PointerEvent): void {
    this.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    // A second finger is a pinch: the touch handlers zoom, nothing pans.
    if (this.pointers.size > 1) { this.suspendPan(); return; }
    if (this.scale() <= 1) return;
    this.anchorPan(e.pointerId, e.clientX, e.clientY);
    (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
  }

  protected onPanMove(e: PointerEvent): void {
    const known = this.pointers.get(e.pointerId);
    if (known) { known.x = e.clientX; known.y = e.clientY; }
    if (!this.isPanning() || e.pointerId !== this.panPointerId) return;
    const scale = this.scale();
    const rawX = this.panOriginX + (e.clientX - this.panStartX) / scale;
    const rawY = this.panOriginY + (e.clientY - this.panStartY) / scale;
    // Pointer and keyboard panning share the same bounds.
    this.applyPan(rawX, rawY);
  }

  protected onPanEnd(e: PointerEvent): void {
    this.pointers.delete(e.pointerId);
    if (e.pointerId === this.panPointerId) {
      this.isPanning.set(false);
      this.panPointerId = null;
      (e.target as HTMLElement).releasePointerCapture?.(e.pointerId);
    }
    // The pinch is over: carry on panning from the finger that stayed down.
    if (this.pointers.size === 1 && this.scale() > 1) {
      const [[id, last]] = [...this.pointers];
      this.anchorPan(id, last.x, last.y);
    }
  }

  private anchorPan(pointerId: number, x: number, y: number): void {
    this.isPanning.set(true);
    this.panPointerId = pointerId;
    this.panStartX = x;
    this.panStartY = y;
    this.panOriginX = this.panX();
    this.panOriginY = this.panY();
  }

  private suspendPan(): void {
    this.isPanning.set(false);
    this.panPointerId = null;
  }

  protected onTouchStart(e: TouchEvent): void {
    if (e.touches.length === 2) {
      this.grip = null;
      this.lastPinchDist = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY,
      );
    }
  }

  private onTouchMove(e: TouchEvent): void {
    if (e.touches.length === 2) {
      e.preventDefault();
      const dist = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY,
      );
      if (this.lastPinchDist > 0) {
        this.stepTo(this.scale() * (dist / this.lastPinchDist),
          (e.touches[0].clientX + e.touches[1].clientX) / 2, (e.touches[0].clientY + e.touches[1].clientY) / 2, true);
      }
      this.lastPinchDist = dist;
    }
  }

  protected onTouchEnd(): void {
    this.lastPinchDist = 0;
    // The next pair of fingers holds the point under its own midpoint.
    this.grip = null;
  }
}
