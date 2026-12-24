import type { MatDialogRef } from '@angular/material/dialog';
import { Subject } from 'rxjs';
import { openHoldingKeys } from './held-keys';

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
    pending = openHoldingKeys(() => new Promise<MatDialogRef<unknown>>(resolve => { open = () => resolve(ref()); }));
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

  it('is over once the field has the focus: the next keys are ordinary ones', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref()));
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
    pending = openHoldingKeys(() => Promise.resolve(ref()));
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
    pending = openHoldingKeys(() => Promise.resolve(ref()));
    type('a');
    await pending;
    expect(search.value).toBe('');
    const field = dialog().querySelector('input')!;
    field.focus();
    expect(search.value).toBe('');
    expect(field.value).toBe('a');
  });

  it('writes a line break in a text area, and hands Escape to a dialog without a field', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref()));
    type('a', 'Enter', 'b');
    await pending;
    const area = dialog('<textarea></textarea>').querySelector('textarea')!;
    area.focus();
    expect(area.value).toBe('a\nb');
    closed.next(undefined);
    document.body.replaceChildren();

    pending = openHoldingKeys(() => Promise.resolve(ref()));
    type('Escape');
    await pending;
    const sheet = dialog('');
    const seen = vi.fn();
    sheet.addEventListener('keydown', event => seen(event.key, event.keyCode));
    sheet.focus();
    expect(seen).toHaveBeenCalledOnce();
  });

  it('keeps the key code, which Material reads to close on Escape', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref()));
    press({ key: 'Escape', keyCode: 27 });
    await pending;
    const field = dialog().querySelector('input')!;
    const seen = vi.fn();
    field.addEventListener('keydown', event => seen(event.keyCode));
    field.focus();
    expect(seen).toHaveBeenCalledWith(27);
  });

  it('gives nothing more once one of the keys has closed the dialog', async () => {
    pending = openHoldingKeys(() => Promise.resolve(ref()));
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
    pending = openHoldingKeys(() => Promise.resolve(ref()));
    expect(press({ key: 'r', ctrlKey: true }).defaultPrevented).toBe(false);
    expect(press({ key: 'F5' }).defaultPrevented).toBe(false);
    expect(press({ key: 'k', ctrlKey: true }).defaultPrevented).toBe(true);
    expect(page).not.toHaveBeenCalled();
    await pending;
    const field = dialog().querySelector('input')!;
    field.focus();
    expect(field.value).toBe('');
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
    pending = openHoldingKeys(() => Promise.resolve(ref()));
    await pending;
    type('k');
    closed.next(undefined);
    type('x');
    expect(page.mock.calls.map(([event]) => event.key)).toEqual(['x']);
  });

  it('opens one dialog at a time', async () => {
    const second = vi.fn(() => Promise.resolve(ref()));
    pending = openHoldingKeys(() => Promise.resolve(ref()));
    expect(await openHoldingKeys(second)).toBeUndefined();
    expect(second).not.toHaveBeenCalled();
    await pending;
    expect(await openHoldingKeys(second)).toBeUndefined();
    dialog().querySelector('input')!.focus();
    // The first has the focus: a dialog opened from it is a new one.
    expect(await openHoldingKeys(second)).toBeDefined();
  });
});
