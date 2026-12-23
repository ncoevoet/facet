import { ContextHelpComponent } from '../../shared/components/context-help/context-help.component';
import { Component, DestroyRef, ElementRef, Injector, afterNextRender, inject, signal, viewChild, ChangeDetectionStrategy } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { firstValueFrom, Observable } from 'rxjs';
import { UserActivityJournal, activityName } from '../../core/agent/user-activity-journal.service';
import { AlbumService } from '../../core/services/album.service';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';
import { i18nKeys } from '../../core/i18n/keys';
import { AuthService } from '../../core/services/auth.service';
import { Router } from '@angular/router';
import { AlbumDialogContext } from './album-dialog-context';

/** The longest album name the create endpoints accept. */
export const ALBUM_NAME_MAX_LENGTH = 200;

/** For a caller that creates the album itself, from a suggested name. */
export interface CreateAlbumDialogData {
  name: string;
  create: (name: string, description: string) => Observable<{ id: number; name: string }>;
}

@Component({
  selector: 'app-create-album-dialog',
  standalone: true,
  imports: [
    FormsModule, MatDialogModule, MatFormFieldModule, MatInputModule,
    MatButtonModule, MatTooltipModule, TranslatePipe, ContextHelpComponent,
  ],
  changeDetection: ChangeDetectionStrategy.Eager,
  template: `
    <h2 mat-dialog-title class="truncate" [matTooltip]="I18N.albums.create | translate">{{ I18N.albums.create | translate }}</h2>
    <mat-dialog-content>
      <mat-form-field class="w-full">
        <mat-label>{{ I18N.albums.name | translate }}</mat-label>
        <input matInput [(ngModel)]="name" [maxlength]="nameMaxLength" (keydown.enter)="save()" />
      </mat-form-field>
      <mat-form-field class="w-full">
        <mat-label>{{ I18N.albums.description_label | translate }}</mat-label>
        <textarea matInput [(ngModel)]="description" maxlength="500" rows="2"></textarea>
      </mat-form-field>
      <app-context-help [label]="I18N.albums.creation.help" [keys]="helpKeys" />
      @if (saveFailed()) {
        <p #saveError role="alert" tabindex="-1" class="rounded-md bg-[var(--mat-sys-error-container)] p-3 text-[var(--mat-sys-on-error-container)]">{{ I18N.albums.save_error | translate }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button mat-dialog-close class="max-sm:!min-h-11">{{ I18N.ui.buttons.cancel | translate }}</button>
      <button mat-flat-button class="max-sm:!min-h-11" [disabled]="!name.trim() || saving()" (click)="save()">
        {{ saving() ? (I18N.ui.buttons.saving | translate) : (I18N.albums.create | translate) }}
      </button>
    </mat-dialog-actions>
  `,
})
export class CreateAlbumDialogComponent {
  protected readonly I18N = i18nKeys();
  protected readonly nameMaxLength = ALBUM_NAME_MAX_LENGTH;
  protected readonly helpKeys = [this.I18N.albums.creation.manual];
  private albumService = inject(AlbumService);
  private readonly data = inject<CreateAlbumDialogData | null>(MAT_DIALOG_DATA, { optional: true });
  private journal = inject(UserActivityJournal);
  private dialogRef = inject(MatDialogRef<CreateAlbumDialogComponent>);
  private readonly injector = inject(Injector);
  private readonly errorElement = viewChild<ElementRef<HTMLElement>>('saveError');
  private readonly guard = new AlbumDialogContext(inject(AuthService), inject(Router), inject(DestroyRef));

  name = this.data?.name ?? '';
  description = '';
  readonly saving = signal(false);
  readonly saveFailed = signal(false);

  async save(): Promise<void> {
    if (!this.name.trim() || this.saving() || !this.guard.canStart()) return;
    this.saving.set(true);
    this.saveFailed.set(false);
    try {
      const name = this.name.trim();
      const description = this.description.trim();
      const album = await firstValueFrom(
        this.data ? this.data.create(name, description) : this.albumService.create(name, description),
      );
      if (!await this.guard.settled()) return;
      this.journal.record('album', [], { album_id: album.id, action: 'create', name: activityName(album.name) });
      this.dialogRef.close(album);
    } catch {
      if (await this.guard.settled()) {
        this.saving.set(false);
        this.saveFailed.set(true);
        afterNextRender(() => this.errorElement()?.nativeElement.focus(), { injector: this.injector });
      }
    }
  }
}
