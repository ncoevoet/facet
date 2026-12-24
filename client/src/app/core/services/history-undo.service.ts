import { DestroyRef, Injectable, inject } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom, Observable, Subject } from 'rxjs';
import { I18N } from '../i18n/keys';
import { ApiService } from './api.service';
import { AuthService } from './auth.service';
import { I18nService } from './i18n.service';
import { type OrganizationEntry, type OrganizationHistory, type OrganizationRevert, REVERT_ERROR_BY_STATUS } from './organization-history';
import { PhotoStackService } from './photo-stack.service';
import { UndoService } from './undo.service';
import { GalleryStore } from '../../features/gallery/gallery.store';

export type HistoryDirection = 'undo' | 'redo';

/** The entry Ctrl/Cmd+Z reverts, from `GET /api/organization_history` (newest
 *  first): the newest one not yet reverted that is not itself an undo. A redo
 *  counts as an action, so undoing after a redo undoes it again. A superseded
 *  entry is passed over: the server always refuses it, so it would hold every
 *  later press. */
export function historyUndoTarget(entries: readonly OrganizationEntry[]): OrganizationEntry | null {
  return entries.find(entry => !entry.reverted && !entry.superseded && entry.origin !== 'undo') ?? null;
}

/** The entry Ctrl/Cmd+Shift+Z reverts: the newest undo not yet reverted, nor
 *  superseded. A revert records the state it replaced, so reverting an undo
 *  entry re-applies the change it undid. A new action ends the redo chain, as in
 *  any editor: an undo older than the newest action is never redone. */
export function historyRedoTarget(entries: readonly OrganizationEntry[]): OrganizationEntry | null {
  for (const entry of entries) {
    if (entry.origin === 'action') return null;
    if (entry.origin === 'undo' && !entry.reverted && !entry.superseded) return entry;
  }
  return null;
}

/**
 * The history half of Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z (#476). UndoService owns
 * the keys and their context guards, takes back what its snackbar or a countdown
 * still offers when nothing was changed since, and hands every other press here.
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
  /** The photo paths of each revert this service applied, for views that keep their own copy. */
  readonly reverted$: Observable<string[]> = this.revertedSubject.asObservable();
  private running: Promise<void> | null = null;
  /** Entries the server refused since the last revert that worked. Something the history
   *  does not record changed their photos, so the list never marks them as superseded. */
  private readonly refused = new Set<number>();
  private readonly destroyRef = inject(DestroyRef);
  private connected = false;

  /** Hands UndoService the keys it does not take itself. The app shell calls
   *  this once; views that only read `reverted$` inject the service without it. */
  connect(): void {
    if (this.connected) return;
    this.connected = true;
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

  /** Reverts the history's undo or redo target. While one revert is in flight,
   *  another call starts nothing and returns the one already running. */
  step(direction: HistoryDirection): Promise<void> {
    this.running ??= this.run(direction).finally(() => { this.running = null; });
    return this.running;
  }

  private async run(direction: HistoryDirection): Promise<void> {
    const owner = this.auth.identity();
    const current = () => this.auth.identity() === owner && this.auth.isEdition();
    if (!current()) return;
    let target: OrganizationEntry | null = null;
    try {
      // A write still on its way must reach the history before it is read. One that failed has
      // told the user so: there is nothing of it to undo, and an older change is not what was asked.
      if (!await this.undo.settle() || !current()) return;
      // Picking the entry needs none of its changes, and a batch lists up to 1000 of them.
      const history = await firstValueFrom(this.api.get<OrganizationHistory>('/organization_history', { max_changes: 1 }));
      if (!current()) return;
      const entries = history.entries.map(entry => this.refused.has(entry.id) ? { ...entry, superseded: true } : entry);
      target = direction === 'undo' ? historyUndoTarget(entries) : historyRedoTarget(entries);
      if (!target) {
        this.say(this.i18n.t(direction === 'undo' ? I18N.undo.history_nothing_to_undo : I18N.undo.history_nothing_to_redo));
        return;
      }
      const path = `/organization_history/${target.id}/revert`;
      // A stack revert goes through PhotoStackService so open stack views reload.
      const { paths } = await firstValueFrom(target.kind === 'stack' ? this.stacks.revert(target.id) : this.api.post<OrganizationRevert>(path, {}));
      if (!current()) return;
      // This revert may have removed what blocked those entries. No press can hang on one: a
      // second refusal puts it back, and the press after that goes on to an older entry.
      this.refused.clear();
      if (direction === 'undo') this.undo.passEntry(target.id);
      void this.store.refreshPaths(null);
      this.store.notifyOrganizationRestored();
      this.revertedSubject.next(paths);
      const params = { kind: this.i18n.t(I18N.organization_history[target.kind]), count: target.photos };
      const done = this.i18n.t(direction === 'undo' ? I18N.undo.history_undone : I18N.undo.history_redone, params);
      this.say(target.parts > 1
        ? `${done} · ${this.i18n.t(I18N.organization_history.part, { part: target.part, parts: target.parts, count: target.photos })}`
        : done);
    } catch (failure) {
      if (!current()) return;
      const refusal = REVERT_ERROR_BY_STATUS[(failure as { status?: number }).status ?? 0];
      if (refusal && target) {
        this.refused.add(target.id);
        if (direction === 'undo') this.undo.passEntry(target.id);
      }
      this.say(this.i18n.t(I18N.organization_history[refusal ?? 'error']));
    }
  }

  /** A notice must not replace an Undo snackbar the user opened meanwhile: that
   *  would commit its deferred action and take its Undo away. */
  private say(message: string): void {
    if (!this.undo.isShowing()) this.snackBar.open(message, '', { duration: 3000 });
  }
}
