import { DestroyRef, Injectable, inject } from '@angular/core';
import { MatSnackBar, MatSnackBarRef, TextOnlySnackBar } from '@angular/material/snack-bar';
import { I18nService } from './i18n.service';
import { REVERT_ERROR_BY_STATUS } from './organization-history';
import { I18N } from '../i18n/keys';
import { isImeOrRepeat, isRedoChord, isUndoChord, isUndoContextBlocked } from '../../shared/utils/keyboard';

/** Handles Ctrl/Cmd+Z when no Undo snackbar is showing, and Ctrl/Cmd+Shift+Z.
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
  /** How long the Undo stays offered; 7 s unless the action asks for longer. */
  durationMs?: number;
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
  private showing: MatSnackBarRef<TextOnlySnackBar> | null = null;
  /** What Ctrl/Cmd+Z takes back without the history, oldest first: the snackbar
   *  on screen and the actions counting down before they are saved. */
  private readonly offers = new Set<() => void>();
  private readonly pressSnackbar = () => { this.showing?.dismissWithAction(); };
  /** Writes on their way to the server: deferred commits, Undo reversals and
   *  whatever `track()` was given. */
  private readonly inFlight = new Set<Promise<unknown>>();
  private historyStep: HistoryStep | null = null;

  constructor() {
    // Deferred commits must not be lost when the tab closes mid-countdown
    window.addEventListener('pagehide', () => { void this.flushPending(); });
    // Capture phase, so Ctrl/Cmd+Z works on every page, including regions
    // such as the darkroom that stop keys from bubbling to the document.
    const onKey = (event: KeyboardEvent) => this.onUndoKey(event);
    document.addEventListener('keydown', onKey, true);
    inject(DestroyRef).onDestroy(() => document.removeEventListener('keydown', onKey, true));
  }

  /** Ctrl/Cmd+Z takes back the newest of the Undo snackbar on screen and the
   *  actions counting down, and otherwise hands the key to the history step;
   *  Ctrl/Cmd+Shift+Z always goes to it. A text field keeps its own undo, and an
   *  open dialog or bottom sheet keeps the keys; the darkroom, a modal marked
   *  `data-undo-surface`, does not. */
  private onUndoKey(event: KeyboardEvent): void {
    const undo = isUndoChord(event);
    if (!(undo || isRedoChord(event)) || isImeOrRepeat(event) || isUndoContextBlocked(event)) return;
    const newest = undo ? [...this.offers].at(-1) : undefined;
    if (newest) { event.preventDefault(); newest(); return; }
    if (this.historyStep?.(undo ? 'undo' : 'redo')) event.preventDefault();
  }

  /** Installs the handler for the keys no offer takes (HistoryUndoService). */
  setHistoryStep(step: HistoryStep | null): void { this.historyStep = step; }

  /** Whether an Undo snackbar is on screen. */
  isShowing(): boolean { return this.showing !== null; }

  /** Whether an action was just taken that Ctrl/Cmd+Z takes back itself, not
   *  through the history: a snackbar on screen or an action counting down. */
  isOffering(): boolean { return this.offers.size > 0; }

  /** Makes `takeBack` what the next Ctrl/Cmd+Z runs, for an action that counts
   *  down before it is saved. The returned function withdraws it; call it once
   *  the action is saved or cancelled. */
  offer(takeBack: () => void): () => void {
    const run = () => {
      takeBack();
      // The countdown may be off screen (the darkroom has moved on), so say it is undone.
      if (!this.showing) this.snackBar.open(this.i18n.t(I18N.undo.restored), '', { duration: 2000 });
    };
    this.offers.add(run);
    return () => { this.offers.delete(run); };
  }

  private setShowing(ref: MatSnackBarRef<TextOnlySnackBar> | null): void {
    this.showing = ref;
    this.offers.delete(this.pressSnackbar);
    if (ref) this.offers.add(this.pressSnackbar);
  }

  register(cmd: UndoableCommand): void {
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
    this.setShowing(ref);

    let undone = false;
    ref.onAction().subscribe(() => {
      undone = true;
      // The bar stays on screen through its exit animation: a second Ctrl+Z must not undo again.
      if (this.showing === ref) this.setShowing(null);
      if (this.pendingCommit === cmd.commit) this.pendingCommit = null;
      this.track(cmd.undo())
        .then(() => this.snackBar.open(this.i18n.t(I18N.undo.restored), '', { duration: 2000 }))
        .catch((error: { status?: number } | undefined) => {
          const refusal = REVERT_ERROR_BY_STATUS[error?.status ?? 0];
          this.snackBar.open(this.i18n.t(refusal ? I18N.organization_history[refusal] : I18N.undo.restore_failed), '', { duration: 3000 });
        });
    });

    ref.afterDismissed().subscribe(() => {
      if (this.showing === ref) this.setShowing(null);
      if (!undone && cmd.commit && this.pendingCommit === cmd.commit) {
        this.pendingCommit = null;
        void this.track(cmd.commit()).catch(() => {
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
      await this.track(commit());
    } catch {
      if (!silent) this.reportCommitFailure();
    }
  }

  /** Commits any pending deferred command, then waits until every write already
   *  sent has settled, so the server's history holds them. Resolves false when
   *  one of them failed. A key press asked for it, so a commit that fails is
   *  reported. */
  async settle(): Promise<boolean> {
    void this.flushPending({ silent: false });
    let saved = true;
    while (this.inFlight.size) {
      const results = await Promise.allSettled([...this.inFlight]);
      if (results.some(result => result.status === 'rejected')) saved = false;
    }
    return saved;
  }

  /** Makes `settle()` wait for `work`, a write the history records. Returns
   *  `work` itself, so the caller handles its result and its failure as before. */
  track<T>(work: Promise<T>): Promise<T> {
    this.inFlight.add(work);
    const forget = () => { this.inFlight.delete(work); };
    work.then(forget, forget);
    return work;
  }

  /** Shows a failed commit without replacing an Undo bar still on screen.
   *
   * MatSnackBar keeps one bar at a time: opening the error over the Undo bar of
   * the command that preempted this one would dismiss it, which commits that
   * command early (deferred) or takes its Undo away (invert). So the error
   * waits until no Undo bar is showing.
   */
  private reportCommitFailure(): void {
    const live = this.showing;
    if (live) {
      live.afterDismissed().subscribe(() => this.reportCommitFailure());
      return;
    }
    this.snackBar.open(this.i18n.t(I18N.errors.action_failed), '', { duration: 3000 });
  }
}
