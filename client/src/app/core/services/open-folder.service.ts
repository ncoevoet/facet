import { Injectable, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { filter } from 'rxjs';
import { readGallerySessionQuery } from '../../features/gallery/gallery-filters.util';
import { privateImageSessionKey } from '../../shared/utils/private-image-session';
import { pathOf } from '../../shared/utils/url-path';

/**
 * The folder open in the gallery, as Statistics, Timeline and Map follow it. Each page calls `sync()` when it
 * opens. Clearing the folder there covers all three pages and leaves the gallery alone, so the folder is back once
 * the gallery has been opened again; an album does not count.
 */
@Injectable({ providedIn: 'root' })
export class OpenFolderService {
  /** The account session whose saved gallery query is followed; null after a clear. */
  private followed: string | null = privateImageSessionKey();
  private readonly state = signal({ prefix: '', session: '' });

  /** The folder prefix the page is limited to, or '' for the whole library. It never outlives a change of account. */
  readonly folder = computed(() => this.state().session === privateImageSessionKey() ? this.state().prefix : '');
  /** The folder as a request or gallery-address parameter: empty without one. */
  readonly params = computed((): Record<string, string> => {
    const folder = this.folder();
    if (!folder) return {};
    return { path_prefix: folder };
  });

  constructor() {
    inject(Router).events.pipe(
      filter(event => event instanceof NavigationEnd && pathOf(event.urlAfterRedirects) === '/'),
      takeUntilDestroyed(),
    ).subscribe(() => { this.followed = privateImageSessionKey(); });
  }

  /** Take over the folder of the gallery's last view. */
  sync(): void {
    const session = privateImageSessionKey();
    this.state.set({ prefix: this.followed === session ? readGallerySessionQuery()?.['path_prefix'] ?? '' : '', session });
  }

  /** Show the whole library on these pages. */
  clear(): void {
    this.followed = null;
    this.state.set({ prefix: '', session: '' });
  }
}
