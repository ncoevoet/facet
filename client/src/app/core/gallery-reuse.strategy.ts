import { Injectable, Injector, OnDestroy, inject } from '@angular/core';
import {
  ActivatedRouteSnapshot,
  BaseRouteReuseStrategy,
  DetachedRouteHandle,
  destroyDetachedRouteHandle,
  Router,
} from '@angular/router';

const ALBUM_PATH = 'album/:albumId';
export const GALLERY_PATHS: readonly string[] = ['', ALBUM_PATH];
export const PHOTO_PATH = 'photo';
const STACK_EDITOR_PATH = 'stacks/edit';
export const PHOTO_COMPARE_PATH = 'photo-compare';
/** Transient NavigationExtras.info, never persisted into browser history. */
export const GALLERY_REVISIT = Symbol('gallery-revisit');

const isGallery = (route: ActivatedRouteSnapshot) => GALLERY_PATHS.includes(route.routeConfig?.path ?? '-');

// Reattaching avoids rebuilding the gallery DOM on return from a photo.
@Injectable()
export class GalleryReuseStrategy extends BaseRouteReuseStrategy implements OnDestroy {
  // The Router injects this strategy, so it can only be looked up lazily.
  private readonly injector = inject(Injector);
  private kept: { key: string; handle: DetachedRouteHandle; setVisit: boolean } | null = null;
  /** The gallery on screen was opened from a photo to show its set, which its address does not say. */
  private setVisit = false;

  private get router(): Router {
    return this.injector.get(Router);
  }

  // The gallery reads its album id once on init, so another album needs a fresh instance.
  override shouldReuseRoute(future: ActivatedRouteSnapshot, curr: ActivatedRouteSnapshot): boolean {
    const navigation = this.router.currentNavigation();
    if (isGallery(future) && isGallery(curr) && (navigation?.extras.info === GALLERY_REVISIT
      || (navigation?.trigger === 'popstate' && this.keyOf(future) !== this.keyOf(curr)))) {
      // A retrieved handle can still alias the active gallery. The router owns
      // its destruction on this explicit fresh visit; do not destroy it twice.
      this.kept = null;
      return false;
    }
    if (future.routeConfig === curr.routeConfig && future.routeConfig?.path === ALBUM_PATH
      && future.paramMap.get('albumId') !== curr.paramMap.get('albumId')) return false;
    if (future.routeConfig === curr.routeConfig
      && ['shared/album/:albumId', 'shared/album/:albumId/photo'].includes(future.routeConfig?.path ?? '')
      && (future.paramMap.get('albumId') !== curr.paramMap.get('albumId')
        || future.queryParamMap.get('token') !== curr.queryParamMap.get('token')
        || future.queryParamMap.get('asset_id') !== curr.queryParamMap.get('asset_id'))) return false;
    return super.shouldReuseRoute(future, curr);
  }

  override shouldDetach(route: ActivatedRouteSnapshot): boolean {
    const navigation = this.router.currentNavigation();
    // Back from such a set leads to its photo, and then to the gallery before it, which can have the
    // same address: a kept set would be shown there instead.
    if (this.setVisit && navigation?.trigger === 'popstate') return false;
    const next = navigation?.finalUrl;
    const segments = next?.root.children['primary']?.segments.map(segment => segment.path) ?? [];
    return isGallery(route) && (segments[0] === PHOTO_PATH || [STACK_EDITOR_PATH, PHOTO_COMPARE_PATH].includes(segments.join('/')));
  }

  override store(route: ActivatedRouteSnapshot, handle: DetachedRouteHandle | null): void {
    if (!handle) {
      this.kept = null;
      return;
    }
    this.drop();
    this.kept = { key: this.keyOf(route), handle, setVisit: this.setVisit };
  }

  override shouldAttach(route: ActivatedRouteSnapshot): boolean {
    const back = !!this.kept && isGallery(route) && this.isBackToKept(route);
    if (isGallery(route)) this.setVisit = back ? this.kept!.setVisit : !!this.router.currentNavigation()?.extras.state?.['setScope'];
    if (!this.kept) return false;
    if (back) return true;
    // Activation asks about the photo immediately after storing the gallery.
    if (![PHOTO_PATH, STACK_EDITOR_PATH, PHOTO_COMPARE_PATH].includes(route.routeConfig?.path ?? '')) this.drop();
    return false;
  }

  override retrieve(): DetachedRouteHandle | null {
    return this.kept?.handle ?? null;
  }

  private isBackToKept(route: ActivatedRouteSnapshot): boolean {
    const navigation = this.router.currentNavigation();
    const previous = navigation?.previousNavigation?.finalUrl?.root.children['primary']?.segments.map(segment => segment.path).join('/');
    return (navigation?.trigger === 'popstate' || [STACK_EDITOR_PATH, PHOTO_COMPARE_PATH].includes(previous ?? ''))
      && this.keyOf(route) === this.kept?.key;
  }

  private keyOf(route: ActivatedRouteSnapshot): string {
    return this.router.serializeUrl(this.router.createUrlTree(
      ['/', ...route.url.map(s => s.path)], { queryParams: route.queryParams },
    ));
  }

  ngOnDestroy(): void {
    this.drop();
  }

  private drop(): void {
    if (this.kept) destroyDetachedRouteHandle(this.kept.handle);
    this.kept = null;
  }
}
