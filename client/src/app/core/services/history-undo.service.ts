import { DestroyRef, Injectable, inject } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom, from, Observable, of, Subject, timeout, TimeoutError } from 'rxjs';
import { I18N } from '../i18n/keys';
import { HISTORY_STEP_TIMEOUT_MS } from '../interceptors/history-step.interceptor';
import { ApiService } from './api.service';
import { AuthService } from './auth.service';
import { I18nService } from './i18n.service';
import { type OrganizationStep, revertRefusal } from './organization-history';
import { PhotoStackService } from './photo-stack.service';
import { UndoService } from './undo.service';
import { GalleryStore } from '../../features/gallery/gallery.store';

export type HistoryDirection = 'undo' | 'redo';

/** Opens the organization history dialog; `tooOld` says there why the keys left the newest change alone. */
export type OpenHistory = (tooOld?: boolean) => void;

/** The 412 of the undo and redo routes: the change is older, or of an older version, than the keys take. */
const TOO_OLD = 412;

/** A key press waiting for its turn, with UndoService's count of changes when it was made. */
interface Press { direction: HistoryDirection; owner: string; changes: number }

/** The result of `writes`, or null when they are not all answered in time. */
const inTime = (writes: Promise<boolean>): Promise<boolean | null> =>
  firstValueFrom(from(writes).pipe(timeout({ first: HISTORY_STEP_TIMEOUT_MS, with: () => of(null) })));

/**
 * The history half of Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z (#476). UndoService owns
 * the keys and their context guards, takes back what its snackbar or a countdown
 * still offers when nothing was changed since, and hands every other press here.
 * The server picks the change: the newest one, or none. One it cannot restore is
 * never skipped for an older one, which would change photos nobody asked about.
 * Reverting needs editing rights, so in read-only mode the keys are left alone.
 */
