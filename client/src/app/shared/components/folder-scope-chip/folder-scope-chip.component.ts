import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { i18nKeys } from '../../../core/i18n/keys';
import { OpenFolderService } from '../../../core/services/open-folder.service';
import { folderDisplayName } from '../../../features/folders/folders.util';
import { TranslatePipe } from '../../pipes/translate.pipe';

/** Names the folder a page is limited to, with a button that shows the whole library again. */
@Component({
  selector: 'app-folder-scope-chip',
  imports: [MatIconModule, MatTooltipModule, TranslatePipe],
  host: { class: 'contents' },
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (openFolder.folder(); as folder) {
      <div data-folder-scope-chip role="status" class="inline-flex min-w-24 items-center gap-1 pl-2.5 pr-1 py-0.5 rounded-full bg-[var(--mat-sys-secondary-container)] text-[var(--mat-sys-on-secondary-container)] text-xs font-medium">
        <mat-icon aria-hidden="true" class="shrink-0 !text-sm !w-3.5 !h-3.5 !leading-[14px]">folder</mat-icon>
        <span class="sr-only">{{ I18N.folders.scope_label | translate }}</span>
        <span class="mx-0.5 min-w-0 max-w-48 truncate" [title]="folder">{{ name() }}</span>
        <button type="button"
          class="inline-flex shrink-0 items-center justify-center min-w-8 min-h-8 max-sm:min-w-11 max-sm:min-h-11 rounded-full hover:bg-black/20 transition-colors"
          [matTooltip]="I18N.folders.scope_clear | translate" [attr.aria-label]="I18N.folders.scope_clear | translate"
          (click)="openFolder.clear()">
          <mat-icon class="!text-sm !w-3.5 !h-3.5 !leading-[14px]">close</mat-icon>
        </button>
      </div>
    }
  `,
})
export class FolderScopeChipComponent {
  protected readonly I18N = i18nKeys();
  protected readonly openFolder = inject(OpenFolderService);
  protected readonly name = computed(() => folderDisplayName(this.openFolder.folder()));
}
