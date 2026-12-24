import type { AlbumTagCount } from './album-tag-groups.util';
import { localSettings } from '../../shared/utils/local-settings';
import { DEFAULT_BREAKPOINT_PX } from '../../shared/utils/media-query';
import { LogicalAssetApplied } from '../../shared/models/logical-asset-change';
import { LogicalReviewAction, LogicalReviewService, LogicalReviewState, LogicalReviewWriteError } from '../../core/services/logical-review.service';
import { Injectable, inject, signal, computed, effect, untracked, DestroyRef } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { pathOf } from '../../shared/utils/url-path';
import { HttpErrorResponse } from '@angular/common/http';
import { Router, ActivatedRoute, NavigationStart, NavigationCancel, NavigationError, NavigationEnd } from '@angular/router';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom, Observable, Subject, finalize, takeUntil, timeout } from 'rxjs';
import { ApiService } from '../../core/services/api.service';
import { PersonAssignmentHistoryService } from '../../core/services/person-assignment-history.service';
import { AuthService } from '../../core/services/auth.service';
import { AlbumService, Album } from '../../core/services/album.service';
import { I18nService } from '../../core/services/i18n.service';
import { AssistantChangesService } from '../../core/agent/assistant-changes.service';
import { UserActivityJournal, UserActivityKind, activityName } from '../../core/agent/user-activity-journal.service';
import { Photo, KeeperHint, normalisePhotoFlags, normalisePhotoFlagsAll } from '../../shared/models/photo.model';
import type { MetricDistribution } from '../../shared/utils/metric-distribution';
import type { CardSetKind } from '../../shared/components/photo-card/card-actions';
import { I18N } from '../../core/i18n/keys';
import { reviewQueueClearVersion } from '../../core/services/review-queue.storage';
import { readReviewQueue, saveReviewQueue } from './review-queue.util';
import { REVIEW_PROGRESS_VISIBLE_KEY, readReviewProgressVisible } from './review-progress-dismiss.util';
import type { components } from '../../core/api/schema';
import {
  type GalleryFilters, type GalleryMode, type TooltipMode, type PanelActivation, type DisplayOptions,
  type ViewFilterParams,
  ALBUM_VIEW_KEYS, DEFAULT_FILTERS, DISPLAY_OPTION_KEYS,
  GALLERY_MODE_KEY, DRAWER_STATE_KEY, CARD_WIDTH_KEY, GALLERY_SESSION_QUERY_KEY, LAST_SORT_KEY, RELEVANCE_SORT, parseGalleryMode,
  loadDisplayOptionsFromStorage, saveDisplayOptionsToStorage,
  countActiveFilters, reviewStatusPatch, setScopePatch, inAlbum, applyQueryParams, applySavedAlbumFilters, buildSyncParams, buildApiParams,
  buildViewFilterParams, viewFilterParamsEqual, anyHideToggleActive,
  seededSearchThreshold, buildByPathsFilters, BY_PATHS_MAX, semanticSortPatch, exclusiveHidePatch,
} from './gallery-filters.util';

// Re-export the filter types/consts so existing importers of gallery.store keep working.
export type { GalleryFilters, GalleryMode, TooltipMode, PanelActivation, DisplayOptions, ViewFilterParams };
export { DEFAULT_FILTERS, anyHideToggleActive };

/** The five hide toggles the hidden-photos banner clears and restores together. */
export type HiddenFilterFlags = Pick<GalleryFilters,
  'hide_blinks' | 'hide_bursts' | 'hide_duplicates' | 'hide_brackets' | 'hide_panoramas'>;

export const FILTER_OPTIONS_TIMEOUT_MS = 20000;
export const REVIEW_RESUME_NAVIGATION = 'facetReviewResume';

/**
 * How many photo paths one batch-mutation request may name.
 *
 * The server's own bound on the field — `BatchPhotoRequest.photo_paths`,
 * `Field(default=None, max_length=1000)` — not a client-side preference: a
 * longer list is a 422, not a slow request.
 */
export const BATCH_PATHS_PER_REQUEST = 1000;

/**
 * Split a path list into request-sized chunks for any `photo_paths` endpoint.
 *
 * A list at or under the cap yields one chunk holding it unchanged, so the
 * common case is the single request it always was — including the empty list,
 * which yields one empty chunk: callers that must not post an empty target
 * (undo's replay, junk sweep's reject-all) check for it before calling.
 *
 * Undo cannot reach the cap today — `GalleryComponent.UNDO_MAX_PHOTOS` = 500
 * gates its only caller — but `restoreSnapshot` is a public store method, so it
 * chunks rather than relying on a bound held one file away.
 */
export function chunkPhotoPaths(paths: string[]): string[][] {
  if (paths.length <= BATCH_PATHS_PER_REQUEST) return [paths];
  const chunks: string[][] = [];
  for (let i = 0; i < paths.length; i += BATCH_PATHS_PER_REQUEST) {
    chunks.push(paths.slice(i, i + BATCH_PATHS_PER_REQUEST));
  }
  return chunks;
}

function readStackCollapse(): boolean {
  return localSettings.getItem('facet_collapse_stacks') !== 'off';
}

// --- API response types ---

export interface HiddenSummary {
  total: number;
  blinks: number;
  bursts: number;
  duplicates: number;
  brackets: number;
  panoramas: number;
  /** Frames `hide_rejected` removes from an opened set; absent outside a set scope. */
  rejected?: number;
}

const EMPTY_HIDDEN_SUMMARY: HiddenSummary = { total: 0, blinks: 0, bursts: 0, duplicates: 0, brackets: 0, panoramas: 0 };

export interface PhotosResponse {
  photos: Photo[];
  total: number;
  page: number;
  per_page: number;
  total_pages: number;
  photo_total?: number | null;
  has_more: boolean;
  hidden_summary?: HiddenSummary;
}

/** How many photos the current filters match, across every page. */
export interface PhotoCountResponse {
  total: number;
}

/** Every path the current filters match — unordered, and bounded server-side:
 *  a view past the cap is refused with a 412, never truncated. */
export interface PhotoPathsResponse {
  total: number;
  paths: string[];
}

/** Pre-mutation flag state, used to revert optimistic updates and power undo. */
export interface PhotoFlagSnapshot {
  is_favorite: boolean;
  is_rejected: boolean;
  is_kept?: boolean;
  star_rating: number | null;
}

/**
 * What a selection names.
 *
 * `'paths'` is an explicit list of photo paths. `'view'` is every row the
 * current filters match — the client never enumerates it, so it stays exact
 * however far past the loaded pages the view runs.
 */
export type SelectionScope = 'paths' | 'view';

/** Outcome of a batch mutation: what it touched, and what the server changed. */
export interface BatchResult {
  /** Pre-mutation flags for the photos the client could capture — LOADED ones
   *  only. Smaller than `targeted` whenever the action reached past the page,
   *  which is exactly when undo must not be offered. */
  snapshot: Map<string, PhotoFlagSnapshot>;
  /** How many photos the action was aimed at, as the client understood it. */
  targeted: number;
  /** How many rows the server reports it changed. */
  count: number;
}

export interface TypeCount {
  id: string;
  label: string;
  count: number;
}

export interface FilterOption {
  value: string;
  count: number;
}

export interface PersonOption {
  id: number;
  name: string | null;
  face_count: number;
}

export interface SortOption {
  column: string;
  label: string;
}

export interface ViewerConfig {
  place_search_enabled?: boolean;
  /** The operator's self-hosted basemap; '' (absent) keeps the OSM default. */
  map_tile_url?: string;
  map_tile_attribution?: string;
  map_tile_max_zoom?: number;
  /** Release version of the running server (pyproject). */
  version?: string;
  /** Source the server image was built from (branch@commit), when recorded. */
  build?: string | null;
  pagination: { default_per_page: number };
  defaults: {
    type: string;
    sort: string;
    sort_direction: string;
    hide_blinks: boolean;
    hide_bursts: boolean;
    hide_duplicates: boolean;
    hide_brackets: boolean;
    hide_panoramas: boolean;
    hide_details: boolean;
    tooltip_mode: TooltipMode;
    panel_activation: PanelActivation;
    hide_rejected: boolean;
    gallery_mode: GalleryMode;
  };
  display: {
    tags_per_photo: number;
    card_width_px: number;
    image_width_px: number;
    thumbnail_slider?: {
      min_px: number;
      max_px: number;
      default_px: number;
      step_px: number;
    };
  };
  sort_options_grouped: Record<string, SortOption[]> | null;
  /** Photos-column names of metrics hidden by the licensing policy (commercial mode). */
  unavailable_metrics?: string[];
  /** Extended-IQA score columns at least one photo carries (their model has run). */
  populated_scores?: string[];
  /** Default merge-suggestion threshold of the active face-recognition model. */
  face_merge_threshold?: number;
  features: {
    show_similar_button: boolean;
    show_merge_suggestions: boolean;
    show_rating_controls: boolean;
    show_semantic_search: boolean;
    show_albums: boolean;
    show_critique: boolean;
    show_vlm_critique: boolean;
    show_memories: boolean;
    show_captions: boolean;
    show_timeline: boolean;
    show_map: boolean;
    show_capsules: boolean;
    show_folders: boolean;
    show_my_taste?: boolean;
    show_scenes?: boolean;
    show_junk_sweep?: boolean;
    show_social_export?: boolean;
  };
  quality_thresholds: {
    good: number;
    great: number;
    excellent: number;
    best: number;
  };
  /** Resolved semantic-search cosine gate (0-1) for the active encoder, always
   *  present -- the client seeds its filter state from this rather than a
   *  hardcoded constant. */
  search_threshold_default: number;
  /** Per-badge opt-out for the gallery card (`viewer.badges`). Every key
   *  defaults to true except shadow clipping — see DEFAULT_BADGE_VISIBILITY. */
  badges?: Record<string, boolean>;
  /** One definition of "clipped" shared by the card badge, the histogram
   *  markers and the gallery filter, plus each histogram surface's own house
   *  default channel mode (validated with `isHistogramMode` before use — the
   *  server sends a plain string). */
  clipping?: {
    badge_percent?: number;
    indicator_percent?: number;
    histogram_mode?: string;
    tooltip_histogram_mode?: string;
  };
  /** Min narrative-moment posterior below which a moment label is shown dimmed + "(uncertain)". 0 = never dim. */
  moment_confidence_min?: number;
  /** Social-export crop presets surfaced to the download menu. */
  social_export?: {
    presets: { key: string; label_key: string; aspect: string }[];
  };
  /** Named darktable styles for the edited-look cull preview. Empty/absent = feature hidden. */
  cull_styles?: { name: string; label_key: string }[];
  /** Whether the "Trash rejects" cull action can succeed server-side (config allows it AND
   *  send2trash is importable). Absent/undefined reads as unavailable (fail-closed). */
  cull?: { allow_trash: boolean; trash_available: boolean };
  /** RAW rows whose stored thumbnail still comes from the pre-fix rendering.
   *  Served from the stats cache, so it is an estimate that trails the last refresh
   *  by at most one TTL — never a number to drive anything but the advisory banner. */
  render_migration?: { pending: number };
  [key: string]: unknown;
}

/** One page of `/api/similar_photos`; `message` is a machine code from
 *  `SimilarPhotosResponse` (`no_visual_features`, `no_histogram`, `no_faces`). */
type SimilarPage = Pick<components['schemas']['SimilarPhotosResponse'], 'total' | 'has_more' | 'message'> & {
  similar: Photo[];
};

/** Machine code from /similar_photos -> the translated reason shown instead of an empty grid. */
const SIMILAR_REASON_KEYS = {
  no_visual_features: I18N.similar.no_visual_features,
  no_histogram: I18N.similar.no_histogram,
  no_faces: I18N.similar.no_faces,
} as const;

/** The journal entry a batch endpoint stands for, with the value the user chose. */
const BATCH_ACTIVITY: Record<string, { kind: UserActivityKind; value: (extra: Record<string, unknown>) => unknown }> = {
  '/photos/batch_favorite': { kind: 'favorite', value: () => true },
  '/photos/batch_reject': { kind: 'reject', value: () => true },
  '/photos/batch_review': { kind: 'review', value: extra => extra['decision'] },
  '/photos/batch_rating': { kind: 'rating', value: extra => extra['rating'] ?? null },
};

type FilterReadFamily = 'types' | 'options' | 'persons' | 'ranges';

/** The lists of the open folder; a family that is missing shows the library list. */
interface FolderLists {
  prefix: string;
  types?: TypeCount[];
  cameras?: FilterOption[];
  lenses?: FilterOption[];
  tags?: FilterOption[];
  albumTags?: FilterOption[];
  persons?: PersonOption[];
  patterns?: FilterOption[];
  colorTemps?: FilterOption[];
  hueBuckets?: FilterOption[];
}

const FOLDER_FAMILIES = ['types', 'cameras', 'lenses', 'tags', 'albumTags', 'persons', 'patterns', 'colors'] as const;
type FolderFamily = typeof FOLDER_FAMILIES[number];

function toOptions(rows: [string, number][] | undefined): FilterOption[] {
  return (rows ?? []).map(([value, count]) => ({ value, count }));
}

function toAlbumTagOptions(rows: AlbumTagCount[] | undefined): FilterOption[] {
  return (rows ?? []).map(({ tag, count }) => ({ value: tag, count }));
}

function toPersons(rows: [number, string | null, number][] | undefined): PersonOption[] {
  return (rows ?? []).map(([id, name, face_count]) => ({ id, name, face_count }));
}

function toTypes(types: TypeCount[]): TypeCount[] {
  return types.filter(t => t.id).sort((a, b) => b.count - a.count);
}

