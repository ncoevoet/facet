import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { describe, expect, it, vi } from 'vitest';
import { I18N } from '../../core/i18n/keys';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { EditionDialogComponent } from '../../shared/components/edition-dialog/edition-dialog.component';
import { FirstScanHintComponent, FOCUS_AFTER_UNLOCK } from './first-scan-hint.component';

describe('FirstScanHintComponent', () => {
  interface Session { scanButton: boolean; multiUser: boolean; passwordSet: boolean; edition: boolean }
  const LOCKED: Session = { scanButton: true, multiUser: false, passwordSet: true, edition: false };

  function render(session: Session): { element: HTMLElement; open: ReturnType<typeof vi.fn> } {
    const open = vi.fn();
    TestBed.configureTestingModule({
      providers: [
        { provide: AuthService, useValue: {
          hasFeature: (key: string) => key === 'show_scan_button' && session.scanButton,
          isMultiUser: () => session.multiUser, editionPasswordRequired: () => session.passwordSet, isEdition: () => session.edition,
        } },
        { provide: I18nService, useValue: { locale: signal('en'), t: (key: string) => key, translations: signal({}) } },
        { provide: MatDialog, useValue: { open } },
      ],
    });
    const fixture = TestBed.createComponent(FirstScanHintComponent);
    fixture.detectChanges();
    return { element: fixture.nativeElement as HTMLElement, open };
  }

  it('gives the scan command of each install and links the installation guide', () => {
    const { element } = render(LOCKED);
    expect(Array.from(element.querySelectorAll('dd'), row => row.textContent)).toEqual([
      'venv/bin/python facet.py /path/to/your/photos',
      'docker compose exec -u facet facet python facet.py /data/photos',
    ]);
    expect(element.querySelector('a')?.href).toBe('https://github.com/ncoevoet/facet/blob/master/docs/INSTALLATION.md');
  });

  it('opens the unlock window when only the edition password keeps the scan button away', () => {
    const { element, open } = render(LOCKED);
    const button = element.querySelector('button');
    expect(button?.textContent).toContain(I18N.gallery.first_scan.unlock);
    button?.click();
    expect(open).toHaveBeenCalledExactlyOnceWith(EditionDialogComponent, expect.objectContaining({ restoreFocus: FOCUS_AFTER_UNLOCK }));
    expect(element.querySelector(FOCUS_AFTER_UNLOCK)).toBe(button);
  });

  it.each<[string, Partial<Session>]>([
    ['the scan button is switched off', { scanButton: false }],
    ['no edition password exists', { passwordSet: false }],
    ['editing is already unlocked', { edition: true }],
    ['the install has accounts', { multiUser: true }],
  ])('offers no unlock when %s', (_label, change) => {
    expect(render({ ...LOCKED, ...change }).element.querySelector('button')).toBeNull();
  });
});
