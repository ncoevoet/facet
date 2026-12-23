import { RENDERED_THUMBNAIL_EDGE } from '../../shared/pipes/thumbnail-url.pipe';
import { abortImage } from '../../shared/utils/abort-image';

export interface CanvasBox {
  width: number;
  height: number;
  dpr: number;
}

export interface PreviewedPhoto {
  path: string;
  preview_revision?: string | null;
  image_width?: number | null;
  image_height?: number | null;
}

/** Whether the server's still preview falls short: the photo may be animated, or is fitted at more device pixels. */
export function needsOriginal(photo: PreviewedPhoto, box: CanvasBox): boolean {
  if (/\.(gif|webp|avif)$/i.test(photo.path)) return true;
  if (!box.width || !box.height) return false;
  const aspect = photo.image_width && photo.image_height ? photo.image_width / photo.image_height : box.width / box.height;
  const longEdge = aspect >= 1 ? Math.min(box.width, box.height * aspect) : Math.min(box.height, box.width / aspect);
  return longEdge * box.dpr > RENDERED_THUMBNAIL_EDGE;
}

/** Whether the original may show more than any preview on this screen: a JPEG's HDR gain map is not in the render. */
export function mayGainHdr(path: string): boolean {
  return /\.jpe?g$/i.test(path) && window.matchMedia('(dynamic-range: high)').matches;
}

/** Fetches `urls` into the browser cache one at a time after `delayMs`; returns the cancel function. */
export function preloadInOrder(urls: string[], delayMs: number): () => void {
  let image: HTMLImageElement | null = null;
  const load = (index: number) => {
    if (index >= urls.length) return;
    image = new Image();
    image.fetchPriority = 'low';
    image.onload = image.onerror = () => load(index + 1);
    image.src = urls[index];
  };
  const timer = setTimeout(() => load(0), delayMs);
  return () => {
    clearTimeout(timer);
    if (image) abortImage(image);
  };
}