@Injectable({ providedIn: 'root' })
export class GalleryStore {
  private api = inject(ApiService);
  private auth = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly pageReadCancelled = new Subject<void>();
  private readonly progressReadCancelled = new Subject<void>();
  private readonly organizationRestoredSubject = new Subject<void>();
  /** An Organization history restore landed; a view holding its own photo copy refetches it. */
  readonly organizationRestored$ = this.organizationRestoredSubject.asObservable();
  private readOwner = this.auth.identity();
  private filterReadScope = { owner: this.auth.identity(), status: this.auth.status(), token: this.auth.token };
  private readonly filterReadCancelled = new Subject<void>();
  private filterOptionsSeq = 0;
  private typeOptionsSeq = 0;
  private personOptionsSeq = 0;
  private tagOptionsSeq = 0;
  private readonly folderSeqs = new Map<FolderFamily, number>();
  /** The path prefix the folder lists were last asked for. */
  private folderPrefix = '';
  private readonly filterFamilyScopes = new Map<FilterReadFamily, typeof this.filterReadScope>();
  private listingReadsActive = true;
  private listingViewParked = false;
  private listingRefreshOwed = false;
  private listingPagesInterrupted = false;
  private reviewRefreshOwed = false;
  /** Tail-only review repairs in flight: parking one leaves the loaded prefix's offsets stale. */
  private reviewRepairsInFlight = 0;
  /** Queued or active whole-view repairs must survive parking independently of row repairs. */
  private readonly pendingViewRepairs = new Set<{ loadSeq: number; paths: string[] | null }>();
  private readonly parkedRefreshPaths = new Set<string>();
  private readonly pendingKeeperHints = new Set<string>();
  private pageReadsInFlight = 0;
  /** Concurrent paging cannot bypass an awaited repair of shifted offsets. */
  private listingPageRepairSeq: number | null = null;
  private progressReadsInFlight = 0;
  private progressRefreshOwed = false;
  private suspendedFromPath: string | null = null;
  private suspendedNavigation: number | null = null;
  private readonly assignmentHistory = inject(PersonAssignmentHistoryService);
  private albumService = inject(AlbumService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  private snackBar = inject(MatSnackBar);
  private i18n = inject(I18nService);
  private assistantChanges = inject(AssistantChangesService);
  private journal = inject(UserActivityJournal);

  private readonly reviewProgressSnapshot = signal<{
    counts: components['schemas']['ReviewProgressResponse']; identity: string; key: string;
  } | null>(null);
  /** Counts stay visible during same-scope refreshes, but never under another
   *  identity or filter scope, including before its next request starts. */
  readonly reviewProgress = computed(() => {
    const snapshot = this.reviewProgressSnapshot();
    return snapshot && snapshot.identity === this.auth.identity() && snapshot.key === this.reviewProgressKey()
      && this.pinnedPaths() === null && !this.filters().similar_to ? snapshot.counts : null;
  });
  /** Whether the review-progress banner is shown at all — a persisted viewer
   *  setting (user menu), not a per-dismissal memory: users who just browse
   *  turn it off once instead of closing the same fixture every visit. */
  readonly reviewProgressVisible = signal(readReviewProgressVisible());

  setReviewProgressVisible(visible: boolean): void {
    this.reviewProgressVisible.set(visible);
    localSettings.setItem(REVIEW_PROGRESS_VISIBLE_KEY, visible ? 'true' : 'false');
  }
  readonly reviewPercent = computed(() => {
    const progress = this.reviewProgress();
    return progress?.total ? Math.floor(100 * (progress.kept + progress.rejected) / progress.total) : 0;
  });
  private readonly bookmarkVersion = signal(0);
  readonly reviewBookmark = computed(() => {
    this.bookmarkVersion();
    reviewQueueClearVersion();
    return readReviewQueue(this.auth.identity());
  });
  private reviewProgressSeq = 0;
  private resumeSeq = 0;
  private readonly transientReviewStatus = signal(false);

  /** The review-progress scope: the full query minus paging and ordering, which never change the counts. */
  reviewProgressKey(): string {
    const scope = buildApiParams(this.filters(), this.currentAlbum()?.is_smart ?? false, this.config()?.search_threshold_default);
    for (const key of ['page', 'per_page', 'sort', 'sort_direction']) delete scope[key];
    return JSON.stringify([scope, this.currentAlbum()?.smart_filter_json, this.useSavedReviewStatus()]);
  }

  /** A review queue keeps the saved album decision scope; ordinary refinements
   *  use the visible criterion regardless of edition rights. */
  private useSavedReviewStatus(): boolean {
    const album = this.currentAlbum();
    return !!album?.is_smart && !!album.smart_filter_json
      && this.transientReviewStatus();
  }

  async startReviewQueue(): Promise<void> {
    await this.updateFilter('review_status', 'undecided', true);
  }

  /** The same full query as the grid; pagination never affects the aggregate. */
  async loadReviewProgress(): Promise<void> {
    if (this.destroyRef.destroyed) return;
    if (!this.listingReadsActive) { this.progressRefreshOwed = true; return; }
    this.syncReadOwner();
    this.progressRefreshOwed = false;
    const seq = ++this.reviewProgressSeq;
    this.progressReadCancelled.next();
    const identity = this.auth.identity();
    const key = this.reviewProgressKey();
    const previous = this.reviewProgressSnapshot();
    if (previous?.identity !== identity || previous?.key !== key) this.reviewProgressSnapshot.set(null);
    if (this.pinnedPaths() !== null || this.filters().similar_to) {
      this.reviewProgressSnapshot.set(null);
      return;
    }
    const params = buildApiParams(this.filters(), this.currentAlbum()?.is_smart ?? false, this.config()?.search_threshold_default);
    const album = this.currentAlbum();
    if (album?.is_smart && album.smart_filter_json) {
      try {
        const saved = JSON.parse(album.smart_filter_json).review_status;
        const status = this.useSavedReviewStatus() ? saved : this.filters().review_status;
        if (status) params['scope_review_status'] = status;
      } catch { return; }
    }
    this.progressReadsInFlight++;
    try {
      const progress = await firstValueFrom(this.api.get<components['schemas']['ReviewProgressResponse']>('/photos/review_progress', params).pipe(
        takeUntil(this.progressReadCancelled), finalize(() => this.progressReadsInFlight--),
      ));
      if (seq === this.reviewProgressSeq && identity === this.auth.identity() && key === this.reviewProgressKey()) {
        this.reviewProgressSnapshot.set({ counts: progress, identity, key });
      }
    } catch {
      // A current failed read has no fresh denominator; superseded/cancelled reads cannot clear a newer one.
      if (seq === this.reviewProgressSeq && identity === this.auth.identity() && key === this.reviewProgressKey()) {
        this.reviewProgressSnapshot.set(null);
      }
    }
  }

  /** Restore this browser's queue and return its first remaining photo, skipping deleted/decided rows. */
  async continueReview(ownsView: () => boolean = () => true): Promise<string | null> {
    const queue = this.reviewBookmark();
    if (!queue || !ownsView()) return null;
    const seq = ++this.resumeSeq;
    const identity = this.auth.identity();
    const loadSeq = this._loadSeq;
    const originKey = this.filterKey();
    const live = () => seq === this.resumeSeq && ownsView() && identity === this.auth.identity();
    let album: Album | null = null;
    if (queue.filters.album_id) {
      try { album = await firstValueFrom(this.albumService.get(+queue.filters.album_id)); }
      catch {
        if (live() && loadSeq === this._loadSeq) this.notifyActionFailed();
        return null;
      }
    }
    if (!live() || loadSeq !== this._loadSeq || originKey !== this.filterKey()) return null;
    const restored = this.restoreQueueScope(queue.filters, album);
    if (!restored) return null;
    await this.applyQueue(queue.filters.album_id, album, restored, seq);
    if (!live()) return null;
    const scopeKey = this.filterKey();
    const acceptsResume = () => seq === this.resumeSeq && ownsView() && scopeKey === this.filterKey();
    const loading = this.loadPhotos(acceptsResume);
    const expected = this._loadSeq;
    await loading;
    if (expected !== this._loadSeq || !acceptsResume() || identity !== this.auth.identity()) return null;
    const first = this.photos()[0]?.path ?? null;
    this.focusedPath.set(first);
    return first;
  }

  /** Filters to resume with: the bookmark's own, or its album's current saved scope. Null (after telling the user) when that scope can no longer resume. */
  private restoreQueueScope(bookmarked: GalleryFilters, album: Album | null): GalleryFilters | null {
    if (!album) return bookmarked;
    // Album criteria can change after bookmarking: the current saved scope wins.
    const base = { ...DEFAULT_FILTERS, per_page: bookmarked.per_page, sort: bookmarked.sort, sort_direction: bookmarked.sort_direction,
      hide_blinks: bookmarked.hide_blinks, hide_bursts: bookmarked.hide_bursts, hide_duplicates: bookmarked.hide_duplicates,
      hide_brackets: bookmarked.hide_brackets, hide_panoramas: bookmarked.hide_panoramas, hide_rejected: bookmarked.hide_rejected };
    let restored: GalleryFilters;
    try {
      restored = applySavedAlbumFilters(base, album.smart_filter_json ?? '{}', String(album.id));
    } catch { this.notifyActionFailed(); return null; }
    if (restored.review_status && restored.review_status !== 'undecided') {
      this.notifyActionFailed();
      return null;
    }
    return restored;
  }

  /** Reset the view to the restored undecided queue scope and sync the URL. */
  private async applyQueue(albumId: string | undefined, album: Album | null, restored: GalleryFilters, seq: number): Promise<void> {
    this.cancelRangeLoad();
    this.clearSelection();
    this.transientReviewStatus.set(true);
    this.currentAlbum.set(album);
    this.replaceFilters({ ...restored, review_status: 'undecided', album_id: albumId || '0', page: 1 });
    // Keep the current component mounted; album_id in the URL also supports reload.
    await this.router.navigate([], {
      queryParams: { ...this.galleryQueryParams(), album_id: this.filters().album_id || '0' },
      replaceUrl: true,
      state: { [REVIEW_RESUME_NAVIGATION]: seq },
    });
  }

  // --- State signals ---
  readonly filters = signal<GalleryFilters>({ ...DEFAULT_FILTERS });
  readonly currentAlbum = signal<Album | null>(null);
  readonly temporaryReviewQueue = this.transientReviewStatus.asReadonly();

  async restoreAlbumRules(filters: GalleryFilters): Promise<void> {
    this.transientReviewStatus.set(false);
    const before = this.filters();
    this.filters.set({ ...filters, page: 1 });
    this.journalFilters(before, this.filters());
    this.cancelRangeLoad(); this.syncUrl();
    await this.loadPhotos();
  }
  readonly initializing = signal(false);
  /** Bumped each time the gallery page initialises, so a caller that navigated to it can await a real mount rather than a delay. */
  readonly galleryMounts = signal(0);
  private rangeLoadTimer: ReturnType<typeof setTimeout> | null = null;
  private rangeLoadCurrent: (() => boolean) | null = null;
  readonly photos = signal<Photo[]>([]);
  /** Number of display items, used only for paging/layout. */
  readonly total = signal(0);
  private readonly matchingPhotoTotal = signal<number | null>(null);
  /** Individual matching photos, including folded members. Optional on non-gallery feeds. */
  readonly photoTotal = computed(() => this.matchingPhotoTotal() ?? this.total());
  readonly collapseStacks = signal(readStackCollapse());

  async toggleStackCollapse(): Promise<void> {
    this.collapseStacks.update(value => !value);
    localSettings.setItem('facet_collapse_stacks', this.collapseStacks() ? 'on' : 'off');
    await this.loadPhotos();
  }

  private listingParams(f: GalleryFilters = this.filters()): Record<string, string | number | boolean> {
    return { ...buildApiParams(f, this.currentAlbum()?.is_smart ?? false, this.config()?.search_threshold_default),
      collapse_stacks: this.collapseStacks() ? '1' : '0' };
  }

  private setTotals(response: { total: number; photo_total?: number | null }): void {
    this.total.set(response.total);
    this.matchingPhotoTotal.set(response.photo_total ?? null);
  }

  private readonly listedAlbum = signal<string | null>('');
  /** The album the rows were loaded for, '' for none and null for an explicit photo list. The filters and
   *  `currentAlbum` cannot tell: another page resets the first, a failed album read leaves the second empty. */
  readonly listedAlbumId = this.listedAlbum.asReadonly();

  /** Forget the listing another view left behind. Rows, both totals, the hidden-photos summary and the
   *  selection go together, so no count, notice or batch action of the old view outlives its rows. */
  clearListing(): void {
    // A page of the old view still on its way would put its rows back.
    this.cancelListingReads();
    this.dropSelection();
    this.photos.set([]);
    this.setTotals({ total: 0 });
    this.hiddenSummary.set(EMPTY_HIDDEN_SUMMARY);
  }

  readonly loading = signal(false);
  /** Invalidates timeline snapshots for changes that can affect unloaded rows. */
  readonly timelineMembershipRevision = signal(0);
  /** Set when the current photo request failed; the grid stays empty rather than
   *  silently reinstating the previous view's photos. Cleared on every new load. */
  readonly loadError = signal(false);
  /** i18n key explaining a load error the server diagnosed (e.g. a source photo
   *  with nothing to compare), shown instead of the generic failure message. */
  readonly loadErrorKey = signal<string | undefined>(undefined);
  private _loadSeq = 0;
  private pageAppendSeq: number | null = null;
  isPageAppending(): boolean { return this.loading() && this.pageAppendSeq === this._loadSeq; }
  /** In-place refreshes run one after another so batches land in arrival order; a failure never blocks the next. */
  private refreshChain: Promise<void> = Promise.resolve();
  /** A null batch arrived while a page fetch was in flight: `nextPage` runs the view refetch when it completes. */
  private viewRefreshOwed = false;
  /** False until the gallery has asked for photos once: a write seen from /culling or /stats must not load it. */
  private loadedOnce = false;
  /**
   * An explicit, ordered photo list shown in place of the filtered view (set by the
   * assistant's `ui_show_photos`). Deliberately NOT a GalleryFilters key: it never reaches
   * the URL, a smart album or buildApiParams. `loadPhotos` clears it unless `showPaths`
   * raised `pinnedLoad`, so every filter writer that reloads also drops the pin.
   */
  readonly pinnedPaths = signal<string[] | null>(null);
  /** Requested paths the server did not return for the current pin (invisible, unknown). */
  readonly pinnedMissing = signal<string[]>([]);
  private pinnedLoad = false;
  /**
   * The photo the keyboard cursor last stood on, mirrored by the gallery's `setCursor` for
   * `ui_get_context`. Unlike the cursor it survives the window losing focus (the user switching to
   * the agent), and goes only when its photo leaves the list or the cursor is dropped on purpose.
   * Hover never sets it.
   */
  readonly focusedPath = signal<string | null>(null);
  readonly hasMore = signal(false);
  readonly config = signal<ViewerConfig | null>(null);
  // On a phone the drawer is a full-screen overlay, so a state saved on a wide screen must not reopen it over the grid.
  readonly filterDrawerOpen = signal(
    localSettings.getItem(DRAWER_STATE_KEY) === 'true'
    && (typeof window.matchMedia !== 'function' || window.matchMedia(`(min-width: ${DEFAULT_BREAKPOINT_PX}px)`).matches),
  );
  readonly slideshowActive = signal(false);
  readonly cardWidth = signal(parseInt(localSettings.getItem(CARD_WIDTH_KEY) ?? '', 10) || 0);
  /** The width thumbnails are requested for. While the size slider moves it stays put: each new size is a new request for every card. */
  readonly thumbnailWidth = signal(this.cardWidth());
  readonly galleryMode = signal<GalleryMode>(parseGalleryMode(localSettings.getItem(GALLERY_MODE_KEY)));
  /** Row-windowed rendering for large galleries; 'off' opts back into full DOM rendering. */
  readonly virtualScroll = signal(localSettings.getItem('facet_virtual_scroll') !== 'off');

  // Hidden-photo summary (populated from /photos response)
  readonly hiddenSummary = signal<HiddenSummary>(EMPTY_HIDDEN_SUMMARY);

  /** The gallery's EFFECTIVE hide-toggle state as explicit '1'/'0' wire strings —
   *  see buildViewFilterParams. Consumers that fetch independently of the gallery
   *  grid (timeline, folders, type counts) read this rather than re-deriving it,
   *  so they stay in sync with whatever the user has actually toggled. The custom
   *  `equal` keeps this signal stable across unrelated filter churn (camera, page,
   *  sort…), so effects that depend on it only re-fire when a hide toggle changes. */
  readonly viewFilterParams = computed(
    () => buildViewFilterParams(this.filters()),
    { equal: viewFilterParamsEqual },
  );

  /**
   * The hide toggles as they stood before "Show all" cleared them.
   *
   * View state, not a filter: "Show all" used to be one-way, so peeking at the
   * blinks and burst frames a filter was holding back meant walking to the
   * sidebar and re-ticking boxes from memory. Lives on the store (rather than a
   * single component) because both the gallery banner and the timeline's
   * reachability banner offer the same show-all/restore affordance.
   */
  readonly hiddenFiltersStash = signal<HiddenFilterFlags | null>(null);

  // --- View snapshot for back-navigation restoration ---
  readonly viewSnapshot = signal<{ scrollTop: number; albumId: string | null; filterKey: string; photoSession: string } | null>(null);

  /** Cheap equality token for the current query state (or an explicit candidate filter set). */
  filterKey(f: GalleryFilters = this.filters()): string {
    return JSON.stringify(this.listingParams(f));
  }

  // --- Selection state (store-level so it survives navigation and is visible to services) ---
  //
  // Two scopes, because the gallery paginates. A 'paths' selection names
  // photos and survives photo navigation, but a different query clears it. A 'view'
  // selection names the VIEW: nothing is enumerated, mutations send the filter
  // and the server derives the rows, which is what makes "select all" mean all
  // 650 rather than the 64 fetched so far. `excludedPaths` carries the few the
  // user then unticked.
  readonly selectedPaths = signal<Set<string>>(new Set());
  readonly selectionScope = signal<SelectionScope>('paths');
  /** Photos unticked out of a 'view'-scoped selection. Always empty under 'paths'. */
  readonly excludedPaths = signal<Set<string>>(new Set());
  private lastSelectedIndex = -1;
  private bottomSelectionRequest = 0;

  readonly selectionCount = computed(() =>
    this.viewScopeSelected()
      ? Math.max(0, this.photoTotal() - this.excludedPaths().size)
      : this.selectedPaths().size,
  );

  /** True while the selection means "every photo the current filters match". */
  readonly viewScopeSelected = computed(() => this.selectionScope() === 'view');

  /**
   * Whether the current view can be handed to the server AS a filter.
   *
   * `similar_to` ranks server-side outside the gallery's WHERE clause, and the
   * filter-scoped endpoints (cull, export, writes, select_bottom_percent) do not
   * know `semantic_q`: no payload reproduces either, so a 'view'-scoped
   * selection under either would quietly stand for a different set of photos
   * than the one on screen. Select-all falls back to the loaded photos there —
   * a shortcut that does less is still better than one that no-ops.
   */
  readonly canScopeSelectionToView = computed(() => {
    const f = this.filters();
    return !f.similar_to && !f.semanticQuery && this.pinnedPaths() === null;
  });

  /** The loaded photos the selection covers, in grid order — either scope. */
  readonly selectedLoadedPaths = computed(() => {
    if (this.viewScopeSelected()) {
      const excluded = this.excludedPaths();
      return this.photos().filter(p => !excluded.has(p.path)).map(p => p.path);
    }
    const selected = this.selectedPaths();
    return this.photos().filter(p => selected.has(p.path)).map(p => p.path);
  });

  /**
   * Toggle a photo's selection; shift-click extends from the last selected index.
   *
   * Under 'view' scope the sets are mirrored: everything is already selected,
   * so what a click builds is the EXCLUSION list.
   */
  toggleSelection(photo: Photo, event?: MouseEvent): void {
    const photos = this.photos();
    const clickedIndex = photos.findIndex(p => p.path === photo.path);
    const target = this.viewScopeSelected() ? this.excludedPaths : this.selectedPaths;
    const next = new Set(target());

    if (event?.shiftKey && this.lastSelectedIndex >= 0 && clickedIndex >= 0) {
      const start = Math.min(this.lastSelectedIndex, clickedIndex);
      const end = Math.max(this.lastSelectedIndex, clickedIndex);
      for (let i = start; i <= end; i++) {
        next.add(photos[i].path);
      }
    } else if (next.has(photo.path)) {
      next.delete(photo.path);
    } else {
      next.add(photo.path);
    }

    if (clickedIndex >= 0) this.lastSelectedIndex = clickedIndex;
    target.set(next);
  }

  /**
   * Select everything.
   *
   * From an EMPTY selection that means the whole filtered view, and it costs no
   * request: the filter set the grid was already fetched with is the selection.
   * From a partial one it widens to the loaded photos only — which is what the
   * button in the selection bar reads as — and the bar then offers the
   * escalation to the whole view explicitly rather than taking it silently.
   */
  selectAll(): void {
    // Already view-scoped: "select all" can only mean re-ticking whatever was
    // unticked. Falling through would DESELECT the view down to the loaded page.
    const meansEverything = this.viewScopeSelected() || this.selectionCount() === 0;
    if (meansEverything && this.canScopeSelectionToView()) {
      this.selectWholeView();
      return;
    }
    this.selectAllLoaded();
  }

  /** Select every currently loaded photo, as an explicit path set. */
  selectAllLoaded(): void {
    this.selectionScope.set('paths');
    this.excludedPaths.set(new Set());
    this.selectedPaths.set(new Set(this.photos().map(p => p.path)));
  }

  /** Select the whole filtered view without enumerating it. Makes no request. */
  selectWholeView(): void {
    this.selectedPaths.set(new Set());
    this.excludedPaths.set(new Set());
    this.selectionScope.set('view');
    this.lastSelectedIndex = -1;
  }

  /**
   * Swap the selection for its complement. Three cases, none of them a request:
   *
   * - Empty selection: the complement of nothing is everything, and everything
   *   is the filter — not the page of it that happens to be loaded. This is the
   *   case the old "deliberately bounded to what is loaded" note got wrong once
   *   the view outgrew a page.
   * - 'view' scope: the complement of "all but these" is "these", which the
   *   exclusion list already spells out exactly.
   * - A partial 'paths' selection: the complement over the LOADED photos, and
   *   still deliberately bounded there. Inverting a hand-picked keep list is
   *   the "pick the keepers, invert, reject" move, and it must not reach photos
   *   the user never looked at.
   */
  invertSelection(): void {
    if (this.viewScopeSelected()) {
      const excluded = this.excludedPaths();
      this.selectionScope.set('paths');
      this.excludedPaths.set(new Set());
      this.selectedPaths.set(new Set(excluded));
      this.lastSelectedIndex = -1;
      return;
    }
    const selected = this.selectedPaths();
    if (selected.size === 0 && this.canScopeSelectionToView()) {
      this.selectWholeView();
      return;
    }
    this.selectedPaths.set(new Set(
      this.photos().filter(p => !selected.has(p.path)).map(p => p.path),
    ));
    this.lastSelectedIndex = -1;
  }

  /**
   * Capture the exact selection generation, including a newer same-content selection.
   * `restore` re-selects `paths` (Undo) only while the empty selection `clear` left is untouched.
   */
  captureSelectionClear(paths: readonly string[]): { clear: () => void; restore: () => void } {
    const owner = this.auth.identity();
    const selected = this.selectedPaths();
    const eligible = !this.viewScopeSelected() && selected.size === paths.length && paths.every(path => selected.has(path));
    let cleared: ReadonlySet<string> | null = null;
    return {
      clear: () => {
        if (!eligible || owner !== this.auth.identity() || this.viewScopeSelected() || this.selectedPaths() !== selected) return;
        this.clearSelection();
        cleared = this.selectedPaths();
      },
      restore: () => {
        if (cleared && owner === this.auth.identity() && !this.viewScopeSelected() && this.selectedPaths() === cleared) this.restoreSelection(paths);
      },
    };
  }

  clearSelection(): void {
    this.selectedPaths.set(new Set());
    this.excludedPaths.set(new Set());
    this.selectionScope.set('paths');
    this.lastSelectedIndex = -1;
  }

  /** Bumped each time a view change drops the selection, so the gallery can drop its own selection affordance with it. */
  readonly viewChangeClears = signal(0);
  private lastViewKey: string | null = null;

  /** What the loaded photos are a view of: the query without sort or paging, which reorder or slice the same set. */
  private viewKey(pinned: boolean): string {
    if (pinned) return 'pinned';
    const query = buildApiParams(
      this.filters(), this.currentAlbum()?.is_smart ?? false, this.config()?.search_threshold_default);
    for (const key of ['page', 'per_page', 'sort', 'sort_direction']) delete query[key];
    return JSON.stringify(query);
  }

  /**
   * A selection names photos of the view it was made in, so a different view drops it: a hidden
   * selection would still be the target of the next batch action. A reload of the same view keeps it.
   */
  private dropSelectionOnViewChange(pinned: boolean, rebuild: boolean): void {
    const key = this.viewKey(pinned);
    // A rebuild keeps the rows on screen: it refreshes the same view, never replaces it.
    const changed = !rebuild && this.lastViewKey !== null && key !== this.lastViewKey;
    this.lastViewKey = key;
    if (!changed) {
      this.resetViewScope();
      return;
    }
    this.dropSelection();
  }

  /** Drop the selection because its view is gone, and say so. */
  private dropSelection(): void {
    const hadSelection = this.selectedPaths().size > 0 || this.viewScopeSelected();
    this.clearSelection();
    this.viewChangeClears.update(n => n + 1);
    if (hadSelection) {
      this.snackBar.open(this.i18n.t(I18N.gallery.selection.cleared_by_view), '', { duration: 5000, verticalPosition: 'top' });
    }
  }

  /**
   * Drop a 'view'-scoped selection.
   *
   * A view selection names the view, so it must not outlive a reload that
   * left the query alone but changed what "the view" means (a refresh that
   * rebuilt the rows). A different view drops every selection first, in
   * dropSelectionOnViewChange(). Pagination (nextPage) deliberately does not
   * reset: appending a page does not change what the view is.
   */
  private resetViewScope(): void {
    if (this.viewScopeSelected()) this.clearSelection();
  }

  /** Restore a previously captured selection (used by undo). */
  restoreSelection(paths: Iterable<string>): void {
    this.selectionScope.set('paths');
    this.excludedPaths.set(new Set());
    this.selectedPaths.set(new Set(paths));
  }

  /**
   * The current view as the filter payload the server accepts in place of a
   * path list. Null when the view cannot be expressed as one.
   *
   * Every value is stringified because this same shape travels as a query
   * string on `GET /photos`, where `ApiService` runs it through `String()` —
   * and the server's `GalleryParams` types the hide toggles as `str`, so a raw
   * JSON `true` in a POST body would 422 where `'true'` parses.
   */
  filterPayload(): Record<string, string> | null {
    if (!this.canScopeSelectionToView()) return null;
    const params = buildApiParams(this.filters(), this.currentAlbum()?.is_smart ?? false, this.config()?.search_threshold_default);
    return Object.fromEntries(Object.entries(params).map(([k, v]) => [k, String(v)]));
  }

  /**
   * How many photos the current filters match, across every page.
   *
   * Asked of the server rather than read off `total()`: a whole-view mutation
   * is about to change rows the user cannot see, so the number it is confirmed
   * against must not be whichever page response happened to land last.
   */
  async countInView(): Promise<number | null> {
    const params = this.filterPayload();
    if (!params) return null;
    try {
      const res = await firstValueFrom(this.api.get<PhotoCountResponse>('/photos/count', params));
      return res.total;
    } catch {
      this.notifyActionFailed();
      return null;
    }
  }

  /**
   * Every path the current filters match, minus the excluded ones.
   *
   * The on-demand escape hatch for the handful of actions that genuinely need
   * strings client-side (copy filenames, download, add to album) — never for
   * selection, which is the whole point of the 'view' scope: this costs one
   * response covering the entire filtered set.
   *
   * The server refuses rather than truncates past its own cap (412, the shape
   * `/api/cull/apply` and `/api/export/sidecars` already use), because half a
   * view silently copied or added to an album is worse than none. Say so in
   * those words: "action failed" reads as a bug the user cannot act on, while
   * "too many photos" names the filter as the way out.
   */
  async pathsInView(): Promise<string[] | null> {
    const params = this.filterPayload();
    if (!params) return null;
    try {
      const res = await firstValueFrom(
        this.api.get<PhotoPathsResponse>('/photos/paths', params),
      );
      const excluded = this.excludedPaths();
      return res.paths.filter(p => !excluded.has(p));
    } catch (err) {
      if (err instanceof HttpErrorResponse && err.status === 412) {
        this.snackBar.open(
          this.i18n.t(I18N.gallery.selection.paths_too_many), '', { duration: 5000 },
        );
      } else {
        this.notifyActionFailed();
      }
      return null;
    }
  }

  // Filter options
  readonly types = signal<TypeCount[]>([]);
  readonly cameras = signal<FilterOption[]>([]);
  readonly lenses = signal<FilterOption[]>([]);
  readonly tags = signal<FilterOption[]>([]);
  /** Album (organisation) tags, library-wide: the tag picker's own group. */
  readonly albumTags = signal<FilterOption[]>([]);
  /** Bumped after a tag write, so the album's Set and Photographer options are read again. */
  readonly tagsRevision = signal(0);
  readonly persons = signal<PersonOption[]>([]);
  readonly patterns = signal<FilterOption[]>([]);
  readonly colorTemps = signal<FilterOption[]>([]);
  readonly hueBuckets = signal<FilterOption[]>([]);
  readonly metricRanges = signal<Record<string, MetricDistribution>>({});

  private readonly folderLists = signal<FolderLists | null>(null);
  private readonly activeFolderLists = computed(() => {
    const lists = this.folderLists();
    return lists && lists.prefix === this.filters().path_prefix ? lists : null;
  });
  /** What the filter sidebar offers: the open folder's lists, else the library's. */
  readonly shownTypes = computed(() => this.activeFolderLists()?.types ?? this.types());
  readonly shownCameras = computed(() => this.activeFolderLists()?.cameras ?? this.cameras());
  readonly shownLenses = computed(() => this.activeFolderLists()?.lenses ?? this.lenses());
  readonly shownTags = computed(() => this.activeFolderLists()?.tags ?? this.tags());
  readonly shownAlbumTags = computed(() => (this.activeFolderLists()?.albumTags ?? this.albumTags()).filter(tag => tag.count > 0));
  /** The chosen tag is an album tag, so its field and its chip read "Album tag", not "Tag". */
  readonly selectedTagIsAlbumTag = computed(() => {
    const tag = this.filters().tag;
    return !!tag && this.albumTags().some(t => t.value === tag);
  });
  readonly shownPersons = computed(() => this.activeFolderLists()?.persons ?? this.persons());
  readonly shownPatterns = computed(() => this.activeFolderLists()?.patterns ?? this.patterns());
  readonly shownColorTemps = computed(() => this.activeFolderLists()?.colorTemps ?? this.colorTemps());
  readonly shownHueBuckets = computed(() => this.activeFolderLists()?.hueBuckets ?? this.hueBuckets());
  /** Every person whose name is known: the library list is cut, so a folder can hold others. */
  readonly knownPersons = computed(() => {
    const library = this.persons();
    const ids = new Set(library.map(p => p.id));
    return [...library, ...(this.activeFolderLists()?.persons ?? []).filter(p => !ids.has(p.id))];
  });

  /** The same ranges keyed by the photo field they describe, for placing one photo's value. */
  readonly metricRangesByColumn = computed(() => {
    const out: Record<string, MetricDistribution> = {};
    for (const range of Object.values(this.metricRanges())) {
      // star_rating's range is the global column, while a photo shows the viewer's own rating.
      if (range.column && range.column !== 'star_rating') out[range.column] = range;
    }
    return out;
  });

  /** Reverse-geocoded place name for the active GPS filter. */
  readonly gpsLocationName = signal('');

  private readonly gpsCoords = computed(() => {
    const f = this.filters();
    return f.gps_lat && f.gps_lng ? `${f.gps_lat},${f.gps_lng}` : '';
  });

  private _gpsLocationSeq = 0;

  private gpsLocationEffect = effect(() => {
    const coords = this.gpsCoords();
    const seq = ++this._gpsLocationSeq;
    if (!coords) {
      this.gpsLocationName.set('');
      return;
    }
    const [lat, lng] = coords.split(',');
    firstValueFrom(this.api.get<{ display_name: string }>('/filter_options/location_name', { lat, lng }))
      .then(res => {
        if (seq !== this._gpsLocationSeq) return;
        this.gpsLocationName.set(res.display_name || `${(+lat).toFixed(2)}, ${(+lng).toFixed(2)}`);
      })
      .catch(() => {
        if (seq !== this._gpsLocationSeq) return;
        this.gpsLocationName.set(`${(+lat).toFixed(2)}, ${(+lng).toFixed(2)}`);
      });
  });

  // --- Computed ---
  readonly activeFilterCount = computed(() => countActiveFilters(this.filters()));

  constructor() {
    this.destroyRef.onDestroy(() => { this.cancelRangeLoad(); this.cancelListingReads(); this.filterReadCancelled.next(); });
    effect(() => {
      const owner = this.auth.identity();
      this.auth.status();
      untracked(() => {
        this.syncReadOwner(owner);
        this.syncFilterReadScope();
        const status = this.auth.status();
        if (!status || !status.authenticated && status.login_password_required) return;
        // Types also feed the Weight Tuning header picker, so they refresh off the gallery too.
        if (this.needsFilterRefresh('types')) void this.loadTypeCounts();
        if (this.listingReadsActive && !this.listingViewParked) {
          if (this.needsFilterRefresh('options')) void this.loadFilterOptions();
          else if (this.needsFilterRefresh('persons')) void this.reloadPersonOptions();
        }
        if (this.needsFilterRefresh('ranges')) void this.ensureMetricRanges();
      });
    });
    effect(() => { this.auth.identity(); untracked(() => this.clearForeignReviewedPhotos()); });
    this.router.events.pipe(takeUntilDestroyed()).subscribe(event => {
      // Navigation 1 opens the page; a gallery reached by a later one reads a fresh config.
      if (event instanceof NavigationStart && event.id > 1) this.startupConfig = null;
      if (event instanceof NavigationStart && pathOf(event.url) !== pathOf(this.router.url)) {
        this.suspendedFromPath = pathOf(this.router.url);
        this.suspendedNavigation = event.id;
        this.pauseListingReads();
      }
      if ((event instanceof NavigationEnd || event instanceof NavigationCancel || event instanceof NavigationError)
        && event.id === this.suspendedNavigation) {
        // A wildcard redirect can retain the attached gallery without outlet attach.
        const attachedGallery = !this.listingViewParked;
        const returned = !(event instanceof NavigationEnd)
          || (this.suspendedFromPath === '/' && pathOf(event.urlAfterRedirects) === '/');
        this.suspendedNavigation = null;
        this.suspendedFromPath = null;
        if (attachedGallery && returned) void this.resumeListingReads();
      }
      if (event instanceof NavigationStart
        && this.router.currentNavigation?.()?.extras?.state?.[REVIEW_RESUME_NAVIGATION] !== this.resumeSeq) this.resumeSeq++;
    });
    this.assistantChanges.batch$.pipe(takeUntilDestroyed()).subscribe(batch => void this.refreshPaths(batch.paths));
  }

  /** Re-fetch viewer config (features + edition/identity flags) WITHOUT re-applying
   *  filter defaults — used after an auth identity change (login, edition grant or
   *  drop) so config-derived UI reflects the new rights without clobbering the
   *  user's active filters. */
  async refreshConfig(): Promise<void> {
    this.startupConfig = null;
    try {
      this.config.set(await this.fetchConfig());
    } catch {
      // Keep the existing config on failure.
    }
  }

  private configLoadSequence = 0;
  /** The config read the page load started. The first gallery to mount takes it over instead of
   *  repeating it; a different session, a config refresh or a later navigation drops it. */
  private startupConfig: { owner: string; token: string | null; read: Promise<ViewerConfig> } | null = null;

  private fetchConfig(): Promise<ViewerConfig> {
    return firstValueFrom(this.api.get<ViewerConfig>('/config'));
  }

  /** Load defaults only while this caller and request still own initialization. */
  async loadConfig(acceptResult: () => boolean = () => true, { startup = false }: { startup?: boolean } = {}): Promise<boolean> {
    if (!acceptResult()) return false;
    const sequence = ++this.configLoadSequence;
    const owner = this.auth.identity(), token = this.auth.token;
    const current = () => sequence === this.configLoadSequence && !this.destroyRef.destroyed
      && owner === this.auth.identity() && token === this.auth.token && acceptResult();
    if (!current()) return false;
    this.transientReviewStatus.set(this.route.snapshot.queryParams['review_queue'] === '1');
    // loadConfig replaces `filters` wholesale, so an explicit list shown under the old ones is stale.
    this.pinnedPaths.set(null);
    const shared = this.startupConfig;
    this.startupConfig = null;
    const read = shared && shared.owner === owner && shared.token === token
      ? shared.read.catch(() => this.fetchConfig())
      : this.fetchConfig();
    if (startup) this.startupConfig = { owner, token, read };
    try {
      const cfg = await read;
      if (!current()) return false;
      this.config.set(cfg);

      // Initialize card width from localStorage or config default
      if (!this.cardWidth()) {
        const defaultPx = cfg.display?.thumbnail_slider?.default_px ?? cfg.display?.card_width_px ?? 168;
        this.applyCardWidth(defaultPx);
      }

      // Initialize gallery mode from localStorage or config default
      if (!localSettings.getItem(GALLERY_MODE_KEY) && cfg.defaults?.gallery_mode) {
        this.galleryMode.set(parseGalleryMode(cfg.defaults.gallery_mode));
      }

      // Apply config defaults to filters, then overlay localStorage display options, then URL params
      const defaults = cfg.defaults;
      const storedDisplay = loadDisplayOptionsFromStorage();
      // The sort the user last picked in the sort control (localStorage, see
      // setUserSort) seeds the base, under the URL: "sort how I used to" beats
      // "sort how the config says", and a shared link's own sort beats both.
      // Relevance is never remembered: it means nothing without a query.
      const defaultSort = defaults?.sort || 'aggregate';
      const lastSort = localSettings.getItem(LAST_SORT_KEY) ?? '';
      const rememberedSort = lastSort && lastSort !== defaultSort && lastSort !== RELEVANCE_SORT ? lastSort : '';
      const base: GalleryFilters = {
        ...DEFAULT_FILTERS,
        per_page: cfg.pagination?.default_per_page ?? 64,
        // No `?? 0.15` fallback: a client-side default would silently diverge
        // from the server's calibrated per-model value the moment the two
        // disagreed. A MISSING field resolves to '' rather than a guess, which
        // is what makes /search omit `threshold` and resolve its own.
        search_threshold: seededSearchThreshold(cfg.search_threshold_default),
        sort: rememberedSort || defaultSort,
        sort_direction: defaults?.sort_direction ?? 'DESC',
        type: defaults?.type ?? '',
        hide_details: storedDisplay.hide_details ?? (defaults?.hide_details ?? true),
        tile_fit: storedDisplay.tile_fit ?? 'square',
        tooltip_mode: storedDisplay.tooltip_mode ?? (defaults?.tooltip_mode ?? 'panel'),
        panel_activation: storedDisplay.panel_activation ?? (defaults?.panel_activation ?? 'both'),
        hide_blinks: storedDisplay.hide_blinks ?? (defaults?.hide_blinks ?? true),
        hide_bursts: storedDisplay.hide_bursts ?? (defaults?.hide_bursts ?? true),
        hide_duplicates: storedDisplay.hide_duplicates ?? (defaults?.hide_duplicates ?? true),
        hide_brackets: storedDisplay.hide_brackets ?? (defaults?.hide_brackets ?? true),
        hide_panoramas: storedDisplay.hide_panoramas ?? (defaults?.hide_panoramas ?? true),
        hide_rejected: storedDisplay.hide_rejected ?? (defaults?.hide_rejected ?? true),
        favorites_only: storedDisplay.favorites_only ?? false,
        is_monochrome: storedDisplay.is_monochrome ?? false,
      };

      // Overlay query params
      const params = this.route.snapshot.queryParams;
      const merged = applyQueryParams(base, params);
      this.replaceFilters(merged);
    } catch {
      // An obsolete failure must not replace a newer visit with defaults.
      if (!current()) return false;
      const params = this.route.snapshot.queryParams;
      this.replaceFilters(applyQueryParams({ ...DEFAULT_FILTERS }, params));
    }
    return true;
  }

  /** Install the filters of another view. The old one's lift goes: restoring it would write over their own choice. */
  private replaceFilters(filters: GalleryFilters): void {
    this.lifted = null;
    this.filters.set(filters);
  }

  private syncReadOwner(owner = this.auth.identity()): void {
    if (owner === this.readOwner) return;
    this.readOwner = owner;
    this.bottomSelectionRequest++;
    this.cancelRangeLoad();
    this.cancelListingReads();
    this.resumeSeq++;
    this.reviewProgressSnapshot.set(null);
    this.parkedRefreshPaths.clear();
    this.pendingKeeperHints.clear();
    this.listingRefreshOwed = false;
    this.reviewRefreshOwed = false;
    this.listingPagesInterrupted = false;
    this.progressRefreshOwed = false;
  }

  /** The outlet parked this view; cancel reads without losing its rows or selection. */
  parkListingReads(): void {
    this.listingViewParked = true;
    this.pauseListingReads();
  }

  private pauseListingReads(): void {
    this.bottomSelectionRequest++;
    // Keep the committed filter edit, but defer its first-page load until Back.
    if (this.rangeLoadTimer !== null) clearTimeout(this.rangeLoadTimer);
    this.rangeLoadTimer = null;
    let loaded: Set<string> | null = null;
    for (const repair of this.pendingViewRepairs) {
      if (repair.loadSeq !== this._loadSeq) continue;
      if (repair.paths === null) this.listingRefreshOwed = true;
      else {
        loaded ??= new Set(this.photos().map(photo => photo.path));
        for (const path of repair.paths) if (loaded.has(path)) this.parkedRefreshPaths.add(path);
      }
    }
    this.listingRefreshOwed ||= this.pageReadsInFlight > 0 && !this.loading();
    this.listingPagesInterrupted ||= this.loading();
    this.reviewRefreshOwed ||= this.reviewRepairsInFlight > 0;
    this.progressRefreshOwed ||= this.progressReadsInFlight > 0;
    this.listingReadsActive = false;
    this.cancelListingReads();
  }

  /** Called by this gallery's own attach/restore, never by unrelated navigation. */
  async resumeListingReads(): Promise<void> {
    if (this.destroyRef.destroyed) return;
    this.listingViewParked = false;
    this.suspendedNavigation = null;
    if (this.listingReadsActive) return;
    this.listingReadsActive = true;
    if (this.rangeLoadCurrent) {
      if (this.rangeLoadCurrent()) { await this.loadPhotos(); return; }
      this.cancelRangeLoad();
    }
    if (!this.loadedOnce) return;
    const seq = this._loadSeq;
    const identity = this.auth.identity();
    const query = this.reviewViewKey();
    const refresh = this.listingRefreshOwed || this.reviewRefreshOwed;
    const interrupted = this.listingPagesInterrupted;
    const progress = this.progressRefreshOwed;
    const paths = [...this.parkedRefreshPaths];
    this.parkedRefreshPaths.clear();
    this.reviewRefreshOwed = false;
    this.progressRefreshOwed = false;
    this.listingRefreshOwed = false;
    this.listingPagesInterrupted = false;
    if (refresh || interrupted) {
      this.viewRefreshOwed = false;
      const previous = this.photos();
      if (interrupted && this.filters().similar_to) await this.resumeSimilarPages();
      else await this.refreshPaths(null);
      if (seq === this._loadSeq && identity === this.auth.identity() && this.filters().review_status) {
        this.rememberReviewedPhotos(previous);
      }
    } else if (paths.length) await this.refreshPaths(paths);
    else if (progress) await this.loadReviewProgress();
    if (seq !== this._loadSeq || identity !== this.auth.identity() || query !== this.reviewViewKey() || !this.listingReadsActive) return;
    const loaded = new Set(this.photos().map(photo => photo.path));
    for (const path of this.pendingKeeperHints) if (!loaded.has(path)) this.pendingKeeperHints.delete(path);
    if (this.listingReadsActive && !refresh && !interrupted) {
      void this.fetchKeeperHints([...this.pendingKeeperHints]);
    }
  }

  private photoReadAllowed(): boolean {
    return this.suspendedNavigation === null && pathOf(this.router.url) === '/photo';
  }

  private async resumeSimilarPages(whileParked = false, preserveLoaded = false): Promise<void> {
    const f = this.filters();
    const seq = this._loadSeq;
    const identity = this.auth.identity();
    const current = this.staleGuard(seq, identity, () => this.listingReadsActive || (whileParked && this.photoReadAllowed()));
    const prefix = preserveLoaded ? this.photos().slice(0, Math.min(Math.floor(this.photos().length / f.per_page), f.page - 1) * f.per_page) : [];
    const pages: SimilarPage[] = [];
    this.loading.set(true);
    try {
      for (let page = prefix.length / f.per_page; page < f.page; page++) {
        const result = await this.fetchSimilarPage(f, page * f.per_page);
        if (!current()) return;
        pages.push(result);
        if (!result.has_more) break;
      }
      const last = pages[pages.length - 1];
      this.photos.set([...prefix, ...normalisePhotoFlagsAll(pages.flatMap(page => page.similar ?? []))]);
      this.setTotals(last);
      this.hasMore.set(last.has_more);
      this.loadError.set(false);
    } catch {
      if (current()) {
        this.loadError.set(true);
        this.listingPagesInterrupted = true;
        this.listingRefreshOwed = true;
      }
    } finally {
      if (current()) this.loading.set(false);
    }
  }

  private pageRead<T>(request: Observable<T>, targeted = false): Promise<T> {
    if (!targeted) this.pageReadsInFlight++;
    return firstValueFrom(request.pipe(
      takeUntil(this.pageReadCancelled),
      finalize(() => { if (!targeted) this.pageReadsInFlight--; }),
    ));
  }

  private cancelListingReads(): void {
    // Invalidate guards before unsubscribe completes firstValueFrom's promise.
    this._loadSeq++;
    this.reviewProgressSeq++;
    this.pageReadCancelled.next();
    this.progressReadCancelled.next();
    this.loading.set(false);
  }

  /** Load photos based on current filters (replaces list) */
  async loadPhotos(acceptResult: () => boolean = () => true, { retainRows = false }: { retainRows?: boolean } = {}): Promise<void> {
    if (this.destroyRef.destroyed) return;
    this.cancelRangeLoad();
    this.syncReadOwner();
    this.listingReadsActive = true;
    this.listingViewParked = false;
    this.suspendedNavigation = null;
    this.listingRefreshOwed = false;
    this.listingPagesInterrupted = false;
    this.reviewRefreshOwed = false;
    this.parkedRefreshPaths.clear();
    this.pendingKeeperHints.clear();
    // Always load from page 1 — only nextPage() uses page > 1
    const pinned = this.pinnedLoad ? this.pinnedPaths() : null;
    this.pinnedLoad = false;
    if (!pinned) {
      this.pinnedPaths.set(null);
    }
    this.dropSelectionOnViewChange(pinned !== null, retainRows);
    this.filters.update(f => ({ ...f, page: 1 }));
    this.listedAlbum.set(pinned ? null : inAlbum(this.filters()) ? this.filters().album_id : '');
    const seq = ++this._loadSeq;
    this.pageReadCancelled.next();
    const identity = this.auth.identity();
    const fresh = this.staleGuard(seq, identity, acceptResult);
    const bookmarkVersion = reviewQueueClearVersion();
    this.loadedOnce = true;
    void this.loadReviewProgress();
    if (!retainRows) this.photos.set([]);
    this.loadError.set(false);
    this.loadErrorKey.set(undefined);
    this.loading.set(true);
    try {
      const f = this.filters();

      if (pinned) {
        const { rows, missing } = await this.fetchByPaths(pinned);
        if (!fresh()) return;
        const byPath = new Map(rows.map(photo => [photo.path, photo]));
        this.photos.set(pinned.flatMap(path => byPath.has(path) ? [byPath.get(path)!] : []));
        this.setTotals({ total: rows.length });
        this.hasMore.set(false);
        this.pinnedMissing.set(missing);
        this.hiddenSummary.set(EMPTY_HIDDEN_SUMMARY);
        return;
      }

      if (f.similar_to) {
        const res = await this.fetchSimilarPage(f, (f.page - 1) * f.per_page);
        if (!fresh()) return;
        this.photos.set(normalisePhotoFlagsAll(res.similar ?? []));
        this.setTotals(res);
        this.hasMore.set(res.has_more);
        const reasonKey = res.message ? SIMILAR_REASON_KEYS[res.message] : undefined;
        if (reasonKey) {
          this.loadErrorKey.set(reasonKey);
          this.loadError.set(true);
        }
        return;
      }

      const params = this.listingParams(f);
      const res = await this.pageRead(this.api.get<PhotosResponse>('/photos', params));
      if (!fresh()) return;
      this.photos.set(normalisePhotoFlagsAll(res.photos));
      if (f.review_status === 'undecided' && bookmarkVersion === reviewQueueClearVersion()) {
        saveReviewQueue(this.auth.identity(), f);
        this.bookmarkVersion.update(n => n + 1);
      }
      this.setTotals(res);
      this.hasMore.set(res.has_more);
      this.hiddenSummary.set(res.hidden_summary ?? EMPTY_HIDDEN_SUMMARY);
      void this.fetchKeeperHints(res.photos.map(p => p.path));
    } catch {
      if (!fresh()) return;
      this.setTotals({ total: 0 });
      this.hasMore.set(false);
      this.loadError.set(true);
    } finally {
      if (fresh()) {
        this.syncFolderLists();
        // Timeline sees one settled reload, not its transient clear and repopulation.
        this.timelineMembershipRevision.update(value => value + 1);
        this.loading.set(false);
      }
    }
  }

  /**
   * Show exactly these photos, in this order, until any filter change reloads the view.
   * Resolves with the requested paths the server did not return.
   */
  async showPaths(paths: string[]): Promise<string[]> {
    // The previous view's selection names photos this list may not hold.
    this.clearSelection();
    this.pinnedPaths.set(paths);
    this.pinnedMissing.set([]);
    this.pinnedLoad = true;
    await this.loadPhotos();
    return this.pinnedMissing();
  }

  notifyOrganizationRestored(): void { this.organizationRestoredSubject.next(); }

  /**
   * Bring the rows an assistant write changed up to date WITHOUT reloading the grid: the pin,
   * the scroll position and the selection all survive.
   * `paths` null means the write's scope is not enumerable, so the whole view is refetched and swapped
   * in when it lands. Best effort: a failed refetch leaves the rows as they are. A no-op until the
   * gallery has loaded once, so a write seen from /culling or /stats never loads it behind the user.
   */
  async refreshPaths(paths: string[] | null): Promise<void> {
    if (!this.loadedOnce || this.destroyRef.destroyed) return;
    if (paths !== null && this.readOwner === this.auth.identity() && this.pinnedPaths() === null
      && this.photos().some(photo => !!photo.stack_id)) {
      const loaded = new Set(this.photos().map(photo => photo.path));
      // A folded or offscreen member can leave the filter while its displayed
      // representative stays. Membership is private server state: refresh the
      // projected scope rather than silently discard an unknown changed path.
      if (paths.some(path => !loaded.has(path))) paths = null;
    }
    if (!this.listingReadsActive) {
      this.progressRefreshOwed = true;
      if (paths === null) this.listingRefreshOwed = true;
      else {
        const loaded = new Set(this.photos().map(photo => photo.path));
        for (const path of paths) if (loaded.has(path)) this.parkedRefreshPaths.add(path);
      }
      return;
    }
    this.syncReadOwner();
    void this.loadReviewProgress();
    const loadSeq = this._loadSeq;
    const repair = { loadSeq, paths };
    if (repair.paths !== null) {
      const loaded = new Set(this.photos().map(photo => photo.path));
      repair.paths = [...new Set(repair.paths)].filter(path => loaded.has(path));
    }
    this.pendingViewRepairs.add(repair);
    const claimedPaths = repair.paths ?? [...this.parkedRefreshPaths];
    for (const path of claimedPaths) this.parkedRefreshPaths.delete(path);
    const run = this.refreshChain.then(() => this.runRefresh(repair.paths, loadSeq, claimedPaths));
    this.refreshChain = run.catch(() => undefined);
    try { await run; }
    finally { this.pendingViewRepairs.delete(repair); }
  }

  private async runRefresh(paths: string[] | null, loadSeq: number, claimedPaths: string[]): Promise<void> {
    if (!this.claimRefresh(loadSeq)) return;
    let membershipChanged = false;
    try {
      if (paths === null) {
        if (this.pinnedPaths() !== null) await this.refreshPinnedList(loadSeq);
        else await this.refreshViewInPlace(loadSeq);
        return;
      }
      const loaded = new Set(this.photos().map(p => p.path));
      const wanted = [...new Set(paths)].filter(path => loaded.has(path));
      if (wanted.length === 0) return;
      const pinned = this.pinnedPaths() !== null;
      const f = this.filters();
      const membership = !pinned && !f.similar_to;
      const filters = membership
        ? buildByPathsFilters(f, this.currentAlbum()?.is_smart ?? false, this.config()?.search_threshold_default)
        : undefined;
      const rowsBefore = this.photos();
      const { rows, missing } = await this.fetchByPaths(wanted, filters, true);
      if (!this.claimRefresh(loadSeq)) return;
      this.mergeRows(rows);
      // A similarity view ranks outside the gallery's WHERE clause: by_paths cannot say a photo left it.
      if (pinned || membership) this.dropMissing(missing);
      const stackMembershipRemoved = rowsBefore.some(photo =>
        missing.includes(photo.path) && !!photo.stack_id && (photo.stack_count ?? 0) > 1);
      if (membership && missing.length && (this.hasMore() || stackMembershipRemoved)) {
        // Ordinary removals preserve earlier pages. A new stack representative can reorder the prefix.
        membershipChanged = true;
        await this.refreshViewInPlace(loadSeq, false, !stackMembershipRemoved);
      }
    } catch {
      // Retain failed repair debt; parking already claimed cancelled reads.
      if (this.claimRefresh(loadSeq)) {
        if (membershipChanged || paths === null) this.listingRefreshOwed = true;
        const loaded = new Set(this.photos().map(photo => photo.path));
        for (const path of paths ?? claimedPaths) if (loaded.has(path)) this.parkedRefreshPaths.add(path);
      }
    }
  }

  /** True when this refresh may land: the view was not reloaded since it started. */
  private claimRefresh(loadSeq: number): boolean {
    return loadSeq === this._loadSeq;
  }

  /** POST the paths in chunks of the server cap; `missing` is requested minus returned. */
  private async fetchByPaths(
    paths: string[],
    filters?: Record<string, string | number | boolean>,
    targeted = false,
  ): Promise<{ rows: Photo[]; missing: string[] }> {
    const chunks: string[][] = [];
    for (let i = 0; i < paths.length; i += BY_PATHS_MAX) chunks.push(paths.slice(i, i + BY_PATHS_MAX));
    const responses = await Promise.all(chunks.map(chunk => this.pageRead(
      this.api.post<{ photos: Photo[]; missing?: string[] }>('/photos/by_paths', filters ? { paths: chunk, filters } : { paths: chunk }), targeted,
    )));
    const rows = normalisePhotoFlagsAll(responses.flatMap(res => res.photos));
    const returned = new Set(rows.map(p => p.path));
    return { rows, missing: [...new Set([...paths.filter(path => !returned.has(path)), ...responses.flatMap(response => response.missing ?? [])])] };
  }

  private mergeRows(rows: Photo[]): void {
    const fresh = new Map(rows.map(p => [p.path, p] as const));
    this.photos.update(current => current.map(p => {
      const next = fresh.get(p.path);
      if (next?.logical_review && p.logical_review?.asset_id === next.logical_review.asset_id
        && p.logical_review.group_revision === next.logical_review.group_revision
        && p.logical_review.revision > next.logical_review.revision) return p;
      return next ? { ...p, ...next } : p;
    }));
  }

  /** Remove photos that are no longer part of the view, and out of the pin with them. */
  private dropMissing(missing: string[]): void {
    if (missing.length === 0) return;
    const gone = new Set(missing);
    this.removePhotos(gone, false);
    if (this.pinnedPaths() === null) return;
    this.pinnedPaths.update(current => current && current.filter(path => !gone.has(path)));
    this.pinnedMissing.update(current => [...new Set([...current, ...missing])]);
  }

  /** Refetch the whole pinned list quietly: the pin and the grid stay up until the rows swap. */
  private async refreshPinnedList(loadSeq: number): Promise<void> {
    const pinned = this.pinnedPaths() ?? [];
    if (pinned.length === 0) return;
    const { rows, missing } = await this.fetchByPaths(pinned);
    if (!this.claimRefresh(loadSeq)) return;
    const fresh = new Map(rows.map(p => [p.path, p] as const));
    const old = new Map(this.photos().map(p => [p.path, p] as const));
    this.photos.set(pinned.filter(path => fresh.has(path)).map(path => ({ ...old.get(path), ...fresh.get(path) }) as Photo));
    this.setTotals({ total: rows.length });
    this.dropMissing(missing);
  }

  /**
   * Refetch the loaded pages of a filter view and swap them in when they land. Unlike `loadPhotos`
   * this blanks nothing and leaves `selectedPaths`, `excludedPaths` and a view-scoped selection alone.
   * A similarity view keeps its rows: its membership is not a filter. A semantic search is a filter.
   */
  private async refreshViewInPlace(loadSeq: number, recovering = false, preserveLoaded = false): Promise<void> {
    if (this.filters().similar_to) {
      // A similarity view keeps its membership: refresh the rows on screen without filters and never remove one.
      const { rows } = await this.fetchByPaths(this.photos().map(p => p.path));
      if (this.claimRefresh(loadSeq)) this.mergeRows(rows);
      return;
    }
    // One re-run when the user paged mid-fetch; a page fetch in flight defers the refetch to `nextPage`.
    for (let attempt = 0; attempt < 2; attempt++) {
      if (this.loading() && !recovering) {
        this.viewRefreshOwed = true;
        return;
      }
      const f = this.filters();
      const base = this.listingParams(f);
      const prefix = preserveLoaded ? this.photos().slice(0, Math.min(Math.floor(this.photos().length / f.per_page), f.page - 1) * f.per_page) : [];
      const pages: PhotosResponse[] = [];
      for (let page = prefix.length / f.per_page + 1; page <= f.page; page++) {
        if (!this.claimRefresh(loadSeq)) return;
        pages.push(await this.pageRead(this.api.get<PhotosResponse>('/photos', { ...base, page })));
      }
      if (!this.claimRefresh(loadSeq)) return;
      if (this.filters().page !== f.page) continue;
      const last = pages[pages.length - 1];
      const rows = [...prefix, ...normalisePhotoFlagsAll(pages.flatMap(res => res.photos))];
      this.photos.set(rows);
      this.setTotals(last);
      this.hasMore.set(last.has_more);
      this.hiddenSummary.set(pages[0].hidden_summary ?? EMPTY_HIDDEN_SUMMARY);
      void this.fetchKeeperHints(rows.map(p => p.path));
      return;
    }
  }

  /** Reload what is on screen without it counting as a filter change: a pinned list stays pinned. */
  async reloadPhotos(): Promise<void> {
    this.pinnedLoad = this.pinnedPaths() !== null;
    await this.loadPhotos();
  }

  /** Drop the explicit list and reload the filtered view. */
  async clearPinned(): Promise<void> {
    if (this.pinnedPaths() === null) return;
    await this.loadPhotos();
  }

  /** Load next page and append to existing photos */
  async nextPage(acceptResult: () => boolean = () => true, { whileParked = false }: { whileParked?: boolean } = {}): Promise<void> {
    if (this.destroyRef.destroyed || (!this.listingReadsActive && !(whileParked && this.photoReadAllowed()))) return;
    this.syncReadOwner();
    if (this.listingPageRepairSeq === this._loadSeq) return;
    if (this.listingReadsActive && this.listingRefreshOwed) {
      if (this.loading()) return;
      // Repair shifted offsets once per paging action; an error leaves debt for retry.
      const seq = this._loadSeq;
      const identity = this.auth.identity();
      const query = this.filterKey();
      this.listingPageRepairSeq = seq;
      this.listingRefreshOwed = false;
      try { await this.refreshPaths(null); }
      finally { if (this.listingPageRepairSeq === seq) this.listingPageRepairSeq = null; }
      if (seq !== this._loadSeq || identity !== this.auth.identity() || query !== this.filterKey()
        || !acceptResult() || this.destroyRef.destroyed || !this.listingReadsActive
        || this.listingRefreshOwed || this.viewRefreshOwed) return;
    }
    if (!this.listingReadsActive && (this.listingPagesInterrupted || this.listingRefreshOwed)) {
      if (this.loading()) return;
      const seq = this._loadSeq;
      const identity = this.auth.identity();
      this.listingPagesInterrupted = false;
      const preserveLoaded = !this.listingRefreshOwed && !this.reviewRefreshOwed && !this.viewRefreshOwed
        && !this.parkedRefreshPaths.size;
      const previous = this.photos();
      // Claim only debt that predates this snapshot. Writes arriving during recovery
      // must remain queued for Back instead of being erased by this request's success.
      const owed = {
        listing: this.listingRefreshOwed, review: this.reviewRefreshOwed,
        view: this.viewRefreshOwed, paths: [...this.parkedRefreshPaths],
      };
      if (!preserveLoaded) {
        this.listingRefreshOwed = false;
        this.reviewRefreshOwed = false;
        this.viewRefreshOwed = false;
        this.parkedRefreshPaths.clear();
      }
      const query = this.filterKey();
      if (this.filters().similar_to) await this.resumeSimilarPages(true, preserveLoaded);
      else {
        this.loading.set(true);
        try { await this.refreshViewInPlace(seq, true, preserveLoaded); }
        catch {
          if (seq === this._loadSeq && identity === this.auth.identity()) {
            this.listingPagesInterrupted = true;
            this.listingRefreshOwed = true;
          }
        } finally {
          if (seq === this._loadSeq && identity === this.auth.identity()) this.loading.set(false);
        }
      }
      if (!preserveLoaded && identity === this.auth.identity() && query === this.filterKey()) {
        if (this.listingPagesInterrupted && (seq === this._loadSeq || !this.listingReadsActive)) {
          // A failed or parked-again recovery did not settle its claimed debt.
          this.listingRefreshOwed ||= owed.listing;
          this.reviewRefreshOwed ||= owed.review;
          this.viewRefreshOwed ||= owed.view;
          for (const path of owed.paths) this.parkedRefreshPaths.add(path);
        } else if (seq === this._loadSeq && this.filters().review_status) {
          this.rememberReviewedPhotos(previous);
        }
      }
      return;
    }
    if (this.pinnedPaths() !== null) return;
    if (!this.hasMore() || this.loading()) return;

    const seq = this._loadSeq;
    const identity = this.auth.identity();
    this.pageAppendSeq = seq;
    this.loading.set(true);
    const f = this.filters();
    const nextPage = f.page + 1;
    this.filters.update(prev => ({ ...prev, page: nextPage }));
    let key = this.filterKey();
    const current = this.staleGuard(seq, identity, () => key === this.filterKey() && acceptResult());
    try {
      if (f.similar_to) {
        const res = await this.fetchSimilarPage(f, (nextPage - 1) * f.per_page);
        if (!current()) return;
        this.photos.update(prev => [...prev, ...normalisePhotoFlagsAll(res.similar ?? [])]);
        this.setTotals(res);
        this.hasMore.set(res.has_more);
      } else {
        const params = this.listingParams();
        const res = await this.pageRead(this.api.get<PhotosResponse>('/photos', params));
        if (!current()) return;
        this.photos.update(prev => [...prev, ...normalisePhotoFlagsAll(res.photos)]);
        this.setTotals(res);
        this.hasMore.set(res.has_more);
        if (res.hidden_summary) {
          this.hiddenSummary.set(res.hidden_summary);
        }
        void this.fetchKeeperHints(res.photos.map(p => p.path));
      }
    } catch {
      if (!current()) return;
      // Revert page increment on error
      this.filters.update(prev => ({ ...prev, page: f.page }));
      key = this.filterKey();
      this.snackBar.open(this.i18n.t(I18N.gallery.load_error.page_failed), '', { duration: 3000 });
    } finally {
      if (this.pageAppendSeq === seq) this.pageAppendSeq = null;
      if (current()) {
        this.loading.set(false);
      }
      if (this.viewRefreshOwed && current()) {
        this.viewRefreshOwed = false;
        void this.refreshPaths(null);
      }
    }
  }

  /** Display-only keys that never affect the API query */
  private static readonly DISPLAY_ONLY_KEYS: ReadonlySet<keyof GalleryFilters> = new Set([
    'hide_details', 'tooltip_mode', 'panel_activation', 'tile_fit',
  ]);

  private static readonly JOURNAL_SKIPPED_KEYS: ReadonlySet<string> = new Set([
    'page', 'per_page', ...GalleryStore.DISPLAY_ONLY_KEYS,
  ]);

  private static readonly SORT_KEYS: ReadonlySet<string> = new Set(['sort', 'sort_direction']);

  // A threshold edit has no query to reload until semantic search is active.
  private isDisplayOnlyFilter(key: keyof GalleryFilters): boolean {
    return GalleryStore.DISPLAY_ONLY_KEYS.has(key)
      || (key === 'search_threshold' && !this.filters().semanticQuery);
  }

  /** An explicit sidebar edit leaves temporary album review mode before saving. */
  private withoutTemporaryReview(current: GalleryFilters): GalleryFilters {
    if (!this.transientReviewStatus()) return current;
    const album = this.currentAlbum();
    if (album) {
      try {
        const saved = JSON.parse(album.smart_filter_json ?? '{}') as Partial<GalleryFilters>;
        return { ...current, review_status: saved.review_status ?? '',
          sort: saved.sort ?? this.config()?.defaults.sort ?? DEFAULT_FILTERS.sort,
          sort_direction: saved.sort_direction ?? this.config()?.defaults.sort_direction ?? DEFAULT_FILTERS.sort_direction };
      } catch { /* Existing malformed album handling remains responsible for reporting it. */ }
    }
    return current;
  }

  private leaveTemporaryReview(): void {
    if (!this.transientReviewStatus()) return;
    this.filters.set(this.withoutTemporaryReview(this.filters()));
    this.transientReviewStatus.set(false);
  }

  /** Similar Photos is a separate library-wide ranking endpoint, not a
   * gallery query. A deliberate refinement must resume the real gallery
   * rather than silently storing a value that this ranking ignores. */
  private similarRefinementPatch(updates: Partial<GalleryFilters>, current: GalleryFilters): Partial<GalleryFilters> {
    if (!current.similar_to || updates.similar_to) return {};
    const rankingKeys: ReadonlySet<keyof GalleryFilters> = new Set(['similar_to', 'similarity_mode', 'min_similarity', 'page', 'per_page']);
    return (Object.keys(updates) as (keyof GalleryFilters)[]).some(key => !this.isDisplayOnlyFilter(key) && !rankingKeys.has(key) && updates[key] !== current[key])
      ? { similar_to: '' } : {};
  }

  /** Update a single filter; reload from page 1 only when the query changes. */
  async updateFilter<K extends keyof GalleryFilters>(
    key: K,
    value: GalleryFilters[K],
    transientReview = false,
  ): Promise<void> {
    const isDisplayOnly = this.isDisplayOnlyFilter(key);
    if (transientReview) this.transientReviewStatus.set(true);
    else if (!isDisplayOnly && !GalleryStore.SORT_KEYS.has(key)) this.leaveTemporaryReview();
    const update = { [key]: value } as Partial<GalleryFilters>;
    const normalized = this.normalizedFilterPatch(update, this.filters());
    // Reload person dropdown when person filter is cleared (was seeded with filtered subset)
    const wasPersonFiltered = !!this.filters().person_id;
    const before = this.filters();
    this.filters.update(current => ({
      ...current, ...normalized, ...(isDisplayOnly ? {} : { page: 1 }),
    }));
    this.journalFilters(before, this.filters());
    if ((DISPLAY_OPTION_KEYS as string[]).includes(key as string)) {
      this.saveDisplayOptions([key as keyof DisplayOptions]);
    }
    this.syncUrl();
    if (!isDisplayOnly) {
      this.cancelRangeLoad();
      await this.loadPhotos();
    }
    if (key === 'person_id' && wasPersonFiltered && !value) {
      this.reloadPersonOptions();
    }
  }

  /** Update a range filter; reload is debounced so a slider drag fires one request. */
  updateFilterDebounced<K extends keyof GalleryFilters>(key: K, value: GalleryFilters[K]): void {
    this.leaveTemporaryReview();
    const before = this.filters();
    const update = { [key]: value } as Partial<GalleryFilters>;
    const similarityPatch = this.similarRefinementPatch(update, this.filters());
    this.filters.update(current => ({ ...current, ...update, ...similarityPatch, page: 1 }));
    this.journalFilters(before, this.filters());
    this.syncUrl();
    this.scheduleRangeLoad();
  }

  /** Records what a user edit changed; `page` and display-only keys (layout, tooltip) are noise, and so is a change of sort alone. */
  private journalFilters(before: GalleryFilters, after: GalleryFilters): void {
    const changed: Record<string, unknown> = {};
    for (const key of Object.keys(after) as (keyof GalleryFilters)[]) {
      if (GalleryStore.JOURNAL_SKIPPED_KEYS.has(key) || before[key] === after[key]) continue;
      changed[key] = after[key];
    }
    if (Object.keys(changed).every(key => GalleryStore.SORT_KEYS.has(key))) return;
    this.journal.recordFilters({ changed });
  }

  private scheduleRangeLoad(): void {
    this.cancelRangeLoad();
    const owner = this.auth.identity(), token = this.auth.token;
    this.rangeLoadCurrent = () => !this.destroyRef.destroyed && owner === this.auth.identity() && token === this.auth.token;
    this.rangeLoadTimer = setTimeout(() => {
      this.rangeLoadTimer = null;
      if (!this.rangeLoadCurrent?.()) { this.cancelRangeLoad(); return; }
      if (!this.listingReadsActive) return;
      void this.loadPhotos();
    }, 300);
  }

  private cancelRangeLoad(): void {
    this.rangeLoadCurrent = null;
    if (this.rangeLoadTimer) {
      clearTimeout(this.rangeLoadTimer);
      this.rangeLoadTimer = null;
    }
  }

  /**
   * Scope the gallery to the set a photo belongs to — the card button's twin of
   * the photo page's "open this set in the gallery".
   *
   * Same precedence and the same hide-toggle release the photo page applies:
   * any prior set scope is cleared first (a photo can belong to a burst AND a
   * duplicate group at once, and only one scope can be active), and the toggle
   * that would collapse this set's members is turned off so the whole set is
   * actually listed. `kind: 'sequence'` covers bracket, panorama and
   * hdr_panorama alike — they all share the `(sequence_kind, sequence_group_id)`
   * pair and the `hide_panoramas` toggle.
   *
   * The release is for the open set alone, so it is not saved: leaving the set puts it back,
   * and so does opening another one from it.
   */
  async scopeToSet(photo: Photo, kind: CardSetKind): Promise<void> {
    let updates: Partial<GalleryFilters>;
    if (kind === 'burst' && photo.burst_group_id != null) {
      updates = setScopePatch('burst', String(photo.burst_group_id));
    } else if (kind === 'duplicate' && photo.duplicate_group_id != null) {
      updates = setScopePatch('duplicate', String(photo.duplicate_group_id));
    } else if (kind === 'sequence' && photo.sequence_kind && photo.sequence_group_id != null) {
      updates = setScopePatch('sequence', String(photo.sequence_group_id), photo.sequence_kind);
    } else {
      return;
    }
    const previousSet = this.takeTransientRestore();
    if (this.stashedForSet) this.hiddenFiltersStash.set(null);
    this.liftDisplayOptions(updates, { ...this.filters(), ...previousSet });
    await this.updateFilters({ ...previousSet, ...updates }, { persist: false });
  }

  /** The sort control's entry point: apply the sort AND remember it as this
   *  browser's landing sort. Only a user's pick in the sort control lands
   *  here -- URL hydration and the assistant's updateFilters never touch the
   *  memory, so a shared link or an agent re-sort is not mistaken for a
   *  choice. Picking the default forgets the memory; relevance is never
   *  remembered (it means nothing without a query). */
  async setUserSort(sort: string): Promise<void> {
    if (sort !== RELEVANCE_SORT) {
      if (sort === (this.config()?.defaults?.sort || 'aggregate')) localSettings.removeItem(LAST_SORT_KEY);
      else localSettings.setItem(LAST_SORT_KEY, sort);
    }
    await this.updateFilter('sort', sort);
  }

  /** The same normalization as Apply, without changing query, history or reads. */
  previewFilters(updates: Partial<GalleryFilters>): GalleryFilters {
    return this.prepareFilterUpdates(updates).next;
  }

  private prepareFilterUpdates(updates: Partial<GalleryFilters>) {
    const keys = Object.keys(updates) as (keyof GalleryFilters)[];
    const isDisplayOnly = keys.length > 0 && keys.every(key => this.isDisplayOnlyFilter(key));
    const leaveReview = keys.some(key => !this.isDisplayOnlyFilter(key) && !GalleryStore.SORT_KEYS.has(key));
    const before = leaveReview ? this.withoutTemporaryReview(this.filters()) : this.filters();
    return { before, next: { ...before, ...this.normalizedFilterPatch(updates, before), ...(isDisplayOnly ? {} : { page: 1 }) }, isDisplayOnly, leaveReview };
  }

  private normalizedFilterPatch(updates: Partial<GalleryFilters>, before: GalleryFilters): Partial<GalleryFilters> {
    const gpsPatch: Partial<GalleryFilters> = {};
    const reviewPatch = reviewStatusPatch(updates);
    if (updates.no_gps) {
      gpsPatch.gps_lat = ''; gpsPatch.gps_lng = ''; gpsPatch.gps_radius_km = '';
      gpsPatch.similar_to = ''; gpsPatch.semanticQuery = '';
    } else if (updates.semanticQuery || updates.similar_to || updates.gps_lat || updates.gps_lng || updates.gps_radius_km) {
      gpsPatch.no_gps = '';
    }
    const extra: Partial<GalleryFilters> = {
      ...gpsPatch,
      ...(('person_id' in updates && !updates.person_id) ? { person_match: 'all' as const } : {}),
      ...this.similarRefinementPatch(updates, before),
      ...semanticSortPatch(before, { ...updates, ...gpsPatch, ...reviewPatch }, this.config()?.defaults),
      ...reviewPatch,
      ...exclusiveHidePatch(updates),
    };
    return { ...updates, ...extra };
  }

  /** Update multiple filters; reload only when the query changes. `persist: false` leaves
   *  saved display preferences intact while sharing the preview normalization. */
  async updateFilters(updates: Partial<GalleryFilters>, options: { persist?: boolean } = {}): Promise<void> {
    const { before, next, isDisplayOnly, leaveReview } = this.prepareFilterUpdates(updates);
    if (leaveReview) this.transientReviewStatus.set(false);
    const keys = Object.keys(updates) as (keyof GalleryFilters)[];
    const displayKeys = keys.filter(k => (DISPLAY_OPTION_KEYS as string[]).includes(k as string));
    this.filters.set(next);
    this.journalFilters(before, this.filters());
    if (options.persist !== false && displayKeys.length > 0) {
      this.saveDisplayOptions(displayKeys as (keyof DisplayOptions)[]);
    }
    this.syncUrl();
    if (!isDisplayOnly) {
      this.cancelRangeLoad();
      await this.loadPhotos();
    }
  }

  /** The display options switched off for the open set alone (its opening, its Show all), with the two
   *  values each had: `stored` is the browser's preference and the only one ever saved as such, `view`
   *  is what the view the set was opened from showed, for its address and for putting it back. The two
   *  differ in a view opened from a link. Null while nothing is lifted. */
  private lifted: { stored: Partial<DisplayOptions>; view: Partial<DisplayOptions> } | null = null;

  /** Notes the display options `updates` is about to switch off, with their values in `before`;
   *  one lifted already keeps its first values. */
  private liftDisplayOptions(updates: Partial<GalleryFilters>, before: GalleryFilters = this.filters()): void {
    const { stored, view } = (this.lifted ??= { stored: {}, view: {} }) as Record<'stored' | 'view', Record<string, unknown>>;
    const saved = loadDisplayOptionsFromStorage() as Record<string, unknown>;
    const current = before as unknown as Record<string, unknown>;
    for (const key of DISPLAY_OPTION_KEYS as string[]) {
      if (!(key in updates) || key in view) continue;
      view[key] = current[key];
      stored[key] = saved[key] ?? current[key];
    }
  }

  /** `scopeToSet` for a page that is opening on the set and loads its rows itself. */
  applySetScope(scope: Partial<GalleryFilters>): void {
    this.liftDisplayOptions(scope);
    this.filters.update(current => ({ ...current, ...scope }));
  }

  /** The filters the address and the session query carry: without the lift, which ends with the set. */
  private addressFilters(): GalleryFilters {
    return { ...this.filters(), ...this.lifted?.view } as GalleryFilters;
  }

  /** What the page's address stands for, or would with `params`, as one key. A view is shown again
   *  only for the same key: the open set's lift is not part of it, on either side. */
  addressKey(params: Record<string, string> = {}): string {
    return this.filterKey(applyQueryParams(this.addressFilters(), params));
  }

  /** The one place display options reach storage. An option the caller names was changed
   *  explicitly: that value wins and the option leaves the lift. */
  private saveDisplayOptions(named: (keyof DisplayOptions)[] = []): void {
    if (this.lifted) {
      for (const key of named) { delete this.lifted.stored[key]; delete this.lifted.view[key]; }
      if (Object.keys(this.lifted.view).length === 0) this.lifted = null;
    }
    saveDisplayOptionsToStorage({ ...this.filters(), ...this.lifted?.stored } as GalleryFilters);
  }

  /** Ends the lift: the updates putting back every lifted option still at its lifted (off) value,
   *  so a toggle the user turned on meanwhile is never fought. Apply them with `persist: false`:
   *  the saved preferences never carried the lift. */
  takeTransientRestore(): Partial<GalleryFilters> {
    const before = Object.entries(this.lifted?.view ?? {});
    this.lifted = null;
    const current = this.filters() as unknown as Record<string, unknown>;
    return Object.fromEntries(before.filter(([key]) => current[key] === false)) as Partial<GalleryFilters>;
  }

  /** Whether the stash was taken for an open set alone, so its restore is not saved either. */
  private stashedForSet = false;

  /** Clear all five hide toggles, stashing their prior state so restoreHidden()
   *  can bring them back. `persist: false` leaves the saved display preferences alone;
   *  `includeRejected` lifts `hide_rejected` too (it is not part of the stash). */
  showAllHidden(options: { persist?: boolean; includeRejected?: boolean } = {}): void {
    const f = this.filters();
    this.stashedForSet = options.persist === false;
    this.hiddenFiltersStash.set({
      hide_blinks: f.hide_blinks,
      hide_bursts: f.hide_bursts,
      hide_duplicates: f.hide_duplicates,
      hide_brackets: f.hide_brackets,
      hide_panoramas: f.hide_panoramas,
    });
    const updates: Partial<GalleryFilters> = {
      hide_blinks: false,
      hide_bursts: false,
      hide_duplicates: false,
      hide_brackets: false,
      hide_panoramas: false,
      ...(options.includeRejected ? { hide_rejected: false } : {}),
    };
    if (this.stashedForSet) this.liftDisplayOptions(updates);
    void this.updateFilters(updates, { persist: options.persist });
  }

  /** Restore the hide toggles stashed by showAllHidden(), if any. */
  restoreHidden(): void {
    const stash = this.hiddenFiltersStash();
    if (!stash) return;
    this.hiddenFiltersStash.set(null);
    void this.updateFilters({ ...stash }, { persist: !this.stashedForSet });
  }

  /** Reset all filters to config defaults */
  async resetFilters(): Promise<void> {
    localSettings.removeItem(LAST_SORT_KEY);
    this.currentAlbum.set(null);
    this.journal.recordFilters({ reset: true });
    const cfg = this.config();
    const defaults = cfg?.defaults;
    this.filters.set({
      ...DEFAULT_FILTERS,
      per_page: cfg?.pagination?.default_per_page ?? 64,
      // Same re-seed loadConfig() does -- otherwise reset drops back to the
      // unseeded '' and the sidebar readout/thumb render as if the gate were 0.
      search_threshold: seededSearchThreshold(cfg?.search_threshold_default),
      sort: defaults?.sort ?? 'aggregate',
      sort_direction: defaults?.sort_direction ?? 'DESC',
      hide_details: defaults?.hide_details ?? true,
      tooltip_mode: defaults?.tooltip_mode ?? 'panel',
      panel_activation: defaults?.panel_activation ?? 'both',
      hide_blinks: defaults?.hide_blinks ?? true,
      hide_bursts: defaults?.hide_bursts ?? true,
      hide_duplicates: defaults?.hide_duplicates ?? true,
      hide_brackets: defaults?.hide_brackets ?? true,
      hide_panoramas: defaults?.hide_panoramas ?? true,
      hide_rejected: defaults?.hide_rejected ?? true,
    });
    this.resetCardWidth();
    // Preserve user's gallery mode preference from localStorage
    if (!localSettings.getItem(GALLERY_MODE_KEY)) {
      this.setGalleryMode(defaults?.gallery_mode ?? 'grid');
    }
    this.lifted = null;
    saveDisplayOptionsToStorage(this.filters());
    this.cancelRangeLoad();
    this.syncUrl();
    await this.loadPhotos();
  }

  setFilterDrawerOpen(open: boolean): void {
    this.filterDrawerOpen.set(open);
    localSettings.setItem(DRAWER_STATE_KEY, String(open));
  }

  /** The size slider on the move: the cards follow; those on screen keep their thumbnails until it rests. */
  previewCardWidth(px: number): void { this.cardWidth.set(px); }

  private applyCardWidth(px: number): void {
    this.cardWidth.set(px);
    this.thumbnailWidth.set(px);
  }

  setCardWidth(px: number): void {
    this.applyCardWidth(px);
    localSettings.setItem(CARD_WIDTH_KEY, String(px));
  }

  resetCardWidth(): void {
    const cfg = this.config();
    const defaultPx = cfg?.display?.thumbnail_slider?.default_px ?? cfg?.display?.card_width_px ?? 168;
    this.applyCardWidth(defaultPx);
    localSettings.removeItem(CARD_WIDTH_KEY);
  }

  setGalleryMode(mode: GalleryMode): void {
    this.galleryMode.set(mode);
    localSettings.setItem(GALLERY_MODE_KEY, mode);
  }

  /** Restore the configured presentation without changing membership, paging or selection. */
  async resetDisplay(): Promise<void> {
    const config = this.config();
    this.setGalleryMode(config?.defaults.gallery_mode ?? 'grid');
    this.resetCardWidth();
    await this.updateFilters({
      hide_details: config?.defaults.hide_details ?? true,
      tooltip_mode: config?.defaults.tooltip_mode ?? 'panel',
      panel_activation: config?.defaults.panel_activation ?? 'both',
    });
  }

  setVirtualScroll(enabled: boolean): void {
    this.virtualScroll.set(enabled);
    localSettings.setItem('facet_virtual_scroll', enabled ? 'on' : 'off');
  }

  private metricRangesLoad: Promise<void> | null = null;

  private syncFilterReadScope(): void {
    const next = { owner: this.auth.identity(), status: this.auth.status(), token: this.auth.token };
    const old = this.filterReadScope;
    if (old.owner === next.owner && old.status === next.status && old.token === next.token) return;
    this.filterReadScope = next;
    this.filterReadCancelled.next();
    this.metricRangesLoad = null;
    this.types.set([]); this.cameras.set([]); this.lenses.set([]); this.tags.set([]); this.albumTags.set([]);
    this.persons.set([]); this.patterns.set([]); this.colorTemps.set([]); this.hueBuckets.set([]);
    this.metricRanges.set({});
    this.folderLists.set(null);
  }

  private needsFilterRefresh(family: FilterReadFamily): boolean {
    const prior = this.filterFamilyScopes.get(family);
    return !!prior && prior !== this.filterReadScope;
  }

  private currentFilterRead(scope: typeof this.filterReadScope): boolean {
    return !this.destroyRef.destroyed && scope === this.filterReadScope
      && scope.owner === this.auth.identity() && scope.status === this.auth.status() && scope.token === this.auth.token;
  }


  /** Fetch a filter-option endpoint, giving up after FILTER_OPTIONS_TIMEOUT_MS. */
  private fetchFilterOption<T>(path: string, params?: Record<string, string | number | boolean>): Promise<T> {
    const request = params ? this.api.get<T>(path, params) : this.api.get<T>(path);
    return firstValueFrom(request.pipe(timeout(FILTER_OPTIONS_TIMEOUT_MS), takeUntil(this.filterReadCancelled)));
  }

  /** Load type counts (for the type toggle bar) */
  async loadTypeCounts(): Promise<void> {
    this.syncFilterReadScope();
    const scope = this.filterReadScope, seq = ++this.typeOptionsSeq;
    this.filterFamilyScopes.set('types', scope);
    try {
      const res = await this.fetchFilterOption<{types: TypeCount[]}>('/type_counts', { ...this.viewFilterParams() });
      if (this.currentFilterRead(scope) && seq === this.typeOptionsSeq) this.types.set(toTypes(res.types));
    } catch {
      if (this.currentFilterRead(scope) && seq === this.typeOptionsSeq) this.types.set([]);
    }
    await this.reloadFolderFamily('types');
  }

  /** Reload one folder list that is already shown, beside its library list. While the gallery starts, the lists
   *  are those of an earlier visit: without them `loadFilterOptions` reads them all. */
  private async reloadFolderFamily(family: FolderFamily): Promise<void> {
    if (this.initializing()) {
      this.folderLists.set(null);
      this.folderPrefix = '';  // an answer still on its way belongs to that visit too
    } else if (this.folderListsShown()) await this.loadFolderLists([family]);
  }

  private folderListsShown(): boolean {
    return !this.initializing() && this.activeFolderLists() !== null;
  }

  /** Follow a folder change once the first page of photos is in. While the gallery starts,
   *  `loadFilterOptions` does it. */
  private syncFolderLists(): void {
    if (this.initializing() || !this.filterFamilyScopes.has('options')) return;
    const prefix = this.filters().path_prefix;
    if (prefix === this.folderPrefix) return;
    void this.loadFolderLists();
    // A person picked inside the folder can be outside the library list: ask for them by id.
    const known = new Set(this.persons().map(p => String(p.id)));
    if (!prefix && this.filters().person_id.split(',').some(id => id && !known.has(id))) void this.reloadPersonOptions();
  }

  /** Load the lists of the open folder, or drop them when no folder is open. */
  private async loadFolderLists(families: readonly FolderFamily[] = FOLDER_FAMILIES): Promise<void> {
    this.syncFilterReadScope();
    const scope = this.filterReadScope, prefix = this.filters().path_prefix;
    this.folderPrefix = prefix;
    if (!prefix) {
      this.folderLists.set(null);
      return;
    }
    await Promise.all(families.map(async family => {
      const seq = (this.folderSeqs.get(family) ?? 0) + 1;
      this.folderSeqs.set(family, seq);
      const lists = await this.fetchFolderFamily(family, prefix).catch(() => family === 'colors'
        ? { colorTemps: undefined, hueBuckets: undefined } : { [family]: undefined });
      if (!this.currentFilterRead(scope) || seq !== this.folderSeqs.get(family) || prefix !== this.folderPrefix) return;
      this.folderLists.update(current => ({ ...(current?.prefix === prefix ? current : {}), ...lists, prefix }));
    }));
  }

  private async fetchFolderFamily(family: FolderFamily, path_prefix: string): Promise<Partial<FolderLists>> {
    const params = { path_prefix };
    switch (family) {
      case 'types': {
        const res = await this.fetchFilterOption<{types: TypeCount[]}>('/type_counts', { ...this.viewFilterParams(), ...params });
        return { types: toTypes(res.types) };
      }
      case 'albumTags': {
        const res = await this.fetchFilterOption<{tags: AlbumTagCount[]}>('/album_tags/facets', params);
        return { albumTags: toAlbumTagOptions(res.tags) };
      }
      case 'persons': {
        const ids = this.filters().person_id;
        const res = await this.fetchFilterOption<{persons: [number, string | null, number][]}>(
          '/filter_options/persons', ids ? { ...params, ids } : params);
        return { persons: toPersons(res.persons) };
      }
      case 'colors': {
        const res = await this.fetchFilterOption<{temps: [string, number][]; hue_buckets: [string, number][]}>(
          '/filter_options/colors', params);
        return { colorTemps: toOptions(res.temps), hueBuckets: toOptions(res.hue_buckets) };
      }
      default: {
        const res = await this.fetchFilterOption<Record<string, [string, number][]>>(`/filter_options/${family}`, params);
        return { [family]: toOptions(res[family]) };
      }
    }
  }

  /** Read the tag lists again after a tag write, without the other filter options. */
  async reloadTagOptions(): Promise<void> {
    this.tagsRevision.update(revision => revision + 1);
    this.syncFilterReadScope();
    const scope = this.filterReadScope, seq = ++this.tagOptionsSeq;
    const [tagsRes, albumTagsRes] = await Promise.all([
      this.fetchFilterOption<{tags: [string, number][]}>('/filter_options/tags').catch(() => null),
      this.fetchFilterOption<{tags: AlbumTagCount[]}>('/album_tags').catch(() => null),
      this.reloadFolderFamily('tags'),
      this.reloadFolderFamily('albumTags'),
    ]);
    if (!this.currentFilterRead(scope) || seq !== this.tagOptionsSeq) return;
    if (tagsRes) this.tags.set(toOptions(tagsRes.tags));
    if (albumTagsRes) this.albumTags.set(toAlbumTagOptions(albumTagsRes.tags));
  }

  /** Load all filter dropdown options in parallel */
  async loadFilterOptions(): Promise<void> {
    this.syncFilterReadScope();
    const scope = this.filterReadScope, seq = ++this.filterOptionsSeq, personSeq = ++this.personOptionsSeq, tagSeq = ++this.tagOptionsSeq;
    this.filterFamilyScopes.set('options', scope);
    this.filterFamilyScopes.set('persons', scope);
    // loadTypeCounts reloads the types of a folder already shown.
    const folder = this.loadFolderLists(this.folderListsShown() ? FOLDER_FAMILIES.filter(family => family !== 'types') : FOLDER_FAMILIES);
    const [camerasRes, lensesRes, tagsRes, personsRes, patternsRes, colorsRes, albumTagsRes] = await Promise.all([
      this.fetchFilterOption<{cameras: [string, number][]}>('/filter_options/cameras').catch(() => ({cameras: []})),
      this.fetchFilterOption<{lenses: [string, number][]}>('/filter_options/lenses').catch(() => ({lenses: []})),
      this.fetchFilterOption<{tags: [string, number][]}>('/filter_options/tags').catch(() => ({tags: []})),
      this.fetchFilterOption<{persons: [number, string | null, number][]}>('/filter_options/persons',
        this.filters().person_id ? { ids: this.filters().person_id } : undefined).catch(() => ({persons: []})),
      this.fetchFilterOption<{patterns: [string, number][]}>('/filter_options/patterns').catch(() => ({patterns: []})),
      this.fetchFilterOption<{temps: [string, number][]; hue_buckets: [string, number][]}>('/filter_options/colors')
        .catch(() => ({temps: [], hue_buckets: []})),
      this.fetchFilterOption<{tags: AlbumTagCount[]}>('/album_tags').catch(() => ({tags: []})),
      this.loadMetricRanges(),
    ]);
    if (!this.currentFilterRead(scope) || seq !== this.filterOptionsSeq) return;
    this.cameras.set(toOptions(camerasRes.cameras));
    this.lenses.set(toOptions(lensesRes.lenses));
    if (tagSeq === this.tagOptionsSeq) {
      this.tags.set(toOptions(tagsRes.tags));
      this.albumTags.set(toAlbumTagOptions(albumTagsRes.tags));
    }
    if (personSeq === this.personOptionsSeq) this.persons.set(toPersons(personsRes.persons));
    this.patterns.set(toOptions(patternsRes.patterns));
    this.colorTemps.set(toOptions(colorsRes.temps));
    this.hueBuckets.set(toOptions(colorsRes.hue_buckets));
    await folder;
  }

  /** Load the metric ranges unless they already are: a deep-linked photo page never ran the gallery's load. */
  async ensureMetricRanges(): Promise<void> {
    this.syncFilterReadScope();
    if (Object.keys(this.metricRanges()).length) return;
    await this.loadMetricRanges();
  }

  /** One request at a time, shared by both loaders; a failed one keeps the ranges already shown. */
  private loadMetricRanges(): Promise<void> {
    this.syncFilterReadScope();
    if (this.metricRangesLoad) return this.metricRangesLoad;
    const scope = this.filterReadScope;
    this.filterFamilyScopes.set('ranges', scope);
    const request: Promise<void> = this.fetchFilterOption<{ranges: Record<string, MetricDistribution>}>('/filter_options/metric_ranges')
      .then(res => { if (this.currentFilterRead(scope)) this.metricRanges.set(res.ranges ?? {}); }, () => undefined)
      .finally(() => { if (this.metricRangesLoad === request) this.metricRangesLoad = null; });
    this.metricRangesLoad = request;
    return request;
  }

  /** Reload person dropdown without filter restriction */
  async reloadPersonOptions(): Promise<void> {
    this.syncFilterReadScope();
    const scope = this.filterReadScope, seq = ++this.personOptionsSeq;
    this.filterFamilyScopes.set('persons', scope);
    const folder = this.reloadFolderFamily('persons');
    const ids = this.filters().person_id;
    try {
      const res = await this.fetchFilterOption<{persons: [number, string | null, number][]}>(
        '/filter_options/persons', ids ? { ids } : undefined);
      if (this.currentFilterRead(scope) && seq === this.personOptionsSeq) this.persons.set(toPersons(res.persons));
    } catch { /* keep existing list */ }
    await folder;
  }

  private readonly logicalReviews = inject(LogicalReviewService);

  /** Preserve logical selection ownership when the representative path changes. */
  reconcileLogicalAssetChange(change: LogicalAssetApplied): void {
    if (change.operation !== 'dissolve' && change.primaryPath) {
      const members = new Set(change.members);
      const primary = change.primaryPath;
      for (const selection of [this.selectedPaths, this.excludedPaths]) {
        const current = selection();
        if (![...members].some(path => current.has(path))) continue;
        const next = new Set([...current].filter(path => !members.has(path)));
        next.add(primary);
        selection.set(next);
      }
      if (members.has(this.focusedPath() ?? '')) this.focusedPath.set(primary);
    }
    void this.refreshPaths(null);
  }

  async applyLogicalReview(state: LogicalReviewState): Promise<void> {
    const isOrigin = this.captureReviewView();
    const previous = this.photos().filter(photo => photo.logical_review?.asset_id === state.asset_id
      && photo.logical_review.group_revision === state.group_revision && photo.logical_review.revision <= state.revision);
    const paths = new Set(previous.map(photo => photo.path));
    this.photos.update(photos => photos.map(photo => paths.has(photo.path)
      ? normalisePhotoFlags({ ...photo, logical_review: state }) : photo));
    if (!this.loadedOnce || !paths.size) return;
    // The write is already confirmed. Repair membership/tokens without replaying it,
    // and keep ordinary rating edits on the targeted-row path rather than every loaded page.
    try {
      if (this.ratingShapesView() && previous.some(photo => photo.star_rating !== state.values['star_rating'])) {
        await this.refreshReviewResults(true);
      } else await this.refreshPaths([...paths]);
    } catch { if (isOrigin()) this.loadError.set(true); }
  }

  /** Patch one photo's fields in place. */
  patchPhoto(path: string, partial: Partial<Photo>): void {
    if ('date_taken' in partial || 'is_blink' in partial || 'burst_group_id' in partial
      || 'is_burst_lead' in partial || 'duplicate_group_id' in partial || 'is_duplicate_lead' in partial
      || 'sequence_kind' in partial || 'sequence_group_id' in partial
      || 'sequence_override' in partial) this.timelineMembershipRevision.update(value => value + 1);
    this.photos.update(photos =>
      photos.map(p => p.path === path ? { ...p, ...partial } : p),
    );
  }

  /** Drop deleted rows immediately. Projected stacks need authoritative representative/count
   *  reconciliation: deleting a cover can replace its tile, and deleting an unloaded member
   *  can change a loaded stack's badge. Ordinary rows keep the local-only fast path. */
  removePhotos(paths: Iterable<string>, reconcileStacks = true): void {
    const pathSet = new Set(paths);
    if (pathSet.size === 0) return;
    this.timelineMembershipRevision.update(value => value + 1);
    const rows = this.photos();
    const loaded = new Set(rows.map(photo => photo.path));
    const unknownMember = [...pathSet].some(path => !loaded.has(path));
    const repairsStack = reconcileStacks && this.pinnedPaths() === null
      && !this.filters().similar_to && rows.some(photo => !!photo.stack_id
        && (pathSet.has(photo.path) || unknownMember));
    const before = this.photos().length;
    this.photos.update(photos => photos.filter(p => !pathSet.has(p.path)));
    const removed = before - this.photos().length;
    this.total.update(total => Math.max(0, total - removed));
    this.matchingPhotoTotal.update(total => total === null ? null : Math.max(0, total - removed));
    this.selectedPaths.update(selected => {
      const next = new Set(selected);
      for (const path of pathSet) next.delete(path);
      return next;
    });
    // Under 'view' scope `excludedPaths` is what NARROWS the effective
    // selection away from "everything" (selectionCount = total - excluded.size).
    // Dropping a deleted path out of it WIDENS that selection back by one --
    // which exactly cancels the `total` decrement above for a photo that was
    // excluded, so selectionCount lands correctly whether the deleted photo
    // was selected or excluded.
    this.excludedPaths.update(excluded => {
      const next = new Set(excluded);
      for (const path of pathSet) next.delete(path);
      return next;
    });
    if (repairsStack) void this.refreshPaths(null);
  }

  /** Fetch "a better shot exists in this group" hints and merge them in.
   *  Head-gated server-side: returns {} (a no-op) when no keeper head is
   *  trained, so the default gallery pays nothing. Best-effort, fire-and-forget. */
  private async fetchKeeperHints(paths: string[]): Promise<void> {
    if (!paths.length) return;
    const current = this.captureReviewView();
    const seq = this._loadSeq;
    const loaded = new Set(this.photos().map(photo => photo.path));
    for (const path of this.pendingKeeperHints) if (!loaded.has(path)) this.pendingKeeperHints.delete(path);
    for (const path of paths) if (loaded.has(path)) this.pendingKeeperHints.add(path);
    try {
      // Hints are advisory: cancelling one must not force every page to reload on Back.
      const hints = await firstValueFrom(
        this.api.post<Record<string, KeeperHint>>('/photos/keeper_hints', { paths }).pipe(takeUntil(this.pageReadCancelled)),
      );
      if (!current()) return;
      for (const path of paths) this.pendingKeeperHints.delete(path);
      for (const [path, hint] of Object.entries(hints)) {
        this.patchPhoto(path, { keeper_hint: hint });
      }
    } catch {
      // Cancellation retains bounded loaded-path debt for the next attach.
      if (seq === this._loadSeq) for (const path of paths) this.pendingKeeperHints.delete(path);
    }
  }

  /** Patch many photos at once. */
  private patchPhotos(pathSet: ReadonlySet<string>, partial: Partial<Photo>): void {
    this.photos.update(photos =>
      photos.map(p => pathSet.has(p.path) ? { ...p, ...partial } : p),
    );
  }

  /**
   * Mark the given photos as carrying (or no longer carrying) a pending
   * panorama correction.
   *
   * Kept out of `patchPhotos`' flag snapshot machinery: a correction is not a
   * rating, it is undone by dropping it server-side, and the tile badge only
   * needs the value the server already accepted.
   */
  patchSequenceOverride(paths: string[], value: string | null): void {
    // A correction written now cannot have been applied yet -- the detector is a
    // batch pass -- so the pending flag moves with the value it qualifies.
    this.patchPhotos(new Set(paths), {
      sequence_override: value,
      sequence_override_pending: value ? 1 : null,
    });
  }

  /** Capture pre-mutation flag state for the given paths (revert / undo input). */
  private snapshotFlags(paths: string[]): Map<string, PhotoFlagSnapshot> {
    const pathSet = new Set(paths);
    const snap = new Map<string, PhotoFlagSnapshot>();
    for (const p of this.photos()) {
      if (pathSet.has(p.path)) {
        snap.set(p.path, {
          is_favorite: !!p.is_favorite,
          is_rejected: !!p.is_rejected,
          is_kept: !!p.is_kept,
          star_rating: p.star_rating ?? null,
        });
      }
    }
    return snap;
  }

  private revertSnapshot(snap: Map<string, PhotoFlagSnapshot>): void {
    this.photos.update(photos =>
      photos.map(p => snap.has(p.path) ? { ...p, ...snap.get(p.path)! } : p),
    );
  }

  /** True while a read started at `seq` for `identity` still owns the view; `extra` adds the caller's own condition. */
  private staleGuard(seq: number, identity: string, extra: () => boolean = () => true): () => boolean {
    return () => seq === this._loadSeq && identity === this.auth.identity() && extra();
  }

  private notifyActionFailed(): void {
    this.snackBar.open(this.i18n.t(I18N.errors.action_failed), '', { duration: 3000 });
  }

  /** Async decision completions may refresh only the view they started in. Paging,
   *  and the reloads a previous decision's own refresh runs, stay the same view. */
  captureReviewView(): () => boolean {
    const identity = this.auth.identity();
    const key = this.reviewViewKey();
    return () => identity === this.auth.identity() && key === this.reviewViewKey();
  }

  /** True while the principal a write started for (identity and token) is still the one signed in. */
  private captureOwner(): () => boolean {
    const identity = this.auth.identity();
    const token = this.auth.token;
    return () => identity === this.auth.identity() && token === this.auth.token;
  }

  private reviewViewKey(): string {
    return this.filterKey({ ...this.filters(), page: 1 });
  }

  private async saveLogicalReview(photoPath: string, state: LogicalReviewState, action: LogicalReviewAction): Promise<boolean> {
    try {
      const result = await this.logicalReviews.save(state, action, () =>
        this.photos().some(photo => photo.path === photoPath && photo.logical_review?.input_token === state.input_token));
      if (!result) return false;
      await this.applyLogicalReview(result);
      return true;
    } catch (error) {
      if (error instanceof LogicalReviewWriteError && error.recovered) await this.applyLogicalReview(error.recovered);
      this.notifyActionFailed(); return false;
    }
  }

  /** Set star rating for a photo (0 = clear). Optimistic with revert on error. */
  async setRating(photoPath: string, rating: number): Promise<boolean> {
    const logical = this.photos().find(photo => photo.path === photoPath)?.logical_review;
    if (logical) {
      return this.saveLogicalReview(photoPath, logical, { rating });
    }
    if (this.toggleInFlight.has(photoPath)) return false;
    this.toggleInFlight.add(photoPath);
    const isOrigin = this.captureReviewView();
    const sameOwner = this.captureOwner();
    const snap = this.snapshotFlags([photoPath]);
    this.patchPhoto(photoPath, { star_rating: rating || null });
    try {
      try {
        await firstValueFrom(this.api.post('/photo/set_rating', { photo_path: photoPath, rating }));
      } catch {
        if (sameOwner()) {
          if (isOrigin()) this.revertSnapshot(snap);
          this.notifyActionFailed();
        }
        return false;
      }
      if (!sameOwner()) return false;
      this.journal.record('rating', [photoPath], rating);
      // A read repair is not a second write, and cannot roll back an accepted edit.
      if (isOrigin() && this.ratingShapesView()) {
        try { await this.refreshReviewResults(true); }
        catch { if (sameOwner() && isOrigin()) this.loadError.set(true); }
      }
      return true;
    } finally {
      this.toggleInFlight.delete(photoPath);
    }
  }

  /**
   * Paths with an in-flight toggleFavorite/toggleRejected call. Shared between
   * both methods (not just per-method) because they mutate overlapping fields
   * (rejecting clears favorite and vice versa): a reject fired while a favorite
   * call for the same photo is still pending is just as much a race as a second
   * favorite click. A second call for a path already in flight is dropped
   * rather than queued -- the in-flight call's own response reconciliation
   * already brings local state to server truth, so queuing would only replay
   * a now-stale intent.
   */
  private readonly toggleInFlight = new Set<string>();

  /** Toggle favorite flag for a photo. Optimistic, reconciled with server truth. */
  async toggleFavorite(photoPath: string): Promise<void> {
    const logical = this.photos().find(photo => photo.path === photoPath)?.logical_review;
    if (logical) {
      await this.saveLogicalReview(photoPath, logical, 'favorite');
      return;
    }
    const isOrigin = this.captureReviewView();
    const sameOwner = this.captureOwner();
    if (this.toggleInFlight.has(photoPath)) return;
    this.toggleInFlight.add(photoPath);
    try {
      const snap = this.snapshotFlags([photoPath]);
      const prev = snap.get(photoPath);
      if (!prev) return;
      const next = !prev.is_favorite;
      this.patchPhoto(photoPath, {
        is_favorite: next,
        is_rejected: next ? false : prev.is_rejected,
      });
      try {
        const res = await firstValueFrom(
          this.api.post<{ is_favorite: boolean }>('/photo/toggle_favorite', { photo_path: photoPath }),
        );
        // The write landed: only another principal's view must not see it.
        if (!sameOwner()) return;
        this.patchPhoto(photoPath, {
          is_favorite: res.is_favorite,
          is_rejected: res.is_favorite ? false : prev.is_rejected,
        });
        this.journal.record('favorite', [photoPath], res.is_favorite);
        if (isOrigin()) {
          try { await this.refreshReviewResults(this.filters().favorites_only); }
          catch { if (sameOwner() && isOrigin()) this.loadError.set(true); }
        }
        else void this.loadReviewProgress();
      } catch {
        if (sameOwner()) {
          if (isOrigin()) this.revertSnapshot(snap);
          this.notifyActionFailed();
        }
      }
    } finally {
      this.toggleInFlight.delete(photoPath);
    }
  }

  /** Toggle rejected flag for a photo. Optimistic, reconciled with server truth. */
  async toggleRejected(photoPath: string): Promise<boolean> {
    const logical = this.photos().find(photo => photo.path === photoPath)?.logical_review;
    if (logical) {
      return this.saveLogicalReview(photoPath, logical, 'reject');
    }
    const isOrigin = this.captureReviewView();
    const sameOwner = this.captureOwner();
    if (this.toggleInFlight.has(photoPath)) return false;
    this.toggleInFlight.add(photoPath);
    try {
      const snap = this.snapshotFlags([photoPath]);
      const prev = snap.get(photoPath);
      if (!prev) return false;
      const next = !prev.is_rejected;
      this.patchPhoto(photoPath, {
        is_rejected: next,
        is_kept: next ? false : prev.is_kept,
        is_favorite: next ? false : prev.is_favorite,
        star_rating: next ? null : prev.star_rating,
      });
      try {
        const res = await firstValueFrom(
          this.api.post<{ is_rejected: boolean; star_rating: number | null }>('/photo/toggle_rejected', { photo_path: photoPath }),
        );
        // The write landed: only another principal's view must not see it.
        if (!sameOwner()) return false;
        this.patchPhoto(photoPath, {
          is_rejected: res.is_rejected,
          is_kept: res.is_rejected ? false : prev.is_kept,
          is_favorite: res.is_rejected ? false : prev.is_favorite,
          star_rating: res.star_rating === null ? prev.star_rating : res.star_rating,
        });
        this.journal.record('reject', [photoPath], res.is_rejected);
        if (isOrigin()) {
          try { await this.refreshReviewResults(this.filters().review_status === 'rejected'); }
          catch { if (sameOwner() && isOrigin()) this.loadError.set(true); }
        }
        else void this.loadReviewProgress();
        return true;
      } catch {
        if (sameOwner()) {
          if (isOrigin()) this.revertSnapshot(snap);
          this.notifyActionFailed();
        }
        return false;
      }
    } finally {
      this.toggleInFlight.delete(photoPath);
    }
  }

  /**
   * The wire shapes naming the photos a batch mutation acts on — one per
   * request, in the order they must be sent.
   *
   * Exactly one of the two forms per request, which is also what the server
   * enforces: `photo_paths` for a path selection, or the filter the grid itself
   * was fetched with plus the unticked photos, from which the server derives
   * the rows — no path list on the wire, and no cap.
   *
   * A path selection is split across as many requests as it takes, because the
   * two caps do not meet: the server binds `BatchPhotoRequest.photo_paths` to
   * BATCH_PATHS_PER_REQUEST entries (`Field(default=None, max_length=1000)`)
   * while "Keep top N%" hands the client up to `_SELECT_BOTTOM_MAX` = 5000 of
   * them to act on. One POST of the whole list simply 422s.
   */
  private batchBodies(paths: string[], useSelectionScope = true): Record<string, unknown>[] {
    const filters = useSelectionScope && this.viewScopeSelected() ? this.filterPayload() : null;
    if (filters) return [{ filters, exclude: [...this.excludedPaths()] }];
    return chunkPhotoPaths(paths).map(chunk => ({ photo_paths: chunk }));
  }

  /**
   * Run one batch mutation: patch the loaded photos optimistically, post, and
   * report what it touched.
   *
   * The optimistic patch and the snapshot only ever cover LOADED photos — the
   * others are not on screen to patch and have no state to remember. That gap
   * is why `BatchResult` carries `targeted` as well: a caller offering undo has
   * to know the snapshot is partial, rather than infer coverage from its size.
   *
   * A path selection larger than the server's cap goes out as several requests
   * (see `batchBodies`), so a failure can land with earlier chunks already
   * written. Those rows are the server's truth now: only the photos whose own
   * request never landed are reverted, and the user is told how many did
   * change rather than shown a blanket "action failed" over a half-applied
   * write.
   */
  private async runBatch(
    paths: string[],
    endpoint: string,
    patch: Partial<Photo>,
    extraBody: Record<string, unknown> = {},
    useSelectionScope = true,
  ): Promise<BatchResult | null> {
    if (!this.auth.isEdition()) return null;
    const originSeq = this._loadSeq;
    const originIdentity = this.auth.identity();
    const originSession = this.auth.status();
    const originToken = this.auth.token;
    const originKey = this.filterKey();
    const current = this.staleGuard(originSeq, originIdentity, () => originKey === this.filterKey());
    const refreshConfirmed = async () => {
      if (originIdentity !== this.auth.identity()) return;
      const rebuild = (endpoint === '/photos/batch_rating' && this.ratingShapesView())
        || (endpoint === '/photos/batch_reject' && this.filters().review_status === 'rejected');
      if (current()) {
        if (logicalTouched && !rebuild) await this.refreshPaths([...persisted]);
        if (!logicalTouched || rebuild || this.filters().review_status) await this.refreshReviewResults(rebuild);
      }
      else {
        if (!this.listingReadsActive && originIdentity === this.auth.identity() && originKey === this.filterKey()) {
          this.reviewRefreshOwed ||= rebuild || !!this.filters().review_status;
        }
        void this.loadReviewProgress();
      }
    };
    const viewScoped = useSelectionScope && this.viewScopeSelected();
    const targeted = viewScoped ? this.selectionCount() : paths.length;
    const loaded = viewScoped ? this.selectedLoadedPaths() : paths;
    const snapshot = this.snapshotFlags(loaded);
    this.patchPhotos(new Set(loaded), patch);
    const persisted = new Set<string>();
    let count = 0;
    let logicalTouched = false;
    const coveredMembers = new Set<string>();
    for (const originalBody of this.batchBodies(paths, useSelectionScope)) {
      const originalChunk = originalBody['photo_paths'] as string[] | undefined;
      const remaining = originalChunk?.filter(path => !coveredMembers.has(path));
      if (remaining && !remaining.length) continue;
      const body = remaining ? { ...originalBody, photo_paths: remaining } : originalBody;
      if (originIdentity !== this.auth.identity() || originSession !== this.auth.status() || originToken !== this.auth.token || !this.auth.isEdition()) {
        if (current()) this.revertSnapshot(new Map([...snapshot].filter(([path]) => !persisted.has(path))));
        if (count > 0 && originIdentity === this.auth.identity()) {
          this.snackBar.open(this.i18n.t(I18N.gallery.selection.batch_partial, { count }), '', { duration: 5000 });
          await refreshConfirmed();
        }
        return null;
      }
      const chunk = body['photo_paths'] as string[] | undefined;
      try {
        const res = await firstValueFrom(
          this.api.post<{ count?: number; logical_asset_ids?: string[]; logical_member_paths?: string[] }>(endpoint, { ...body, ...extraBody }),
        );
        logicalTouched ||= !!res?.logical_asset_ids?.length;
        for (const path of res?.logical_member_paths ?? []) {
          coveredMembers.add(path);
          persisted.add(path);
        }
        count += res?.count ?? chunk?.length ?? targeted;
        chunk?.forEach(p => persisted.add(p));
      } catch {
        if (originIdentity !== this.auth.identity()) return null;
        if (current()) this.revertSnapshot(new Map([...snapshot].filter(([p]) => !persisted.has(p))));
        if (count > 0) {
          this.snackBar.open(
            this.i18n.t(I18N.gallery.selection.batch_partial, { count }), '', { duration: 5000 },
          );
        } else {
          this.notifyActionFailed();
        }
        if (count > 0) await refreshConfirmed();
        return null;
      }
    }
    const kind = BATCH_ACTIVITY[endpoint];
    if (kind && !logicalTouched && originIdentity === this.auth.identity()) this.journal.record(kind.kind, paths, kind.value(extraBody));
    await refreshConfirmed();
    // Physical flag snapshots cannot undo logical review authority.
    if (logicalTouched) snapshot.clear();
    return { snapshot, targeted, count };
  }

  private readonly reviewedPhotos = new Map<string, Photo>();
  private reviewedPhotosIdentity: string | undefined;

  private clearForeignReviewedPhotos(): void {
    const identity = this.auth.identity();
    if (identity !== this.reviewedPhotosIdentity) {
      this.reviewedPhotos.clear();
      this.reviewedPhotosIdentity = identity;
    }
  }

  /** A rating never changes review membership, so the loaded review list is rebuilt
   *  only when the rating orders or filters it; otherwise every 1-5 key press would
   *  re-fetch each scrolled page. */
  private ratingShapesView(): boolean {
    const f = this.filters();
    return f.sort === 'star_rating' || !!f.min_star_rating || !!f.max_star_rating;
  }

  /** Repair shifted offsets with one tail-page request; Undo can restore earlier rows. */
  async refreshReviewResults(rebuild = false, { whileParked = false }: { whileParked?: boolean } = {}): Promise<void> {
    if (this.destroyRef.destroyed) return;
    if (!this.listingReadsActive && !(whileParked && this.photoReadAllowed())) {
      this.progressRefreshOwed = true;
      this.reviewRefreshOwed ||= rebuild || !!this.filters().review_status;
      return;
    }
    this.syncReadOwner();
    this.clearForeignReviewedPhotos();
    const f = this.filters();
    const identity = this.auth.identity();
    // Pagination changes during a rebuild, but the query and principal must not.
    const scope = () => this.filterKey({ ...this.filters(), page: 1 });
    const key = scope();
    let seq = this._loadSeq;
    const current = () => seq === this._loadSeq && identity === this.auth.identity() && key === scope() && this.pinnedPaths() === null;
    const previous = this.photos();
    const retained = previous.filter(photo => f.review_status === 'kept' ? !!photo.is_kept
      : f.review_status === 'rejected' ? !!photo.is_rejected : !photo.is_kept && !photo.is_rejected);
    const retainedPaths = new Set(retained.map(photo => photo.path));
    // A sibling elected after the old representative leaves may sort into any loaded page.
    // Only that stack case invalidates the prefix; ordinary decisions retain the tail fast path.
    rebuild ||= this.collapseStacks() && previous.some(photo => !!photo.stack_id
      && (photo.stack_count ?? 0) > 1 && !retainedPaths.has(photo.path));
    // A rebuild delegates its one count request to loadPhotos.
    const ratingRebuild = rebuild && this.ratingShapesView();
    if (!rebuild || (!f.review_status && !ratingRebuild) || this.pinnedPaths() !== null) void this.loadReviewProgress();
    if ((!f.review_status && !ratingRebuild) || this.pinnedPaths() !== null) return;
    this.reviewRefreshOwed = false;
    if (rebuild) {
      const pages = Math.max(1, Math.ceil(previous.length / f.per_page));
      const loading = this.loadPhotos(current, { retainRows: true });
      seq = this._loadSeq;
      await loading;
      if (!current()) return;
      for (let page = 1; page < pages && this.hasMore() && current(); page++) await this.nextPage(current);
      if (!current()) return;
    } else {
      const page = Math.max(1, Math.ceil(retained.length / f.per_page));
      const offset = (page - 1) * f.per_page;
      this.resetViewScope();
      seq = ++this._loadSeq;
      this.pageReadCancelled.next();
      this.loadError.set(false);
      this.loadErrorKey.set(undefined);
      this.loading.set(true);
      this.reviewRepairsInFlight++;
      try {
        const params = this.listingParams({ ...f, page });
        const res = await this.pageRead(this.api.get<PhotosResponse>('/photos', params));
        if (!current()) return;
        this.photos.set([...retained.slice(0, offset), ...normalisePhotoFlagsAll(res.photos)]);
        this.filters.update(current => ({ ...current, page }));
        this.setTotals(res);
        this.hasMore.set(res.has_more);
        this.hiddenSummary.set(res.hidden_summary ?? EMPTY_HIDDEN_SUMMARY);
        void this.fetchKeeperHints(res.photos.map(photo => photo.path));
      } catch {
        if (!current()) return;
        this.loadError.set(true);
        return;
      } finally {
        this.reviewRepairsInFlight--;
        if (current()) this.loading.set(false);
      }
    }
    if (!current()) return;
    this.rememberReviewedPhotos(previous);
    if (whileParked && !this.listingReadsActive) {
      this.saveSessionQuery();
    } else this.syncUrl();
  }

  private rememberReviewedPhotos(previous: Photo[]): void {
    const currentPaths = new Set(this.photos().map(photo => photo.path));
    for (const photo of previous) {
      if (currentPaths.has(photo.path)) continue;
      // Reinsert to retain the latest removed photos when the cache is capped.
      this.reviewedPhotos.delete(photo.path);
      this.reviewedPhotos.set(photo.path, photo);
    }
    while (this.reviewedPhotos.size > 1000) this.reviewedPhotos.delete(this.reviewedPhotos.keys().next().value!);
  }

  async batchReview(paths: string[], decision: 'kept' | 'undecided', useSelectionScope = true): Promise<BatchResult | null> {
    return this.runBatch(paths, '/photos/batch_review', { is_kept: decision === 'kept', is_rejected: false }, { decision }, useSelectionScope);
  }

  /**
   * Batch favorite multiple photos. Optimistic with revert on error.
   * Returns what the action touched for undo, or null on failure.
   */
  async batchFavorite(paths: string[]): Promise<BatchResult | null> {
    return this.runBatch(paths, '/photos/batch_favorite', { is_favorite: true, is_rejected: false });
  }

  /**
   * Batch reject multiple photos. Optimistic with revert on error.
   * Returns what the action touched for undo, or null on failure.
   */
  async batchReject(paths: string[]): Promise<BatchResult | null> {
    return this.runBatch(
      paths, '/photos/batch_reject', { is_rejected: true, is_kept: false, is_favorite: false, star_rating: null },
    );
  }

  /**
   * Select the bottom (100 - keepPercent)% of the CURRENT filtered view, ranked
   * by the current sort on the server, so the user can review/reject them
   * ("Keep top N%"). Replaces the current selection with the returned paths.
   * Read-only — mutates no photo here; the reject is the existing batch action.
   * Returns the server summary (counts + truncated flag), or null on failure.
   */
  async selectBottomPercent(
    keepPercent: number,
  ): Promise<{ total: number; keep: number; cut: number; truncated: boolean; paths: string[] } | null> {
    if (this.destroyRef.destroyed || !this.listingReadsActive || this.listingViewParked) return null;
    const f = this.filters();
    if (!this.canScopeSelectionToView()) {
      this.notifyActionFailed();
      return null;
    }
    const params = buildApiParams(f, this.currentAlbum()?.is_smart ?? false, this.config()?.search_threshold_default);
    const request = ++this.bottomSelectionRequest;
    const owner = this.auth.identity(), token = this.auth.token;
    const query = this.reviewViewKey();
    const selected = this.selectedPaths(), excluded = this.excludedPaths(), scope = this.selectionScope();
    const current = () => !this.destroyRef.destroyed && this.listingReadsActive && !this.listingViewParked
      && request === this.bottomSelectionRequest && owner === this.auth.identity() && token === this.auth.token
      && query === this.reviewViewKey() && this.canScopeSelectionToView()
      && selected === this.selectedPaths() && excluded === this.excludedPaths() && scope === this.selectionScope();
    try {
      const res = await firstValueFrom(
        this.api.get<{ total: number; keep: number; cut: number; truncated: boolean; paths: string[] }>(
          '/photos/select_bottom_percent', { ...params, keep_percent: keepPercent },
        ),
      );
      if (!current()) return null;
      this.restoreSelection(res.paths);
      return res;
    } catch {
      if (current()) this.notifyActionFailed();
      return null;
    }
  }

  /**
   * Batch set rating for multiple photos. Optimistic with revert on error.
   * Returns what the action touched for undo, or null on failure.
   */
  async batchRating(paths: string[], rating: number): Promise<BatchResult | null> {
    return this.runBatch(paths, '/photos/batch_rating', { star_rating: rating || null }, { rating });
  }

  /** A previewed explicit list never adopts a later whole-view selection. */
  async batchRatingPaths(paths: string[], rating: number): Promise<BatchResult | null> {
    return this.runBatch(paths, '/photos/batch_rating', { star_rating: rating || null }, { rating }, false);
  }

  /** Rating Undo never restores unrelated favorite or review-decision fields. */
  async restoreRatingSnapshot(snapshot: Map<string, PhotoFlagSnapshot>, expectedRating: number): Promise<boolean> {
    const owner = this.auth.identity(), status = this.auth.status(), token = this.auth.token;
    const authorized = () => owner === this.auth.identity() && status === this.auth.status() && token === this.auth.token && this.auth.isEdition();
    if (!authorized()) return false;
    const current = new Map([...this.reviewedPhotos, ...this.photos().map(photo => [photo.path, photo] as const)]);
    if ([...snapshot.keys()].some(path => !current.has(path) || (current.get(path)!.star_rating ?? 0) !== expectedRating)) {
      this.notifyActionFailed();
      return false;
    }
    const groups = new Map<number, string[]>();
    for (const [path, flags] of snapshot) {
      const rating = flags.star_rating ?? 0;
      const paths = groups.get(rating) ?? [];
      paths.push(path); groups.set(rating, paths);
    }
    for (const [rating, paths] of groups) {
      const latest = new Map([...this.reviewedPhotos, ...this.photos().map(photo => [photo.path, photo] as const)]);
      if (!authorized() || paths.some(path => !latest.has(path) || (latest.get(path)!.star_rating ?? 0) !== expectedRating)) return false;
      if (!await this.batchRatingPaths(paths, rating)) return false;
    }
    return authorized();
  }

  /** Run up to `limit` path-keyed async tasks concurrently. Returns the paths whose task rejected. */
  private async runChunked(tasks: { path: string; run: () => Promise<unknown> }[], limit = 10): Promise<Set<string>> {
    const failed = new Set<string>();
    for (let i = 0; i < tasks.length; i += limit) {
      const batch = tasks.slice(i, i + limit);
      const results = await Promise.allSettled(batch.map(t => t.run()));
      results.forEach((r, idx) => { if (r.status === 'rejected') failed.add(batch[idx].path); });
    }
    return failed;
  }

  /**
   * Restore photos to a previously captured flag snapshot via inverse API
   * calls, then patch local state. Powers undo of batch operations.
   *
   * Each API call's outcome is tracked per photo path: only paths whose calls
   * all succeeded are reverted locally to the snapshot's target state. A path
   * with any failed call keeps its current (unreverted) local state, since we
   * cannot know how much of its restore actually landed server-side, and the
   * user is notified rather than left with a UI that silently disagrees with
   * the server.
   */
  async restoreSnapshot(snapshot: Map<string, PhotoFlagSnapshot>): Promise<void> {
    const isOrigin = this.captureReviewView();
    // Reject has one meaning across every public write, including Undo.
    const snap = new Map([...snapshot].map(([path, flags]) => [path, flags.is_rejected
      ? { ...flags, is_kept: false, is_favorite: false, star_rating: null }
      : flags]));
    this.clearForeignReviewedPhotos();
    const current = new Map([...this.reviewedPhotos, ...this.photos().map(p => [p.path, p] as const)]);
    const toKeep: string[] = [];
    const toReset: string[] = [];
    const toUnreject: string[] = [];
    const toReject: string[] = [];
    const toFavorite: string[] = [];
    const toUnfavorite: string[] = [];
    const ratingGroups = new Map<number, string[]>();
    const failed = new Set<string>();

    for (const [path, want] of snap) {
      const now = current.get(path);
      if (!now) { failed.add(path); continue; }
      if (!want.is_rejected && !!want.is_kept !== !!now.is_kept) {
        (want.is_kept ? toKeep : toReset).push(path);
      }
      if (!want.is_rejected && now.is_rejected) toUnreject.push(path);
      if (want.is_rejected) { toReject.push(path); continue; }
      if (want.is_favorite && !now.is_favorite) toFavorite.push(path);
      if (!want.is_favorite && now.is_favorite) toUnfavorite.push(path);
      const wantRating = want.star_rating ?? 0;
      if (wantRating !== (now.star_rating ?? 0)) {
        const group = ratingGroups.get(wantRating) ?? [];
        group.push(path);
        ratingGroups.set(wantRating, group);
      }
    }

    // Chunked to the server's `photo_paths` cap like every other batch write:
    // a chunk that fails marks only its own paths failed, so the rest of the
    // restore still lands and only what genuinely did not revert is reported.
    const runBatch = async (
      endpoint: string, paths: string[], extra: Record<string, unknown> = {},
    ): Promise<void> => {
      if (!paths.length) return;
      for (const chunk of chunkPhotoPaths(paths)) {
        try {
          await firstValueFrom(this.api.post(endpoint, { photo_paths: chunk, ...extra }));
        } catch {
          chunk.forEach(p => failed.add(p));
        }
      }
    };

    // Order matters: clear rejected first (rejecting wipes rating+favorite
    // server-side), then re-apply rejected/favorite/rating states
    (await this.runChunked(toUnreject.map(path => ({
      path,
      run: () => firstValueFrom(this.api.post('/photo/toggle_rejected', { photo_path: path })),
    })))).forEach(p => failed.add(p));
    await runBatch('/photos/batch_review', toKeep, { decision: 'kept' });
    await runBatch('/photos/batch_review', toReset, { decision: 'undecided' });
    await runBatch('/photos/batch_favorite', toFavorite);
    (await this.runChunked(toUnfavorite.map(path => ({
      path,
      run: () => firstValueFrom(this.api.post('/photo/toggle_favorite', { photo_path: path })),
    })))).forEach(p => failed.add(p));
    for (const [rating, paths] of ratingGroups) {
      await runBatch('/photos/batch_rating', paths, { rating });
    }
    await runBatch('/photos/batch_review', toReject, { decision: 'rejected' });

    const succeeded = new Map([...snap].filter(([path]) => !failed.has(path)));
    if (succeeded.size > 0 && isOrigin()) this.revertSnapshot(succeeded);
    if (failed.size > 0) this.notifyActionFailed();
    if (isOrigin()) await this.refreshReviewResults(true);
  }

  /** Unassign a person from a photo */
  async unassignPerson(photoPath: string, personId: number): Promise<void> {
    try {
      await firstValueFrom(this.api.post('/photo/unassign_person', { photo_path: photoPath, person_id: personId }));
      this.journal.record('person', [photoPath], { action: 'unassign', person_id: personId });
      this.photos.update(photos =>
        photos.map(p => p.path === photoPath
          ? { ...p, persons: p.persons.filter(pr => pr.id !== personId) }
          : p),
      );
      if (this.filters().faces_need_names) await this.refreshPaths([photoPath]);
    } catch {
      // The chip the user asked to remove stays on screen: say the action
      // failed instead of leaving them to wonder.
      this.notifyActionFailed();
    }
  }

  /**
   * Create a new person, optionally attaching faces atomically.
   * Returns the new person record on success, null on failure.
   */
  async createPerson(name: string, faceIds: number[] = [], photoPath?: string): Promise<PersonOption | null> {
    const trimmed = name.trim();
    if (!trimmed) return null;
    const owner = this.auth.identity();
    try {
      const res = await firstValueFrom(
        this.api.post<{ id: number; name: string; face_count: number }>(
          '/persons',
          { name: trimmed, face_ids: faceIds },
        ),
      );
      if (faceIds.length > 0 && res.face_count > 0) this.assignmentHistory.record(res.id, owner);
      if (this.auth.identity() !== owner) return null;
      this.journal.record('person', photoPath ? [photoPath] : [], {
        action: 'create', person_id: res.id, name: activityName(trimmed), count: faceIds.length,
      });
      const newPerson: PersonOption = { id: res.id, name: res.name, face_count: res.face_count };
      this.personOptionsSeq++;
      this.persons.update(list => [newPerson, ...list]);
      this.folderSeqs.set('persons', (this.folderSeqs.get('persons') ?? 0) + 1);
      this.folderLists.update(lists => lists?.persons ? { ...lists, persons: [newPerson, ...lists.persons] } : lists);
      if (photoPath && faceIds.length > 0) {
        this.photos.update(photos =>
          photos.map(p => {
            if (p.path !== photoPath) return p;
            return {
              ...p,
              persons: [...p.persons, { id: newPerson.id, name: trimmed }],
              unassigned_faces: Math.max(0, p.unassigned_faces - faceIds.length),
            };
          }),
        );
      }
      if (photoPath && faceIds.length && this.filters().faces_need_names) await this.refreshPaths([photoPath]);
      return newPerson;
    } catch {
      return null;
    }
  }

  /** Assign a single face to a person. Returns true on success, false on failure. */
  async assignFace(faceId: number, personId: number, photoPath: string, personName: string): Promise<boolean> {
    const owner = this.auth.identity();
    try {
      const result = await firstValueFrom(this.api.post<{ success: boolean }>(`/face/${faceId}/assign`, { person_id: personId }));
      if (result.success !== true) return false;
      this.assignmentHistory.record(personId, owner);
      if (this.auth.identity() !== owner) return false;
      this.journal.record('person', [photoPath], { action: 'assign', person_id: personId });
      this.photos.update(photos =>
        photos.map(p => {
          if (p.path !== photoPath) return p;
          const alreadyHas = p.persons.some(pr => pr.id === personId);
          return {
            ...p,
            persons: alreadyHas ? p.persons : [...p.persons, { id: personId, name: personName }],
            unassigned_faces: Math.max(0, p.unassigned_faces - 1),
          };
        }),
      );
      if (this.filters().faces_need_names) await this.refreshPaths([photoPath]);
      return true;
    } catch {
      return false;
    }
  }

  /** The address of the current view: the filters without what the open set lifted, and the review queue. */
  galleryQueryParams(): Record<string, string> {
    return {
      ...buildSyncParams(this.addressFilters(), this.config()?.defaults, this.config()?.search_threshold_default, this.currentAlbum()?.smart_filter_json),
      ...(this.transientReviewStatus() ? { review_queue: '1' } : {}),
    };
  }

  /** Sync current filters to URL query params */
  private syncUrl(): void {
    this.saveSessionQuery();
    this.router.navigate([], {
      queryParams: this.galleryQueryParams(),
      replaceUrl: true,
    });
  }

  /**
   * Snapshot the CURRENT filters' query form into sessionStorage for the
   * nav-icon return. Only the gallery itself calls this — its init (a URL
   * entry must record its own filters, syncUrl never runs for one) and
   * syncUrl (every user-driven change). Startup also loads defaults but
   * must never touch this memory: the albums page used to overwrite it with
   * that page's default query on every visit.
   */
  saveSessionQuery(): void {
    try {
      sessionStorage.setItem(GALLERY_SESSION_QUERY_KEY, JSON.stringify(buildSyncParams(
        this.addressFilters(), this.config()?.defaults, this.config()?.search_threshold_default, this.currentAlbum()?.smart_filter_json,
      )));
    } catch { /* storage unavailable: the nav return just falls back to defaults */ }
  }

  /**
   * The last gallery query the session synced, minus `album_id` and the two
   * filters that only exist inside an album (Set, Photographer) — an album
   * scope travels the route param, and re-applying a stale one over a fresh
   * nav visit would resurrect an album the user navigated away from. Null
   * when the session has none (first visit, or a reset was the last action).
   */
  readGallerySessionQuery(): Record<string, string> | null {
    try {
      const raw = sessionStorage.getItem(GALLERY_SESSION_QUERY_KEY);
      if (!raw) return null;
      const saved = JSON.parse(raw) as Record<string, string>;
      for (const key of ['album_id', ...ALBUM_VIEW_KEYS]) delete saved[key];
      return Object.keys(saved).length ? saved : null;
    } catch {
      return null;
    }
  }

  /**
   * Merge the session's last gallery query into the current filters and
   * reflect it in the URL. Used on a parameterless `/` landing — the nav
   * icon's return from another page. This writes the filters DIRECTLY rather
   * than navigating to the saved query first: the ActivatedRoute snapshot
   * does not refresh for same-component param-only navigations, so a
   * navigate-then-read would hand the re-initialisation an empty param set
   * and the restored filters would never come back (the album-route return
   * was losing them exactly this way).
   */
  applySessionQuery(saved: Record<string, string>): void {
    this.filters.update(current => applyQueryParams(current, saved));
    this.syncUrl();
  }

  /** Fetch a page of similar photos from the API */
  private fetchSimilarPage(f: GalleryFilters, offset: number): Promise<SimilarPage> {
    const minSim = (parseInt(f.min_similarity || '70', 10) / 100).toString();
    return this.pageRead(
      this.api.get<SimilarPage>(
        `/similar_photos/${encodeURIComponent(f.similar_to)}`,
        { limit: f.per_page, offset, min_similarity: minSim, mode: f.similarity_mode || 'visual', full: 1 },
      ),
    );
  }

}
