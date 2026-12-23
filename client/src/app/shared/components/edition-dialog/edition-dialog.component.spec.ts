import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatDialog, MatDialogRef } from '@angular/material/dialog';
import { Mock, beforeEach, describe, expect, it, vi } from 'vitest';
import { I18N } from '../../../core/i18n/keys';
import { AuthService } from '../../../core/services/auth.service';
import { I18nService } from '../../../core/services/i18n.service';
import { EditionDialogComponent, openEditionDialog } from './edition-dialog.component';

describe('EditionDialogComponent', () => {
  let fixture: ComponentFixture<EditionDialogComponent>;
  let editionLogin: Mock;
  let close: Mock;

  beforeEach(() => {
    editionLogin = vi.fn(() => Promise.resolve('ok'));
    close = vi.fn();
    TestBed.configureTestingModule({
      providers: [
        { provide: AuthService, useValue: { editionLogin } },
        { provide: I18nService, useValue: { locale: signal('en'), t: (key: string) => key, translations: signal({}) } },
        { provide: MatDialogRef, useValue: { close } },
      ],
    });
    fixture = TestBed.createComponent(EditionDialogComponent);
    fixture.detectChanges();
  });

  async function submit(password: string): Promise<void> {
    const input = fixture.nativeElement.querySelector('input') as HTMLInputElement;
    input.value = password;
    input.dispatchEvent(new Event('input'));
    input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter' }));
    await fixture.whenStable();
    fixture.detectChanges();
  }

  it('closes with true once the password is accepted', async () => {
    await submit('secret');
    expect(editionLogin).toHaveBeenCalledWith('secret');
    expect(close).toHaveBeenCalledExactlyOnceWith(true);
  });

  it.each([
    ['invalid', I18N.edition.invalid_password],
    ['unavailable', I18N.auth.config_unreadable],
    ['rate_limited', I18N.errors.rate_limited],
    ['storage', I18N.auth.storage_blocked],
  ])('stays open and names the reason when the login answers %s', async (outcome, message) => {
    editionLogin.mockResolvedValue(outcome);
    await submit('wrong');
    expect(close).not.toHaveBeenCalled();
    expect(fixture.nativeElement.textContent).toContain(message);
  });

  it('opens through the shared helper', () => {
    const open = vi.fn();
    openEditionDialog({ open } as unknown as MatDialog);
    expect(open).toHaveBeenCalledExactlyOnceWith(EditionDialogComponent, { width: '95vw', maxWidth: '360px', restoreFocus: true });
  });
});
