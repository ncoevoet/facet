import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { NavigationStart, Router } from '@angular/router';
import { SwUpdate } from '@angular/service-worker';
import { Subject } from 'rxjs';
import { GalleryStore } from '../../features/gallery/gallery.store';
import { I18N } from '../i18n/keys';
import {
  AppUpdateService, IDLE_RECHECK_INTERVAL_MS, PAGE_RELOAD, UNRECOVERABLE_RELOAD_WINDOW_MS, UPDATE_CHECK_INTERVAL_MS,
} from './app-update.service';
import { I18nService } from './i18n.service';

const ready = (hash: string) => ({ type: 'VERSION_READY', latestVersion: { hash } });
const flush = () => vi.advanceTimersByTimeAsync(0);

describe('AppUpdateService', () => {
  let versionUpdates: Subject<unknown>;
  let unrecoverable: Subject<unknown>;
  let sw: {
    isEnabled: boolean; versionUpdates: Subject<unknown>; unrecoverable: Subject<unknown>;
    checkForUpdate: ReturnType<typeof vi.fn>; activateUpdate: ReturnType<typeof vi.fn>;
  };
  let reload: ReturnType<typeof vi.fn>;
  let open: ReturnType<typeof vi.fn>;
  let onAction: Subject<void>;
  let dialogs: unknown[];
  let snackBar: { open: typeof open; _openedSnackBarRef: unknown };
  let router: { url: string; events: Subject<unknown> };
  const selectionCount = signal(0);
  const pinnedPaths = signal<string[] | null>(null);

  function setup(isEnabled = true) {
    versionUpdates = new Subject();
    unrecoverable = new Subject();
    sw = {
      isEnabled, versionUpdates, unrecoverable,
      checkForUpdate: vi.fn(() => Promise.resolve(false)),
      activateUpdate: vi.fn(() => Promise.resolve(true)),
    };
    reload = vi.fn();
    onAction = new Subject<void>();
    // As Material does: the snackbar opened last is the one on screen.
    open = vi.fn(() => (snackBar._openedSnackBarRef = { onAction: () => onAction }));
    snackBar = { open, _openedSnackBarRef: null };
    router = { url: '/', events: new Subject() };
    selectionCount.set(0);
    pinnedPaths.set(null);
    dialogs = [];
    TestBed.configureTestingModule({
      providers: [
        { provide: SwUpdate, useValue: sw },
        { provide: PAGE_RELOAD, useValue: reload },
        { provide: MatSnackBar, useValue: snackBar },
        { provide: MatDialog, useValue: { get openDialogs() { return dialogs; } } },
        { provide: Router, useValue: router },
        { provide: GalleryStore, useValue: { selectionCount, pinnedPaths } },
        { provide: I18nService, useValue: { t: (k: string) => k } },
      ],
    });
    TestBed.inject(AppUpdateService).start();
  }

  beforeEach(() => {
    vi.useFakeTimers();
    sessionStorage.clear();
  });

  afterEach(() => {
    (document.activeElement as HTMLElement | null)?.blur();
    document.body.innerHTML = '';
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  /** A build arrives while the page is busy: it waits, and lands within one look after the page goes idle. */
  async function expectDeferredUntil(idle: () => void) {
    versionUpdates.next(ready('waiting'));
    await vi.advanceTimersByTimeAsync(3 * IDLE_RECHECK_INTERVAL_MS);
    expect(reload).not.toHaveBeenCalled();
    expect(sw.activateUpdate).not.toHaveBeenCalled();
    idle();
    await vi.advanceTimersByTimeAsync(IDLE_RECHECK_INTERVAL_MS);
    expect(sw.activateUpdate).toHaveBeenCalledTimes(1);
    expect(reload).toHaveBeenCalledTimes(1);
  }

  function addField<K extends 'input' | 'textarea'>(tag: K, value = ''): HTMLElementTagNameMap[K] {
    const field = document.createElement(tag);
    document.body.appendChild(field);
    if (value) {
      field.value = value;
      field.dispatchEvent(new Event('input', { bubbles: true }));
    }
    return field;
  }

  it('does nothing without an enabled service worker', () => {
    setup(false);
    versionUpdates.next(ready('a'));
    expect(sw.checkForUpdate).not.toHaveBeenCalled();
    expect(reload).not.toHaveBeenCalled();
  });

  describe('looking for updates', () => {
    it('checks at startup, when the tab becomes visible, and on an interval', async () => {
      setup();
      expect(sw.checkForUpdate).toHaveBeenCalledTimes(1);
      document.dispatchEvent(new Event('visibilitychange'));
      expect(sw.checkForUpdate).toHaveBeenCalledTimes(2);
      await vi.advanceTimersByTimeAsync(UPDATE_CHECK_INTERVAL_MS);
      expect(sw.checkForUpdate).toHaveBeenCalledTimes(3);
    });

    it('survives a failing check', async () => {
      setup();
      sw.checkForUpdate.mockRejectedValueOnce(new Error('offline'));
      document.dispatchEvent(new Event('visibilitychange'));
      await flush();
      expect(reload).not.toHaveBeenCalled();
    });
  });

  describe('VERSION_READY', () => {
    it('activates and reloads at once when the page is idle', async () => {
      setup();
      versionUpdates.next(ready('hash-1'));
      await flush();
      expect(sw.activateUpdate).toHaveBeenCalledTimes(1);
      expect(reload).toHaveBeenCalledTimes(1);
      expect(open).not.toHaveBeenCalled();
    });

    it('ignores other version events', async () => {
      setup();
      versionUpdates.next({ type: 'VERSION_DETECTED' });
      await flush();
      expect(reload).not.toHaveBeenCalled();
      expect(open).not.toHaveBeenCalled();
    });

    it.each<[string, () => void, () => void]>([
      ['a dialog is open', () => { dialogs = [{}]; }, () => { dialogs = []; }],
      ['a menu or select is open', () => { document.body.innerHTML = '<div class="cdk-overlay-backdrop"></div>'; }, () => { document.body.innerHTML = ''; }],
      ['a slideshow runs', () => { document.body.innerHTML = '<app-lazy-slideshow></app-lazy-slideshow>'; }, () => { document.body.innerHTML = ''; }],
      ['photos are selected', () => selectionCount.set(2), () => selectionCount.set(0)],
      ['the gallery shows a list from the assistant', () => pinnedPaths.set(['/a.jpg']), () => pinnedPaths.set(null)],
      ['a page with unconfirmed choices is open', () => { router.url = '/culling?mode=similar'; }, () => { router.url = '/'; }],
      ['a text field has focus', () => addField('input').focus(), () => (document.activeElement as HTMLElement).blur()],
      ['a field that lost focus holds typed text', () => { addField('textarea', 'draft'); }, () => { document.querySelector('textarea')!.value = ''; }],
      ['another snackbar is open', () => { snackBar._openedSnackBarRef = {}; }, () => { snackBar._openedSnackBarRef = null; }],
    ])('waits while %s', async (_case, begin, end) => {
      setup();
      begin();
      await expectDeferredUntil(end);
    });

    it('waits while the page is fullscreen', async () => {
      setup();
      let shown: Element | null = document.body;
      Object.defineProperty(document, 'fullscreenElement', { configurable: true, get: () => shown });
      try {
        await expectDeferredUntil(() => { shown = null; });
      } finally {
        delete (document as unknown as Record<string, unknown>)['fullscreenElement'];
      }
    });

    it('says once that the reload waits, without replacing another snackbar', async () => {
      setup();
      dialogs = [{}];
      const undo = {};
      snackBar._openedSnackBarRef = undo;
      versionUpdates.next(ready('hash-2'));
      await vi.advanceTimersByTimeAsync(IDLE_RECHECK_INTERVAL_MS);
      expect(open).not.toHaveBeenCalled();

      snackBar._openedSnackBarRef = null;
      await vi.advanceTimersByTimeAsync(IDLE_RECHECK_INTERVAL_MS);
      expect(open).toHaveBeenCalledExactlyOnceWith(I18N.pwa.update_when_idle, I18N.pwa.reload, { duration: expect.any(Number) });
      snackBar._openedSnackBarRef = null;
      await vi.advanceTimersByTimeAsync(3 * IDLE_RECHECK_INTERVAL_MS);
      expect(open).toHaveBeenCalledTimes(1);
    });

    it('its own message does not hold the reload back', async () => {
      setup();
      dialogs = [{}];
      await expectDeferredUntil(() => { dialogs = []; });
      expect(open).toHaveBeenCalledTimes(1);
    });

    it('ignores a value nobody typed, a field that is gone, and a focused button', async () => {
      setup();
      addField('input').value = 'loaded from the server';
      addField('textarea', 'x').remove();
      const button = document.createElement('button');
      document.body.appendChild(button);
      button.focus();
      versionUpdates.next(ready('hash-preset'));
      await flush();
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it.each<[string, () => void]>([
      ['a form submit', () => document.dispatchEvent(new Event('submit'))],
      ['a route change', () => router.events.next(new NavigationStart(1, '/albums'))],
    ])('%s ends the wait for typed text', async (_case, used) => {
      setup();
      addField('input', 'query');
      await expectDeferredUntil(used);
    });

    it('rechecks when the tab is hidden, but never reloads over a busy page', async () => {
      setup();
      dialogs = [{}];
      versionUpdates.next(ready('hash-6'));
      await flush();
      vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
      document.dispatchEvent(new Event('visibilitychange'));
      await flush();
      expect(reload).not.toHaveBeenCalled();
      dialogs = [];
      document.dispatchEvent(new Event('visibilitychange'));
      await flush();
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it('the banner action reloads immediately even while busy', async () => {
      setup();
      dialogs = [{}];
      versionUpdates.next(ready('hash-7'));
      await flush();
      onAction.next();
      await flush();
      expect(sw.activateUpdate).toHaveBeenCalledTimes(1);
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it('still reloads when activation fails', async () => {
      setup();
      sw.activateUpdate.mockRejectedValueOnce(new Error('no'));
      versionUpdates.next(ready('hash-8'));
      await flush();
      expect(reload).toHaveBeenCalledTimes(1);
    });
  });

  describe('reload-loop guard', () => {
    it('reloads only once for the same build, then falls back to the banner', async () => {
      setup();
      versionUpdates.next(ready('same'));
      await flush();
      expect(reload).toHaveBeenCalledTimes(1);

      // Same tab after the reload: the worker reports the same build ready again.
      TestBed.resetTestingModule();
      setup();
      versionUpdates.next(ready('same'));
      await flush();
      expect(reload).not.toHaveBeenCalled();
      expect(open).toHaveBeenCalledWith(I18N.pwa.update_available, I18N.pwa.reload, { duration: 0 });
    });

    it('reloads again for a different, newer build', async () => {
      setup();
      versionUpdates.next(ready('one'));
      await flush();
      TestBed.resetTestingModule();
      setup();
      versionUpdates.next(ready('two'));
      await flush();
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it('does not auto-reload when sessionStorage is unavailable', async () => {
      setup();
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('denied'); });
      vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('denied'); });
      versionUpdates.next(ready('x'));
      await flush();
      expect(reload).not.toHaveBeenCalled();
      expect(open).toHaveBeenCalledWith(I18N.pwa.update_available, I18N.pwa.reload, { duration: 0 });
    });
  });

  describe('unrecoverable', () => {
    it('reloads, and does not repeat inside the window', () => {
      setup();
      unrecoverable.next({ type: 'UNRECOVERABLE_STATE' });
      expect(reload).toHaveBeenCalledTimes(1);
      unrecoverable.next({ type: 'UNRECOVERABLE_STATE' });
      expect(reload).toHaveBeenCalledTimes(1);
      expect(open).toHaveBeenCalled();
    });

    it('reloads again after the window has passed', () => {
      setup();
      unrecoverable.next({});
      vi.setSystemTime(Date.now() + UNRECOVERABLE_RELOAD_WINDOW_MS + 1);
      unrecoverable.next({});
      expect(reload).toHaveBeenCalledTimes(2);
    });
  });
});
