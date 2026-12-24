/** The zoom ceiling never goes below this, whatever the image size. */
export const MIN_MAXIMUM_SCALE = 5;
/** How far past its actual pixels an image may be enlarged (4 = 400%). */
const MAX_PIXEL_RATIO = 4;

export interface Size {
  width: number;
  height: number;
}

/** Fraction of its pixel size at which an `object-contain` image is drawn in the box, 0 when unknown. */
export function fitFactor(image: Size | null, box: Size): number {
  if (!image?.width || !image.height || !box.width || !box.height) return 0;
  return Math.min(box.width / image.width, box.height / image.height);
}

/** Scale, relative to Fit, at which one image pixel covers one screen pixel; null while the size is unknown. */
export function actualPixelsScale(image: Size | null, box: Size, devicePixelRatio: number): number | null {
  const fit = fitFactor(image, box);
  return fit ? 1 / (fit * devicePixelRatio) : null;
}

/** Highest scale, relative to Fit: 400% of the image's actual pixels, never below 5. */
export function maximumScale(image: Size | null, box: Size, devicePixelRatio: number): number {
  return Math.max(MIN_MAXIMUM_SCALE, MAX_PIXEL_RATIO * (actualPixelsScale(image, box, devicePixelRatio) ?? 0));
}

/**
 * How many times larger Fit draws the picture in `to` than in `from`, two images of the same picture. Of two
 * shapes, the one with fewer pixels is taken for a centred crop that keeps the full width or height of the
 * other, as a camera set to 16:9 makes of its RAW. 1 while a size is unknown.
 */
export function contentRatio(from: Size | null, to: Size | null, box: Size): number {
  const before = fitFactor(from, box);
  const after = fitFactor(to, box);
  if (!from || !to || !before || !after) return 1;
  const across = (to.width * after) / (from.width * before);
  const down = (to.height * after) / (from.height * before);
  return to.width * to.height < from.width * from.height ? Math.max(across, down) : Math.min(across, down);
}

// On each axis an image point is drawn at `scale * (point + pan)` from the panel centre; `offset` is that distance.

/** The image point drawn at `offset`. */
export function pointAt(offset: number, scale: number, pan: number): number {
  return offset / scale - pan;
}

/** The pan that draws the image point at `offset`. */
export function panToPoint(point: number, offset: number, scale: number): number {
  return offset / scale - point;
}
