import { sharedAssetPhoto, type SharedAsset } from '../../shared/utils/shared-album-media';
import { HttpContext } from '@angular/common/http';
import { Injectable, WritableSignal, computed, effect, inject, untracked } from '@angular/core';
import { EMPTY, Observable, defer, expand, filter, last, map, of, switchMap } from 'rxjs';
import { ApiService } from './api.service';
import { AuthService } from './auth.service';
import { Photo, normalisePhotoFlagsAll } from '../../shared/models/photo.model';

export interface Album {
  id: number;
  name: string;
  description: string;
  cover_photo_path: string | null;
  preview_revision?: string | null;
  first_photo_path: string | null;
  is_smart: boolean;
  is_shared: boolean;
  smart_filter_json: string | null;
  scoring_context: string | null;
  photo_count: number | null;
  created_at: string;
  updated_at: string;
}

export interface AlbumScoringContextResult {
  updated: number;
  conflicts: number;
  manual_skipped: number;
  warning?: string;
}

export interface AlbumScoringContextClearResult {
  ok: boolean;
  cleared: number;
}

export interface AlbumSuggestedContext {
  suggested: string | null;
  moment: string | null;
  share: number;
  counts: Record<string, number>;
}

export interface AlbumPhotosResponse {
  photos: Photo[];
  total: number;
  page: number;
  per_page: number;
  has_more: boolean;
}

type SharedAlbum = Omit<Album, 'cover_photo_path' | 'first_photo_path' | 'smart_filter_json'> & { cover_asset_id: string | null };

@Injectable({ providedIn: 'root' })
export class AlbumService {
  private api = inject(ApiService);

  list(params?: Record<string, string | number>, context?: HttpContext): Observable<{ albums: Album[]; total: number; has_more: boolean }> {
    return this.api.get('/albums', params, context);
  }

  /** Emit one complete list so a failed page never leaves a partial scope menu. */
  listNonSmart(isCurrent: () => boolean): Observable<Album[]> {
    const page = (number: number) => this.list({ type: 'manual', page: number, per_page: 200 });
    const read = defer(() => {
      let total: number;
      const byId = new Map<number, Album>();
      return page(1).pipe(
        expand((result, index) => {
          if (index === 0) total = result.total;
          for (const album of result.albums) byId.set(album.id, album);
          return result.has_more && result.total === total && isCurrent() ? page(index + 2) : EMPTY;
        }),
        last(),
        filter(isCurrent),
        map(result => result.total === total && byId.size === total ? [...byId.values()] : null),
      );
    });
    // An edit can move an unseen album ahead of the current offset. Retry
    // once on a changed total or missing ID, never loop on a busy library.
    return read.pipe(
      switchMap(albums => albums === null ? read : of(albums)),
      filter(albums => albums !== null),
    );
  }

  /** Resolve an album name from a string id (as carried in query params). */
  static nameById(albums: Album[], id: string | null): string | null {
    return id ? albums.find(a => a.id.toString() === id)?.name ?? null : null;
  }

  create(name: string, description = '', is_smart = false, smart_filter_json: string | null = null): Observable<Album> {
    return this.api.post('/albums', { name, description, is_smart, smart_filter_json });
  }

  get(id: number): Observable<Album> {
    return this.api.get(`/albums/${id}`);
  }

  update(id: number, updates: { name?: string; description?: string; cover_photo_path?: string; is_smart?: boolean; smart_filter_json?: string }): Observable<Album> {
    return this.api.put(`/albums/${id}`, updates);
  }

  delete(id: number): Observable<{ ok: boolean }> {
    return this.api.delete(`/albums/${id}`);
  }

  addPhotos(albumId: number, photoPaths: string[]): Observable<{ ok: boolean; photo_count: number }> {
    return this.api.post(`/albums/${albumId}/photos`, { photo_paths: photoPaths });
  }

  removePhotos(albumId: number, photoPaths: string[]): Observable<{ ok: boolean; photo_count: number }> {
    return this.api.delete(`/albums/${albumId}/photos`, { photo_paths: photoPaths });
  }

  getPhotos(albumId: number, params?: Record<string, string | number | boolean>): Observable<AlbumPhotosResponse> {
    return this.api
      .get<AlbumPhotosResponse>(`/albums/${albumId}/photos`, params)
      .pipe(map(res => ({ ...res, photos: normalisePhotoFlagsAll(res.photos ?? []) })));
  }

  share(albumId: number): Observable<{ share_url: string; share_token: string }> {
    return this.api.post(`/albums/${albumId}/share`, {});
  }

  revokeShare(albumId: number): Observable<{ ok: boolean }> {
    return this.api.delete(`/albums/${albumId}/share`);
  }

  getShared(albumId: number, token: string): Observable<{ album: SharedAlbum; photos: Photo[]; total: number }> {
    return this.api
      .get<{ album: SharedAlbum; photos: SharedAsset[]; total: number }>(`/shared/album/${albumId}`, { token })
      .pipe(map(res => ({ ...res, photos: normalisePhotoFlagsAll((res.photos ?? []).map(sharedAssetPhoto)) })));
  }

  /** Set the album's scoring context; materializes it onto member photos (last-write-wins). */
  setScoringContext(albumId: number, scoringContext: string): Observable<AlbumScoringContextResult> {
    return this.api.put(`/albums/${albumId}/scoring_context`, { scoring_context: scoringContext });
  }

  /** Clear the album's scoring context and undo it on exactly the members this album stamped. */
  clearScoringContext(albumId: number): Observable<AlbumScoringContextClearResult> {
    return this.api.delete(`/albums/${albumId}/scoring_context`);
  }

  /** Suggest a scoring context from the album's dominant narrative moment. Writes nothing. */
  getSuggestedContext(albumId: number): Observable<AlbumSuggestedContext> {
    return this.api.get(`/albums/${albumId}/suggested_context`);
  }

}

/** Bind a scope picker to the active account. Skip stack review and unconfirmed sessions. */
export function bindScopeAlbums(target: WritableSignal<Album[]>, enabled = () => true): void {
  const service = inject(AlbumService);
  const auth = inject(AuthService);
  // `status` is null while a login, an edition unlock or another tab's sign-in
  // settles, even when the account does not change. Keep the last confirmed
  // owner through that window rather than empty and re-page the picker.
  let confirmed: string | null = null;
  const owner = computed(() => {
    if (auth.status() !== null) confirmed = auth.isAuthenticated() ? auth.identity() : null;
    return enabled() ? confirmed : null;
  });
  effect(onCleanup => {
    const current = owner();
    target.set([]);
    if (current === null) return;
    const subscription = untracked(() => service.listNonSmart(() => current === owner()).subscribe({
      next: albums => target.set(albums),
      error: () => { /* Optional picker. The feed still works without it. */ },
    }));
    onCleanup(() => subscription.unsubscribe());
  });
}
