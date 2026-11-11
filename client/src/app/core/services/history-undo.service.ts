import { DestroyRef, Injectable, inject } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom, Observable, Subject } from 'rxjs';
import type { components } from '../api/schema';
import { I18N } from '../i18n/keys';
import { ApiService } from './api.service';
import { AuthService } from './auth.service';
import { I18nService } from './i18n.service';
import { PhotoStackService } from './photo-stack.service';
import { UndoService } from './undo.service';
import { GalleryStore } from '../../features/gallery/gallery.store';

type Entry = components['schemas']['OrganizationEntry'];
type History = components['schemas']['OrganizationHistory'];
type Revert = components['schemas']['OrganizationRevert'];
export type HistoryDirection = 'undo' | 'redo';

/** The entry Ctrl/Cmd+Z reverts, from `GET /api/organization_history` (newest
 *  first): the newest one not yet reverted that is not itself an undo. A redo
 *  counts as an action, so undoing after a redo undoes it again. */
export function historyUndoTarget(entries: readonly Entry[]): Entry | null {
  return entries.find(entry => !entry.reverted && entry.origin !== 'undo') ?? null;
}

/** The entry Ctrl/Cmd+Shift+Z reverts: the newest undo not yet reverted. A
 *  revert records the state it replaced, so reverting an undo entry re-applies
 *  the change it undid. A new action ends the redo chain, as in any editor:
 *  an undo older than the newest action is never redone. */
export function historyRedoTarget(entries: readonly Entry[]): Entry | null {
  for (const entry of entries) {
    if (entry.origin === 'action') return null;
    if (entry.origin === 'undo' && !entry.reverted) return entry;
  }
  return null;
}

/**
 * The history half of Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z (#476). UndoService owns
 * the keys and their context guards, presses the snackbar's Undo while one is
 * showing, and hands every other press here. Reverting needs editing rights, so
 * in read-only mode the keys are left alone.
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
  private readonly destroyRef = inject(DestroyRef);
  private connected = false;

  /** Hands UndoService the keys its snackbar does not take. The app shell calls
   *  this once; views that only read `reverted$` inject the service without it. */
  connect(): void {
    if (this.connected) return;
    this.connected = true;
    this.undo.setHistoryStep(direction => this.onKey(direction));
    this.destroyRef.onDestroy(() => this.undo.setHistoryStep(null));
  }

  private onKey(direction: HistoryDirection): boolean {
    if (!this.auth.isEdition()) return false;
    // An Undo snackbar means an action was just taken, which ends the redo chain.
    // Doing nothing here also leaves its deferred commit and its Undo alone.
    if (direction === 'redo' && this.undo.isShowing()) return false;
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
    try {
      // A deferred commit, or an Undo reversal still on the wire, must reach the history before it is read.
      await this.undo.settle();
      if (!current()) return;
      const { entries } = await firstValueFrom(this.api.get<History>('/organization_history'));
      if (!current()) return;
      const target = direction === 'undo' ? historyUndoTarget(entries) : historyRedoTarget(entries);
      if (!target) {
        this.say(this.i18n.t(direction === 'undo' ? I18N.undo.history_nothing_to_undo : I18N.undo.history_nothing_to_redo));
        return;
      }
      const path = `/organization_history/${target.id}/revert`;
      // A stack revert goes through PhotoStackService so open stack views reload.
      await firstValueFrom(target.kind === 'stack' ? this.stacks.revert(target.id) : this.api.post<Revert>(path, {}));
      if (!current()) return;
      void this.store.refreshPaths(null);
      this.store.notifyOrganizationRestored();
      this.revertedSubject.next(target.changes.map(change => change.path));
      const params = { kind: this.i18n.t(I18N.organization_history[target.kind]), count: target.changes.length };
      const done = this.i18n.t(direction === 'undo' ? I18N.undo.history_undone : I18N.undo.history_redone, params);
      this.say(target.parts > 1
        ? `${done} · ${this.i18n.t(I18N.organization_history.part, { part: target.part, parts: target.parts, count: target.changes.length })}`
        : done);
    } catch (failure) {
      if (!current()) return;
      const status = (failure as { status?: number }).status;
      this.say(this.i18n.t(status === 409 ? I18N.organization_history.conflict
        : status === 404 ? I18N.organization_history.unavailable : I18N.organization_history.error));
    }
  }

  /** A notice must not replace an Undo snackbar the user opened meanwhile: that
   *  would commit its deferred action and take its Undo away. */
  private say(message: string): void {
    if (!this.undo.isShowing()) this.snackBar.open(message, '', { duration: 3000 });
  }
}
