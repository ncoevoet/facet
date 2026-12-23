import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import { i18nKeys } from '../../core/i18n/keys';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { openEditionDialog } from '../../shared/components/edition-dialog/edition-dialog.component';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';
import { copyText } from '../../shared/utils/clipboard';

/** Where focus goes when the unlock window closes: the scan button that replaced the hint, else the unlock button. */
export const FOCUS_AFTER_UNLOCK = '#gallery-scan, #gallery-unlock';

/** An empty library this page cannot scan itself: the commands that score the first photos. */
@Component({
  selector: 'app-first-scan-hint',
  imports: [MatButtonModule, MatIconModule, TranslatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'flex w-full max-w-xl flex-col items-center gap-4' },
  template: `
    <p class="text-center text-sm text-[var(--mat-sys-on-surface-variant)]">{{ I18N.gallery.first_scan.hint | translate }}</p>
    <dl class="m-0 flex w-full flex-col gap-3 text-sm">
      @for (command of commands; track command.text) {
        <div class="flex flex-col gap-1">
          <dt class="text-[var(--mat-sys-on-surface-variant)]">{{ command.label | translate }}</dt>
          <dd class="m-0 flex items-center gap-1 rounded bg-[var(--mat-sys-surface-container-high)] pl-3">
            <code class="min-w-0 flex-1 select-all overflow-x-auto whitespace-nowrap py-2 font-mono" tabindex="0">{{ command.text }}</code>
            <button mat-icon-button type="button" class="shrink-0" data-testid="copy-command"
                    [attr.aria-label]="(I18N.ui.buttons.copy | translate) + ': ' + (command.label | translate)" (click)="copy(command.text)">
              <mat-icon>content_copy</mat-icon>
            </button>
          </dd>
        </div>
      }
    </dl>
    <div class="flex flex-wrap items-center justify-center gap-2">
      @if (canUnlock()) {
        <button mat-flat-button type="button" id="gallery-unlock" (click)="unlock()">
          <mat-icon>lock_open</mat-icon>
          {{ I18N.gallery.first_scan.unlock | translate }}
        </button>
      }
      <a mat-button target="_blank" rel="noopener" href="https://github.com/ncoevoet/facet/blob/master/docs/INSTALLATION.md">
        {{ I18N.gallery.first_scan.guide | translate }}
      </a>
    </div>
  `,
})
export class FirstScanHintComponent {
  protected readonly I18N = i18nKeys();
  private readonly auth = inject(AuthService);
  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);
  private readonly i18n = inject(I18nService);

  protected readonly commands = [
    { label: this.I18N.gallery.first_scan.native, text: 'venv/bin/python facet.py /path/to/your/photos' },
    { label: this.I18N.gallery.first_scan.docker, text: 'docker compose exec -u facet facet python facet.py /data/photos' },
  ];

  /** The scan button is switched on and only the edition password stands in the way. */
  protected readonly canUnlock = computed(() => this.auth.hasFeature('show_scan_button') && this.auth.canUnlockEdition());

  protected async copy(command: string): Promise<void> {
    const copied = await copyText(command);
    this.snackBar.open(this.i18n.t(copied ? this.I18N.notifications.copied : this.I18N.ui.copy_failed), '', { duration: 2000 });
  }

  protected unlock(): void {
    openEditionDialog(this.dialog, FOCUS_AFTER_UNLOCK);
  }
}
