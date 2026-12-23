import { DestroyRef, inject, Injectable, InjectionToken, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { NavigationEnd, Router } from '@angular/router';
import { SwUpdate, VersionReadyEvent } from '@angular/service-worker';
import { filter } from 'rxjs';
import { AlbumsFiltersService } from '../../features/albums/albums-filters.service';
import { CapsuleFiltersService } from '../../features/capsules/capsule-filters.service';
import { CompareFiltersService } from '../../features/comparison/compare-filters.service';
import { ComparisonSessionService } from '../../features/gallery/comparison-session.service';
import { GalleryStore } from '../../features/gallery/gallery.store';
import { MapFiltersService } from '../../features/map/map-filters.service';
import { PersonsFiltersService } from '../../features/persons/persons-filters.service';
import { StatsFiltersService } from '../../features/stats/stats-filters.service';
import { TimelineFiltersService } from '../../features/timeline/timeline-filters.service';
import { pathOf } from '../../shared/utils/url-path';
import { AssistantCullPlanService } from '../agent/assistant-cull-plan.service';
import { PHOTO_COMPARE_PATH } from '../gallery-reuse.strategy';
import { I18N } from '../i18n/keys';
import { I18nService } from './i18n.service';
import { RequestsInFlight } from './requests-in-flight.service';

/** Reloads the page. Injectable so specs can observe it instead of reloading the test runner. */
export const PAGE_RELOAD = new InjectionToken<() => void>('PAGE_RELOAD', {
  providedIn: 'root',
  factory: () => () => location.reload(),
});

/** Transient `NavigationExtras.info` of the main menu's links (`ShellLinkDirective`), never persisted into browser history. */
export const MENU_NAVIGATION = Symbol('menu-navigation');

/** How often an open tab asks the server whether a newer build exists. */
export const UPDATE_CHECK_INTERVAL_MS = 10 * 60 * 1000;

/** How long the snackbar offers the reload. The button in the page header stays. */
const OFFER_MS = 15 * 1000;
const RELOADED_FOR_KEY = 'facet_sw_reload';
/** Stands in for a build hash when the worker's cache is broken and only a reload can help. */
const UNRECOVERABLE = 'unrecoverable';
/** Any of these means the user has begun to use the page. */
const USER_INPUT = ['pointerdown', 'mousedown', 'touchstart', 'wheel', 'keydown', 'input', 'click', 'drop'];

/**
 * Moves an open tab onto a new app build.
 *
 * The worker serves the cached app, so after a server upgrade an open tab keeps running the old
 * bundle against the new server. This service looks for the update early (at startup, when the tab
 * is shown again and on a timer) and offers a reload. It reloads by itself only at the two moments
 * when the page holds nothing of the user's:
 * - nobody has touched the page since it loaded, as after a refresh that still brought the old build;
 * - the user has just gone to another page through the main menu, which drops what the page before
 *   held anyway. `keepsWork` names the few things that outlive such a change.
 *
 * It never reloads by itself twice for the same build in one tab, so servers that disagree about
 * the build cannot make it loop.
 *
 * The build is never activated under the running page: that would serve the page's lazy chunks from
 * the new build, whose file names it does not know. The worker gives a page that loads the newest
 * build by itself, so the reload follows the check that the page is free with nothing in between.
 */
@Injectable({ providedIn: 'root' })
export class AppUpdateService {
  private readonly swUpdate = inject(SwUpdate, { optional: true });
  private readonly snackBar = inject(MatSnackBar);
  private readonly dialog = inject(MatDialog);
  private readonly i18n = inject(I18nService);
  private readonly reloadPage = inject(PAGE_RELOAD);
  private readonly router = inject(Router);
  private readonly gallery = inject(GalleryStore);
  private readonly cullPlan = inject(AssistantCullPlanService);
  private readonly comparison = inject(ComparisonSessionService);
  private readonly mapFilters = inject(MapFiltersService);
  private readonly statsFilters = inject(StatsFiltersService);
  private readonly timelineFilters = inject(TimelineFiltersService);
  private readonly capsuleFilters = inject(CapsuleFiltersService);
  private readonly albumsFilters = inject(AlbumsFiltersService);
  private readonly personsFilters = inject(PersonsFiltersService);
  private readonly compareFilters = inject(CompareFiltersService);
  private readonly inFlight = inject(RequestsInFlight);
  private readonly destroyRef = inject(DestroyRef);

  private readonly pending = signal<{ build: string; running: string | null } | null>(null);
  /** The update that waits for a reload, or null. */
  readonly waiting = this.pending.asReadonly();

  private started = false;
  private touched = false;
  private reloading = false;
  private offerQueued = false;

  /** Begin watching for updates. Safe to call more than once; does nothing without a service worker. */
  start(): void {
    const sw = this.swUpdate;
    if (this.started || !sw?.isEnabled) return;
    this.started = true;

    const onTouch = () => {
      this.touched = true;
      stopWatchingInput();
    };
    const stopWatchingInput = () => USER_INPUT.forEach(type => document.removeEventListener(type, onTouch, true));
    USER_INPUT.forEach(type => document.addEventListener(type, onTouch, { capture: true, passive: true }));

    const onVisibility = () => {
      if (document.visibilityState === 'visible') this.checkNow();
    };
    document.addEventListener('visibilitychange', onVisibility);
    const checkTimer = setInterval(() => this.checkNow(), UPDATE_CHECK_INTERVAL_MS);

    let path = pathOf(this.router.url);
    const subscriptions = [
      sw.versionUpdates.pipe(filter((e): e is VersionReadyEvent => e.type === 'VERSION_READY'))
        .subscribe(e => this.onUpdate(e.latestVersion.hash, e.currentVersion.hash)),
      sw.unrecoverable.subscribe(() => this.onUpdate(UNRECOVERABLE, null)),
      this.router.events.pipe(filter(e => e instanceof NavigationEnd)).subscribe(e => {
        const previous = path;
        path = pathOf(e.urlAfterRedirects);
        if (path !== previous && this.router.currentNavigation()?.extras.info === MENU_NAVIGATION) this.reloadIfFree(previous);
      }),
    ];
    this.destroyRef.onDestroy(() => {
      subscriptions.forEach(s => s.unsubscribe());
      stopWatchingInput();
      document.removeEventListener('visibilitychange', onVisibility);
      clearInterval(checkTimer);
    });

    this.checkNow();
  }

  /** Reload onto the waiting build now, because the user asked for it. */
  reload(): void {
    if (!this.pending() || this.reloading) return;
    this.reloading = true;
    this.reloadPage();
  }

  /** Ask the service worker to look for a newer build; a failure (offline) is retried at the next check. */
  private checkNow(): void {
    this.swUpdate?.checkForUpdate().catch(() => undefined);
  }

  private onUpdate(build: string, running: string | null): void {
    if (this.pending()?.build === build) return;
    this.pending.set({ build, running });
    if (this.touched || !this.reloadIfFree()) this.offer();
  }

  /**
   * What a change of page keeps in memory and a reload would lose: a file or a change on its way, a
   * snackbar (an Undo, a download's progress) or dialog, the gallery's selection, its opened photo
   * set, its place when scrolled or the assistant's photo list, the assistant's culling plan with
   * the user's choices in it, the comparison just left, which Back still reaches, and the filters
   * of the other pages. A page nobody has touched took those filters from its address, which
   * survives. The two unsaved switches of the culling page are not here: its store loads with it.
   */
  private keepsWork(left: string | null): boolean {
    const { burst_group_id, duplicate_group_id, sequence_group_id } = this.gallery.filters();
    return this.inFlight.any()
      || !!this.snackBar._openedSnackBarRef || this.dialog.openDialogs.length > 0
      || this.gallery.selectionCount() > 0 || this.gallery.pinnedPaths() !== null
      || (this.gallery.viewSnapshot()?.scrollTop ?? 0) > 0
      || !!(burst_group_id || duplicate_group_id || sequence_group_id)
      || this.cullPlan.pin() !== null
      || (left === `/${PHOTO_COMPARE_PATH}` && this.comparison.snapshot().photos.length > 0)
      || (this.touched && this.pageFiltersSet());
  }

  /** The other pages' filters outlive them in memory only; the gallery's are in sessionStorage. */
  private pageFiltersSet(): boolean {
    const { mapFilters: map, statsFilters: stats, timelineFilters: timeline } = this;
    const { capsuleFilters: capsules, albumsFilters: albums, personsFilters: persons } = this;
    // The compare page selects the first category by itself.
    const category = this.compareFilters.selectedCategory();
    return [map, stats, timeline, capsules].some(page => page.dateFrom() || page.dateTo())
      || !!stats.filterCategory() || timeline.sortDirection() !== 'older'
      || !!albums.search() || !!albums.typeFilter() || albums.sort() !== 'updated_at'
      || !!persons.search() || persons.showHidden() || persons.sort() !== 'count' || persons.sortDirection() !== 'desc'
      || (!!category && category !== this.gallery.types()[0]?.id);
  }

  /** Reload without asking, unless that would lose something or was tried before. `left` is the page
   *  a menu link has just led away from. */
  private reloadIfFree(left: string | null = null): boolean {
    const update = this.pending();
    if (!update || this.keepsWork(left) || !this.markReloaded(update)) return false;
    this.reload();
    return true;
  }

  /** Say once that a new build is there. Another snackbar goes first: opening this one would dismiss it. */
  private offer(): void {
    const other = this.snackBar._openedSnackBarRef;
    if (other) {
      if (!this.offerQueued) other.afterDismissed().subscribe(() => {
        this.offerQueued = false;
        this.offer();
      });
      this.offerQueued = true;
      return;
    }
    this.snackBar.open(this.i18n.t(I18N.pwa.update_available), this.i18n.t(I18N.pwa.reload), { duration: OFFER_MS })
      .onAction().subscribe(() => this.reload());
  }

  /** Note both builds as done with, so that going back to the older one is not automatic either.
   *  False when this one was done before, or when the note cannot be kept: the reload could then loop. */
  private markReloaded({ build, running }: { build: string; running: string | null }): boolean {
    try {
      const stored: unknown = JSON.parse(sessionStorage.getItem(RELOADED_FOR_KEY) ?? '[]');
      const done = new Set<unknown>(Array.isArray(stored) ? stored : []);
      if (done.has(build)) return false;
      done.add(build);
      if (running) done.add(running);
      sessionStorage.setItem(RELOADED_FOR_KEY, JSON.stringify([...done]));
      return true;
    } catch {
      return false;
    }
  }
}
