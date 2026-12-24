import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { HttpClient, provideHttpClient, withInterceptors, withXhr } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom, Subject } from 'rxjs';
import { HISTORY_STEP_TIMEOUT_MS, historyStepInterceptor } from '../interceptors/history-step.interceptor';
import { HistoryUndoService } from './history-undo.service';
import { UndoService } from './undo.service';
import { AuthService } from './auth.service';
import { I18nService } from './i18n.service';
import type { OrganizationStep } from './organization-history';
import { PhotoStackService } from './photo-stack.service';
import { GalleryStore } from '../../features/gallery/gallery.store';

/** The answer of the undo and redo routes for the entry `id`. */
const restored = (id: number, overrides: Partial<OrganizationStep> = {}): OrganizationStep => ({
  id, kind: 'review', changed: 1, unavailable: 0, stays_reviewed: false, remaining: 0, paths: [`/p/${id}.jpg`], ...overrides,
});

/** Lets every pending microtask (and the HTTP fake's handlers) run. */
const settle = () => new Promise<void>(resolve => setTimeout(resolve));

describe('HistoryUndoService', () => {
  let service: HistoryUndoService;
  let undo: UndoService;
  let http: HttpTestingController;
  let messages: string[];
  let actions: string[];
  let durations: number[];
  const openHistory = vi.fn();
  let snackRefs: { onAction: Subject<void>; afterDismissed: Subject<void> }[];
  let store: { refreshPaths: ReturnType<typeof vi.fn>; notifyOrganizationRestored: ReturnType<typeof vi.fn> };
  const isEdition = signal(true);
  const identity = signal('1|alice');

  const press = (init: KeyboardEventInit, target: EventTarget = document.body): KeyboardEvent => {
    const event = new KeyboardEvent('keydown', { key: init.shiftKey ? 'Z' : 'z', bubbles: true, cancelable: true, ...init });
    target.dispatchEvent(event);
    return event;
  };
  /** The one request a press may send: it names no entry, the server picks it. */
  const expectStep = (direction: 'undo' | 'redo') => {
    const request = http.expectOne(() => true);
    expect([request.request.method, request.request.url, request.request.body]).toEqual(['POST', `/api/organization_history/${direction}`, {}]);
    return request;
  };
  const refuse = (request: ReturnType<typeof expectStep>, status: number, detail: string) =>
    request.flush({ detail }, { status, statusText: 'Refused' });

  /** What a press leaves in the browser when the user rates a photo: the write itself, tracked by UndoService. */
  const rate = () => undo.track(firstValueFrom(TestBed.inject(HttpClient).post('/api/photo/set_rating', {})));

  beforeEach(() => {
    messages = [];
    actions = [];
    durations = [];
    openHistory.mockReset();
    snackRefs = [];
    isEdition.set(true);
    identity.set('1|alice');
    store = { refreshPaths: vi.fn(() => Promise.resolve()), notifyOrganizationRestored: vi.fn() };
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withXhr(), withInterceptors([historyStepInterceptor])), provideHttpClientTesting(), provideRouter([]),
        { provide: AuthService, useValue: { isEdition, identity } },
        { provide: GalleryStore, useValue: store },
        { provide: I18nService, useValue: { locale: () => 'en', t: (k: string, vars?: Record<string, unknown>) => vars ? `${k} ${JSON.stringify(vars)}` : k } },
        { provide: MatSnackBar, useValue: { open: (message: string, action: string, config: { duration: number }) => {
          messages.push(message);
          durations.push(config.duration);
          actions.push(action);
          const ref = { onAction: new Subject<void>(), afterDismissed: new Subject<void>() };
          snackRefs.push(ref);
          return {
            onAction: () => ref.onAction.asObservable(),
            afterDismissed: () => ref.afterDismissed.asObservable(),
            // Like MatSnackBar: the action fires now, afterDismissed only after the exit animation.
            dismissWithAction: () => ref.onAction.next(),
          };
        } } },
      ],
    });
    service = TestBed.inject(HistoryUndoService);
    service.connect(openHistory);
    undo = TestBed.inject(UndoService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    try { http.verify(); } finally { TestBed.resetTestingModule(); }
  });

  it('Ctrl+Z with no snackbar asks the server for the newest change, then refreshes the gallery and open views', async () => {
    const paths: string[][] = [];
    service.reverted$.subscribe(p => paths.push(p));
    const event = press({ ctrlKey: true });
    expect(event.defaultPrevented).toBe(true);
    await settle();
    expectStep('undo').flush(restored(8, { kind: 'gps', changed: 2, paths: ['/a.jpg', '/b.jpg'] }));
    await settle();
    expect(store.refreshPaths).toHaveBeenCalledWith(null);
    expect(store.notifyOrganizationRestored).toHaveBeenCalledTimes(1);
    expect(paths).toEqual([['/a.jpg', '/b.jpg']]);
    expect(messages).toEqual(['undo.history_undone {"kind":"organization_history.gps","count":"2"}']);
  });

  it('Ctrl+Shift+Z redoes the newest undo', async () => {
    press({ ctrlKey: true, shiftKey: true });
    await settle();
    expectStep('redo').flush(restored(12));
    await settle();
    expect(messages).toEqual(['undo.history_redone {"kind":"organization_history.review","count":"1"}']);
    expect(store.refreshPaths).toHaveBeenCalledWith(null);
  });

  it('commits a pending deferred action, and waits for it, before asking the history', async () => {
    let finishCommit!: () => void;
    const commit = vi.fn(() => new Promise<void>(resolve => { finishCommit = resolve; }));
    undo.register({ labelKey: 'x', commit, undo: () => Promise.resolve() });
    // The bar's exit animation ends: the commit is now on the wire, and no Undo is showing.
    snackRefs[0].afterDismissed.next();
    expect(commit).toHaveBeenCalledTimes(1);
    press({ metaKey: true });
    await settle();
    http.expectNone(() => true);
    finishCommit();
    await settle();
    expectStep('undo').flush(restored(3));
    await settle();
  });

  it('waits for a review write still on its way before asking the history', async () => {
    let finish!: () => void;
    void undo.track(new Promise<void>(resolve => { finish = resolve; }));
    press({ ctrlKey: true });
    await settle();
    http.expectNone(() => true);
    finish();
    await settle();
    expectStep('undo').flush(restored(4));
    await settle();
  });

  it('undoes no older change when the write it waited for failed', async () => {
    let fail!: (error: Error) => void;
    const write = undo.track(new Promise<void>((_, reject) => { fail = reject; }));
    write.catch(() => undefined);
    press({ ctrlKey: true });
    await settle();
    fail(new Error('refused'));
    await settle();
    http.expectNone(() => true);
    // The writer reported its own failure; the next press asks the history.
    expect(messages).toEqual([]);
    press({ ctrlKey: true });
    await settle();
    expectStep('undo').flush(restored(3));
    await settle();
  });

  it('cancels an action counting down instead of reverting the history, and does not redo over it', async () => {
    const cancel = vi.fn(() => { withdraw(); });
    const withdraw = undo.offer(cancel);
    expect(press({ ctrlKey: true, shiftKey: true }).defaultPrevented).toBe(false);
    expect(press({ ctrlKey: true }).defaultPrevented).toBe(true);
    await settle();
    expect(cancel).toHaveBeenCalledTimes(1);
    http.expectNone(() => true);
    expect(messages).toEqual(['undo.restored']);
  });

  it.each([
    ['conflict', 'Photos changed since this action; nothing was restored'], ['too_large', 'too_large'],
  ])('stops at a change that cannot be restored, says why (%s) and offers the history', async (reason, detail) => {
    press({ ctrlKey: true });
    await settle();
    refuse(expectStep('undo'), 409, detail);
    await settle();
    expect(messages).toEqual([`organization_history.${reason}`]);
    expect(actions).toEqual(['undo.history_show']);
    expect(store.refreshPaths).not.toHaveBeenCalled();
    expect(store.notifyOrganizationRestored).not.toHaveBeenCalled();
    expect(openHistory).not.toHaveBeenCalled();
    snackRefs[0].onAction.next();
    expect(openHistory).toHaveBeenCalledExactlyOnceWith();
  });

  it('opens the history at a change too old for the keys, and restores nothing', async () => {
    press({ ctrlKey: true });
    await settle();
    refuse(expectStep('undo'), 412, 'too_old');
    await settle();
    expect(openHistory).toHaveBeenCalledExactlyOnceWith(true);
    expect(messages).toEqual([]);
    expect(store.refreshPaths).not.toHaveBeenCalled();
  });

  it('says why it stopped once the Undo bar on screen has closed', async () => {
    const reverse = vi.fn(() => Promise.resolve());
    undo.register({ labelKey: 'batch', entryId: 7, undo: reverse });
    await undo.track(Promise.resolve());
    press({ ctrlKey: true });
    await settle();
    refuse(expectStep('undo'), 409, 'changed');
    await settle();
    // The refused change is still the newest: the next press does not take the older batch.
    expect(messages).toEqual(['batch']);
    press({ ctrlKey: true });
    await settle();
    expect(reverse).not.toHaveBeenCalled();
    refuse(expectStep('undo'), 409, 'changed');
    await settle();
    snackRefs[0].afterDismissed.next();
    expect(messages).toEqual(['batch', 'organization_history.conflict', 'organization_history.conflict']);
  });

  it('does not replace an Undo bar opened while the revert was in flight', async () => {
    const commit = vi.fn(() => Promise.resolve());
    press({ ctrlKey: true });
    await settle();
    undo.register({ labelKey: 'x', commit, undo: () => Promise.resolve() });
    expectStep('undo').flush(restored(2));
    await settle();
    expect(store.refreshPaths).toHaveBeenCalledWith(null);
    // Any other snackbar would close this one, which commits its action and takes its Undo away.
    expect(messages).toEqual(['x']);
    expect(commit).not.toHaveBeenCalled();
  });

  it('says there is nothing to undo or redo, and reports a failed request apart from that', async () => {
    press({ ctrlKey: true });
    await settle();
    refuse(expectStep('undo'), 404, 'Nothing to restore');
    await settle();
    press({ ctrlKey: true, shiftKey: true });
    await settle();
    refuse(expectStep('redo'), 404, 'Nothing to restore');
    await settle();
    press({ ctrlKey: true });
    await settle();
    expectStep('undo').error(new ProgressEvent('error'));
    await settle();
    expect(messages).toEqual(['undo.history_nothing_to_undo', 'undo.history_nothing_to_redo', 'organization_history.error']);
    expect(store.refreshPaths).not.toHaveBeenCalled();
  });

  it('three quick presses are three undos, one after the other', async () => {
    for (let index = 0; index < 3; index++) expect(press({ ctrlKey: true }).defaultPrevented).toBe(true);
    for (const id of [3, 2, 1]) {
      await settle();
      // expectStep fails on a second request: the next one waits for this answer.
      expectStep('undo').flush(restored(id));
    }
    await settle();
    expect(store.notifyOrganizationRestored).toHaveBeenCalledTimes(3);
  });

  it('runs a redo pressed during an undo after it', async () => {
    press({ ctrlKey: true });
    expect(press({ ctrlKey: true, shiftKey: true }).defaultPrevented).toBe(true);
    await settle();
    expectStep('undo').flush(restored(3));
    await settle();
    expectStep('redo').flush(restored(4));
    await settle();
    expect(messages.map(message => message.split(' ')[0])).toEqual(['undo.history_undone', 'undo.history_redone']);
  });

  it.each([[409, 'changed'], [412, 'too_old'], [404, 'Nothing to restore'], [503, 'busy']])(
    'drops the presses waiting behind one that restored nothing (%i)', async (status, detail) => {
      press({ ctrlKey: true });
      press({ ctrlKey: true });
      press({ ctrlKey: true, shiftKey: true });
      await settle();
      refuse(expectStep('undo'), status, detail);
      await settle();
      http.expectNone(() => true);
      // The next press is a new one.
      press({ ctrlKey: true });
      await settle();
      expectStep('undo').flush(restored(1));
      await settle();
    });

  it('drops the presses waiting behind it when the account changes', async () => {
    press({ ctrlKey: true });
    press({ ctrlKey: true });
    await settle();
    const first = expectStep('undo');
    identity.set('2|bob');
    first.flush(restored(2));
    await settle();
    http.expectNone(() => true);
    expect(store.refreshPaths).not.toHaveBeenCalled();
    expect(messages).toEqual([]);
  });

  it('a press waiting behind an undo takes back the batch whose bar that undo made the newest', async () => {
    const reverse = vi.fn(() => Promise.resolve());
    undo.register({ labelKey: 'batch', entryId: 7, undo: reverse });
    await undo.track(Promise.resolve());
    for (let index = 0; index < 3; index++) press({ ctrlKey: true });
    await settle();
    expect(reverse).not.toHaveBeenCalled();
    expectStep('undo').flush(restored(8));
    await settle();
    expect(reverse).toHaveBeenCalledTimes(1);
    expectStep('undo').flush(restored(6));
    await settle();
  });

  it('a rating made during an undo is sent after it, and no press made before it undoes it', async () => {
    press({ ctrlKey: true });
    press({ ctrlKey: true });
    await settle();
    const first = expectStep('undo');
    void rate();
    // The change is newer than both presses: the one on its way must not find it in the history, the other is dropped.
    http.expectNone('/api/photo/set_rating');
    first.flush(restored(2));
    await settle();
    // The gallery would read the old rating while the new one is on its way.
    expect(store.refreshPaths).not.toHaveBeenCalled();
    http.expectOne('/api/photo/set_rating').flush({});
    await settle();
    expect(store.refreshPaths).toHaveBeenCalledTimes(1);
    expect(messages).toHaveLength(1);
    // The next press is newer than the rating.
    press({ ctrlKey: true });
    await settle();
    expectStep('undo').flush(restored(3));
    await settle();
  });

  it('drops a press that waits for a write while the user makes a new change', async () => {
    let finish!: () => void;
    void undo.track(new Promise<void>(resolve => { finish = resolve; }));
    press({ ctrlKey: true });
    await settle();
    void undo.track(Promise.resolve());
    finish();
    await settle();
    http.expectNone(() => true);
    expect(messages).toEqual([]);
  });

  it('drops the presses still waiting for a held write that UndoService does not track', async () => {
    press({ ctrlKey: true });
    press({ ctrlKey: true });
    await settle();
    const first = expectStep('undo');
    TestBed.inject(HttpClient).put('/api/photo/gps', {}).subscribe();
    first.flush(restored(2));
    await settle();
    http.expectOne('/api/photo/gps').flush({});
    await settle();
    expect(messages).toHaveLength(1);
  });

  it('keeps the presses waiting when a view reads again, or when the undo saves an action first', async () => {
    const client = TestBed.inject(HttpClient);
    undo.register({ labelKey: 'x', commit: async () => { await firstValueFrom(client.post('/api/photos/batch_reject', {})); }, undo: () => Promise.resolve() });
    await undo.track(Promise.resolve());
    press({ ctrlKey: true });
    press({ ctrlKey: true });
    await settle();
    http.expectOne('/api/photos/batch_reject').flush({});
    // Its bar closes, so the second press goes to the history as well.
    snackRefs[0].afterDismissed.next();
    await settle();
    const first = expectStep('undo');
    client.post('/api/photos/by_paths', {}).subscribe();
    http.expectOne('/api/photos/by_paths').flush({});
    first.flush(restored(2));
    await settle();
    expectStep('undo').flush(restored(1));
    await settle();
  });

  it('saves an action still counting down when the page closes during an undo', async () => {
    press({ ctrlKey: true });
    await settle();
    const first = expectStep('undo');
    undo.register({
      labelKey: 'x', undo: () => Promise.resolve(),
      commit: async () => { await firstValueFrom(TestBed.inject(HttpClient).post('/api/photos/batch_reject', {})); },
    });
    window.dispatchEvent(new Event('pagehide'));
    http.expectOne('/api/photos/batch_reject').flush({});
    first.flush(restored(2));
    await settle();
  });

  it.each([
    ['undo', { ctrlKey: true }], ['redo', { ctrlKey: true, shiftKey: true }],
  ] as const)('says it does not know the outcome of an unanswered %s, drops the waiting presses and sends the held write', async (direction, keys) => {
    vi.useFakeTimers();
    try {
      press(keys);
      press(keys);
      await vi.advanceTimersByTimeAsync(0);
      expectStep(direction);
      void rate();
      await vi.advanceTimersByTimeAsync(HISTORY_STEP_TIMEOUT_MS);
      http.expectOne('/api/photo/set_rating').flush({});
      await vi.advanceTimersByTimeAsync(0);
      http.expectNone(() => true);
      expect(messages).toEqual([`undo.history_${direction}_unknown`]);
      expect(actions).toEqual(['undo.history_show']);
      expect(store.refreshPaths).not.toHaveBeenCalled();
      snackRefs[0].onAction.next();
      expect(openHistory).toHaveBeenCalledExactlyOnceWith();
      // The next press is a new one.
      press(keys);
      await vi.advanceTimersByTimeAsync(0);
      expectStep(direction).flush(restored(1));
      await vi.advanceTimersByTimeAsync(0);
    } finally { vi.useRealTimers(); }
  });

  it('says what was undone and goes on when a write held meanwhile is never answered', async () => {
    vi.useFakeTimers();
    try {
      const paths: string[][] = [];
      service.reverted$.subscribe(p => paths.push(p));
      press({ ctrlKey: true });
      press({ ctrlKey: true });
      await vi.advanceTimersByTimeAsync(0);
      const first = expectStep('undo');
      // The Undo of a bar is a restore, not a change, so the second press still waits.
      void undo.waitFor(firstValueFrom(TestBed.inject(HttpClient).post('/api/organization_history/5/revert', {})));
      first.flush(restored(2));
      await vi.advanceTimersByTimeAsync(HISTORY_STEP_TIMEOUT_MS - 1);
      const stuck = http.expectOne('/api/organization_history/5/revert');
      expect(messages).toEqual([]);
      await vi.advanceTimersByTimeAsync(1);
      expect(messages).toEqual(['undo.history_undone {"kind":"organization_history.review","count":"1"}']);
      expect(store.refreshPaths).toHaveBeenCalledExactlyOnceWith(null);
      expect(paths).toEqual([['/p/2.jpg']]);
      // The second press waits for that write as long, then undoes nothing and says so.
      await vi.advanceTimersByTimeAsync(HISTORY_STEP_TIMEOUT_MS);
      http.expectNone('/api/organization_history/undo');
      expect(messages.slice(1)).toEqual(['organization_history.error']);
      // Once the write is answered, the keys work again.
      stuck.flush({});
      press({ ctrlKey: true });
      await vi.advanceTimersByTimeAsync(0);
      expectStep('undo').flush(restored(1));
      await vi.advanceTimersByTimeAsync(0);
      expect(messages).toHaveLength(3);
    } finally { vi.useRealTimers(); }
  });

  it.each([
    ['is saved after all', 'saved', () => { /* nothing else happens */ }, 2],
    ['fails after all', 'refused', () => { /* nothing else happens */ }, 2],
    ['is saved after another account signed in', 'saved', () => { identity.set('2|bob'); }, 1],
    ['is saved after edition mode ended', 'saved', () => { isEdition.set(false); }, 1],
    ['is saved after the app closed', 'saved', () => { TestBed.resetTestingModule(); }, 1],
  ] as const)('reads the views again without a second message when a change that kept the undo waiting %s', async (_name, answer, meanwhile, refreshes) => {
    vi.useFakeTimers();
    try {
      const paths: string[][] = [];
      service.reverted$.subscribe(p => paths.push(p));
      press({ ctrlKey: true });
      await vi.advanceTimersByTimeAsync(0);
      const saving = new Subject<void>();
      undo.track(firstValueFrom(saving)).catch(() => undefined);
      expectStep('undo').flush(restored(2));
      await vi.advanceTimersByTimeAsync(HISTORY_STEP_TIMEOUT_MS);
      expect(store.refreshPaths).toHaveBeenCalledTimes(1);
      meanwhile();
      if (answer === 'saved') saving.next();
      else saving.error(new Error('refused'));
      await vi.advanceTimersByTimeAsync(0);
      expect(store.refreshPaths.mock.calls).toEqual(Array(refreshes).fill([null]));
      expect(store.notifyOrganizationRestored).toHaveBeenCalledTimes(refreshes);
      expect(paths).toEqual(Array(refreshes).fill(['/p/2.jpg']));
      expect(messages).toHaveLength(1);
    } finally { vi.useRealTimers(); }
  });

  it('reads the views only once when the change made meanwhile is saved in time', async () => {
    press({ ctrlKey: true });
    await settle();
    const saving = new Subject<void>();
    void undo.track(firstValueFrom(saving));
    expectStep('undo').flush(restored(2));
    await settle();
    expect(store.refreshPaths).not.toHaveBeenCalled();
    saving.next();
    await settle();
    expect(store.refreshPaths).toHaveBeenCalledExactlyOnceWith(null);
  });

  it.each([
    ['a culling countdown', (takeBack: () => void) => { undo.offer(takeBack); }],
    ['an Undo bar', (takeBack: () => void) => { undo.register({ labelKey: 'hidden', undo: () => Promise.resolve(takeBack()) }); }],
    ['an action saved when its Undo bar closes', (takeBack: () => void) => {
      undo.register({ labelKey: 'later', commit: () => Promise.resolve(), undo: () => Promise.resolve(takeBack()) });
    }],
  ])('a waiting press does not take back %s started after it, the next press does', async (_name, start) => {
    const takeBack = vi.fn();
    press({ ctrlKey: true });
    press({ ctrlKey: true });
    await settle();
    start(takeBack);
    expectStep('undo').flush(restored(2));
    await settle();
    expect(takeBack).not.toHaveBeenCalled();
    press({ ctrlKey: true });
    await settle();
    expect(takeBack).toHaveBeenCalledTimes(1);
  });

  it('takes no key until the app shell connects it', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withXhr()), provideHttpClientTesting(), provideRouter([]),
        { provide: AuthService, useValue: { isEdition, identity } },
        { provide: GalleryStore, useValue: store },
        { provide: I18nService, useValue: { t: (k: string) => k } },
        { provide: MatSnackBar, useValue: { open: () => ({ onAction: () => new Subject<void>(), afterDismissed: () => new Subject<void>() }) } },
      ],
    });
    TestBed.inject(HistoryUndoService);
    TestBed.inject(UndoService);
    http = TestBed.inject(HttpTestingController);
    expect(press({ ctrlKey: true }).defaultPrevented).toBe(false);
    await settle();
    http.expectNone(() => true);
  });

  it('does nothing in read-only mode and leaves the keys alone', async () => {
    isEdition.set(false);
    const undoKey = press({ ctrlKey: true });
    const redoKey = press({ ctrlKey: true, shiftKey: true });
    await settle();
    expect(undoKey.defaultPrevented).toBe(false);
    expect(redoKey.defaultPrevented).toBe(false);
    http.expectNone(() => true);
    expect(messages).toEqual([]);
  });

  it('keeps Ctrl+Z on the snackbar while one is showing', async () => {
    const reverse = vi.fn(() => Promise.resolve());
    undo.register({ labelKey: 'x', undo: reverse });
    press({ ctrlKey: true });
    await settle();
    expect(reverse).toHaveBeenCalledTimes(1);
    // Its reversal settled; the next Ctrl+Z goes to the history.
    snackRefs[0].afterDismissed.next();
    press({ ctrlKey: true });
    await settle();
    expectStep('undo').flush(restored(1));
    await settle();
  });

  it('undoes a rating made after a batch first, then the batch whose bar is still showing', async () => {
    const reverse = vi.fn(() => Promise.resolve());
    undo.register({ labelKey: 'batch', entryId: 7, undo: reverse });
    await undo.track(Promise.resolve());
    press({ ctrlKey: true });
    await settle();
    expectStep('undo').flush(restored(8));
    await settle();
    expect(reverse).not.toHaveBeenCalled();
    press({ ctrlKey: true });
    await settle();
    expect(reverse).toHaveBeenCalledTimes(1);
  });

  it.each(['before', 'after'])('undoes a second batch still being saved, and drops the Undo bar it opens %s the revert', async when => {
    const reverse = vi.fn(() => Promise.resolve());
    const openBar = () => undo.register({ labelKey: 'second', entryId: 8, undo: reverse });
    undo.register({ labelKey: 'first', entryId: 7, undo: reverse });
    let finish!: () => void;
    void undo.track(new Promise<void>(resolve => { finish = resolve; }));
    press({ ctrlKey: true });
    await settle();
    finish();
    await settle();
    if (when === 'before') openBar();
    expectStep('undo').flush(restored(8));
    await settle();
    if (when === 'after') openBar();
    expect(messages.at(-1)).toBe(when === 'before' ? 'undo.history_undone {"kind":"organization_history.review","count":"1"}' : 'first');
    snackRefs[0].afterDismissed.next();
    press({ ctrlKey: true });
    await settle();
    expectStep('undo').flush(restored(7));
    await settle();
    expect(reverse).not.toHaveBeenCalled();
  });

  it('never goes back to an action counting down while the newer change cannot be restored', async () => {
    const cancel = vi.fn();
    undo.offer(cancel);
    await undo.track(Promise.resolve());
    for (let attempt = 0; attempt < 2; attempt++) {
      press({ ctrlKey: true });
      await settle();
      refuse(expectStep('undo'), 409, 'changed');
      await settle();
    }
    expect(cancel).not.toHaveBeenCalled();
    // Once the newer change is undone, the countdown is next.
    press({ ctrlKey: true });
    await settle();
    expectStep('undo').flush(restored(8));
    await settle();
    press({ ctrlKey: true });
    await settle();
    expect(cancel).toHaveBeenCalledTimes(1);
  });

  it('leaves Ctrl+Shift+Z alone while an Undo snackbar is showing, without committing its deferred action', async () => {
    const commit = vi.fn(() => Promise.resolve());
    undo.register({ labelKey: 'x', commit, undo: () => Promise.resolve() });
    const event = press({ ctrlKey: true, shiftKey: true });
    await settle();
    expect(event.defaultPrevented).toBe(false);
    expect(commit).not.toHaveBeenCalled();
    http.expectNone(() => true);
    expect(messages).toEqual(['x']);
  });

  it.each([
    ['a text field', () => document.body.appendChild(document.createElement('input'))],
    ['an open dialog', () => { document.body.appendChild(document.createElement('mat-dialog-container')); return document.body; }],
  ])('leaves both keys to %s', async (_name, target) => {
    const at = target();
    press({ ctrlKey: true }, at);
    press({ ctrlKey: true, shiftKey: true }, at);
    press({ ctrlKey: true, isComposing: true });
    document.querySelectorAll('input, mat-dialog-container').forEach(el => el.remove());
    await settle();
    http.expectNone(() => true);
  });

  it('works in the darkroom (a modal marked data-undo-surface), but not under a dialog opened over it', async () => {
    const darkroom = document.body.appendChild(document.createElement('div'));
    darkroom.setAttribute('role', 'dialog');
    darkroom.setAttribute('aria-modal', 'true');
    darkroom.setAttribute('data-undo-surface', '');
    const dialog = darkroom.appendChild(document.createElement('div'));
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    press({ ctrlKey: true }, dialog);
    await settle();
    http.expectNone(() => true);
    dialog.remove();
    press({ ctrlKey: true }, darkroom);
    darkroom.remove();
    await settle();
    expectStep('undo').flush(restored(1));
    await settle();
  });

  it('makes open stack views reload after a stack change', async () => {
    const stacks = TestBed.inject(PhotoStackService);
    const before = stacks.revision();
    press({ ctrlKey: true });
    await settle();
    expectStep('undo').flush(restored(19));
    await settle();
    expect(stacks.revision()).toBe(before);
    press({ ctrlKey: true });
    await settle();
    expectStep('undo').flush(restored(20, { kind: 'stack' }));
    await settle();
    expect(stacks.revision()).toBe(before + 1);
  });

  it('says how many photos of a change in parts the next presses still restore', async () => {
    press({ ctrlKey: true });
    await settle();
    expectStep('undo').flush(restored(31, { changed: 1000, remaining: 1500 }));
    await settle();
    expect(messages).toEqual(['undo.history_undone {"kind":"organization_history.review","count":"1,000"} · undo.history_more {"count":"1,500"}']);
  });

  it('says how many photos it had to leave out, and that a culling group stays reviewed', async () => {
    press({ ctrlKey: true });
    press({ ctrlKey: true });
    await settle();
    expectStep('undo').flush(restored(31, { changed: 2, unavailable: 1200, stays_reviewed: true, remaining: 5 }));
    await settle();
    expectStep('undo').flush(restored(30));
    await settle();
    expect(messages).toEqual([
      'undo.history_undone {"kind":"organization_history.review","count":"2"} · organization_history.unavailable_photos {"count":"1,200"}'
        + ' · organization_history.stays_reviewed · undo.history_more {"count":"5"}',
      'undo.history_undone {"kind":"organization_history.review","count":"1"}',
    ]);
    // Longer to read than the plain message.
    expect(durations).toEqual([7000, 3000]);
  });

  it('drops the result when the account changed while the revert was in flight', async () => {
    press({ ctrlKey: true });
    await settle();
    const step = expectStep('undo');
    identity.set('2|bob');
    step.flush(restored(2));
    await settle();
    expect(store.refreshPaths).not.toHaveBeenCalled();
    expect(messages).toEqual([]);
  });
});
