import { chordLetter, isLayerOpen, isPageShortcutBlocked, isPaletteChord, isRedoChord, isTextField, isTypingContext, isUndoChord, isUndoContextBlocked } from './keyboard';

function eventFrom(el: Partial<HTMLElement> | null): Event {
  return { target: el } as unknown as Event;
}

describe('isTypingContext', () => {
  it('is true for INPUT / TEXTAREA / SELECT', () => {
    expect(isTypingContext(eventFrom({ tagName: 'INPUT' } as HTMLElement))).toBe(true);
    expect(isTypingContext(eventFrom({ tagName: 'TEXTAREA' } as HTMLElement))).toBe(true);
    expect(isTypingContext(eventFrom({ tagName: 'SELECT' } as HTMLElement))).toBe(true);
  });

  it('is true for contenteditable', () => {
    expect(isTypingContext(eventFrom({ tagName: 'DIV', isContentEditable: true } as HTMLElement))).toBe(true);
  });

  it.each(['combobox', 'listbox', 'option', 'menu', 'menubar', 'menuitem', 'menuitemcheckbox', 'menuitemradio'])('recognizes a nested target in an ARIA %s', role => {
    const control = document.createElement('div');
    control.setAttribute('role', role);
    const label = document.createElement('span');
    control.appendChild(label);
    expect(isTypingContext(eventFrom(label))).toBe(true);
  });

  it('is false for a plain element', () => {
    expect(isTypingContext(eventFrom({ tagName: 'DIV', isContentEditable: false } as HTMLElement))).toBe(false);
  });

  it('is false when there is no target', () => {
    expect(isTypingContext(eventFrom(null))).toBe(false);
  });
});

describe('isTextField', () => {
  it.each([
    ['text', true], ['search', true], ['number', true], ['password', true],
    ['checkbox', false], ['radio', false], ['range', false], ['button', false],
  ])('tells an input of type %s with a caret from one without: %s', (type, caret) => {
    const input = document.createElement('input');
    input.type = type;
    expect(isTextField(input)).toBe(caret);
  });

  it('is true for a textarea, false for a button or nothing', () => {
    expect(['textarea', 'button'].map(tag => !!isTextField(document.createElement(tag)))).toEqual([true, false]);
    expect(isTextField(null)).toBe(false);
  });
});

describe('isPageShortcutBlocked', () => {
  function key(init: KeyboardEventInit = {}, target: Element = document.body): KeyboardEvent {
    const event = new KeyboardEvent('keydown', { key: 'b', bubbles: true, ...init });
    target.dispatchEvent(event);
    return event;
  }
  afterEach(() => document.body.replaceChildren());

  it('is false for a plain key on the page', () => {
    expect(isPageShortcutBlocked(key())).toBe(false);
  });

  it('is true in a typing context', () => {
    const input = document.createElement('input');
    document.body.append(input);
    expect(isPageShortcutBlocked(key({}, input))).toBe(true);
  });

  it.each(['[', ']', '/', '+'])('is false for %s typed with AltGr, which Windows reports as Ctrl+Alt', character => {
    expect(isPageShortcutBlocked(key({ key: character, ctrlKey: true, altKey: true, modifierAltGraph: true }))).toBe(false);
    expect(isPageShortcutBlocked(key({ key: character, ctrlKey: true, altKey: true }))).toBe(true);
  });

  it.each(['[', ']', '|', '~'])('is false for %s typed with Option, which a Mac reports as Alt', character => {
    expect(isPageShortcutBlocked(key({ key: character, code: 'Digit5', altKey: true }))).toBe(false);
    expect(isPageShortcutBlocked(key({ key: character, metaKey: true }))).toBe(true);
    expect(isPageShortcutBlocked(key({ key: character, altKey: true, metaKey: true }))).toBe(true);
  });

  it.each(['b', '7', 'ArrowLeft'])('is true for %s with AltGr, which types no character of its own', name => {
    expect(isPageShortcutBlocked(key({ key: name, ctrlKey: true, altKey: true, modifierAltGraph: true }))).toBe(true);
  });

  it.each([{ ctrlKey: true }, { metaKey: true }, { altKey: true }])('is true with a modifier held (%o)', init => {
    expect(isPageShortcutBlocked(key(init))).toBe(true);
  });

  it('blocks photo actions while a settings or help popover is open', () => {
    const panel = document.createElement('section');
    panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-modal', 'true');
    document.body.append(panel);
    expect(isPageShortcutBlocked(key({ key: 'x' }))).toBe(true);
    panel.remove();
    expect(isPageShortcutBlocked(key({ key: 'x' }))).toBe(false);
  });

  it.each(['mat-dialog-container', 'mat-bottom-sheet-container'])('is true while a %s is open', tag => {
    document.body.append(document.createElement(tag));
    expect(isPageShortcutBlocked(key())).toBe(true);
  });
});

