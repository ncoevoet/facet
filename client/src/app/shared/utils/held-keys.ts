import { MatDialogRef, MatDialogState } from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';
import { isCommandChord, isPaletteChord, isPrintedKey, isTextField } from './keyboard';

/** The named keys a field or the dialog around it answers. */
const FIELD_KEYS = ['Enter', 'Escape', 'Backspace', 'Delete', 'Tab', 'Home', 'End', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'];

/** How long the keys are kept for a dialog that does not come, or does not take the focus. */
const LIMIT_MS = 10_000;

/** The keys kept from the page now; null when no dialog is on its way. */
let current: HeldKeys | null = null;

/**
 * Keeps every key from the page until a dialog has the focus, then gives them to its focused field in
 * order. Until that dialog is there the user can change their mind: Escape, Tab, a press of the mouse, a
 * text field taking the focus or another page end the wait. The keys are dropped then, and so is the dialog.
 */
class HeldKeys {
  private readonly keys: KeyboardEvent[] = [];
  private readonly page = location.pathname;
  /** A key asked for the dialog, so the limit ends the whole wait. After a click it only stops the holding. */
  private readonly typed = window.event instanceof KeyboardEvent;
  private settle!: (none: undefined) => void;
  /** Settles when the wait ends. */
  readonly ended = new Promise<undefined>(resolve => { this.settle = resolve; });
  private limit = setTimeout(() => {
    if (this.typed || this.keys.length) this.end();
    else this.expired = true;
  }, LIMIT_MS);
  /** Past the limit after a click: the dialog may still open, but the next key ends the wait and is the page's. */
  private expired = false;
  private ref: MatDialogRef<unknown> | undefined;
  /** False while nothing has asked for a dialog yet: see {@link holdKeysAhead}. */
  claimed = false;

  constructor() {
    // On window and in the capture phase: ahead of every handler of the page.
    window.addEventListener('keydown', this.onKey, true);
    window.addEventListener('pointerdown', this.onPress, true);
    document.addEventListener('focusin', this.onFocus);
  }

  /** Whether the dialog may still open. */
  wanted(): boolean { return current === this && location.pathname === this.page; }

  end(): void {
    clearTimeout(this.limit);
    window.removeEventListener('keydown', this.onKey, true);
    window.removeEventListener('pointerdown', this.onPress, true);
    document.removeEventListener('focusin', this.onFocus);
    if (current === this) current = null;
    this.settle(undefined);
  }

  /** The dialog is there; it has the focus only once it has faded in. */
  opened(ref: MatDialogRef<unknown>): void {
    this.ref = ref;
    clearTimeout(this.limit);
    this.limit = setTimeout(() => this.end(), LIMIT_MS);
    if (!this.give()) ref.afterClosed().subscribe(() => this.end());
  }

  /** Until the dialog is there the wait can be given up. */
  private cancellable(): boolean { return this.claimed && !this.ref; }

  private give(): boolean {
    const field = document.activeElement;
    if (!this.ref || !(field instanceof HTMLElement) || !field.closest('mat-dialog-container')) return false;
    this.end();
    for (const key of this.keys) {
      if (this.ref.getState() === MatDialogState.OPEN) press(field, key);
      // A key closed the dialog (Enter picks a line): the rest is for the one that follows, if any.
      else current?.keys.push(key);
    }
    return true;
  }

  private readonly onKey = (event: KeyboardEvent): void => {
    // A window in the background is told of the focus only when it is in front again.
    if (this.give()) return;
    if (this.cancellable() && (event.key === 'Tab' || this.expired || !this.wanted())) return this.end();
    event.stopImmediatePropagation();
    if (this.cancellable() && event.key === 'Escape') this.end();
    else if (writes(event) || FIELD_KEYS.includes(event.key) && !event.ctrlKey && !event.metaKey && !event.altKey) this.keys.push(event);
    else if (!isPaletteChord(event)) return;
    event.preventDefault();
  };

  private readonly onPress = (): void => { if (this.cancellable()) this.end(); };

  private readonly onFocus = (event: FocusEvent): void => {
    if (!this.give() && this.cancellable() && isTextField(event.target)) this.end();
  };
}

/** Whether the key writes a character in a field. Unlike a shortcut, a letter typed with AltGr or with Option on a Mac
 *  does ("œ"); Alt with a plain letter or digit is a command of the browser. */
function writes(event: KeyboardEvent): boolean {
  return isPrintedKey(event) && (!isCommandChord(event) || event.getModifierState('AltGraph')
    || event.altKey && !event.ctrlKey && !event.metaKey && !/[a-z0-9]/i.test(event.key));
}

type Open<T, R> = () => MatDialogRef<T, R> | undefined;

/**
 * Opens a dialog. Most need their code or an answer of the server first: `prepare` gets them and returns
 * how to open it. Whoever types on after the shortcut must neither lose letters nor act on the photos, so the
 * keys are held (see {@link HeldKeys}) from this call until the dialog has the focus. Returns undefined
 * when none opens: `prepare` found nothing to open, or the user did something else meanwhile. While one is
 * on its way a second is not opened either, unless a click asks for it.
 */
export async function openHoldingKeys<T, R>(prepare: () => Open<T, R> | Promise<Open<T, R> | undefined>): Promise<MatDialogRef<T, R> | undefined> {
  if (current?.claimed) {
    if (!(window.event instanceof MouseEvent)) return undefined;
    current.end();
  }
  const held = current ??= new HeldKeys();
  held.claimed = true;
  let ref: MatDialogRef<T, R> | undefined;
  try {
    const prepared = prepare();
    const open = typeof prepared === 'function' ? prepared : await Promise.race([prepared, held.ended]);
    if (held.wanted()) ref = open?.();
  } finally {
    if (!ref) held.end();
  }
  if (ref) held.opened(ref);
  return ref;
}

/** Holds the keys already while another dialog closes, for the one that may follow. Returns how to stop when none did. */
export function holdKeysAhead(): () => void {
  const held = current ??= new HeldKeys();
  return () => { if (!held.claimed) held.end(); };
}

/**
 * Waits until a dialog has closed and gives its answer to `then`. When the answer `leads` to another dialog, what is
 * typed while this one fades out is for that one: see {@link holdKeysAhead}.
 */
export async function closeHoldingKeys<T, R>(ref: MatDialogRef<T, R>, leads: (answer: NoInfer<R> | undefined) => boolean,
  then: (answer: NoInfer<R> | undefined) => unknown): Promise<void> {
  let release = () => {};
  ref.beforeClosed().subscribe(answer => { if (leads(answer)) release = holdKeysAhead(); });
  try { await then(await firstValueFrom(ref.afterClosed())); } finally { release(); }
}

/** Does to `field` what a real key press would: its handlers see the key, and then a text field takes it. */
function press(field: HTMLElement, event: KeyboardEvent): void {
  const { key, code, keyCode, shiftKey, repeat } = event;
  const answered = !field.dispatchEvent(new KeyboardEvent('keydown', { key, code, keyCode, shiftKey, repeat, bubbles: true, cancelable: true }));
  if (answered || !(field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement)) return;
  const { selectionStart: start, selectionEnd: end } = field;
  if (start === null || end === null) {
    // A number or email field does not tell its caret, and setRangeText throws there. The browser's own editing
    // does what the key would, and refuses what the field does not take: every letter on a checkbox, for one.
    if (key === 'Backspace') document.execCommand?.('delete');
    else if (isPrintedKey(event)) document.execCommand?.('insertText', false, key);
    return;
  }
  const { value } = field;
  const before = start - ([...value.slice(0, start)].at(-1)?.length ?? 0);
  const after = end + ([...value.slice(end)][0]?.length ?? 0);
  // The start and the end of the line, which is all of a one-line field.
  const lineEnd = value.indexOf('\n', end);
  const caret = { ArrowLeft: start === end ? before : start, ArrowRight: start === end ? after : end,
    Home: value.slice(0, start).lastIndexOf('\n') + 1, End: lineEnd < 0 ? value.length : lineEnd }[key];
  if (caret !== undefined) return field.setSelectionRange(caret, caret);
  if (key === 'Backspace') field.setRangeText('', start === end ? before : start, end, 'end');
  else if (key === 'Delete') field.setRangeText('', start, start === end ? after : end, 'end');
  else if (key === 'Enter' && field instanceof HTMLTextAreaElement) field.setRangeText('\n', start, end, 'end');
  else if (isPrintedKey(event)) field.setRangeText(key, start, end, 'end');
  else return;
  field.dispatchEvent(new InputEvent('input', { bubbles: true }));
}
