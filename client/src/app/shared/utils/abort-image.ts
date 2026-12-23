/** Stops the download of an image created in code and forgets its handlers. */
export function abortImage(image: HTMLImageElement): void {
  image.onload = image.onerror = null;
  image.src = '';
}
