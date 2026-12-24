import { DestroyRef, ErrorHandler, inject, Injector } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { I18N } from '../i18n/keys';
import { I18nService } from './i18n.service';
import { StalenessGuardFactory, StalenessOptions } from './staleness-guard.service';

/** Only guard the chunk load. Dialog and mutation failures belong to their callers.
 * A caller can additionally invalidate a load when its specific target changes. */
export function injectLazyAction() {
  const owner = inject(DestroyRef);
  const injector = inject(Injector);
  const errors = inject(ErrorHandler);

  return async function loadAction<T>(load: () => Promise<T>, valid?: () => boolean, options: Pick<StalenessOptions, 'sameAddress'> = {}): Promise<T | undefined> {
    if (owner.destroyed) return;
    const guard = injector.get(StalenessGuardFactory).create(owner, { ...options, requireEdition: false, valid });
    let module: T;
    try {
      module = await load();
    } catch (error) {
      errors.handleError(error);
      if (guard.current()) {
        const message = injector.get(I18nService).t(I18N.errors.action_load_failed);
        injector.get(MatSnackBar).open(message, '', { duration: 7000 });
      }
      return;
    } finally {
      guard.dispose();
    }
    return guard.current() ? module : undefined;
  };
}
