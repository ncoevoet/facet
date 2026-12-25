/**
 * True when a keyboard event belongs to text entry or a control with keyboard
 * navigation/typeahead (including ARIA menus, selects and comboboxes), where
 * page-level shortcuts must not fire. Shared by the gallery, photo page and
 * darkroom so they gate keyboard shortcuts the same way.
 */
export function isTypingContext(event: Event): boolean {
  const target = event.target as HTMLElement | null;
  if (!target) return false;
  return ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable
    || !!target.closest?.('[role="combobox"], [role="listbox"], [role="option"], [role="menu"], [role="menubar"], [role^="menuitem"]');
}

/** The inputs nothing is typed into. */
const INPUTS_WITHOUT_CARET = ['button', 'checkbox', 'color', 'file', 'image', 'radio', 'range', 'reset', 'submit'];

/** True for what text is typed into: it shows a caret, unlike the menus and lists of {@link isTypingContext}. */
export function isTextField(target: EventTarget | null): target is HTMLElement {
  if (target instanceof HTMLInputElement) return !INPUTS_WITHOUT_CARET.includes(target.type);
  return target instanceof HTMLTextAreaElement || target instanceof HTMLElement && target.isContentEditable;
}

/**
 * True when Enter or Space would activate the focused control (a button, link or menu item):
 * a page-level shortcut on those keys must leave it to the control.
 */
export function isControlActivation(event: Event): boolean {
  const target = event.target as HTMLElement | null;
  return !!target?.closest?.('button, a[href], [role="menuitem"], [role="option"]');
}

/** True for a keystroke an input method is still composing a character from. */
export function isImeKeystroke(event: KeyboardEvent): boolean {
  return event.isComposing || event.keyCode === 229;
}

/** True for an auto-repeat or an IME composition keystroke, which no shortcut should act on. */
export function isImeOrRepeat(event: KeyboardEvent): boolean {
  return event.repeat || isImeKeystroke(event);
}

/**
 * The letter of a Ctrl or Cmd chord, lowercased. A Cyrillic or Greek keyboard prints its own letters, so
 * there it is the Latin letter of the same key, as the browser's own chords do.
 */
export function chordLetter(event: KeyboardEvent): string {
  const key = event.key.toLowerCase();
  if (!/^\p{L}$/u.test(key) || /\p{Script=Latin}/u.test(key)) return key;
  return /^Key([A-Z])$/.exec(event.code)?.[1].toLowerCase() ?? key;
}

/**
 * True while Ctrl or Cmd is held, never both, and without Alt. Shift is left to the caller. Ask it before the
 * letter: Chrome sends a `keydown` without a key when it fills in a form.
 */
export function isCtrlOrCmd(event: KeyboardEvent): boolean {
  return event.ctrlKey !== event.metaKey && !event.altKey;
}

/** True for Ctrl+Z or Cmd+Z, without Shift. */
export function isUndoChord(event: KeyboardEvent): boolean {
  return isCtrlOrCmd(event) && chordLetter(event) === 'z' && !event.shiftKey;
}

/** True for Ctrl+Shift+Z or Cmd+Shift+Z. */
export function isRedoChord(event: KeyboardEvent): boolean {
  return isCtrlOrCmd(event) && chordLetter(event) === 'z' && event.shiftKey;
}

/** What opens over a page and has the keys while it is there. A tooltip and a snackbar take none. */
const LAYERS = 'mat-dialog-container, mat-bottom-sheet-container, '
  + '.cdk-overlay-container [role="menu"], .cdk-overlay-container [role="listbox"], .cdk-overlay-container [role="dialog"]';

/**
 * True while a dialog, a bottom sheet, a menu, an open select or a modal workspace has the keys, wherever
 * the focus is: a dialog takes it only once it has faded in. Who asks for its own keys (a modal workspace,
 * a field with its suggestions) names its layer in `own`, as a selector; what else is open still counts.
 */
