import { DestroyRef, Injectable, inject } from '@angular/core';
import { MatSnackBar, MatSnackBarRef, TextOnlySnackBar } from '@angular/material/snack-bar';
import { I18nService } from './i18n.service';
import { revertRefusal } from './organization-history';
import { I18N } from '../i18n/keys';
import { isImeOrRepeat, isRedoChord, isUndoChord, isUndoContextBlocked } from '../../shared/utils/keyboard';

/** Handles Ctrl/Cmd+Z when nothing on offer is the newest change, and Ctrl/Cmd+Shift+Z.
 *  Returns whether it took the key (so the browser default is prevented). */
export type HistoryStep = (direction: 'undo' | 'redo') => boolean;

export interface UndoableCommand {
  /** i18n key for the snackbar message. */
  labelKey: string;
  labelParams?: Record<string, string | number>;
  /**
   * Executes the action for deferred-commit commands (commit on snackbar
   * timeout). Invert-strategy commands already executed - pass undefined.
   */
  commit?: () => Promise<void>;
  /** Reverses the action (inverse API calls + local state restore). */
  undo: () => Promise<void>;
  /** The history entry of the action, when it has one, so undoing it through the history also ends this Undo. */
  entryId?: number;
  /** How long the Undo stays offered; 7 s unless the action asks for longer. */
  durationMs?: number;
}

/** What Ctrl/Cmd+Z can take back without the history. */
interface Offer {
  takeBack: () => void;
  /** How many changes made after it are still in place. They go first. */
  newer: number;
}

/**
 * Single-slot undo manager. Shows a snackbar with an Undo action for ~7s, or
 * the command's own ``durationMs``.
 *
 * Two strategies:
 * - invert: the action is already committed; Undo issues inverse calls.
 * - deferred commit: the action is only applied locally; the real API call
 *   fires when the snackbar times out (or the page hides), Undo cancels it.
 *
 * Registering a new command while a deferred one is pending commits the
 * pending one first, so at most one command is ever in flight.
 */
@Injectable({ providedIn: 'root' })
export class UndoService {
  private snackBar = inject(MatSnackBar);
  private i18n = inject(I18nService);

  private pendingCommit: (() => Promise<void>) | null = null;
  /** The Undo snackbar on screen, or null once it is dismissed or replaced. */
  private showing: { ref: MatSnackBarRef<TextOnlySnackBar>; offer: Offer; entryId?: number } | null = null;
  /** What Ctrl/Cmd+Z takes back without the history, oldest first: the snackbar
   *  on screen and the actions counting down before they are saved. */
  private readonly offers = new Set<Offer>();
  /** The history entries `passEntry()` was given; a bar still to come for one of them is not shown. */
  private readonly passedEntries = new Set<number>();
  /** Writes on their way to the server: deferred commits, Undo reversals and
   *  whatever `track()` was given. */
  private readonly inFlight = new Set<Promise<unknown>>();
  private historyStep: HistoryStep | null = null;
  private changes = 0;

  constructor() {
    // Deferred commits must not be lost when the tab closes mid-countdown
    window.addEventListener('pagehide', () => { void this.flushPending(); });
    // Capture phase, so Ctrl/Cmd+Z works on every page, including regions
    // such as the darkroom that stop keys from bubbling to the document.
    const onKey = (event: KeyboardEvent) => this.onUndoKey(event);
    document.addEventListener('keydown', onKey, true);
    inject(DestroyRef).onDestroy(() => document.removeEventListener('keydown', onKey, true));
  }

  /** Ctrl/Cmd+Z takes back the newest change: the Undo snackbar on screen or an
   *  action counting down when nothing was changed since, and otherwise the
   *  history's newest, through the history step;
   *  Ctrl/Cmd+Shift+Z always goes to it. A text field keeps its own undo, and an
   *  open dialog or bottom sheet keeps the keys; the darkroom, a modal marked
   *  `data-undo-surface`, does not. */
  private onUndoKey(event: KeyboardEvent): void {
    const undo = isUndoChord(event);
    if (!(undo || isRedoChord(event)) || isImeOrRepeat(event) || isUndoContextBlocked(event)) return;
    if (this.step(undo ? 'undo' : 'redo')) event.preventDefault();
  }

