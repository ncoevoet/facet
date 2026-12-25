import { of, Subject } from 'rxjs';
import { expect, onTestFinished, vi } from 'vitest';

/** What the page hears of the keys pressed: `page` is called for each one that no dialog on its way kept. */
export function pageKeys() {
  const page = vi.fn();
  document.addEventListener('keydown', page);
  onTestFinished(() => document.removeEventListener('keydown', page));
  return { page, press: (key: string) => document.body.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true })) };
}

/** What Material leaves in the page for a dialog with a button and a field, until the end of the test. */
export function dialogOnPage(): HTMLElement {
  const container = document.createElement('mat-dialog-container');
  container.innerHTML = '<button></button><input>';
  document.body.append(container);
  onTestFinished(() => container.remove());
  return container;
}

/** Stands in for a dialog that closes at once with `answer`. */
export const closesWith = (answer?: unknown) => ({ beforeClosed: () => of(answer), afterClosed: () => of(answer) });

/** Stands in for a dialog that closes when the test says so: `closing` gives its answer, `faded` the end of its fade. */
export function fadingDialog<R = unknown>() {
  const closing = new Subject<R>();
  const faded = new Subject<R>();
  return { ref: { beforeClosed: () => closing, afterClosed: () => faded, getState: () => 0 }, closing, faded };
}

/** Checks that the page hears no key between `ask` and its dialog. `open` is the mock that opens it; its stand-in must close at once. */
export async function expectKeysKept(ask: () => unknown, open: unknown): Promise<void> {
  const { page, press } = pageKeys();
  const asked = ask();
  press('k');
  expect(page).not.toHaveBeenCalled();
  await asked;
  await vi.waitFor(() => expect(open).toHaveBeenCalledOnce());
  press('k');
  expect(page).toHaveBeenCalledOnce();
}