@Injectable({ providedIn: 'root' })
export class HistoryUndoService {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  private readonly undo = inject(UndoService);
  private readonly store = inject(GalleryStore);
  private readonly stacks = inject(PhotoStackService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly i18n = inject(I18nService);
  private readonly revertedSubject = new Subject<string[]>();
  /** The photo paths of each restore from the history, for views that keep their own copy. */
  readonly reverted$: Observable<string[]> = this.revertedSubject.asObservable();
  private readonly presses: Press[] = [];
  private running: Promise<void> | null = null;
  private readonly destroyRef = inject(DestroyRef);
  private openHistory: OpenHistory | null = null;

  /** Hands UndoService the keys it does not take itself. The app shell calls
   *  this once; views that only read `reverted$` inject the service without it. */
  connect(openHistory: OpenHistory): void {
    if (this.openHistory) return;
    this.openHistory = openHistory;
    this.undo.setHistoryStep(direction => this.onKey(direction));
    this.destroyRef.onDestroy(() => this.undo.setHistoryStep(null));
  }

  private onKey(direction: HistoryDirection): boolean {
    if (!this.auth.isEdition()) return false;
    // An Undo still offered means an action was just taken, which ends the redo chain.
    // Doing nothing here also leaves its deferred commit and its Undo alone.
    if (direction === 'redo' && this.undo.isOffering()) return false;
    void this.step(direction);
    return true;
  }

  /** Runs one press after those already waiting, and resolves once none is left.
   *  A press that restores nothing drops the ones after it, and a change made
   *  after a press drops that press, which was not about it. */
  step(direction: HistoryDirection): Promise<void> {
    this.presses.push({ direction, owner: this.auth.identity(), changes: this.undo.changeCount() });
    this.running ??= this.drain();
    return this.running;
  }

  private async drain(): Promise<void> {
    try {
      for (let press = this.presses.shift(); press; press = this.presses.shift()) {
        if (!await this.run(press)) this.presses.length = 0;
      }
    } finally { this.running = null; }
  }

  /** Whether the next press may run: this one did what it asked for, or a newer change dropped it. */
  private async run({ direction, owner, changes }: Press): Promise<boolean> {
    const current = () => this.auth.identity() === owner && this.auth.isEdition();
    const outdated = () => this.undo.changeCount() !== changes;
    if (!current()) return false;
    if (outdated()) return true;
    // The press before this one may have left an offer as the newest change.
    if (direction === 'undo' ? this.undo.takeBackNewest() : this.undo.isOffering()) return direction === 'undo';
    try {
      // A write still on its way must reach the history first. One that failed has told the
      // user so: there is nothing of it to undo, and an older change is not what was asked.
      const settled = await inTime(this.undo.settle());
      if (!current()) return false;
      if (settled === null) this.say(this.i18n.t(I18N.organization_history.error));
      if (!settled) return false;
      if (outdated()) return true;
      const step = await firstValueFrom(this.api.post<OrganizationStep>(`/organization_history/${direction}`, {}));
      if (!current()) return false;
      if (step.kind === 'stack') this.stacks.changed();
      if (direction === 'undo') this.undo.passEntry(step.id);
      // A change made meanwhile was held back until now: a view read again before it is saved would show the old value.
      // One that is not answered in time must not keep the outcome of this undo from the user.
      const saved = this.undo.saved();
      const answered = await inTime(saved) !== null;
      if (!current()) return false;
      this.refreshViews(step.paths);
      // The views just read the values from before that change, so they read again once it is answered.
      if (!answered) void saved.then(() => { if (current() && !this.destroyRef.destroyed) this.refreshViews(step.paths); });
      this.say(this.restoredText(direction, step), step.unavailable || step.stays_reviewed ? 7000 : 3000);
      return true;
    } catch (failure) {
      if (current()) this.explain(direction, failure, current);
      return false;
    }
  }

  private refreshViews(paths: string[]): void {
    void this.store.refreshPaths(null);
    this.announce(paths);
  }

  /** Tells the open views which photos a restore from the history changed. */
  announce(paths: string[]): void {
    this.store.notifyOrganizationRestored();
    this.revertedSubject.next(paths);
  }

  private restoredText(direction: HistoryDirection, step: OrganizationStep): string {
    const count = (value: number) => new Intl.NumberFormat(this.i18n.locale()).format(value);
    const params = { kind: this.i18n.t(I18N.organization_history[step.kind]), count: count(step.changed) };
    const parts = [this.i18n.t(direction === 'undo' ? I18N.undo.history_undone : I18N.undo.history_redone, params)];
    if (step.unavailable) parts.push(this.i18n.t(I18N.organization_history.unavailable_photos, { count: count(step.unavailable) }));
    if (step.stays_reviewed) parts.push(this.i18n.t(I18N.organization_history.stays_reviewed));
    if (step.remaining) parts.push(this.i18n.t(I18N.undo.history_more, { count: count(step.remaining) }));
    return parts.join(' · ');
  }

  private explain(direction: HistoryDirection, failure: unknown, current: () => boolean): void {
    if ((failure as { status?: number }).status === TOO_OLD) {
      this.openHistory?.(true);
      return;
    }
    const refusal = revertRefusal(failure);
    if (refusal === 'unavailable') {
      this.say(this.i18n.t(direction === 'undo' ? I18N.undo.history_nothing_to_undo : I18N.undo.history_nothing_to_redo));
    } else if (refusal) {
      this.offerHistory(I18N.organization_history[refusal], current);
    } else if (failure instanceof TimeoutError) {
      this.offerHistory(direction === 'undo' ? I18N.undo.history_undo_unknown : I18N.undo.history_redo_unknown, current);
    } else this.say(this.i18n.t(I18N.organization_history.error));
  }

  /** Says why the key did not do what was asked, with a way to the list. Worth
   *  waiting for the Undo bar on screen to close. */
  private offerHistory(key: string, current: () => boolean): void {
    this.undo.whenNotShowing(() => {
      if (!current()) return;
      this.snackBar.open(this.i18n.t(key), this.i18n.t(I18N.undo.history_show), { duration: 7000 })
        .onAction().subscribe(() => this.openHistory?.());
    });
  }

  /** A notice must not replace an Undo snackbar the user opened meanwhile: that
   *  would commit its deferred action and take its Undo away. */
  private say(message: string, duration = 3000): void {
    if (!this.undo.isShowing()) this.snackBar.open(message, '', { duration });
  }
}
