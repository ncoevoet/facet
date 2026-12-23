import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { i18nKeys } from '../../../core/i18n/keys';
import { AppUpdateService } from '../../../core/services/app-update.service';
import { TranslatePipe } from '../../pipes/translate.pipe';

/** Reloads onto a new app build. On screen for as long as one waits. */
@Component({
  selector: 'app-update-button',
  imports: [MatButtonModule, MatIconModule, MatTooltipModule, TranslatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'contents' },
  template: `
    @if (update.waiting()) {
      <button mat-icon-button class="shrink-0 !text-[var(--mat-sys-primary)]" (click)="update.reload()"
              [matTooltip]="I18N.pwa.update_available | translate"
              [attr.aria-label]="(I18N.pwa.update_available | translate) + '. ' + (I18N.pwa.reload | translate)">
        <mat-icon>update</mat-icon>
      </button>
    }
  `,
})
export class AppUpdateButtonComponent {
  protected readonly I18N = i18nKeys();
  protected readonly update = inject(AppUpdateService);
}
