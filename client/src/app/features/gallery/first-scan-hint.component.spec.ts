import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { I18N } from '../../core/i18n/keys';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { EditionDialogComponent } from '../../shared/components/edition-dialog/edition-dialog.component';
import { FirstScanHintComponent, FOCUS_AFTER_UNLOCK } from './first-scan-hint.component';

describe('FirstScanHintComponent', () => {
  interface Session { scanButton: boolean; locked: boolean }
  const LOCKED: Session = { scanButton: true, locked: true };

  afterEach(() => {
    Reflect.deleteProperty(navigator, 'clipboard');
    Reflect.deleteProperty(document, 'execCommand');
  });

  function render(session: Session): { element: HTMLElement; open: ReturnType<typeof vi.fn>; toast: ReturnType<typeof vi.fn> } {
    const open = vi.fn();
    const toast = vi.fn();
    TestBed.configureTestingModule({
      providers: [
        { provide: AuthService, useValue: {
          hasFeature: (key: string) => key === 'show_scan_button' && session.scanButton,
          canUnlockEdition: () => session.locked,
        } },
        { provide: I18nService, useValue: { locale: signal('en'), t: (key: string) => key, translations: signal({}) } },
        { provide: MatDialog, useValue: { open } },
        { provide: MatSnackBar, useValue: { open: toast } },
      ],
    });
    const fixture = TestBed.createComponent(FirstScanHintComponent);
    fixture.detectChanges();
    return { element: fixture.nativeElement as HTMLElement, open, toast };
  }

  it('gives the scan command of each install and links the installation guide', () => {
    const { element } = render(LOCKED);
    expect(Array.from(element.querySelectorAll('dd code'), row => row.textContent)).toEqual([
      'venv/bin/python facet.py /path/to/your/photos',
      'docker compose exec -u facet facet python facet.py /data/photos',
    ]);
    expect(element.querySelector('a')?.href).toBe('https://github.com/ncoevoet/facet/blob/master/docs/INSTALLATION.md');
  });

  it('opens the unlock window when only the edition password keeps the scan button away', () => {
    const { element, open } = render(LOCKED);
    const button = element.querySelector<HTMLButtonElement>('#gallery-unlock');
    expect(button?.textContent).toContain(I18N.gallery.first_scan.unlock);
    button?.click();
    expect(open).toHaveBeenCalledExactlyOnceWith(EditionDialogComponent, expect.objectContaining({ restoreFocus: FOCUS_AFTER_UNLOCK }));
    expect(element.querySelector(FOCUS_AFTER_UNLOCK)).toBe(button);
  });

  it.each<[string, Partial<Session>]>([
    ['the scan button is switched off', { scanButton: false }],
    ['there is nothing to unlock', { locked: false }],
  ])('offers no unlock when %s', (_label, change) => {
    expect(render({ ...LOCKED, ...change }).element.querySelector('#gallery-unlock')).toBeNull();
  });

  it('copies each command with a button named after its install', async () => {
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    const { element, toast } = render(LOCKED);
    const buttons = Array.from(element.querySelectorAll<HTMLButtonElement>('[data-testid="copy-command"]'));
    expect(buttons.map(button => button.getAttribute('aria-label'))).toEqual([
      `${I18N.ui.buttons.copy}: ${I18N.gallery.first_scan.native}`,
      `${I18N.ui.buttons.copy}: ${I18N.gallery.first_scan.docker}`,
    ]);
    buttons[1].click();
    await vi.waitFor(() => expect(toast).toHaveBeenCalledExactlyOnceWith(I18N.notifications.copied, '', { duration: 2000 }));
    expect(writeText).toHaveBeenCalledExactlyOnceWith('docker compose exec -u facet facet python facet.py /data/photos');
  });

  it('says so when the command cannot be copied', async () => {
    Object.defineProperty(navigator, 'clipboard', { value: { writeText: () => Promise.reject(new Error('denied')) }, configurable: true });
    Object.defineProperty(document, 'execCommand', { value: () => false, configurable: true });
    const { element, toast } = render(LOCKED);
    element.querySelector<HTMLButtonElement>('[data-testid="copy-command"]')?.click();
    await vi.waitFor(() => expect(toast).toHaveBeenCalledExactlyOnceWith(I18N.ui.copy_failed, '', { duration: 2000 }));
  });
});
