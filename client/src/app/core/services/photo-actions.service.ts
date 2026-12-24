import { injectLazyDialog } from './lazy-action';
import { DestroyRef, Injectable, inject } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom } from 'rxjs';
import { Photo } from '../../shared/models/photo.model';
import { GalleryStore } from '../../features/gallery/gallery.store';
import { ExportService } from './export.service';
import { I18nService } from './i18n.service';
import { ApiService } from './api.service';
import { unrestorableDate } from '../utils/http-error.util';
import { closeHoldingKeys } from '../../shared/utils/held-keys';
import { I18N } from '../i18n/keys';
import { AuthService } from './auth.service';
import { StalenessGuardFactory } from './staleness-guard.service';
import { clearThumbnailCaches } from './thumbnail-cache';

/** `POST /api/photo/delete` response — per-path, see `api.routers.export.api_photo_delete`. */
export interface PhotoDeleteResponse {
  dry_run: boolean;
  would_trash?: string[] | null;
  deleted: string[];
  not_found: string[];
  not_visible: string[];
  refused_bracket_lead: string[];
  sequence_siblings: string[];
  skipped: string[];
  /** Rows removed because their file was already gone (`remove_missing`).
   *  Never folded into `deleted`: no file was trashed for these. */
  removed_missing: string[];
  removed_catalog?: string[];
  trashed: number;
  errors: Record<string, string>;
}

/** Mirrors `MAX_REFRESH_PATHS` in api/routers/photo_refresh.py. */
export const MAX_REFRESH_PATHS = 100;

