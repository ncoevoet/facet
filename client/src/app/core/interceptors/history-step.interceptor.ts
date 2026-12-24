import { HttpInterceptorFn } from '@angular/common/http';
import { DestroyRef, Injectable, inject } from '@angular/core';
import { BehaviorSubject, defer, finalize, first, switchMap, timeout } from 'rxjs';
import { UndoService } from '../services/undo.service';

/** The requests of Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z, for which the server picks the change. */
const HISTORY_STEP = /\/organization_history\/(undo|redo)$/;

/** A restore from the history: held back like any write, but no new change. */
const RESTORE = /\/organization_history\//;

/** Signing in and out waits for nothing. */
const AUTH = /\/api\/auth\//;

/** The reads the app sends as a POST. The views send some of them by themselves after each undo. */
const READ_POST = /\/(photos\/(by_paths|keeper_hints|key_subjects)|culling-group\/(faces|subjects)|culling\/plan|stacks\/suggestions|person\/\d+\/face_boxes|caption|preview)$/;

/** How long an undo or redo may take before its outcome counts as unknown. */
export const HISTORY_STEP_TIMEOUT_MS = 15_000;

/** Whether such a request is on its way and holds the writes back. */
@Injectable({ providedIn: 'root' })
class HistoryStepInFlight extends BehaviorSubject<boolean> {
  constructor() {
    super(false);
    // What a closing page still has to save would be lost if it waited.
    const release = () => this.next(false);
    window.addEventListener('pagehide', release);
    inject(DestroyRef).onDestroy(() => window.removeEventListener('pagehide', release));
  }
}

/** Holds every write back while an undo or a redo is on its way: one that reached
 *  the server first would be its newest change, and be undone right away. A write
 *  held back is newer than the presses still waiting, so it counts as a change. */
export const historyStepInterceptor: HttpInterceptorFn = (req, next) => {
  if (req.method === 'GET' || AUTH.test(req.url) || (req.method === 'POST' && READ_POST.test(req.url))) return next(req);
  const inFlight = inject(HistoryStepInFlight);
  const undo = inject(UndoService);
  return defer(() => {
    if (inFlight.value && !RESTORE.test(req.url)) undo.countChange();
    return inFlight.pipe(first(busy => !busy), switchMap(() => {
      if (!HISTORY_STEP.test(req.url)) return next(req);
      inFlight.next(true);
      return next(req).pipe(timeout(HISTORY_STEP_TIMEOUT_MS), finalize(() => inFlight.next(false)));
    }));
  });
};
