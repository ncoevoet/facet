import { describe, expect, it } from 'vitest';
import { MAT_SNACK_BAR_DEFAULT_OPTIONS, MatSnackBarConfig } from '@angular/material/snack-bar';
import { appConfig } from './app.config';
import { historyStepInterceptor } from './core/interceptors/history-step.interceptor';
import { retryInterceptor } from './core/interceptors/retry.interceptor';
import { inFlightInterceptor } from './core/services/requests-in-flight.service';
import { SNACKBAR_LIFT_CLASS } from './shared/utils/mobile-bar';

describe('appConfig', () => {
  it('lifts every snackbar above the bottom bars by default, so no caller has to', () => {
    const provider = appConfig.providers.find(
      (p): p is { provide: unknown; useValue: MatSnackBarConfig } => typeof p === 'object' && p !== null && 'provide' in p && p.provide === MAT_SNACK_BAR_DEFAULT_OPTIONS,
    );
    expect(provider?.useValue.panelClass).toEqual([SNACKBAR_LIFT_CLASS]);
  });

  it('counts requests on their way outside the retries and the wait for an undo, so both stay counted', () => {
    const interceptors = (appConfig.providers as { ɵproviders?: unknown[] }[])
      .flatMap(p => p.ɵproviders ?? []).flat(Infinity)
      .map(p => (p as { useValue?: unknown }).useValue)
      .filter(value => value === inFlightInterceptor || value === historyStepInterceptor || value === retryInterceptor);
    expect(interceptors).toEqual([inFlightInterceptor, historyStepInterceptor, retryInterceptor]);
  });
});
