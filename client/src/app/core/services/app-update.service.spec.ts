import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { NavigationEnd, Router } from '@angular/router';
import { SwUpdate } from '@angular/service-worker';
import { Subject } from 'rxjs';
import { GalleryStore } from '../../features/gallery/gallery.store';
import { AssistantCullPlanService } from '../agent/assistant-cull-plan.service';
import { I18N } from '../i18n/keys';
import { AppUpdateService, MENU_NAVIGATION, PAGE_RELOAD, UPDATE_CHECK_INTERVAL_MS } from './app-update.service';
import { I18nService } from './i18n.service';
import { RequestsInFlight } from './requests-in-flight.service';

const ready = (latest: string, current = 'running') =>
  ({ type: 'VERSION_READY', latestVersion: { hash: latest }, currentVersion: { hash: current } });
const flush = () => vi.advanceTimersByTimeAsync(0);
const NO_SET = { burst_group_id: '', duplicate_group_id: '', sequence_group_id: '' };

describe('AppUpdateService', () => {
  let versionUpdates: Subject<unknown>;
  let unrecoverable: Subject<unknown>;
  let sw: { isEnabled: boolean; checkForUpdate: ReturnType<typeof vi.fn>; activateUpdate: ReturnType<typeof vi.fn> };
  let reload: ReturnType<typeof vi.fn>;
  let open: ReturnType<typeof vi.fn>;
  let onAction: Subject<void>;
  let dialogs: unknown[];
  let snackBar: { open: typeof open; _openedSnackBarRef: unknown };
  let router: { url: string; events: Subject<unknown>; currentNavigation: () => unknown };
  let service: AppUpdateService;
  const selectionCount = signal(0);
  const pinnedPaths = signal<string[] | null>(null);
  const filters = signal(NO_SET);
  const viewSnapshot = signal<{ scrollTop: number } | null>(null);
  const pin = signal<unknown>(null);

  /** A tab whose page has just loaded; sessionStorage is what an earlier load left there. */
  function setup(isEnabled = true) {
    TestBed.resetTestingModule();
    versionUpdates = new Subject();
    unrecoverable = new Subject();
    sw = { isEnabled, checkForUpdate: vi.fn(() => Promise.resolve(false)), activateUpdate: vi.fn(() => Promise.resolve(true)) };
    reload = vi.fn();
    onAction = new Subject<void>();
    open = vi.fn(() => ({ onAction: () => onAction }));
    snackBar = { open, _openedSnackBarRef: null };
    router = { url: '/', events: new Subject(), currentNavigation: () => null };
    selectionCount.set(0);
    pinnedPaths.set(null);
    filters.set(NO_SET);
    viewSnapshot.set(null);
    pin.set(null);
    dialogs = [];
    TestBed.configureTestingModule({
      providers: [
        { provide: SwUpdate, useValue: { ...sw, versionUpdates, unrecoverable } },
        { provide: PAGE_RELOAD, useValue: reload },
        { provide: MatSnackBar, useValue: snackBar },
        { provide: MatDialog, useValue: { get openDialogs() { return dialogs; } } },
        { provide: Router, useValue: router },
        { provide: GalleryStore, useValue: { selectionCount, pinnedPaths, filters, viewSnapshot } },
        { provide: AssistantCullPlanService, useValue: { pin } },
        { provide: I18nService, useValue: { t: (k: string) => k } },
      ],
    });
    service = TestBed.inject(AppUpdateService);
    service.start();
  }

  const touch = (type = 'pointerdown') => document.body.dispatchEvent(new Event(type, { bubbles: true }));

  async function navigate(url: string, info: unknown = MENU_NAVIGATION) {
    router.currentNavigation = () => ({ extras: { info } });
    router.events.next(new NavigationEnd(1, url, url));
    await flush();
  }

  beforeEach(() => {
    vi.useFakeTimers();
    sessionStorage.clear();
  });

  afterEach(() => {
    TestBed.resetTestingModule();
    document.body.innerHTML = '';
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('does nothing without an enabled service worker', () => {
    setup(false);
    versionUpdates.next(ready('a'));
    expect(sw.checkForUpdate).not.toHaveBeenCalled();
    expect(reload).not.toHaveBeenCalled();
  });

  it('looks for a build at startup, when the tab is shown and on an interval', async () => {
    setup();
    expect(sw.checkForUpdate).toHaveBeenCalledTimes(1);
    document.dispatchEvent(new Event('visibilitychange'));
    expect(sw.checkForUpdate).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(UPDATE_CHECK_INTERVAL_MS);
    expect(sw.checkForUpdate).toHaveBeenCalledTimes(3);
  });

  it('activates the build and reloads at once while nobody has touched the page', async () => {
    setup();
    versionUpdates.next(ready('a'));
    await flush();
    expect(sw.activateUpdate).toHaveBeenCalledTimes(1);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(open).not.toHaveBeenCalled();
  });

  it('reloads even when the activation fails', async () => {
    setup();
    sw.activateUpdate.mockRejectedValue(new Error('no'));
    versionUpdates.next(ready('a'));
    await flush();
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it.each(['pointerdown', 'mousedown', 'touchstart', 'wheel', 'keydown', 'input'])(
    'never reloads the page the user is on after a %s, whatever it holds (a shared link\'s selection, typed text)', async (type) => {
      setup();
      touch(type);
      versionUpdates.next(ready('a'));
      document.dispatchEvent(new Event('visibilitychange'));
      await vi.advanceTimersByTimeAsync(3 * UPDATE_CHECK_INTERVAL_MS);
      expect(reload).not.toHaveBeenCalled();
      expect(sw.activateUpdate).not.toHaveBeenCalled();
      expect(open).toHaveBeenCalledTimes(1);
    });

  describe('going to another page', () => {
    beforeEach(() => {
      setup();
      touch();
      versionUpdates.next(ready('a'));
    });

    it('reloads after a change of page through the main menu', async () => {
      await navigate('/albums');
      expect(sw.activateUpdate).toHaveBeenCalledTimes(1);
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it('does not reload when a photo is opened, on Back, or when only the filters change', async () => {
      await navigate('/photo?path=a', null);
      await navigate('/', null);
      await navigate('/?tag=b');
      expect(reload).not.toHaveBeenCalled();
    });

    it.each<[string, () => void, () => void]>([
      ['a selection in the gallery', () => selectionCount.set(2), () => selectionCount.set(0)],
      ['an assistant\'s photo list', () => pinnedPaths.set([]), () => pinnedPaths.set(null)],
      ['an opened burst', () => filters.set({ ...NO_SET, burst_group_id: '4' }), () => filters.set(NO_SET)],
      ['an opened duplicate set', () => filters.set({ ...NO_SET, duplicate_group_id: '4' }), () => filters.set(NO_SET)],
      ['an opened bracket', () => filters.set({ ...NO_SET, sequence_group_id: '4' }), () => filters.set(NO_SET)],
      ['a scrolled gallery', () => viewSnapshot.set({ scrollTop: 900 }), () => viewSnapshot.set({ scrollTop: 0 })],
      ['a culling plan', () => pin.set({}), () => pin.set(null)],
      ['an open dialog', () => dialogs.push({}), () => dialogs.pop()],
      ['a snackbar, such as an Undo', () => (snackBar._openedSnackBarRef = {}), () => (snackBar._openedSnackBarRef = null)],
    ])('waits for %s, then takes the next change of page', async (_name, hold, release) => {
      hold();
      await navigate('/albums');
      expect(reload).not.toHaveBeenCalled();
      expect(service.waiting()).not.toBeNull();
      release();
      await navigate('/map');
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it('waits for a running download', async () => {
      const end = TestBed.inject(RequestsInFlight).begin();
      await navigate('/albums');
      expect(reload).not.toHaveBeenCalled();
      end();
      await navigate('/map');
      expect(reload).toHaveBeenCalledTimes(1);
    });
  });

  describe('the offer', () => {
    it('reloads on the snackbar\'s action, and keeps the update waiting after the snackbar has gone', async () => {
      setup();
      touch();
      versionUpdates.next(ready('a'));
      expect(open).toHaveBeenCalledWith(I18N.pwa.update_available, I18N.pwa.reload, { duration: expect.any(Number) });
      await vi.advanceTimersByTimeAsync(UPDATE_CHECK_INTERVAL_MS);
      expect(service.waiting()).not.toBeNull();
      onAction.next();
      await flush();
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it('waits for another snackbar and then shows once', () => {
      setup();
      touch();
      const dismissed = new Subject<void>();
      snackBar._openedSnackBarRef = { afterDismissed: () => dismissed };
      versionUpdates.next(ready('a'));
      versionUpdates.next(ready('b'));
      expect(open).not.toHaveBeenCalled();
      snackBar._openedSnackBarRef = null;
      dismissed.next();
      expect(open).toHaveBeenCalledTimes(1);
    });
  });

  describe('reload loops', () => {
    it('stops when two servers alternate between builds', async () => {
      let reloads = 0;
      for (const [latest, current] of [['b', 'a'], ['a', 'b'], ['b', 'a'], ['a', 'b']]) {
        setup();
        versionUpdates.next(ready(latest, current));
        await flush();
        reloads += reload.mock.calls.length;
      }
      expect(reloads).toBe(1);
      expect(open).toHaveBeenCalled();
      expect(service.waiting()).not.toBeNull();
    });

    it('still takes a later build', async () => {
      setup();
      versionUpdates.next(ready('b', 'a'));
      await flush();
      setup();
      versionUpdates.next(ready('c', 'b'));
      await flush();
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it('only offers when sessionStorage is unavailable', async () => {
      setup();
      vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('denied'); });
      versionUpdates.next(ready('a'));
      await flush();
      expect(reload).not.toHaveBeenCalled();
      expect(open).toHaveBeenCalledTimes(1);
    });
  });

  describe('a broken worker cache', () => {
    it('asks before reloading a page the user has typed in', async () => {
      setup();
      touch('input');
      unrecoverable.next({ type: 'UNRECOVERABLE_STATE' });
      await flush();
      expect(reload).not.toHaveBeenCalled();
      onAction.next();
      await flush();
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it('reloads an untouched page once, then asks', async () => {
      setup();
      unrecoverable.next({});
      await flush();
      expect(reload).toHaveBeenCalledTimes(1);
      expect(sw.activateUpdate).not.toHaveBeenCalled();
      setup();
      unrecoverable.next({});
      await flush();
      expect(reload).not.toHaveBeenCalled();
      expect(open).toHaveBeenCalledTimes(1);
    });
  });
});
