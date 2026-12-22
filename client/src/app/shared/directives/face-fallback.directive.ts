import { Directive, ElementRef, inject, OnDestroy, signal } from '@angular/core';

/** Material's `person` glyph on a translucent neutral square, readable on both themes.
 *  The margin keeps the glyph whole when `object-cover` crops the square to 4:3. */
export const PERSON_FALLBACK_SRC = `data:image/svg+xml,${encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="160" height="160" viewBox="-10 -10 44 44">'
  + '<path fill="#808080" fill-opacity="0.18" d="M-10-10h44v44h-44z"/>'
  + '<path fill="#808080" d="M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z"/>'
  + '</svg>',
)}`;

/**
 * Shows a person icon in place of a face picture that cannot be loaded. The `<img>`
 * stays, so its box, classes and accessible name do too. A later `[src]` binding
 * overwrites the icon, so a reused element recovers by itself.
 */
@Directive({ selector: 'img[appFaceFallback]', exportAs: 'appFaceFallback' })
export class FaceFallbackDirective implements OnDestroy {
  private readonly img = inject<ElementRef<HTMLImageElement>>(ElementRef).nativeElement;
  private readonly _failed = signal(false);
  /** True while the icon stands in for the picture. */
  readonly failed = this._failed.asReadonly();

  private readonly onError = (): void => {
    if (this.img.getAttribute('src') === PERSON_FALLBACK_SRC) return;
    this.img.src = PERSON_FALLBACK_SRC;
    this._failed.set(true);
  };
  private readonly onLoad = (): void => {
    if (this.img.getAttribute('src') !== PERSON_FALLBACK_SRC) this._failed.set(false);
  };

  /** Native listeners: a host listener would mark the view dirty for every picture that loads. */
  constructor() {
    this.img.addEventListener('error', this.onError);
    this.img.addEventListener('load', this.onLoad);
  }

  ngOnDestroy(): void {
    this.img.removeEventListener('error', this.onError);
    this.img.removeEventListener('load', this.onLoad);
  }
}
