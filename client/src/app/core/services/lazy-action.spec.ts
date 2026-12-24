import { ErrorHandler, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { MatDialogRef } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { of } from 'rxjs';
import { pageKeys } from '../../../testing/page-keys';
import { AuthService } from './auth.service';
import { I18nService } from './i18n.service';
import { injectLazyAction, injectLazyDialog } from './lazy-action';

describe('lazy actions', () => {
  const owner = signal('alice');
  const open = vi.fn();
  const handleError = vi.fn();

  beforeEach(() => {
    owner.set('alice');
    open.mockClear();
    handleError.mockClear();
    TestBed.configureTestingModule({ providers: [
      provideRouter([]),
      { provide: AuthService, useValue: { identity: owner, isEdition: () => false } },
      { provide: I18nService, useValue: { t: (key: string) => key } },
      { provide: MatSnackBar, useValue: { open } },
      { provide: ErrorHandler, useValue: { handleError } },
    ] });
  });

  it('reports rejected loads for read-only actions and leaves a retry available', async () => {
    const load = TestBed.runInInjectionContext(injectLazyAction);
    const failure = new Error('offline');
    expect(await load(() => Promise.reject(failure))).toBeUndefined();
    expect(handleError).toHaveBeenCalledExactlyOnceWith(failure);
    expect(open).toHaveBeenCalledExactlyOnceWith('errors.action_load_failed', '', expect.anything());
    const chunk = { dialog: 'shortcuts' };
    expect(await load(() => Promise.resolve(chunk))).toBe(chunk);
  });

  it('honours a caller that invalidates the target while the page stays open', async () => {
    const load = TestBed.runInInjectionContext(injectLazyAction);
    let current = true;
    const pending = load(() => Promise.reject(new Error('offline')), () => current);
    current = false;
    expect(await pending).toBeUndefined();
    expect(open).not.toHaveBeenCalled();
    expect(handleError).toHaveBeenCalledTimes(1);
  });

  it('goes on after a navigation when the dialog belongs to no address, but not for another account', async () => {
    const load = TestBed.runInInjectionContext(injectLazyAction);
    const chunk = { dialog: 'palette' };
    const late = () => load(() => new Promise<typeof chunk>(resolve => { setTimeout(() => resolve(chunk)); }), undefined, { sameAddress: false });
    const searched = late();
    await TestBed.inject(Router).navigateByUrl('/?search=hal');
    expect(await searched).toBe(chunk);
    const switched = late();
    owner.set('bob');
    expect(await switched).toBeUndefined();
  });

  it('keeps what is typed while the code of a dialog loads from the page', async () => {
    const openDialog = TestBed.runInInjectionContext(injectLazyDialog);
    const ref = { afterClosed: () => of(undefined) } as MatDialogRef<unknown>;
    let finish!: (module: { dialog: string }) => void;
    const show = vi.fn(() => ref);
    const { page, press } = pageKeys();
    const opened = openDialog(() => new Promise<{ dialog: string }>(resolve => { finish = resolve; }), show);
    press('k');
    expect(page).not.toHaveBeenCalled();
    expect(show).not.toHaveBeenCalled();
    finish({ dialog: 'caption' });
    expect(await opened).toBe(ref);
    expect(show).toHaveBeenCalledExactlyOnceWith({ dialog: 'caption' });
  });

  it.each([
    ['its target is gone', () => Promise.resolve({}), () => false],
    ['its code cannot be loaded', () => Promise.reject(new Error('offline')), undefined],
  ])('opens no dialog when %s, and gives the keys back to the page', async (_why, load, valid) => {
    const openDialog = TestBed.runInInjectionContext(injectLazyDialog);
    const show = vi.fn();
    const { page, press } = pageKeys();
    expect(await openDialog<object, unknown, unknown>(load, show, valid)).toBeUndefined();
    expect(show).not.toHaveBeenCalled();
    press('k');
    expect(page).toHaveBeenCalledOnce();
  });

  for (const change of ['navigation', 'account']) {
    it('suppresses both a late notice and a late dialog after ' + change, async () => {
      const load = TestBed.runInInjectionContext(injectLazyAction);
      let reject!: (error: Error) => void;
      let finish!: (module: string) => void;
      const failed = load(() => new Promise<string>((_, fail) => { reject = fail; }), () => true);
      const success = load(() => new Promise<string>(resolve => { finish = resolve; }), () => true);
      if (change === 'account') owner.set('bob');
      else await TestBed.inject(Router).navigateByUrl('/?elsewhere=1');
      const error = new Error('offline');
      reject(error);
      finish('stale dialog');
      expect(await failed).toBeUndefined();
      expect(await success).toBeUndefined();
      expect(handleError).toHaveBeenCalledExactlyOnceWith(error);
      expect(open).not.toHaveBeenCalled();
    });
  }
});
