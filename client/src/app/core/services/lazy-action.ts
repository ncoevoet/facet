import { DestroyRef, ErrorHandler, inject, Injector } from '@angular/core';
import { MatDialogRef } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { openHoldingKeys } from '../../shared/utils/held-keys';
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

/** Loads the code of a dialog, then opens it. What is typed meanwhile is for that dialog: see {@link openHoldingKeys}. */
export function injectLazyDialog() {
  const loadAction = injectLazyAction();

  return function openDialog<M extends object, T, R>(load: () => Promise<M>, open: (module: M) => MatDialogRef<T, R>,
    ...guard: [valid?: () => boolean, options?: Pick<StalenessOptions, 'sameAddress'>]): Promise<MatDialogRef<T, R> | undefined> {
    return openHoldingKeys(async () => {
      const module = await loadAction(load, ...guard);
      return module && (() => open(module));
    });
  };
}
