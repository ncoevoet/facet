import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { i18nKeys } from '../../../core/i18n/keys';
import { I18nService } from '../../../core/services/i18n.service';
import type { PageCommand } from '../../../core/services/page-commands.service';
import { TranslatePipe } from '../../pipes/translate.pipe';
import { isPaletteChord } from '../../utils/keyboard';
import { SearchListComponent, SearchListItem } from '../search-list/search-list.component';

/**
 * Finds an action or a page by its name. It closes with the chosen command instead of running it, so
 * that focus is back on the page first: a command acts on the focused card, or opens a dialog of its own.
 */
@Component({
  selector: 'app-command-palette-dialog',
  imports: [MatDialogModule, SearchListComponent, TranslatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(document:keydown)': 'onKeydown($event)' },
  template: `
    <mat-dialog-content class="!px-4 !py-4">
      <app-search-list [items]="lines" [label]="I18N.shortcuts.palette | translate"
        [emptyLabel]="I18N.shortcuts.palette_empty | translate" (picked)="dialogRef.close($event.command)" />
    </mat-dialog-content>
  `,
})
export class CommandPaletteDialogComponent {
  protected readonly I18N = i18nKeys();
  protected readonly dialogRef = inject<MatDialogRef<CommandPaletteDialogComponent, PageCommand>>(MatDialogRef);
  private readonly i18n = inject(I18nService);
  protected readonly lines = inject<PageCommand[]>(MAT_DIALOG_DATA).map((command): SearchListItem & { command: PageCommand } => ({
    label: this.i18n.t(command.labelKey), detail: command.detail, icon: command.icon ?? 'keyboard', keys: command.keys, command,
  }));

  /** Ctrl+K again, or held down, would leave the list for the search of the browser. */
  protected onKeydown(event: KeyboardEvent): void {
    if (isPaletteChord(event)) event.preventDefault();
  }
}
