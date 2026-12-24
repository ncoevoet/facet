import type { MatDialogRef } from '@angular/material/dialog';
import { Subject } from 'rxjs';
import { holdKeysAhead, openHoldingKeys } from './held-keys';

describe('openHoldingKeys', () => {
  const page = vi.fn<(event: KeyboardEvent) => void>();
  let closed: Subject<unknown>;
  let state: number;
  let pending: Promise<unknown> | undefined;

  /** What Material leaves in the page, and the reference it returns. */
  const dialog = (inner = '<input>') => {
    const host = document.createElement('mat-dialog-container');
    host.tabIndex = -1;
    host.innerHTML = inner;
    document.body.append(host);
    return host;
  };
  const ref = () => ({ afterClosed: () => closed, getState: () => state }) as unknown as MatDialogRef<unknown>;
  const press = (init: KeyboardEventInit, target: Element = document.activeElement ?? document.body) => {
    const event = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init });
    target.dispatchEvent(event);
    return event;
  };
  const later = () => new Promise<void>(resolve => { setTimeout(resolve); });
  const type = (...keys: string[]) => keys.forEach(key => press({ key }));

  beforeEach(() => {
    closed = new Subject(); state = 0; pending = undefined;
    page.mockClear();
    document.addEventListener('keydown', page);
  });
  afterEach(async () => {
    closed.next(undefined); closed.complete();
    await pending;
    document.removeEventListener('keydown', page);
    document.body.replaceChildren();
  });

  it('keeps every key from the page until the field has the focus, then gives them to it in order', async () => {
    let open!: () => void;
    pending = openHoldingKeys(() => new Promise<typeof ref>(resolve => { open = () => resolve(ref); }));
    type('m', 'x', 'Backspace', 'A');
    const field = dialog().querySelector('input')!;
    const seen: string[] = [];
    field.addEventListener('keydown', event => seen.push(`${event.key}:${field.value}`));
    field.addEventListener('input', () => seen.push(`=${field.value}`));
    open();
    await pending;
    // The dialog is on the page, but its field has no focus yet: nothing has passed.
    type('p');
    expect(page).not.toHaveBeenCalled();
    expect(field.value).toBe('');
    type('Enter', 'Escape');
    field.focus();
    expect(field.value).toBe('mAp');
    expect(seen).toEqual(['m:', '=m', 'x:m', '=mx', 'Backspace:mx', '=m', 'A:m', '=mA', 'p:mA', '=mAp', 'Enter:mAp', 'Escape:mAp']);
  });

  it('does not write a key that a handler of the field took for itself', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref));
    type('a', 'b');
    await pending;
    const field = dialog().querySelector('input')!;
    field.addEventListener('keydown', event => { if (event.key === 'a') event.preventDefault(); });
    field.focus();
    expect(field.value).toBe('b');
  });

  it('is over once the field has the focus: the next keys are ordinary ones', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref));
    await pending;
    const field = dialog().querySelector('input')!;
    field.focus();
    expect(press({ key: 'a' }).defaultPrevented).toBe(false);
    expect(page).toHaveBeenCalledOnce();
    field.blur();
    expect(press({ key: 'k' }, document.body).defaultPrevented).toBe(false);
    expect(page).toHaveBeenCalledTimes(2);
  });

  it('gives the keys up at the next one when the focus came while the window was in the background', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref));
    type('a');
    await pending;
    const field = dialog().querySelector('input')!;
    // The browser sends no focusin to a window without the focus.
    field.addEventListener('focusin', event => event.stopImmediatePropagation());
    window.addEventListener('focusin', event => event.stopImmediatePropagation(), { capture: true, once: true });
    field.focus();
    expect(field.value).toBe('');
    expect(press({ key: 'b' }).defaultPrevented).toBe(false);
    expect(field.value).toBe('a');
  });

  it('does not take the focus of the page, or of another dialog that closes, for the field', async () => {
    const search = document.createElement('input');
    document.body.append(search);
    search.focus();
    pending = openHoldingKeys(() => Promise.resolve(ref));
    type('a');
    await pending;
    expect(search.value).toBe('');
    const field = dialog().querySelector('input')!;
    field.focus();
    expect(search.value).toBe('');
    expect(field.value).toBe('a');
  });

  it('writes a line break in a text area, and hands Escape to a dialog without a field', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref));
    type('a', 'Enter', 'b');
    await pending;
    const area = dialog('<textarea></textarea>').querySelector('textarea')!;
    area.focus();
    expect(area.value).toBe('a\nb');
    closed.next(undefined);
    document.body.replaceChildren();

    pending = openHoldingKeys(() => Promise.resolve(ref));
    await pending;
    type('Escape');
    const sheet = dialog('');
    const seen = vi.fn();
    sheet.addEventListener('keydown', event => seen(event.key, event.keyCode));
    sheet.focus();
    expect(seen).toHaveBeenCalledOnce();
  });

  it.each([
    [['a', 'b', 'ArrowLeft', 'c'], 'acb'],
    [['a', 'b', 'Home', 'c', 'ArrowRight', 'd'], 'cadb'],
    [['a', 'b', 'Home', 'Delete', 'End', 'c'], 'bc'],
    [['😀', 'b', 'ArrowLeft', 'ArrowLeft', 'Delete', 'ArrowLeft', 'c'], 'cb'],
  ])('moves the caret and deletes as the keys %j do', async (keys, value) => {
    pending = openHoldingKeys(() => Promise.resolve(ref));
    type(...keys);
    await pending;
    const field = dialog().querySelector('input')!;
    field.focus();
    expect(field.value).toBe(value);
  });

  it.each([
    [['a', 'Enter', 'b', 'Home', 'c', 'ArrowLeft', 'ArrowLeft', 'd', 'Home', 'e'], 'ead\ncb'],
    [['Enter', 'b', 'ArrowLeft', 'ArrowLeft', 'Home', 'c'], 'c\nb'],
  ])('moves the caret within its line in a text area as the keys %j do', async (keys, value) => {
    pending = openHoldingKeys(() => Promise.resolve(ref));
    type(...keys);
    await pending;
    const field = dialog('<textarea></textarea>').querySelector('textarea')!;
    field.focus();
    expect(field.value).toBe(value);
  });

  it('keeps the key code, which Material reads to close on Escape', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref));
    await pending;
    press({ key: 'Escape', keyCode: 27 });
    const field = dialog().querySelector('input')!;
    const seen = vi.fn();
    field.addEventListener('keydown', event => seen(event.keyCode));
    field.focus();
    expect(seen).toHaveBeenCalledWith(27);
  });

  describe('a field that has no caret to read', () => {
    // jsdom has no editing commands. A browser answers them on the focused field, and refuses one that takes no text.
    const edit = vi.fn<(command: string, ui?: boolean, text?: string) => boolean>();
    beforeEach(() => { edit.mockReset(); Object.assign(document, { execCommand: edit }); });
    afterEach(() => { Reflect.deleteProperty(document, 'execCommand'); });

    it.each(['checkbox', 'radio', 'range', 'number', 'email'])('loses no key typed after a letter (%s)', async kind => {
      pending = openHoldingKeys(() => Promise.resolve(ref));
      type('x', 'Backspace', 'Escape');
      await pending;
      const field = dialog(`<input type="${kind}">`).querySelector('input')!;
      const seen: string[] = [];
      const input = vi.fn();
      field.addEventListener('keydown', event => seen.push(event.key));
      field.addEventListener('input', input);
      field.focus();
      expect(seen).toEqual(['x', 'Backspace', 'Escape']);
      // Whether anything was typed is for the browser to say.
      expect(input).not.toHaveBeenCalled();
      expect(field.checked).toBe(false);
    });

    it('types in a number field the way the browser does', async () => {
      pending = openHoldingKeys(() => Promise.resolve(ref));
      type('1', '.', 'Backspace', 'Enter', '5');
      await pending;
      dialog('<input type="number">').querySelector('input')!.focus();
      expect(edit.mock.calls).toEqual([['insertText', false, '1'], ['insertText', false, '.'], ['delete'], ['insertText', false, '5']]);
    });
  });

  it('gives nothing more once one of the keys has closed the dialog', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref));
    type('a', 'Enter', 'b', 'Enter');
    await pending;
    const field = dialog().querySelector('input')!;
    const picked = vi.fn();
    field.addEventListener('keydown', event => { if (event.key === 'Enter') { picked(); state = 1; } });
    field.focus();
    expect(picked).toHaveBeenCalledOnce();
    expect(field.value).toBe('a');
  });

  it('leaves the chords of the browser to it, but not to the page', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref));
    expect(press({ key: 'r', ctrlKey: true }).defaultPrevented).toBe(false);
    expect(press({ key: 'F5' }).defaultPrevented).toBe(false);
    expect(press({ key: 'k', ctrlKey: true }).defaultPrevented).toBe(true);
    expect(page).not.toHaveBeenCalled();
    await pending;
    const field = dialog().querySelector('input')!;
    field.focus();
    expect(field.value).toBe('');
  });

  it('keeps the letters of Option and AltGr, but not a command of Alt', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref));
    const written = [press({ key: 'C' }), press({ key: 'œ', altKey: true }), press({ key: '@', altKey: true, ctrlKey: true, modifierAltGraph: true }),
      press({ key: 'ł', altKey: true, ctrlKey: true, modifierAltGraph: true })];
    expect(written.every(event => event.defaultPrevented)).toBe(true);
    const commands = [press({ key: 'd', altKey: true }), press({ key: 'ArrowLeft', altKey: true }), press({ key: 'End', ctrlKey: true }), press({ key: '+', metaKey: true })];
    expect(commands.some(event => event.defaultPrevented)).toBe(false);
    expect(page).not.toHaveBeenCalled();
    await pending;
    const field = dialog().querySelector('input')!;
    field.focus();
    expect(field.value).toBe('Cœ@ł');
  });

  it.each([
    ['does not open', () => later().then(() => undefined)],
    ['fails', () => later().then(() => { throw new Error('offline'); })],
  ])('gives the page its keys back when the dialog %s', async (_name, open) => {
    const opened = openHoldingKeys(open as () => Promise<undefined>).catch((error: Error) => error.message);
    type('k');
    expect(page).not.toHaveBeenCalled();
    await opened;
    type('x');
    expect(page.mock.calls.map(([event]) => event.key)).toEqual(['x']);
  });

  it('ends when the dialog closes before it had the focus', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref));
    await pending;
    type('k');
    closed.next(undefined);
    type('x');
    expect(page.mock.calls.map(([event]) => event.key)).toEqual(['x']);
  });

  it('opens one dialog at a time', async () => {
    const second = vi.fn(() => Promise.resolve(ref));
    pending = openHoldingKeys(() => Promise.resolve(ref));
    expect(await openHoldingKeys(second)).toBeUndefined();
    expect(second).not.toHaveBeenCalled();
    await pending;
    expect(await openHoldingKeys(second)).toBeUndefined();
    dialog().querySelector('input')!.focus();
    // The first has the focus: a dialog opened from it is a new one.
    expect(await openHoldingKeys(second)).toBeDefined();
  });

  describe('an answer that does not come', () => {
    const opened = vi.fn(ref);
    let answer: () => void;
    let result: unknown;

    /** Waits for a dialog that opens once `answer` is called, started by a key or by the mouse. */
    const wait = (start: Event = new KeyboardEvent('keydown', { key: 'l' })) => {
      const starter = document.body.appendChild(document.createElement('button'));
      starter.addEventListener(start.type, event => {
        event.stopPropagation();
        result = 'waiting';
        pending = openHoldingKeys(() => new Promise<typeof ref>(resolve => { answer = () => resolve(opened); })).then(got => { result = got; });
      }, { once: true });
      starter.dispatchEvent(start);
      starter.remove();
    };
    const keysOfPage = () => page.mock.calls.map(([event]) => event.key);
    const settle = async () => { for (let i = 0; i < 8; i++) await Promise.resolve(); };

    beforeEach(() => { opened.mockClear(); });
    afterEach(() => { answer(); vi.useRealTimers(); history.replaceState(null, '', '/'); });

    /** The wait is over: the caller goes on without a dialog, the page has its keys and the answer is too late. */
    const isOver = async (seen: string[] = []) => {
      await settle();
      expect(result).toBeUndefined();
      expect(press({ key: 'x' }).defaultPrevented).toBe(false);
      expect(keysOfPage()).toEqual([...seen, 'x']);
      answer();
      await settle();
      expect(opened).not.toHaveBeenCalled();
    };

    it('is given up with Escape, which does nothing else, and the letters typed before are dropped', async () => {
      wait();
      type('m', 'a');
      expect(press({ key: 'Escape' }).defaultPrevented).toBe(true);
      await isOver();
    });

    it('is given up by leaving with Tab, which moves the focus as always', async () => {
      wait();
      type('m');
      expect(press({ key: 'Tab' }).defaultPrevented).toBe(false);
      await isOver(['Tab']);
    });

    it('is given up by a press of the mouse, which opens its own dialog at once', async () => {
      wait();
      type('m');
      const down = new Event('pointerdown', { bubbles: true, cancelable: true });
      document.body.dispatchEvent(down);
      expect(down.defaultPrevented).toBe(false);
      const another = vi.fn(ref);
      const second = openHoldingKeys(() => Promise.resolve(another));
      expect(await second).toBeDefined();
      expect(another).toHaveBeenCalledOnce();
      dialog().querySelector('input')!.focus();
      expect(document.querySelector('input')!.value).toBe('');
      document.body.replaceChildren();
      await isOver();
    });

    it('does not hold back a click that no press came before', async () => {
      wait();
      const another = vi.fn(ref);
      const button = document.body.appendChild(document.createElement('button'));
      button.addEventListener('click', () => void openHoldingKeys(() => Promise.resolve(another)));
      button.click();
      await settle();
      expect(another).toHaveBeenCalledOnce();
      expect(result).toBeUndefined();
      dialog().querySelector('input')!.focus();
    });

    it('is given up when a text field takes the focus, but not when a menu gives it back to its button', async () => {
      wait();
      document.body.appendChild(document.createElement('button')).focus();
      type('m');
      expect(keysOfPage()).toEqual([]);
      const field = document.body.appendChild(document.createElement('input'));
      field.focus();
      expect(field.value).toBe('');
      await isOver();
    });

    it('is given up when the page changes', async () => {
      wait();
      type('m');
      history.pushState(null, '', '/albums');
      expect(press({ key: 'Escape' }).defaultPrevented).toBe(false);
      await isOver(['Escape']);
    });

    it('opens nothing on another page, even when no key was pressed there', async () => {
      wait();
      history.pushState(null, '', '/albums');
      answer();
      await settle();
      expect(opened).not.toHaveBeenCalled();
      expect(result).toBeUndefined();
    });

    it('is over after ten seconds', async () => {
      vi.useFakeTimers();
      wait();
      type('m');
      vi.advanceTimersByTime(9_999);
      type('a');
      expect(keysOfPage()).toEqual([]);
      vi.advanceTimersByTime(1);
      await isOver();
    });

    it('may take longer for a click, but holds the keys no longer than that', async () => {
      vi.useFakeTimers();
      wait(new MouseEvent('click'));
      vi.advanceTimersByTime(60_000);
      answer();
      await settle();
      expect(opened).toHaveBeenCalledOnce();
      dialog().querySelector('input')!.focus();
      document.body.replaceChildren();
      opened.mockClear();

      wait(new MouseEvent('click'));
      vi.advanceTimersByTime(10_000);
      expect(press({ key: 'Escape' }).defaultPrevented).toBe(false);
      await isOver(['Escape']);
    });

    it('is over after ten seconds for a click too, once a key was typed', async () => {
      vi.useFakeTimers();
      wait(new MouseEvent('click'));
      type('m');
      vi.advanceTimersByTime(10_000);
      await isOver();
    });

    it('lets the keys go when the dialog is there but never takes the focus', async () => {
      vi.useFakeTimers();
      wait();
      vi.advanceTimersByTime(9_000);
      answer();
      await settle();
      type('m');
      document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }));
      vi.advanceTimersByTime(9_999);
      type('m');
      expect(keysOfPage()).toEqual([]);
      vi.advanceTimersByTime(1);
      type('x');
      expect(keysOfPage()).toEqual(['x']);
    });
  });

  describe('a dialog that follows another', () => {
    it('gets what was typed while the first one closed', async () => {
      const release = holdKeysAhead();
      type('x', 'Escape');
      const old = dialog('<input id="old">');
      old.querySelector('input')!.focus();
      type('a');
      old.remove();
      expect(page).not.toHaveBeenCalled();
      pending = openHoldingKeys(() => Promise.resolve(ref));
      release();
      type('b');
      await pending;
      expect(page).not.toHaveBeenCalled();
      const field = dialog().querySelector('input')!;
      const seen: string[] = [];
      field.addEventListener('keydown', event => seen.push(event.key));
      field.focus();
      expect(seen).toEqual(['x', 'Escape', 'a', 'b']);
      expect(field.value).toBe('xab');
    });

    it('gets the rest of what was typed ahead of the first one', async () => {
      let release!: () => void;
      pending = openHoldingKeys(() => Promise.resolve(ref));
      type('a', 'Enter', 'x', 'y');
      await pending;
      const field = dialog().querySelector('input')!;
      field.addEventListener('keydown', event => { if (event.key === 'Enter') { state = 1; release = holdKeysAhead(); } });
      field.focus();
      document.body.replaceChildren();
      state = 0;
      pending = openHoldingKeys(() => Promise.resolve(ref));
      release();
      await pending;
      const next = dialog().querySelector('input')!;
      next.focus();
      expect(next.value).toBe('xy');
    });

    it('drops the keys when none follows', async () => {
      const release = holdKeysAhead();
      type('x');
      release();
      type('y');
      expect(page.mock.calls.map(([event]) => event.key)).toEqual(['y']);
    });
  });
});
