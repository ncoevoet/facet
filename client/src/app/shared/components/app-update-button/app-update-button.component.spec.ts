import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { AppUpdateService } from '../../../core/services/app-update.service';
import { I18nService } from '../../../core/services/i18n.service';
import { AppUpdateButtonComponent } from './app-update-button.component';

describe('AppUpdateButtonComponent', () => {
  it('is on screen exactly while an update waits, and reloads on a click', () => {
    const waiting = signal<unknown>(null);
    const reload = vi.fn();
    TestBed.configureTestingModule({
      providers: [
        { provide: AppUpdateService, useValue: { waiting, reload } },
        { provide: I18nService, useValue: { t: (k: string) => k, translations: signal({}), locale: signal('en') } },
      ],
    });
    const fixture = TestBed.createComponent(AppUpdateButtonComponent);
    const button = () => (fixture.nativeElement as HTMLElement).querySelector('button');
    fixture.detectChanges();
    expect(button()).toBeNull();
    waiting.set({ build: 'a' });
    fixture.detectChanges();
    button()!.click();
    expect(reload).toHaveBeenCalledTimes(1);
    waiting.set(null);
    fixture.detectChanges();
    expect(button()).toBeNull();
  });
});