@Injectable({ providedIn: 'root' })
export class PhotoActionsService {
  private readonly dialog = inject(MatDialog);
  private readonly openDialog = injectLazyDialog();
  private readonly store = inject(GalleryStore);
  private readonly snackBar = inject(MatSnackBar);
  private readonly exportService = inject(ExportService);
  private readonly i18n = inject(I18nService);
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);

  /** Explicit catalog erasure. No filesystem operation, expansion or Undo. */
  async removeFromCatalog(input: readonly string[], canProceed: () => boolean = () => true): Promise<string[]> {
    if (!canProceed() || !this.auth.isEdition() || !input.length || input.length > 10000) return [];
    const paths = [...new Set(input)];
    const token = this.auth.token;
    const owner = this.auth.identity();
    const guard = this.staleness.create(this.destroyRef, { track: 'status', valid: () => this.auth.token === token });
    try {
      const ref = await this.openDialog(() => import('../../shared/components/confirm-dialog/confirm-dialog.component'),
        m => this.dialog.open(m.ConfirmDialogComponent, {
          width: '95vw', maxWidth: '30rem', data: {
            title: this.i18n.t(I18N.photo_detail.remove_catalog.title),
            message: this.i18n.t(paths.length === 1 ? I18N.photo_detail.remove_catalog.confirm : I18N.photo_detail.remove_catalog.confirm_plural, { count: paths.length }),
            confirmLabel: this.i18n.t(I18N.photo_detail.remove_catalog.action),
          },
        }), guard.current);
      if (!ref || !await firstValueFrom(ref.afterClosed()) || !guard.current() || !canProceed()) return [];
      const result = await firstValueFrom(this.api.post<PhotoDeleteResponse>('/photo/delete', {
        paths, catalog_only: true, dry_run: false,
      }));
      // Service-worker thumbnail copies outlive their database rows. Clear the
      // matching thumbnail entries after an accepted erase, including old revisions.
      const removed = result.removed_catalog ?? [];
      if (this.auth.identity() !== owner || this.auth.token !== token) return [];
      this.store.removePhotos(removed);
      if (removed.length) void clearThumbnailCaches(removed);
      if (!guard.current()) return [];
      const message = this.i18n.t(removed.length === 1 ? I18N.photo_detail.remove_catalog.result : I18N.photo_detail.remove_catalog.result_plural, { count: removed.length });
      const refused = result.refused_bracket_lead?.length
        ? ' ' + this.i18n.t(I18N.photo_detail.remove_catalog.bracket_refused) : '';
      this.snackBar.open(message + refused, '', { duration: 4000 });
      return removed;
    } catch {
      if (guard.current()) this.snackBar.open(this.i18n.t(I18N.errors.action_failed), '', { duration: 3000 });
      return [];
    } finally { guard.dispose(); }
  }

  /**
   * Send photos to the OS trash via `POST /api/photo/delete`.
   *
   * Owns the request and the failure snackbar, matching `embedMetadata`'s
   * shape -- the only local effect of a delete is REMOVING rows, which the
   * caller applies via `GalleryStore.removePhotos` (this service never
   * reaches into the store for that), so there is no optimistic patch to own
   * here the way `toggleFavorite`/`toggleRejected` do per-component.
   *
   * Returns `null` (rather than throwing) on failure so callers can bail out
   * without a try/catch of their own; the error snackbar is already shown.
   */
  async deletePhotos(
    paths: string[],
    opts: { includeCompanions: boolean; includeSequenceSiblings: boolean; removeMissing?: boolean },
  ): Promise<PhotoDeleteResponse | null> {
    try {
      return await firstValueFrom(this.api.post<PhotoDeleteResponse>('/photo/delete', {
        paths,
        include_companions: opts.includeCompanions,
        include_sequence_siblings: opts.includeSequenceSiblings,
        remove_missing: opts.removeMissing ?? false,
        dry_run: false,
      }));
    } catch {
      this.snackBar.open(this.i18n.t(I18N.errors.action_failed), '', { duration: 3000 });
      return null;
    }
  }

  private readonly staleness = inject(StalenessGuardFactory);
  private readonly destroyRef = inject(DestroyRef);
  private refreshOpening = false;
  protected loadRefreshDialog() { return import('../../features/photo-detail/photo-refresh-dialog.component'); }

  async refreshPhotos(paths: string[]): Promise<string[]> {
    if (!this.auth.isEdition() || this.refreshOpening || this.dialog.openDialogs.length) return [];
    if (!paths.length || paths.length > MAX_REFRESH_PATHS) {
      this.snackBar.open(this.i18n.t(I18N.photo_refresh.limit), '', { duration: 4000 });
      return [];
    }
    this.refreshOpening = true;
    const owner = this.auth.identity();
    const { current, dispose } = this.staleness.create(this.destroyRef);
    try {
      const ref = await this.openDialog(() => this.loadRefreshDialog(), m => this.dialog.open(m.PhotoRefreshDialogComponent, {
        width: '95vw', maxWidth: '520px', closeOnNavigation: false, data: [...paths],
      }), () => current() && !this.dialog.openDialogs.length);
      if (!ref) return [];
      const completed = ref.componentInstance.completed;
      const refreshed: string[] = await firstValueFrom(ref.afterClosed()) ?? completed();
      if (owner !== this.auth.identity() || !this.auth.isEdition()) return [];
      if (refreshed.length) await this.store.refreshPaths(refreshed);
      return refreshed;
    } finally { this.refreshOpening = false; dispose(); }
  }

  embedMetadata(photo: Photo): void {
    const owner = this.auth.identity();
    this.exportService.embedMetadata(photo.path).subscribe({
      next: ({ embedded, unchanged }) => {
        const { metadata_embedded, metadata_unchanged, metadata_sidecar_only } = I18N.notifications;
        const message = embedded ? metadata_embedded : unchanged ? metadata_unchanged : metadata_sidecar_only;
        this.snackBar.open(this.i18n.t(message), '', { duration: 2000 });
      },
      error: (error: unknown) => {
        if (this.auth.identity() !== owner) return;
        const refusal = unrestorableDate(error);
        if (!refusal) this.snackBar.open(this.i18n.t(I18N.notifications.metadata_embed_failed), '', { duration: 3000 });
        else this.snackBar.open(this.i18n.t(I18N.export.jobs.errors.unrestorable_date, { value: refusal.value, name: refusal.source_name }), '', { duration: 8000 });
      },
    });
  }

  openCritique(photo: Photo): void {
    void this.openDialog(() => import('../../features/gallery/photo-critique-dialog.component'), m => {
      const vlmAvailable = this.store.config()?.features?.show_vlm_critique ?? false;
      return this.dialog.open(m.PhotoCritiqueDialogComponent, {
        data: { photoPath: photo.path, vlmAvailable },
        width: '95vw',
        maxWidth: '600px',
      });
    });
  }

  protected loadPersonSelector() { return import('../../features/gallery/person-selector-dialog.component'); }

  async openAddPerson(photo: Photo, onAssigned?: () => void): Promise<void> {
    const owner = this.auth.identity();
    const sameOwner = () => this.auth.identity() === owner;
    const faces = await this.openDialog(() => import('../../features/gallery/face-selector-dialog.component'),
      m => this.dialog.open(m.FaceSelectorDialogComponent, { data: { photoPath: photo.path }, width: '95vw', maxWidth: '400px' }), sameOwner);
    // What is typed while the faces fade out is the name of the person.
    if (faces) await closeHoldingKeys(faces, Boolean, async face => {
      if (!face || !sameOwner()) return;
      const personRef = await this.openDialog(() => this.loadPersonSelector(),
        m => this.dialog.open(m.PersonSelectorDialogComponent, { width: '95vw', maxWidth: '400px' }), sameOwner);
      const result = personRef && await firstValueFrom(personRef.afterClosed());
      if (!result || !sameOwner()) return;
      const creates = result.kind === 'create';
      const assigned = creates
        ? await this.store.createPerson(result.name, [face.id], photo.path)
        : await this.store.assignFace(face.id, result.person.id, photo.path, result.person.name);
      if (!sameOwner()) return;
      if (assigned) {
        this.snackBar.open(this.i18n.t(I18N.notifications.faces_assigned), '', { duration: 2000 });
        onAssigned?.();
      } else {
        this.snackBar.open(this.i18n.t(creates ? I18N.persons.create_error : I18N.errors.action_failed), '', { duration: 3000 });
      }
    });
  }
}