describe('isUndoChord / isRedoChord', () => {
  const chord = (init: KeyboardEventInit) => new KeyboardEvent('keydown', init);

  it.each([
    ['Ctrl+Z', { key: 'z', ctrlKey: true }, true, false],
    ['Cmd+Z', { key: 'z', metaKey: true }, true, false],
    ['Ctrl+Shift+Z', { key: 'Z', ctrlKey: true, shiftKey: true }, false, true],
    ['Cmd+Shift+Z', { key: 'Z', metaKey: true, shiftKey: true }, false, true],
    ['Ctrl+Cmd+Shift+Z', { key: 'Z', ctrlKey: true, metaKey: true, shiftKey: true }, false, false],
    ['Ctrl+Alt+Shift+Z (AltGr layouts)', { key: 'Z', ctrlKey: true, altKey: true, shiftKey: true }, false, false],
    ['Shift+Z', { key: 'Z', shiftKey: true }, false, false],
  ])('%s', (_name, init, undo, redo) => {
    expect(isUndoChord(chord(init))).toBe(undo);
    expect(isRedoChord(chord(init))).toBe(redo);
  });
});

describe('isPaletteChord / chordLetter', () => {
  const chord = (init: KeyboardEventInit) => new KeyboardEvent('keydown', init);

  it('takes the letter of a keyboard without Latin letters from the place of the key', () => {
    expect(isPaletteChord(chord({ key: 'л', code: 'KeyK', ctrlKey: true }))).toBe(true);
    expect(isPaletteChord(chord({ key: 'Л', code: 'KeyK', metaKey: true }))).toBe(true);
    expect(isUndoChord(chord({ key: 'я', code: 'KeyZ', ctrlKey: true }))).toBe(true);
    expect(isRedoChord(chord({ key: 'Я', code: 'KeyZ', ctrlKey: true, shiftKey: true }))).toBe(true);
    expect(chordLetter(chord({ key: 'φ', code: 'KeyF' }))).toBe('f');
  });

  it('leaves Ctrl+Shift+K to the browser', () => {
    expect(isPaletteChord(chord({ key: 'K', code: 'KeyK', ctrlKey: true, shiftKey: true }))).toBe(false);
  });

  it('takes the keydown without a key that Chrome sends when it fills in a form', () => {
    const filled = new Event('keydown') as KeyboardEvent;
    expect([isPaletteChord, isUndoChord, isRedoChord].map(is => is(filled))).toEqual([false, false, false]);
  });

  it('keeps the letter a Latin keyboard prints, wherever its key is', () => {
    // AZERTY has A on the key a QWERTY keyboard calls Q, Dvorak prints ';' on Z.
    expect(chordLetter(chord({ key: 'a', code: 'KeyQ' }))).toBe('a');
    expect(isUndoChord(chord({ key: ';', code: 'KeyZ', ctrlKey: true }))).toBe(false);
    expect(isPaletteChord(chord({ key: 't', code: 'KeyK', ctrlKey: true }))).toBe(false);
  });
});

describe('isLayerOpen', () => {
  const add = (html: string) => { document.body.innerHTML = html; };
  afterEach(() => document.body.replaceChildren());

  it.each([
    ['a dialog', '<mat-dialog-container></mat-dialog-container>'],
    ['a bottom sheet', '<mat-bottom-sheet-container></mat-bottom-sheet-container>'],
    ['a menu', '<div class="cdk-overlay-container"><div role="menu"></div></div>'],
    ['an open select', '<div class="cdk-overlay-container"><div role="listbox"></div></div>'],
    ['a date picker', '<div class="cdk-overlay-container"><mat-datepicker-content role="dialog"></mat-datepicker-content></div>'],
    ['a slideshow', '<div role="dialog" aria-modal="true"></div>'],
  ])('is true for %s, wherever the focus is', (_name, html) => {
    add(html);
    expect(isLayerOpen()).toBe(true);
    expect(isPageShortcutBlocked(new KeyboardEvent('keydown', { key: 'x' }))).toBe(true);
    expect(isUndoContextBlocked(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true }))).toBe(true);
  });

  it.each([
    ['a tooltip', '<div class="cdk-overlay-container"><mat-tooltip-component></mat-tooltip-component></div>'],
    ['a snackbar', '<div class="cdk-overlay-container"><mat-snack-bar-container></mat-snack-bar-container></div>'],
    ['a list on the page', '<ul role="listbox"></ul>'],
  ])('is false for %s', (_name, html) => {
    add(html);
    expect(isLayerOpen()).toBe(false);
  });

  it('leaves out the modal workspace whose own keys are asked about', () => {
    add('<div role="dialog" aria-modal="true" data-undo-surface></div>');
    expect(isLayerOpen()).toBe(true);
    expect(isLayerOpen('[data-undo-surface]')).toBe(false);
    document.body.append(document.createElement('mat-dialog-container'));
    expect(isLayerOpen('[data-undo-surface]')).toBe(true);
  });
});
