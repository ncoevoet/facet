import { computed, DestroyRef, inject, Signal, signal, WritableSignal } from '@angular/core';
import { localSettings } from './local-settings';

export type PanelSide = 'left' | 'right';

export interface PanelWidthOptions {
  /** localStorage key the committed width is remembered under. */
  storageKey: string;
  defaultWidth: number;
  min: number;
  /** The widest the panel may be; a signal when that depends on the room there is. */
  max: number | Signal<number>;
  /** The page side the panel sits on: a left panel widens as its handle moves right, a right panel as it moves left. */
  side: PanelSide | Signal<PanelSide>;
}

/** Arrow keys move the handle by this many pixels; Home and End jump to the narrowest and widest panel. */
const KEY_STEP = 16;

/**
 * The user-resizable width of a side panel, for a `role="separator"` handle on its inner edge:
 * pointer drag (one pointer, rAF-throttled, no text selection meanwhile, Escape or a lost capture restores the starting width),
 * Arrow/Home/End keys, a reset, and the committed width remembered per `storageKey`.
 * The width on screen is the chosen one, held back while `max` leaves less room; the chosen one stays
 * stored, so it comes back with the room.
 * Construct it in an injection context (a field initializer) and give it to `app-panel-resize-handle`,
 * which binds the pointer and key events to `start`, `move`, `finish`, `key` and `reset`; a lost capture needs no binding.
 */
export class PanelWidth {
  readonly min: number;
  readonly max: Signal<number>;
  private readonly chosenWidth: WritableSignal<number>;
  /** The width the user chose: it changes only when the user moves the handle or resets it. */
  readonly chosen: Signal<number>;
  /** The width on screen. */
  readonly width: Signal<number>;
  /** True while a pointer drags the handle: the handle stays lit when the pointer outruns it. */
  readonly dragging = signal(false);
  private drag: { id: number; x: number; width: number; chosen: number; target: HTMLElement } | null = null;
  private frame: number | null = null;
  private pending: number | null = null;
  /** The page's own user-select, put back when a drag ends: dragging must not select the panel's text. */
  private userSelect = '';
  /** On the document: a handle taken out of the page mid-drag loses its capture there, not on itself. */
  private readonly captureLost = (event: PointerEvent): void => this.finish(event, true);

  constructor(private readonly options: PanelWidthOptions) {
    const { max } = options;
    this.min = options.min;
    this.max = typeof max === 'number' ? signal(max) : max;
    this.chosenWidth = signal(this.stored());
    this.chosen = this.chosenWidth.asReadonly();
    this.width = computed(() => this.clamp(this.chosenWidth()));
    inject(DestroyRef).onDestroy(() => this.finishPointer(true));
  }

  private clamp(width: number): number { return Math.max(this.min, Math.min(this.max(), width)); }

  private stored(): number {
    const stored = Number.parseInt(localSettings.getItem(this.options.storageKey) ?? '', 10);
    return Number.isFinite(stored) ? stored : this.options.defaultWidth;
  }

  /** Remember the width on screen as the chosen one, unless the handle ended where it started:
   *  a click, or a push against the limit, must not replace a wider choice the window has no room for. */
  private commit(from: number, chosen: number): void {
    if (this.width() === from) this.chosenWidth.set(chosen);
    else localSettings.setItem(this.options.storageKey, String(this.chosenWidth()));
  }

  /** Back to the default width, with nothing remembered. */
  reset(): void {
    this.finishPointer(true);
    this.chosenWidth.set(this.options.defaultWidth);
    localSettings.removeItem(this.options.storageKey);
  }

  /** Pixels of width per pixel the handle moves right. */
  private get grow(): 1 | -1 {
    const { side } = this.options;
    return (typeof side === 'string' ? side : side()) === 'left' ? 1 : -1;
  }

  start(event: PointerEvent): void {
    if (this.drag || event.button !== 0 || !event.isPrimary) return;
    event.preventDefault(); event.stopPropagation();
    const target = event.currentTarget as HTMLElement;
    target.focus();
    this.drag = { id: event.pointerId, x: event.clientX, width: this.width(), chosen: this.chosenWidth(), target };
    this.dragging.set(true);
    this.userSelect = document.body.style.userSelect;
    document.body.style.userSelect = 'none';
    document.addEventListener('lostpointercapture', this.captureLost);
    try { target.setPointerCapture(event.pointerId); } catch { /* Synthetic pointer. */ }
  }

  move(event: PointerEvent): void {
    if (this.drag?.id !== event.pointerId) return;
    event.preventDefault(); event.stopPropagation();
    this.pending = Math.round(this.drag.width + (event.clientX - this.drag.x) * this.grow);
    if (this.frame === null) this.frame = requestAnimationFrame(() => {
      this.frame = null;
      if (this.pending !== null) this.chosenWidth.set(this.clamp(this.pending));
      this.pending = null;
    });
  }

  finish(event: PointerEvent, cancel = false): void {
    if (this.drag?.id === event.pointerId) this.finishPointer(cancel);
  }

  /** End a drag under way, back at the width it started from: the panel is going away. */
  cancel(): void { this.finishPointer(true); }

  private finishPointer(cancel: boolean): void {
    const drag = this.drag;
    this.drag = null;
    if (this.frame !== null) cancelAnimationFrame(this.frame);
    this.frame = null;
    if (!drag) { this.pending = null; return; }
    this.dragging.set(false);
    document.removeEventListener('lostpointercapture', this.captureLost);
    document.body.style.userSelect = this.userSelect;
    if (!cancel && this.pending !== null) this.chosenWidth.set(this.clamp(this.pending));
    this.pending = null;
    if (cancel) this.chosenWidth.set(drag.chosen);
    else this.commit(drag.width, drag.chosen);
    try { drag.target.releasePointerCapture(drag.id); } catch { /* Already released. */ }
  }

  key(event: KeyboardEvent): void {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Escape'].includes(event.key)) return;
    if (event.key === 'Escape' && !this.drag) return;
    event.preventDefault(); event.stopPropagation();
    this.finishPointer(true);
    if (event.key === 'Escape') return;
    const from = this.width(), chosen = this.chosenWidth();
    const next = event.key === 'Home' ? this.min : event.key === 'End' ? this.max()
      : from + (event.key === 'ArrowRight' ? KEY_STEP : -KEY_STEP) * this.grow;
    this.chosenWidth.set(this.clamp(next));
    this.commit(from, chosen);
  }
}
