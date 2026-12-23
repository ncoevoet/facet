import { HttpInterceptorFn } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { defer, finalize } from 'rxjs';

/** Counts the work a page reload would cut off: a file on its way to the user, or a change on its way to the server. */
@Injectable({ providedIn: 'root' })
export class RequestsInFlight {
  private count = 0;

  /** Count one piece of work; the returned function ends it, once. */
  begin(): () => void {
    let open = true;
    this.count++;
    return () => {
      if (open) this.count--;
      open = false;
    };
  }

  any(): boolean {
    return this.count > 0;
  }
}

/** Counts every request that sends something or fetches a file. Plain reads are left out: the page asks again. */
export const inFlightInterceptor: HttpInterceptorFn = (req, next) => {
  if (req.method === 'GET' && req.responseType !== 'blob') return next(req);
  const inFlight = inject(RequestsInFlight);
  // The retry interceptor comes after this one, so one count spans every attempt and the pauses between them.
  return defer(() => next(req).pipe(finalize(inFlight.begin())));
};
