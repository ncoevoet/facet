import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Subject } from 'rxjs';
import { UndoService } from './undo.service';
import { I18nService } from './i18n.service';

interface FakeSnackRef {
  onAction: Subject<void>;
  afterDismissed: Subject<void>;
}

describe('UndoService', () => {
  let service: UndoService;
  let refs: FakeSnackRef[];
  let snackOpen: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    refs = [];
    snackOpen = vi.fn(() => {
      const ref: FakeSnackRef = { onAction: new Subject(), afterDismissed: new Subject() };
      refs.push(ref);
      return {
        onAction: () => ref.onAction.asObservable(),
        afterDismissed: () => ref.afterDismissed.asObservable(),
        // MatSnackBar emits afterDismissed only once its exit animation ends, so a
        // second Ctrl+Z can land while the bar is still on screen; tests fire it by hand.
        dismissWithAction: () => ref.onAction.next(),
      };
    });
    TestBed.configureTestingModule({
      providers: [
        UndoService,
        { provide: MatSnackBar, useValue: { open: snackOpen } },
        { provide: I18nService, useValue: { t: (k: string) => k } },
      ],
    });
    service = TestBed.inject(UndoService);
  });

  it('invert command: undo action runs undo()', async () => {
    const undo = vi.fn(() => Promise.resolve());
    service.register({ labelKey: 'x', undo });
    refs[0].onAction.next();
    await Promise.resolve();
    expect(undo).toHaveBeenCalled();
  });

  it('deferred command: commit fires on dismissal timeout', async () => {
    const commit = vi.fn(() => Promise.resolve());
    const undo = vi.fn(() => Promise.resolve());
    service.register({ labelKey: 'x', commit, undo });
    refs[0].afterDismissed.next();
    await Promise.resolve();
    expect(commit).toHaveBeenCalled();
    expect(undo).not.toHaveBeenCalled();
  });

  it('deferred command: undo cancels the commit', async () => {
    const commit = vi.fn(() => Promise.resolve());
    const undo = vi.fn(() => Promise.resolve());
    service.register({ labelKey: 'x', commit, undo });
    refs[0].onAction.next();
    refs[0].afterDismissed.next();
    await Promise.resolve();
    expect(undo).toHaveBeenCalled();
    expect(commit).not.toHaveBeenCalled();
  });

  it('registering a second command commits a pending deferred one first', async () => {
    const firstCommit = vi.fn(() => Promise.resolve());
    service.register({ labelKey: 'a', commit: firstCommit, undo: () => Promise.resolve() });
    service.register({ labelKey: 'b', undo: () => Promise.resolve() });
    await Promise.resolve();
    expect(firstCommit).toHaveBeenCalled();
  });

  it('flushPending commits and clears the pending command', async () => {
    const commit = vi.fn(() => Promise.resolve());
    service.register({ labelKey: 'x', commit, undo: () => Promise.resolve() });
    await service.flushPending();
    expect(commit).toHaveBeenCalledTimes(1);
    // Dismissal after flush must not double-commit
    refs[0].afterDismissed.next();
    await Promise.resolve();
    expect(commit).toHaveBeenCalledTimes(1);
  });

  describe('Ctrl/Cmd+Z', () => {
    const press = (init: KeyboardEventInit, target: EventTarget = document.body): KeyboardEvent => {
      const event = new KeyboardEvent('keydown', { key: 'z', bubbles: true, cancelable: true, ...init });
      target.dispatchEvent(event);
      return event;
    };

    it('presses Undo on the showing snackbar and cancels a deferred commit', async () => {
      const commit = vi.fn(() => Promise.resolve());
      const undo = vi.fn(() => Promise.resolve());
      service.register({ labelKey: 'x', commit, undo });
      const event = press({ ctrlKey: true });
      await Promise.resolve();
      expect(event.defaultPrevented).toBe(true);
      expect(undo).toHaveBeenCalledTimes(1);
      expect(commit).not.toHaveBeenCalled();
    });

    it('accepts Cmd+Z and a Caps-Lock Z', async () => {
      const undo = vi.fn(() => Promise.resolve());
      service.register({ labelKey: 'x', undo });
      press({ key: 'Z', metaKey: true });
      await Promise.resolve();
      expect(undo).toHaveBeenCalledTimes(1);
    });

    it('does nothing, and leaves the key alone, once the snackbar is gone', async () => {
      const undo = vi.fn(() => Promise.resolve());
      service.register({ labelKey: 'x', undo });
      refs[0].afterDismissed.next();
      const event = press({ ctrlKey: true });
      await Promise.resolve();
      expect(undo).not.toHaveBeenCalled();
      expect(event.defaultPrevented).toBe(false);
    });

    it('undoes only the newest command, once', async () => {
      const first = vi.fn(() => Promise.resolve());
      const second = vi.fn(() => Promise.resolve());
      service.register({ labelKey: 'a', undo: first });
      refs[0].afterDismissed.next(); // MatSnackBar dismisses the old bar when a new one opens
      service.register({ labelKey: 'b', undo: second });
      press({ ctrlKey: true });
      press({ ctrlKey: true });
      await Promise.resolve();
      expect(first).not.toHaveBeenCalled();
      expect(second).toHaveBeenCalledTimes(1);
    });

    it.each([
      ['Ctrl+Shift+Z (redo, never the snackbar Undo)', { ctrlKey: true, shiftKey: true }],
      ['Ctrl+Alt+Z (AltGr layouts)', { ctrlKey: true, altKey: true }],
      ['Ctrl+Cmd+Z', { ctrlKey: true, metaKey: true }],
      ['a bare Z (darkroom zoom)', {}],
      ['auto-repeat', { ctrlKey: true, repeat: true }],
      ['an IME composition', { ctrlKey: true, isComposing: true }],
    ])('ignores %s', async (_name, init) => {
      const undo = vi.fn(() => Promise.resolve());
      service.register({ labelKey: 'x', undo });
      const event = press(init);
      await Promise.resolve();
      expect(undo).not.toHaveBeenCalled();
      expect(event.defaultPrevented).toBe(false);
    });

    it('leaves Ctrl+Z to a text field', async () => {
      const undo = vi.fn(() => Promise.resolve());
      service.register({ labelKey: 'x', undo });
      const input = document.body.appendChild(document.createElement('input'));
      const event = press({ ctrlKey: true }, input);
      input.remove();
      await Promise.resolve();
      expect(undo).not.toHaveBeenCalled();
      expect(event.defaultPrevented).toBe(false);
    });

    it.each(['mat-dialog-container', 'mat-bottom-sheet-container'])('leaves Ctrl+Z to an open %s', async tag => {
      const undo = vi.fn(() => Promise.resolve());
      service.register({ labelKey: 'x', undo });
      const host = document.body.appendChild(document.createElement(tag));
      const event = press({ ctrlKey: true });
      host.remove();
      await Promise.resolve();
      expect(undo).not.toHaveBeenCalled();
      expect(event.defaultPrevented).toBe(false);
    });

    it('presses Undo while the culling darkroom is open, but not under a dialog opened over it', async () => {
      const undo = vi.fn(() => Promise.resolve());
      service.register({ labelKey: 'x', undo });
      const darkroom = document.body.appendChild(document.createElement('div'));
      darkroom.setAttribute('role', 'dialog');
      darkroom.setAttribute('aria-modal', 'true');
      darkroom.setAttribute('data-undo-surface', '');
      const dialog = darkroom.appendChild(document.createElement('div'));
      dialog.setAttribute('role', 'dialog');
      dialog.setAttribute('aria-modal', 'true');
      press({ ctrlKey: true }, dialog);
      await Promise.resolve();
      expect(undo).not.toHaveBeenCalled();
      dialog.remove();
      press({ ctrlKey: true }, darkroom);
      darkroom.remove();
      await Promise.resolve();
      expect(undo).toHaveBeenCalledTimes(1);
    });

    it('reaches the service even when the page stops the key from bubbling', async () => {
      const undo = vi.fn(() => Promise.resolve());
      service.register({ labelKey: 'x', undo });
      const shield = document.body.appendChild(document.createElement('div'));
      shield.addEventListener('keydown', e => e.stopPropagation());
      press({ ctrlKey: true }, shield);
      shield.remove();
      await Promise.resolve();
      expect(undo).toHaveBeenCalledTimes(1);
    });
  });

  describe('history fallback', () => {
    const press = (init: KeyboardEventInit): KeyboardEvent => {
      const event = new KeyboardEvent('keydown', { key: init.shiftKey ? 'Z' : 'z', bubbles: true, cancelable: true, ...init });
      document.body.dispatchEvent(event);
      return event;
    };

    it('hands Ctrl+Z to the history step only when no snackbar is showing, and Ctrl+Shift+Z always', async () => {
      const step = vi.fn(() => true);
      service.setHistoryStep(step);
      const reverse = vi.fn(() => Promise.resolve());
      service.register({ labelKey: 'x', undo: reverse });
      press({ ctrlKey: true });
      expect(reverse).toHaveBeenCalledTimes(1);
      expect(step).not.toHaveBeenCalled();
      press({ ctrlKey: true, shiftKey: true });
      expect(step).toHaveBeenLastCalledWith('redo');
      const fallback = press({ ctrlKey: true });
      expect(step).toHaveBeenLastCalledWith('undo');
      expect(fallback.defaultPrevented).toBe(true);
    });

    it('leaves the key alone when the history step declines it', () => {
      service.setHistoryStep(() => false);
      expect(press({ ctrlKey: true }).defaultPrevented).toBe(false);
      expect(press({ metaKey: true, shiftKey: true }).defaultPrevented).toBe(false);
    });

    it('settle() commits a pending deferred command and waits for it', async () => {
      let finish!: () => void;
      const commit = vi.fn(() => new Promise<void>(resolve => { finish = resolve; }));
      service.register({ labelKey: 'x', commit, undo: () => Promise.resolve() });
      let settled = false;
      void service.settle().then(() => { settled = true; });
      await Promise.resolve();
      expect(commit).toHaveBeenCalledTimes(1);
      expect(settled).toBe(false);
      finish();
      await new Promise(resolve => setTimeout(resolve));
      expect(settled).toBe(true);
    });

    it('settle() reports a pending command that failed to commit, once its bar has closed', async () => {
      service.register({ labelKey: 'x', commit: () => Promise.reject(new Error('boom')), undo: () => Promise.resolve() });
      await service.settle();
      expect(snackOpen).toHaveBeenCalledTimes(1);
      refs[0].afterDismissed.next();
      await new Promise(resolve => setTimeout(resolve));
      expect(snackOpen).toHaveBeenLastCalledWith('errors.action_failed', '', { duration: 3000 });
    });

    it('settle() waits for an Undo reversal still on the wire, and survives its failure', async () => {
      let fail!: (error: Error) => void;
      service.register({ labelKey: 'x', undo: () => new Promise<void>((_, reject) => { fail = reject; }) });
      refs[0].onAction.next();
      let settled = false;
      void service.settle().then(() => { settled = true; });
      await new Promise(resolve => setTimeout(resolve));
      expect(settled).toBe(false);
      fail(new Error('network'));
      await new Promise(resolve => setTimeout(resolve));
      expect(settled).toBe(true);
    });

    it('settle() waits for tracked writes, including one started by another, and tells whether they were saved', async () => {
      let finish!: () => void;
      const batch = async () => {
        await service.track(new Promise<void>(resolve => { finish = resolve; }));
        await service.track(new Promise<void>(resolve => { finish = resolve; }));
      };
      void batch();
      let saved: boolean | null = null;
      void service.settle().then(result => { saved = result; });
      finish();
      await new Promise(resolve => setTimeout(resolve));
      expect(saved).toBeNull();
      finish();
      await new Promise(resolve => setTimeout(resolve));
      expect(saved).toBe(true);
      const refused = service.track(Promise.reject(new Error('refused')));
      expect(await service.settle()).toBe(false);
      await expect(refused).rejects.toThrow('refused');
      expect(await service.settle()).toBe(true);
    });
  });

  describe('actions counting down', () => {
    const press = (): KeyboardEvent => {
      const event = new KeyboardEvent('keydown', { key: 'z', ctrlKey: true, bubbles: true, cancelable: true });
      document.body.dispatchEvent(event);
      return event;
    };
    let step: ReturnType<typeof vi.fn<() => boolean>>;
    beforeEach(() => { step = vi.fn(() => true); service.setHistoryStep(step); });

    it('Ctrl+Z takes back the newest one, then the one before, and only then reaches the history', () => {
      const taken: string[] = [];
      for (const name of ['first', 'second']) {
        const withdraw = service.offer(() => { taken.push(name); withdraw(); });
      }
      expect(service.isOffering()).toBe(true);
      expect(press().defaultPrevented).toBe(true);
      expect(taken).toEqual(['second']);
      press();
      expect(taken).toEqual(['second', 'first']);
      expect(service.isOffering()).toBe(false);
      expect(step).not.toHaveBeenCalled();
      expect(snackOpen).toHaveBeenLastCalledWith('undo.restored', '', { duration: 2000 });
      press();
      expect(step).toHaveBeenCalledTimes(1);
    });

    it('takes back whichever is newer of the snackbar and the countdown', async () => {
      const reverse = vi.fn(() => Promise.resolve());
      const cancel = vi.fn(() => { withdraw(); });
      service.register({ labelKey: 'x', undo: reverse });
      const withdraw = service.offer(cancel);
      press();
      expect(cancel).toHaveBeenCalledTimes(1);
      expect(reverse).not.toHaveBeenCalled();
      // The older bar keeps its Undo: no notice replaces it.
      expect(snackOpen).toHaveBeenCalledTimes(1);
      const later = service.offer(cancel);
      service.register({ labelKey: 'y', undo: reverse });
      press();
      expect(reverse).toHaveBeenCalledTimes(1);
      expect(cancel).toHaveBeenCalledTimes(1);
      later();
      await Promise.resolve();
    });

    it.each([
      ['the snackbar', (takeBack: () => void) => { service.register({ labelKey: 'x', undo: async () => takeBack() }); }],
      ['a countdown', (takeBack: () => void) => { const withdraw = service.offer(() => { takeBack(); withdraw(); }); }],
    ])('goes to the history while a change newer than %s is saved there, then comes back to it', async (_name, offer) => {
      const takeBack = vi.fn();
      offer(takeBack);
      let finish!: () => void;
      void service.track(new Promise<void>(resolve => { finish = resolve; }));
      press();
      finish();
      await service.settle();
      press();
      expect(step).toHaveBeenCalledTimes(2);
      expect(takeBack).not.toHaveBeenCalled();
      // It stays on offer: its button works, and Ctrl+Shift+Z still leaves it alone.
      expect(service.isOffering()).toBe(true);
      service.passEntry(8);
      press();
      expect(step).toHaveBeenCalledTimes(2);
      expect(takeBack).toHaveBeenCalledTimes(1);
    });

    it('stays the newest when a later write failed, or is not a change of its own', async () => {
      const takeBack = vi.fn();
      service.offer(takeBack);
      const failed = service.track(Promise.reject(new Error('refused')));
      await expect(failed).rejects.toThrow('refused');
      await service.waitFor(Promise.resolve());
      press();
      expect(takeBack).toHaveBeenCalledTimes(1);
      expect(step).not.toHaveBeenCalled();
    });

    it('takes back a countdown older than a bar once the bar is undone', async () => {
      const cancel = vi.fn();
      service.offer(cancel);
      await service.track(Promise.resolve());
      const reverse = vi.fn(() => Promise.resolve());
      service.register({ labelKey: 'x', entryId: 8, undo: reverse });
      press();
      expect(reverse).toHaveBeenCalledTimes(1);
      expect(cancel).not.toHaveBeenCalled();
      press();
      expect(cancel).toHaveBeenCalledTimes(1);
      expect(step).not.toHaveBeenCalled();
    });

    it('leaves the key to the history once the action is saved', () => {
      const cancel = vi.fn();
      service.offer(cancel)();
      expect(service.isOffering()).toBe(false);
      press();
      expect(cancel).not.toHaveBeenCalled();
      expect(step).toHaveBeenCalledTimes(1);
    });
  });

  it('shows confirmation snackbar after successful undo', async () => {
    service.register({ labelKey: 'x', undo: () => Promise.resolve() });
    refs[0].onAction.next();
    await Promise.resolve();
    await Promise.resolve();
    expect(snackOpen).toHaveBeenCalledWith('undo.restored', '', expect.anything());
  });

  it.each([[409, 'organization_history.conflict'], [404, 'organization_history.unavailable'], [500, 'undo.restore_failed']] as const)('says why an Undo refused with %i did not restore', async (status, message) => {
    service.register({ labelKey: 'x', undo: () => Promise.reject({ status }) });
    refs[0].onAction.next();
    await new Promise(resolve => setTimeout(resolve));
    expect(snackOpen).toHaveBeenLastCalledWith(message, '', { duration: 3000 });
  });

  it('preempting a pending command surfaces its failed commit', async () => {
    const failing = vi.fn(() => Promise.reject(new Error('boom')));
    const undo = vi.fn(() => Promise.resolve());
    // First command defers its commit: the bar is still on screen (its 7s
    // window has not closed), so the commit is pending, not yet fired.
    service.register({ labelKey: 'x', undo, commit: failing });
    await Promise.resolve();
    expect(failing).not.toHaveBeenCalled();
    // A second registration preempts the still-showing bar: the pending
    // commit runs now and fails visibly, once the new bar has closed.
    service.register({ labelKey: 'y', undo });
    await Promise.resolve();
    await Promise.resolve();
    expect(failing).toHaveBeenCalled();
    refs[1].afterDismissed.next();
    expect(snackOpen).toHaveBeenCalledWith('errors.action_failed', '', { duration: 3000 });
  });

  it('a preempted commit\'s failure waits for the new Undo bar instead of replacing it', async () => {
    // MatSnackBar keeps one bar at a time: opening a bar dismisses the one on
    // screen, whose afterDismissed fires once its exit animation ends.
    snackOpen.mockImplementation(() => {
      const previous = refs.at(-1);
      const ref: FakeSnackRef = { onAction: new Subject(), afterDismissed: new Subject() };
      refs.push(ref);
      if (previous) queueMicrotask(() => previous.afterDismissed.next());
      return {
        onAction: () => ref.onAction.asObservable(),
        afterDismissed: () => ref.afterDismissed.asObservable(),
        dismissWithAction: () => ref.onAction.next(),
      };
    });
    const failing = vi.fn(() => Promise.reject(new Error('boom')));
    const second = vi.fn(() => Promise.resolve());
    service.register({ labelKey: 'x', undo: vi.fn(() => Promise.resolve()), commit: failing });
    service.register({ labelKey: 'y', undo: vi.fn(() => Promise.resolve()), commit: second });
    for (let i = 0; i < 5; i++) await Promise.resolve();
    expect(failing).toHaveBeenCalled();
    // The second command's bar is still the live one: its deferred commit has
    // not been forced, and the error has not been opened over it.
    expect(refs).toHaveLength(2);
    expect(second).not.toHaveBeenCalled();
    expect(snackOpen).not.toHaveBeenCalledWith('errors.action_failed', '', expect.anything());
    // Once that bar closes on its own, its commit runs and the error shows.
    refs[1].afterDismissed.next();
    await Promise.resolve();
    expect(second).toHaveBeenCalled();
    expect(snackOpen).toHaveBeenCalledWith('errors.action_failed', '', { duration: 3000 });
  });

  it('the pagehide flush stays silent on failure', async () => {
    const failing = vi.fn(() => Promise.reject(new Error('boom')));
    service.register({ labelKey: 'x', undo: vi.fn(() => Promise.resolve()), commit: failing });
    const openCalls = snackOpen.mock.calls.length;
    await service.flushPending();
    expect(failing).toHaveBeenCalledTimes(1);
    expect(snackOpen.mock.calls.length).toBe(openCalls);
    expect(snackOpen).not.toHaveBeenCalledWith('errors.action_failed', '', expect.anything());
    refs[0].afterDismissed.next();
    await Promise.resolve();
    expect(failing).toHaveBeenCalledTimes(1);
    expect(snackOpen.mock.calls.length).toBe(openCalls);
    expect(snackOpen).not.toHaveBeenCalledWith('errors.action_failed', '', expect.anything());
  });
});
