import { Injectable, linkedSignal, signal } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class PersonsFiltersService {
  readonly sort = signal('count');
  readonly sortDirection = signal<'asc' | 'desc'>('desc');
  readonly search = signal('');
  readonly showHidden = signal(false);
  /** Whether a user without edition rights gets the button for hidden people: from the first time they are shown,
   *  so that the button pressed to hide them again stays and keeps the focus. */
  readonly hiddenOffered = linkedSignal<boolean, boolean>({
    source: this.showHidden, computation: (shown, before) => shown || !!before?.value,
  });
  readonly createRequested = signal(0);
  /** Lives here rather than in ManagePersonsComponent so the app shell can swap its
   *  mobile bottom bar for the selection action bar (issue #73). */
  readonly selectedIds = signal<Set<number>>(new Set());
}