export function isLayerOpen(own = ''): boolean {
  return !!document.querySelector(`:is(${LAYERS}, [role="dialog"][aria-modal="true"])${own && `:not(${own})`}`);
}

/** True when focus is in a typing context or something is open over the page, whatever modifiers are held. */
export function isShortcutContextBlocked(event: Event): boolean {
  return isTypingContext(event) || isLayerOpen();
}

/** The culling darkroom, a modal workspace with keys and Undo snackbars of its own. */
export const DARKROOM = '[data-undo-surface]';

/** Like {@link isShortcutContextBlocked}, except that the darkroom lets the key through. A dialog opened over it still blocks. */
export function isUndoContextBlocked(event: Event): boolean {
  return isTypingContext(event) || isLayerOpen(DARKROOM);
}

/** True for a key that prints a character, rather than naming one ('Enter', 'F5'). */
export function isPrintedKey(event: KeyboardEvent): boolean {
  return [...event.key].length === 1;
}

/**
 * True when Ctrl, Cmd or Alt makes the key a command rather than a character. What is printed counts, not
 * what printed it: `[` and `]` need AltGr on AZERTY and QWERTZ keyboards, which Windows reports as Ctrl+Alt,
 * and Option on a Mac, which is reported as Alt. Letters and digits have a key of their own, so there they
 * stay a command.
 */
export function isCommandChord(event: KeyboardEvent): boolean {
  if (!event.ctrlKey && !event.metaKey && !event.altKey) return false;
  const printing = event.getModifierState('AltGraph') || event.altKey && !event.ctrlKey && !event.metaKey;
  return !printing || !isPrintedKey(event) || /[\p{L}\p{N}]/u.test(event.key);
}

/**
 * True when a page-level shortcut on a character must stand down: focus is in a typing
 * context, a command modifier is held, or something is open over the page.
 */
export function isPageShortcutBlocked(event: KeyboardEvent): boolean {
  return isShortcutContextBlocked(event) || isCommandChord(event);
}

/**
 * True for the chord that opens the command palette: Ctrl+K or Cmd+K, without Shift. It counts in a text field
 * too, since nothing is typed with it, except Ctrl+K on a Mac, which deletes to the end of the line there.
 */
export function isPaletteChord(event: KeyboardEvent): boolean {
  return isCtrlOrCmd(event) && chordLetter(event) === 'k' && !event.shiftKey
    && !(event.ctrlKey && isTextField(event.target) && /Mac/.test(navigator.userAgent));
}

/** True when something is open over the page, other than the suggestions of the text field in focus. */
export function isPaletteChordBlocked(event: KeyboardEvent): boolean {
  const suggestions = isTextField(event.target) && event.target.getAttribute('aria-controls');
  return isLayerOpen(suggestions ? `[id="${suggestions}"]` : '');
}

const MODIFIER_KEYS = ['Shift', 'Control', 'Alt', 'AltGraph', 'Meta', 'CapsLock'];

/**
 * Waits `ms` for the second key of a two-key shortcut and hands it to `take`. No page handler sees that
 * key, so `S` after `G` never does what `S` does alone. A key that belongs to a text field, a dialog or
 * a command chord is left alone and ends the wait. Returns how to stop waiting.
 */
export function takeNextKey(ms: number, take: (event: KeyboardEvent) => void): () => void {
  const stop = () => {
    clearTimeout(timer);
    document.removeEventListener('keydown', onKey, true);
  };
  const onKey = (event: KeyboardEvent) => {
    if (event.repeat || MODIFIER_KEYS.includes(event.key)) return;
    stop();
    if (isImeKeystroke(event) || isPageShortcutBlocked(event)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    take(event);
  };
  const timer = setTimeout(stop, ms);
  // Capture phase: ahead of the handlers of the page, which listen while the key bubbles.
  document.addEventListener('keydown', onKey, true);
  return stop;
}