  /** What the two chords do, for the command palette too. False when there was nothing to do. */
  step(direction: 'undo' | 'redo'): boolean {
    return (direction === 'undo' && this.takeBackNewest()) || !!this.historyStep?.(direction);
  }

  /** Takes back what is on offer if nothing was changed after it. Returns whether it did. */
  takeBackNewest(): boolean {
    const newest = [...this.offers].at(-1);
    if (!newest || newest.newer) return false;
    newest.takeBack();
    return true;
  }

  /** Installs the handler for the keys no offer takes (HistoryUndoService). */
  setHistoryStep(step: HistoryStep | null): void { this.historyStep = step; }

  /** How many changes the user has made: a key press waiting for its turn compares
   *  it, because it must not undo a change made after it. */
  changeCount(): number { return this.changes; }

  /** Counts a change that `track()`, `offer()` and `register()` may not know of:
   *  a write that had to wait for an undo or redo on its way. */
  countChange(): void { this.changes++; }

  /** Whether an Undo snackbar is on screen. */
  isShowing(): boolean { return this.showing !== null; }

  /** Whether something is on offer without the history: a snackbar on screen
   *  or an action counting down. */
  isOffering(): boolean { return this.offers.size > 0; }

  /** Makes `takeBack` what Ctrl/Cmd+Z runs until something newer is changed, for
   *  an action that counts down before it is saved. The returned function
   *  withdraws it; call it once the action is saved or cancelled. */
  offer(takeBack: () => void): () => void {
    this.changes++;
    const offer: Offer = { newer: 0, takeBack: () => {
      takeBack();
      // The countdown may be off screen (the darkroom has moved on), so say it is undone.
      if (!this.showing) this.snackBar.open(this.i18n.t(I18N.undo.restored), '', { duration: 2000 });
    } };
    this.offers.add(offer);
    return () => { this.offers.delete(offer); };
  }

  private setShowing(ref: MatSnackBarRef<TextOnlySnackBar> | null, entryId?: number): void {
    if (this.showing) this.offers.delete(this.showing.offer);
    this.showing = ref && { ref, entryId, offer: { newer: 0, takeBack: () => ref.dismissWithAction() } };
    if (this.showing) this.offers.add(this.showing.offer);
  }

  /** This history entry was undone, or its Undo was clicked. Its Undo snackbar
   *  ends, and it no longer goes before older offers. */
  passEntry(entryId: number): void {
    this.passedEntries.add(entryId);
    if (this.showing?.entryId === entryId) this.setShowing(null);
    for (const offer of this.offers) if (offer.newer) offer.newer--;
  }

