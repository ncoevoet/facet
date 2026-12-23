import { ChangeDetectionStrategy, Component, ElementRef, computed, inject, input, linkedSignal } from '@angular/core';
import { PhotoAnnotationsState } from './photo-annotations.state';

/**
 * Plugin annotations drawn over the photo (stars, planets, constellation lines...).
 *
 * The SVG's viewBox is the payload's own pixel frame (``payload.image``), so it
 * letterboxes exactly like the ``object-contain`` image beneath it, follows window
 * resizes with no measuring, and takes the same zoom transform. Labels are plain;
 * hovering or focusing an item shows its score and values in place of its label
 * (and as the native tooltip). The SVG itself never takes the pointer, only the
 * items do, and their presses bubble so panning started on one still pans.
 *
 * The keyboard reaches the items through one tab stop: Left and Right then walk every
 * drawn item by its horizontal position, Up and Down by its vertical one.
 */
@Component({
  selector: 'app-photo-annotation-layer',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'contents', '(keydown)': 'onKeydown($event)' },
  template: `
    @if (state.enabled()) {
      @for (v of state.views(); track v.source) {
        <svg class="absolute inset-0 w-full h-full pointer-events-none" data-annotation-layer
          [attr.viewBox]="v.viewBox" preserveAspectRatio="xMidYMid meet"
          [style.transform]="transform()" role="group" [attr.aria-label]="v.title">
          @for (d of v.drawn; track d.key) {
            <!-- A press never takes the focus, so the arrow keys keep stepping photos for a pointer user. -->
            <g class="group/mark pointer-events-auto outline-none" role="img" data-annotation
              [attr.data-key]="d.key"
              [attr.tabindex]="d.key === tabStop() ? 0 : -1"
              [attr.aria-label]="d.tooltip"
              (pointerenter)="state.hovered.set(d.key)" (pointerleave)="state.hovered.set(null)"
              (mousedown)="$event.preventDefault()"
              (focus)="tabStop.set(d.key); state.hovered.set(d.key)" (blur)="state.hovered.set(null)">
              <title>{{ d.tooltip }}</title>
              <!-- Keyboard focus: a blue line over a dark one, so it reads on any picture. -->
              @for (ring of FOCUS_RINGS; track ring.width) {
                @if (d.shape === 'lines') {
                  <path [attr.d]="d.d" fill="none" [attr.class]="ring.stroke + FOCUS_CLASS" [attr.stroke-width]="ring.width"
                    stroke-linecap="round" vector-effect="non-scaling-stroke" />
                } @else {
                  <circle [attr.cx]="d.x" [attr.cy]="d.y" [attr.r]="d.r" fill="none" [attr.class]="ring.stroke + FOCUS_CLASS"
                    [attr.stroke-width]="ring.width" vector-effect="non-scaling-stroke" />
                }
              }
              @if (d.shape === 'lines') {
                <!-- Light touch: thin, semi-transparent figure lines so the sky stays the subject. -->
                <path [attr.d]="d.d" fill="none" [attr.class]="d.strokeClass + ' opacity-50'" stroke-width="1"
                  stroke-linecap="round" vector-effect="non-scaling-stroke" />
              } @else {
                <!-- Transparent fill so the whole marker answers hover, not just its thin ring. -->
                <circle [attr.cx]="d.x" [attr.cy]="d.y" [attr.r]="d.r" fill="transparent"
                  [attr.class]="(d.shape === 'point' ? 'stroke-white' : d.strokeClass) + (state.hovered() === d.key ? ' opacity-90' : ' opacity-50')"
                  [attr.stroke-width]="state.hovered() === d.key ? 1.5 : 1" vector-effect="non-scaling-stroke" />
              }
              @if (d.labelPlaced || state.hovered() === d.key) {
                <text [attr.x]="d.labelX" [attr.y]="d.labelY" [attr.font-size]="v.fontSize"
                  [attr.class]="d.fillClass + ' stroke-black/40 select-none' + (state.hovered() === d.key ? ' opacity-100' : ' opacity-75')"
                  [attr.stroke-width]="v.fontSize / 12" paint-order="stroke" stroke-linejoin="round"
                  font-family="sans-serif" font-weight="400" aria-hidden="true">{{ state.hovered() === d.key ? d.tooltip : d.text }}</text>
              }
            </g>
          }
        </svg>
      }
    }
  `,
})
export class PhotoAnnotationLayerComponent {
  protected readonly state = inject(PhotoAnnotationsState);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  readonly transform = input<string>('');
  protected readonly FOCUS_RINGS = [{ stroke: 'stroke-black', width: 8 }, { stroke: 'stroke-sky-400', width: 4 }];
  protected readonly FOCUS_CLASS = ' pointer-events-none opacity-0 group-focus-visible/mark:opacity-100';

  /** Every drawn item with its place in the picture (0 to 1), whatever the source's own frame. */
  private readonly marks = computed(() => this.state.views().flatMap((v) => v.drawn.map((d) => ({
    key: d.key,
    x: (d.shape === 'lines' ? d.labelX : d.x) / v.width,
    y: (d.shape === 'lines' ? d.labelY : d.y) / v.height,
  }))));

  /** The one item Tab reaches: the last one focused while it is still drawn, else the leftmost. */
  protected readonly tabStop = linkedSignal<{ key: string }[], string | null>({
    source: () => this.order('x'),
    computation: (marks, previous) => marks.some((m) => m.key === previous?.value) ? previous!.value : marks[0]?.key ?? null,
  });

  private order(axis: 'x' | 'y') {
    const across = axis === 'x' ? 'y' : 'x';
    return [...this.marks()].sort((a, b) => a[axis] - b[axis] || a[across] - b[across]);
  }

  /** Arrows, Home and End move between the items; they stay here, or the page would open the next photo. */
  protected onKeydown(event: KeyboardEvent): void {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const vertical = event.key === 'ArrowUp' || event.key === 'ArrowDown';
    const keys = this.order(vertical ? 'y' : 'x').map((m) => m.key);
    const at = keys.indexOf((event.target as Element).getAttribute('data-key') ?? '');
    const target: Record<string, number> = {
      ArrowLeft: at - 1, ArrowUp: at - 1, ArrowRight: at + 1, ArrowDown: at + 1, Home: 0, End: keys.length - 1,
    };
    if (at < 0 || !(event.key in target)) return;
    event.preventDefault();
    event.stopPropagation();
    const key = keys[Math.min(keys.length - 1, Math.max(0, target[event.key]))];
    // No scrolling: the canvas clips a zoomed picture, and scrolling it would shift the picture under the overlay.
    [...this.host.nativeElement.querySelectorAll<SVGGElement>('[data-key]')]
      .find((mark) => mark.getAttribute('data-key') === key)?.focus({ preventScroll: true });
  }
}
