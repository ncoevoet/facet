import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { provideHttpClient, withXhr } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Subject } from 'rxjs';
import { HistoryUndoService, historyRedoTarget, historyUndoTarget } from './history-undo.service';
import { UndoService } from './undo.service';
import { AuthService } from './auth.service';
import { I18nService } from './i18n.service';
import type { OrganizationEntry, OrganizationRevert } from './organization-history';
import { PhotoStackService } from './photo-stack.service';
import { GalleryStore } from '../../features/gallery/gallery.store';

const entry = (id: number, overrides: Partial<OrganizationEntry> = {}): OrganizationEntry => ({
  id, kind: 'review', created_at: '2026-11-11T10:00:00Z', part: 1, parts: 1, reverted: false, superseded: false,
  origin: 'action', photos: 1, changes: [{ path: `/p/${id}.jpg`, before: [0, 0, 0, 0], after: [0, 0, 0, 1], revision: id }], ...overrides,
});

const restored = (...paths: string[]): OrganizationRevert => ({ changed: paths.length, paths });

/** Lets every pending microtask (and the HTTP fake's handlers) run. */
const settle = () => new Promise<void>(resolve => setTimeout(resolve));

describe('history undo/redo targets', () => {
  it('undo picks the newest entry not yet reverted, skipping undo entries', () => {
    // Newest first: an undo of #3 (#4), #3 itself (reverted), then #2.
    const entries = [entry(4, { origin: 'undo' }), entry(3, { reverted: true }), entry(2), entry(1)];
    expect(historyUndoTarget(entries)?.id).toBe(2);
  });

  it('undo treats a redo like an action, so undoing after a redo undoes it again', () => {
    expect(historyUndoTarget([entry(5, { origin: 'redo' }), entry(4, { origin: 'undo', reverted: true }), entry(3, { reverted: true })])?.id).toBe(5);
  });

  it('redo picks the newest undo not yet reverted, in reverse order of the undos', () => {
    const entries = [entry(6, { origin: 'undo' }), entry(5, { origin: 'undo' }), entry(4, { reverted: true }), entry(3, { reverted: true })];
    expect(historyRedoTarget(entries)?.id).toBe(6);
    expect(historyRedoTarget([entry(7, { origin: 'redo' }), entry(6, { origin: 'undo', reverted: true }), ...entries.slice(1)])?.id).toBe(5);
  });

  it('a new action ends the redo chain', () => {
    expect(historyRedoTarget([entry(7), entry(6, { origin: 'undo' }), entry(5, { reverted: true })])).toBeNull();
  });

  it('passes over superseded entries, which the server always refuses', () => {
    expect(historyUndoTarget([entry(3, { superseded: true }), entry(2)])?.id).toBe(2);
    expect(historyRedoTarget([entry(6, { origin: 'undo', superseded: true }), entry(5, { origin: 'undo' })])?.id).toBe(5);
    // A superseded action is still a newer action: it ends the redo chain.
    expect(historyRedoTarget([entry(7, { superseded: true }), entry(6, { origin: 'undo' })])).toBeNull();
  });

  it('finds nothing in an empty or fully reverted history', () => {
    expect(historyUndoTarget([])).toBeNull();
    expect(historyRedoTarget([])).toBeNull();
    expect(historyUndoTarget([entry(2, { origin: 'undo', reverted: true }), entry(1, { reverted: true })])).toBeNull();
  });
});

