import { MatDialogRef, MatDialogState } from '@angular/material/dialog';
import { isCommandChord, isPaletteChord, isPrintedKey } from './keyboard';

/** The named keys a field or the dialog around it answers. */
const FIELD_KEYS = ['Enter', 'Escape', 'Backspace', 'Delete', 'Tab', 'Home', 'End', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'];

/** The keys typed for a dialog on its way; null when none is opening. */
let held: KeyboardEvent[] | null = null;

/**
 * Opens a dialog from the keyboard. It has the focus only once its code is there and it has faded in, and
 * whoever types on after the shortcut must neither lose letters nor act on the photos: every key from this
 * call until the dialog really has the focus is kept from the page, then given to the focused field in
 * order. That ends as well when `open` returns no dialog, fails, or the dialog closes again. While one is
 * on its way a second is not opened: this returns undefined.
 */
export async function openHoldingKeys<T, R>(open: () => Promise<MatDialogRef<T, R> | undefined>): Promise<MatDialogRef<T, R> | undefined> {
  if (held) return undefined;
  const keys: KeyboardEvent[] = held = [];
  let ref: MatDialogRef<T, R> | undefined;
  const stop = () => {
    window.removeEventListener('keydown', hold, true);
    document.removeEventListener('focusin', give);
    if (held === keys) held = null;
  };
  const give = () => {
    const field = document.activeElement;
    if (!ref || !(field instanceof HTMLElement) || !field.closest('mat-dialog-container')) return false;
    stop();
    // A key can close the dialog (Enter picks a line): what was typed after it has nowhere to go.
    for (const key of keys) if (ref.getState() === MatDialogState.OPEN) press(field, key);
    return true;
  };
  const hold = (event: KeyboardEvent) => {
    // A window in the background is told of the focus only when it is in front again.
    if (give()) return;
    event.stopImmediatePropagation();
    if (isPrintedKey(event) && !isCommandChord(event) || FIELD_KEYS.includes(event.key)) keys.push(event);
    else if (!isPaletteChord(event)) return;
    event.preventDefault();
  };
  // On window and in the capture phase: ahead of every handler of the page.
  window.addEventListener('keydown', hold, true);
  document.addEventListener('focusin', give);
  try {
    ref = await open();
  } finally {
    if (!ref) stop();
  }
  if (!give()) ref?.afterClosed().subscribe(stop);
  return ref;
}

/** Does to `field` what a real key press would: its handlers see the key, and then a text field takes it. */
function press(field: HTMLElement, { key, code, keyCode, shiftKey, repeat }: KeyboardEvent): void {
  const answered = !field.dispatchEvent(new KeyboardEvent('keydown', { key, code, keyCode, shiftKey, repeat, bubbles: true, cancelable: true }));
  if (answered || !(field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement)) return;
  const start = field.selectionStart ?? 0, end = field.selectionEnd ?? 0;
  if (key === 'Backspace') field.setRangeText('', start === end ? start - ([...field.value.slice(0, start)].at(-1)?.length ?? 0) : start, end, 'end');
  else if (key === 'Enter' && field instanceof HTMLTextAreaElement) field.setRangeText('\n', start, end, 'end');
  else if ([...key].length === 1) field.setRangeText(key, start, end, 'end');
  else return;
  field.dispatchEvent(new InputEvent('input', { bubbles: true }));
}
