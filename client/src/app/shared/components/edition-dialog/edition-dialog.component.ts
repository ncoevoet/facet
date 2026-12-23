import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { I18N, i18nKeys } from '../../../core/i18n/keys';
import { AuthService } from '../../../core/services/auth.service';
import { TranslatePipe } from '../../pipes/translate.pipe';

/** Inline dialog for edition password prompt. */
@Component({
  selector: 'app-edition-dialog',
  imports: [FormsModule, MatFormFieldModule, MatInputModule, MatButtonModule, MatIconModule, MatDialogModule, TranslatePipe],
  changeDetection: ChangeDetectionStrategy.Eager,
  template: `
    <h2 mat-dialog-title class="flex items-center gap-2 truncate">
      <mat-icon>lock_open</mat-icon>
      {{ I18N.edition.unlock_title | translate }}
    </h2>
    <mat-dialog-content>
      <p class="text-sm text-[var(--mat-sys-on-surface-variant)] mb-3">{{ I18N.edition.unlock_description | translate }}</p>
      <mat-form-field class="w-full">
        <mat-label>{{ I18N.edition.password_placeholder | translate }}</mat-label>
        <input matInput type="password" [(ngModel)]="password" (keyup.enter)="submit()" />
      </mat-form-field>
      @if (error()) {
        <p class="text-red-400 text-sm">{{ error()! | translate }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button mat-dialog-close>{{ I18N.dialog.cancel | translate }}</button>
      <button mat-flat-button [disabled]="!password" (click)="submit()">{{ I18N.edition.unlock_button | translate }}</button>
    </mat-dialog-actions>
  `,
})
export class EditionDialogComponent {
  protected readonly I18N = i18nKeys();
  private dialogRef = inject(MatDialogRef<EditionDialogComponent>);
  private auth = inject(AuthService);
  protected password = '';
  /** The translation key to show, or null while there is nothing to report.
   *  A key rather than a boolean because the failures differ: a wrong
   *  password, a server that could not read its own config and is refusing
   *  to authenticate anyone, and a rate limit rejected before any password
   *  check ran. */
  protected readonly error = signal<string | null>(null);

  async submit(): Promise<void> {
    this.error.set(null);
    const outcome = await this.auth.editionLogin(this.password);
    if (outcome === 'ok') {
      this.dialogRef.close(true);
      return;
    }
    this.error.set(
      outcome === 'unavailable' ? I18N.auth.config_unreadable
        : outcome === 'rate_limited' ? I18N.errors.rate_limited
          : outcome === 'storage' ? I18N.auth.storage_blocked
            : I18N.edition.invalid_password,
    );
  }
}

/** The same password prompt from every place that offers to unlock editing; closes with `true` once unlocked.
 *  `restoreFocus` is a selector for a caller whose own button goes away with the lock. */
export function openEditionDialog(dialog: MatDialog, restoreFocus: string | boolean = true): MatDialogRef<EditionDialogComponent, boolean> {
  return dialog.open<EditionDialogComponent, unknown, boolean>(EditionDialogComponent, { width: '95vw', maxWidth: '360px', restoreFocus });
}