  register(cmd: UndoableCommand): void {
    // The write of a recorded change was counted by `track()`, before its bar can open.
    if (cmd.entryId === undefined) this.changes++;
    else if (this.passedEntries.has(cmd.entryId)) return;
    // Preempting a pending command with a new one is not a pagehide: if the
    // preempted change fails to commit, the server never saw it and the UI
    // shows state the server does not have — that must be visible.
    void this.flushPending({ silent: false });

    if (cmd.commit) {
      this.pendingCommit = cmd.commit;
    }

    const ref = this.snackBar.open(
      this.i18n.t(cmd.labelKey, cmd.labelParams),
      this.i18n.t(I18N.undo.action),
      { duration: cmd.durationMs ?? 7000 },
    );
    this.setShowing(ref, cmd.entryId);

    let undone = false;
    ref.onAction().subscribe(() => {
      undone = true;
      // The bar stays on screen through its exit animation: a second Ctrl+Z must not undo again.
      if (this.showing?.ref === ref) this.setShowing(null);
      if (cmd.entryId !== undefined) this.passEntry(cmd.entryId);
      if (this.pendingCommit === cmd.commit) this.pendingCommit = null;
      this.waitFor(cmd.undo())
        .then(() => this.snackBar.open(this.i18n.t(I18N.undo.restored), '', { duration: 2000 }))
        .catch((error: unknown) => {
          const refusal = revertRefusal(error);
          this.snackBar.open(this.i18n.t(refusal ? I18N.organization_history[refusal] : I18N.undo.restore_failed), '', { duration: 3000 });
        });
    });

    ref.afterDismissed().subscribe(() => {
      if (this.showing?.ref === ref) this.setShowing(null);
      if (!undone && cmd.commit && this.pendingCommit === cmd.commit) {
        this.pendingCommit = null;
        void this.waitFor(cmd.commit()).catch(() => {
          this.snackBar.open(this.i18n.t(I18N.errors.action_failed), '', { duration: 3000 });
        });
      }
    });
  }

  /** Commit any pending deferred command immediately.
   *
   * Silent by default: the pagehide path cannot show a snackbar and the
   * browser is leaving anyway. Preemption (a new Undo replacing a pending
   * commit) passes ``{ silent: false }`` — its failure is reported with the
   * same feedback the timeout path uses (once the new command's Undo bar has
   * closed), or the UI would permanently show state the server does not have.
   */
  async flushPending({ silent = true }: { silent?: boolean } = {}): Promise<void> {
    const commit = this.pendingCommit;
    this.pendingCommit = null;
    if (!commit) return;
    try {
      await this.waitFor(commit());
    } catch {
      if (!silent) this.reportCommitFailure();
    }
  }

  /** Commits any pending deferred command, then waits until every write already
   *  sent has settled, so the server's history holds them. Resolves false when
   *  one of them failed. A key press asked for it, so a commit that fails is
   *  reported. */
  settle(): Promise<boolean> {
    void this.flushPending({ silent: false });
    return this.saved();
  }

  /** The waiting half of `settle()`, which leaves a pending deferred command alone. */
  async saved(): Promise<boolean> {
    let saved = true;
    while (this.inFlight.size) {
      const results = await Promise.allSettled([...this.inFlight]);
      if (results.some(result => result.status === 'rejected')) saved = false;
    }
    return saved;
  }

  /** Counts `work`, a write the history records, as a change newer than all that
   *  is on offer, unless it fails, and makes `settle()` wait for it. Returns
   *  `work` itself, so the caller handles its result and its failure as before. */
  track<T>(work: Promise<T>): Promise<T> {
    this.changes++;
    const older = [...this.offers];
    for (const offer of older) offer.newer++;
    work.catch(() => { for (const offer of older) offer.newer--; });
    return this.waitFor(work);
  }

  /** The waiting half of `track()`, for a write that is not a new change: an
   *  Undo, or the saving of an action taken earlier. */
  waitFor<T>(work: Promise<T>): Promise<T> {
    this.inFlight.add(work);
    const forget = () => { this.inFlight.delete(work); };
    work.then(forget, forget);
    return work;
  }

  /** Shows a failed commit once no Undo bar is on screen. */
  private reportCommitFailure(): void {
    this.whenNotShowing(() => this.snackBar.open(this.i18n.t(I18N.errors.action_failed), '', { duration: 3000 }));
  }

  /** Runs `notify`, which opens a snackbar, once no Undo bar is on screen.
   *
   * MatSnackBar keeps one bar at a time: opening another over an Undo bar would
   * dismiss it, which commits its command early (deferred) or takes its Undo
   * away (invert).
   */
  whenNotShowing(notify: () => void): void {
    if (this.showing) this.showing.ref.afterDismissed().subscribe(() => this.whenNotShowing(notify));
    else notify();
  }
}
