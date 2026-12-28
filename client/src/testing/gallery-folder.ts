import { GALLERY_SESSION_QUERY_KEY } from '../app/features/gallery/gallery-filters.util';

/** Leave the session as the gallery does with this folder open; '' leaves no saved query. */
export function saveGalleryFolder(path_prefix: string): void {
  if (path_prefix) sessionStorage.setItem(GALLERY_SESSION_QUERY_KEY, JSON.stringify({ path_prefix, sort: 'aggregate' }));
  else sessionStorage.removeItem(GALLERY_SESSION_QUERY_KEY);
}
