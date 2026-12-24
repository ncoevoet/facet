import { ChangeDetectionStrategy, Component, computed, DestroyRef, effect, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { i18nKeys } from '../../core/i18n/keys';
import { AlbumService } from '../../core/services/album.service';
import { AuthService } from '../../core/services/auth.service';
import { SearchListComponent } from '../../shared/components/search-list/search-list.component';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';

interface AlbumLine { id: number; label: string; icon: string }

/** The chosen album, or `create` for one that does not exist yet. */
export type AlbumPickerResult = number | 'create';

/** Asks which manual album to add photos to. A smart album gathers its photos itself, so none is listed. */
@Component({
  selector: 'app-album-picker-dialog',
  imports: [MatButtonModule, MatDialogModule, MatIconModule, SearchListComponent, TranslatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2 mat-dialog-title class="!text-lg">{{ I18N.albums.add_photos | translate }}</h2>
    <mat-dialog-content class="!pt-1">
      @if (failed()) {
        <p role="alert" class="m-0 mb-2 text-sm text-[var(--mat-sys-error)]">{{ I18N.albums.list_load_error | translate }}</p>
      }
      <app-search-list [items]="albums()" [label]="I18N.albums.search | translate"
        [emptyLabel]="emptyKey() | translate"
        (picked)="dialogRef.close($event.id)" />
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button mat-dialog-close class="max-sm:!min-h-11">{{ I18N.dialog.cancel | translate }}</button>
      <button mat-stroked-button data-create-album class="max-sm:!min-h-11" (click)="dialogRef.close('create')"><mat-icon aria-hidden="true">add</mat-icon>{{ I18N.albums.create | translate }}</button>
    </mat-dialog-actions>
  `,
})
export class AlbumPickerDialogComponent {
  protected readonly I18N = i18nKeys();
  protected readonly dialogRef = inject<MatDialogRef<AlbumPickerDialogComponent, AlbumPickerResult>>(MatDialogRef);
  protected readonly albums = signal<AlbumLine[]>([]);
  protected readonly loading = signal(true);
  protected readonly failed = signal(false);
  /** Why the list is empty; the error has a line of its own. */
  protected readonly emptyKey = computed(() => {
    if (this.failed()) return '';
    if (this.loading()) return this.I18N.ui.labels.loading;
    return this.albums().length ? this.I18N.albums.no_search_matches : this.I18N.albums.empty;
  });

  constructor() {
    const auth = inject(AuthService);
    const owner = auth.identity();
    // Another account signed in, in another tab: these are not its albums.
    effect(() => { if (auth.identity() !== owner) this.dialogRef.close(); });
    inject(AlbumService).listNonSmart(() => auth.identity() === owner).pipe(takeUntilDestroyed(inject(DestroyRef))).subscribe({
      next: albums => this.albums.set(albums.map(album => ({ id: album.id, label: album.name, icon: 'photo_library' }))),
      error: () => { this.loading.set(false); this.failed.set(true); },
      complete: () => this.loading.set(false),
    });
  }
}