describe('HistoryUndoService', () => {
  let service: HistoryUndoService;
  let undo: UndoService;
  let http: HttpTestingController;
  let messages: string[];
  let snackRefs: { onAction: Subject<void>; afterDismissed: Subject<void> }[];
  let store: { refreshPaths: ReturnType<typeof vi.fn>; notifyOrganizationRestored: ReturnType<typeof vi.fn> };
  const isEdition = signal(true);
  const identity = signal('1|alice');

  const press = (init: KeyboardEventInit, target: EventTarget = document.body): KeyboardEvent => {
    const event = new KeyboardEvent('keydown', { key: init.shiftKey ? 'Z' : 'z', bubbles: true, cancelable: true, ...init });
    target.dispatchEvent(event);
    return event;
  };
  const expectList = () => http.expectOne(r => r.method === 'GET' && r.url === '/api/organization_history' && r.params.get('max_changes') === '1');
  const expectRevert = (id: number) => http.expectOne(r => r.method === 'POST' && r.url === `/api/organization_history/${id}/revert`);

  beforeEach(() => {
    messages = [];
    snackRefs = [];
    isEdition.set(true);
    identity.set('1|alice');
    store = { refreshPaths: vi.fn(() => Promise.resolve()), notifyOrganizationRestored: vi.fn() };
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withXhr()), provideHttpClientTesting(), provideRouter([]),
        { provide: AuthService, useValue: { isEdition, identity } },
        { provide: GalleryStore, useValue: store },
        { provide: I18nService, useValue: { t: (k: string, vars?: Record<string, unknown>) => vars ? `${k} ${JSON.stringify(vars)}` : k } },
        { provide: MatSnackBar, useValue: { open: (message: string) => {
          messages.push(message);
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
    service.connect();
    undo = TestBed.inject(UndoService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    try { http.verify(); } finally { TestBed.resetTestingModule(); }
  });

  it('Ctrl+Z with no snackbar reverts the newest action, then refreshes the gallery and open views', async () => {
    const paths: string[][] = [];
    service.reverted$.subscribe(p => paths.push(p));
    const event = press({ ctrlKey: true });
    expect(event.defaultPrevented).toBe(true);
    await settle();
    // The list carries one change of the batch; the count and the paths of the others come from elsewhere.
    const target = entry(8, { kind: 'gps', photos: 2, changes: [{ path: '/a.jpg', before: [1, 2, 0], after: [3, 4, 1], revision: 9 }] });
    expectList().flush({ entries: [entry(9, { origin: 'undo' }), target, entry(7)] });
    await settle();
    const revert = expectRevert(8);
    expect(revert.request.body).toEqual({});
    revert.flush(restored('/a.jpg', '/b.jpg'));
    await settle();
    expect(store.refreshPaths).toHaveBeenCalledWith(null);
    expect(store.notifyOrganizationRestored).toHaveBeenCalledTimes(1);
    expect(paths).toEqual([['/a.jpg', '/b.jpg']]);
    expect(messages).toEqual(['undo.history_undone {"kind":"organization_history.gps","count":2}']);
  });

  it('Ctrl+Shift+Z redoes the newest undo', async () => {
    press({ ctrlKey: true, shiftKey: true });
    await settle();
    expectList().flush({ entries: [entry(12, { origin: 'undo' }), entry(11, { reverted: true })] });
    await settle();
    expectRevert(12).flush(restored('/a.jpg'));
    await settle();
    expect(messages).toEqual(['undo.history_redone {"kind":"organization_history.review","count":1}']);
    expect(store.refreshPaths).toHaveBeenCalledWith(null);
  });

  it('commits a pending deferred action, and waits for it, before reading the history', async () => {
    let finishCommit!: () => void;
    const commit = vi.fn(() => new Promise<void>(resolve => { finishCommit = resolve; }));
    undo.register({ labelKey: 'x', commit, undo: () => Promise.resolve() });
    // The bar's exit animation ends: the commit is now on the wire, and no Undo is showing.
    snackRefs[0].afterDismissed.next();
    expect(commit).toHaveBeenCalledTimes(1);
    press({ metaKey: true });
    await settle();
    http.expectNone('/api/organization_history');
    finishCommit();
    await settle();
    expectList().flush({ entries: [entry(3)] });
    await settle();
    expectRevert(3).flush(restored('/a.jpg'));
    await settle();
  });

  it('waits for a review write still on its way before reading the history', async () => {
    let finish!: () => void;
    void undo.track(new Promise<void>(resolve => { finish = resolve; }));
    press({ ctrlKey: true });
    await settle();
    http.expectNone(() => true);
    finish();
    await settle();
    expectList().flush({ entries: [entry(4), entry(3)] });
    await settle();
    expectRevert(4).flush(restored('/a.jpg'));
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
    // The writer reported its own failure; the next press reads the history again.
    expect(messages).toEqual([]);
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [] });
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

  it.each([[409, 'conflict'], [404, 'unavailable']])('passes over an entry the server refused with %i on the next press', async (status, message) => {
    for (const next of [5, 4]) {
      press({ ctrlKey: true });
      await settle();
      // The change that got in the way is not in the history, so #5 is never listed as superseded.
      expectList().flush({ entries: [entry(5), entry(4)] });
      await settle();
      const revert = expectRevert(next);
      if (next === 5) revert.flush({ detail: 'refused' }, { status, statusText: 'Refused' });
      else revert.flush(restored('/p/4.jpg'));
      await settle();
    }
    expect(messages).toEqual([`organization_history.${message}`, 'undo.history_undone {"kind":"organization_history.review","count":1}']);
  });

  it('tries a refused entry again once another change is undone, and never twice in a row', async () => {
    const pressFor = async (entries: OrganizationEntry[], id: number, answer: 'undone' | 'refused') => {
      press({ ctrlKey: true });
      await settle();
      expectList().flush({ entries });
      await settle();
      const revert = expectRevert(id);
      if (answer === 'undone') revert.flush(restored(`/p/${id}.jpg`));
      else revert.flush({ detail: 'refused' }, { status: 409, statusText: 'Conflict' });
      await settle();
    };
    const undone = (id: number) => entry(id, { reverted: true });
    await pressFor([entry(5), entry(4), entry(3), entry(2)], 5, 'refused');
    await pressFor([entry(5), entry(4), entry(3), entry(2)], 4, 'undone');
    // Undoing #4 may have removed what blocked #5. It did not, so the next press moves on again.
    await pressFor([entry(5), undone(4), entry(3), entry(2)], 5, 'refused');
    await pressFor([entry(5), undone(4), entry(3), entry(2)], 3, 'undone');
    await pressFor([entry(5), undone(4), undone(3), entry(2)], 5, 'undone');
    await pressFor([undone(5), undone(4), undone(3), entry(2)], 2, 'undone');
  });

  it('retries an entry whose revert failed for another reason', async () => {
    for (let attempt = 0; attempt < 2; attempt++) {
      press({ ctrlKey: true });
      await settle();
      expectList().flush({ entries: [entry(5), entry(4)] });
      await settle();
      expectRevert(5).flush({}, { status: 503, statusText: 'Unavailable' });
      await settle();
    }
    expect(messages).toEqual(['organization_history.error', 'organization_history.error']);
  });

  it('does not replace an Undo bar opened while the revert was in flight', async () => {
    const commit = vi.fn(() => Promise.resolve());
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [entry(2)] });
    await settle();
    undo.register({ labelKey: 'x', commit, undo: () => Promise.resolve() });
    expectRevert(2).flush(restored('/p/2.jpg'));
    await settle();
    expect(store.refreshPaths).toHaveBeenCalledWith(null);
    // Any other snackbar would close this one, which commits its action and takes its Undo away.
    expect(messages).toEqual(['x']);
    expect(commit).not.toHaveBeenCalled();
  });

  it('shows a 409 as "photos changed since", not as an error, and refreshes nothing', async () => {
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [entry(5)] });
    await settle();
    expectRevert(5).flush({ detail: 'Photos changed since this action; nothing was restored' }, { status: 409, statusText: 'Conflict' });
    await settle();
    expect(messages).toEqual(['organization_history.conflict']);
    expect(store.refreshPaths).not.toHaveBeenCalled();
    expect(store.notifyOrganizationRestored).not.toHaveBeenCalled();
  });

  it('reports an entry gone (404) and a failed request (network error) apart from a conflict', async () => {
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [entry(5)] });
    await settle();
    expectRevert(5).flush({ detail: 'History entry not found' }, { status: 404, statusText: 'Not Found' });
    await settle();
    press({ ctrlKey: true });
    await settle();
    expectList().error(new ProgressEvent('error'));
    await settle();
    expect(messages).toEqual(['organization_history.unavailable', 'organization_history.error']);
    expect(store.refreshPaths).not.toHaveBeenCalled();
  });

  it('says there is nothing to undo or redo, without posting', async () => {
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [] });
    await settle();
    press({ ctrlKey: true, shiftKey: true });
    await settle();
    expectList().flush({ entries: [entry(4), entry(3, { origin: 'undo' })] });
    await settle();
    expect(messages).toEqual(['undo.history_nothing_to_undo', 'undo.history_nothing_to_redo']);
  });

  it('a second Ctrl+Z while a revert is in flight starts no other revert', async () => {
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [entry(2), entry(1)] });
    await settle();
    const first = expectRevert(2);
    const again = press({ ctrlKey: true });
    const redo = press({ ctrlKey: true, shiftKey: true });
    // The key is still taken, so the browser does nothing either.
    expect(again.defaultPrevented).toBe(true);
    expect(redo.defaultPrevented).toBe(true);
    await settle();
    http.expectNone('/api/organization_history');
    first.flush(restored('/a.jpg'));
    await settle();
    expect(messages).toHaveLength(1);
    // Once it settled, the next press works again.
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [entry(13, { origin: 'undo' }), entry(2, { reverted: true }), entry(1)] });
    await settle();
    expectRevert(1).flush(restored('/a.jpg'));
    await settle();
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
    expectList().flush({ entries: [] });
    await settle();
  });

  it('undoes a rating made after a batch first, then the batch whose bar is still showing', async () => {
    const reverse = vi.fn(() => Promise.resolve());
    undo.register({ labelKey: 'batch', entryId: 7, undo: reverse });
    await undo.track(Promise.resolve());
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [entry(8), entry(7)] });
    await settle();
    expectRevert(8).flush(restored('/p/8.jpg'));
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
    expectList().flush({ entries: [entry(8), entry(7)] });
    await settle();
    expectRevert(8).flush(restored('/p/8.jpg'));
    await settle();
    if (when === 'after') openBar();
    expect(messages.at(-1)).toBe(when === 'before' ? 'undo.history_undone {"kind":"organization_history.review","count":1}' : 'first');
    snackRefs[0].afterDismissed.next();
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [entry(9, { origin: 'undo' }), entry(8, { reverted: true }), entry(7)] });
    await settle();
    expectRevert(7).flush(restored('/p/7.jpg'));
    await settle();
    expect(reverse).not.toHaveBeenCalled();
  });

  it('goes back to an action counting down once the server refused the newer change', async () => {
    const cancel = vi.fn();
    undo.offer(cancel);
    await undo.track(Promise.resolve());
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [entry(8), entry(7)] });
    await settle();
    expectRevert(8).flush({ detail: 'refused' }, { status: 409, statusText: 'Conflict' });
    await settle();
    expect(cancel).not.toHaveBeenCalled();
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
    expectList().flush({ entries: [] });
    await settle();
  });

  it('reverts a stack entry through PhotoStackService, so stack views reload', async () => {
    const stacks = TestBed.inject(PhotoStackService);
    const before = stacks.revision();
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [entry(20, { kind: 'stack' })] });
    await settle();
    expectRevert(20).flush(restored('/a.jpg', '/b.jpg'));
    await settle();
    expect(stacks.revision()).toBe(before + 1);
  });

  it('notes the part of a split entry it restored', async () => {
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [entry(31, { part: 2, parts: 2 }), entry(30, { part: 1, parts: 2 })] });
    await settle();
    expectRevert(31).flush(restored('/a.jpg'));
    await settle();
    expect(messages[0]).toContain('organization_history.part {"part":2,"parts":2,"count":1}');
  });

  it('drops the result when the account changed while the revert was in flight', async () => {
    press({ ctrlKey: true });
    await settle();
    expectList().flush({ entries: [entry(2)] });
    await settle();
    const revert = expectRevert(2);
    identity.set('2|bob');
    revert.flush(restored('/a.jpg'));
    await settle();
    expect(store.refreshPaths).not.toHaveBeenCalled();
    expect(messages).toEqual([]);
  });
});
