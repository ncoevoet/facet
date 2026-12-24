import { HttpInterceptorFn } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { BehaviorSubject, defer, finalize, first, switchMap } from 'rxjs';

/** The requests of Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z, for which the server picks the change. */
const HISTORY_STEP = /\/organization_history\/(undo|redo)$/;

/** Whether such a request is on its way. */
@Injectable({ providedIn: 'root' })
class HistoryStepInFlight extends BehaviorSubject<boolean> {
  constructor() { super(false); }
}

/** Holds every write back while an undo or a redo is on its way: one that reached
 *  the server first would be its newest change, and be undone right away. */
export const historyStepInterceptor: HttpInterceptorFn = (req, next) => {
  if (req.method === 'GET') return next(req);
  const inFlight = inject(HistoryStepInFlight);
  return defer(() => inFlight.pipe(first(busy => !busy), switchMap(() => {
    if (!HISTORY_STEP.test(req.url)) return next(req);
    inFlight.next(true);
    return next(req).pipe(finalize(() => inFlight.next(false)));
  })));
};
