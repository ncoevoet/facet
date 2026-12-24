import { injectLazyAction } from '../../core/services/lazy-action';
import { ContextHelpComponent } from '../../shared/components/context-help/context-help.component';
import { FaceOutlinePreferences } from '../../core/services/face-outline-preferences.service';
import { closeOverlayDirectives } from '../../shared/utils/overlays';
import { FEATURE_MARK, MarkTonePipe } from '../../shared/pipes/mark-tone.pipe';
import { Component, computed, DestroyRef, effect, ElementRef, inject, signal, viewChild, viewChildren, ChangeDetectionStrategy, afterNextRender, Injector, input, TemplateRef } from '@angular/core';
import { DecimalPipe, NgTemplateOutlet } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatSelectModule, MatSelect } from '@angular/material/select';
import { MatSliderModule } from '@angular/material/slider';
import { MatIconModule } from '@angular/material/icon';
import { MatBadgeModule } from '@angular/material/badge';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatInputModule } from '@angular/material/input';
import { MAT_TOOLTIP_DEFAULT_OPTIONS, MatTooltip, MatTooltipModule } from '@angular/material/tooltip';
import { HelpTooltipDirective } from '../../shared/directives/help-tooltip.directive';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatTabsModule } from '@angular/material/tabs';
import { MatMenuModule, MatMenuTrigger } from '@angular/material/menu';
import { MatRippleModule } from '@angular/material/core';
import { MatDatepickerModule, MatDatepickerInputEvent } from '@angular/material/datepicker';
import { toIsoDateString } from '../../shared/utils/date-format';
import { MatAutocompleteModule, MatAutocompleteSelectedEvent } from '@angular/material/autocomplete';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';
import { AlbumTagFiltersComponent } from './album-tag-filters.component';
import { FilterOption, GalleryStore } from './gallery.store';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';
import { FilterDisplayPipe } from '../../shared/pipes/filter-display.pipe';
import { CountSuffixPipe } from '../../shared/pipes/count-suffix.pipe';
import { PersonThumbnailUrlPipe } from '../../shared/pipes/thumbnail-url.pipe';
import { FaceFallbackDirective } from '../../shared/directives/face-fallback.directive';
import { SectionOpenPipe } from '../../shared/pipes/section-open.pipe';
import { AdditionalFilterDef } from '../../shared/models/filter-def.model';
import { computeRangeFilterUpdate } from '../../shared/utils/range-filter';
import { useCoarsePointerSignal } from '../../shared/utils/media-query';
import { MOBILE_MIN_CARD_WIDTH_PX } from './gallery-rows.util';
import { FileTypeTokensPipe } from './file-type-tokens.pipe';
import { FILE_TYPES, GalleryFilters, PERSON_FILTER_LIMIT, RAW_COMPANION_VALUES, SEARCH_THRESHOLD_MAX, activeFilterUnits, countActiveFilters, filterUnit, hasZeroStarFilter, seededSearchThreshold, smartAlbumFilterJson } from './gallery-filters.util';
import { AlbumService, Album } from '../../core/services/album.service';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { SaveSmartAlbumDialogComponent } from '../albums/save-smart-album-dialog.component';
import { CardActionsDialogComponent } from './card-actions-dialog.component';
import { folderDisplayName } from '../folders/folders.util';
import { I18N, i18nKeys } from '../../core/i18n/keys';
import { isUnavailableKey, unavailableSet } from '../../shared/utils/unavailable-metrics';
import { MetricSparklineComponent } from '../../shared/components/metric-sparkline/metric-sparkline.component';
import { TagGroupsComponent } from './tag-groups.component';
import { KeywordCatalogComponent } from './keyword-catalog.component';
import { KeywordTreeComponent } from './keyword-tree.component';
import { ScorePresenceComponent } from './score-presence.component';
import { SCORE_PRESENCE_KEYS } from './score-presence.util';
import { ADDITIONAL_FILTERS } from './gallery-metric-filters';
import { FilterPinsService, FILTER_PIN_LIMIT } from './filter-pins.service';



export const COMMON_SECTION_ORDER = [
  'gallery.sidebar.quality',
  'gallery.sidebar.ratings',
];

export const ADVANCED_SECTION_ORDER = [
  'gallery.sidebar.extended_quality',
  'gallery.sidebar.face',
  'gallery.sidebar.composition',
  'gallery.sidebar.saliency',
  'gallery.sidebar.moments',
  'gallery.sidebar.technical',
  'gallery.sidebar.exposure_range',
];

export const SECTION_ORDER = [...COMMON_SECTION_ORDER, ...ADVANCED_SECTION_ORDER];

export interface FilterGroup {
  sectionKey: string;
  filters: AdditionalFilterDef[];
}

// Pre-built map for O(1) section lookup — both filterGroups and sectionActiveCounts use this.
export const FILTERS_BY_SECTION: Record<string, AdditionalFilterDef[]> = Object.fromEntries(
  SECTION_ORDER.map(key => [key, ADDITIONAL_FILTERS.filter(f => f.sectionKey === key)])
);

export const SECTION_ICONS: Record<string, string> = {
  'gallery.sidebar.quality': 'star',
  'gallery.sidebar.extended_quality': 'analytics',
  'gallery.sidebar.face': 'face',
  'gallery.sidebar.composition': 'grid_3x3',
  'gallery.sidebar.saliency': 'center_focus_strong',
  'gallery.sidebar.moments': FEATURE_MARK,
  'gallery.sidebar.technical': 'tune',
  'gallery.sidebar.exposure_range': 'exposure',
  'gallery.sidebar.ratings': 'grade',
};

export type SidebarTabId = 'find' | 'source' | 'review' | 'quality' | 'technical' | 'subject' | 'display';

/** Which panels each tab holds, in render order. Every panel is in exactly one tab. */
export const TAB_SECTIONS: Record<SidebarTabId, readonly string[]> = {
  find: ['semantic', 'content', 'tag_rules', 'persons', 'gallery.sidebar.moments'],
  source: ['date', 'location', 'folder', 'albums', 'equipment'],
  review: ['refine', 'gallery.sidebar.ratings'],
  quality: ['gallery.sidebar.quality', 'gallery.sidebar.extended_quality', 'score_presence'],
  technical: ['gallery.sidebar.technical', 'gallery.sidebar.exposure_range', 'color_quality'],
  subject: ['gallery.sidebar.face', 'gallery.sidebar.composition', 'gallery.sidebar.saliency'],
  display: ['view'],
};

export const TAB_IDS = Object.keys(TAB_SECTIONS) as SidebarTabId[];

export const TAB_ICONS: Record<SidebarTabId, string> = {
  find: 'travel_explore',
  source: 'photo_library',
  review: 'rule',
  quality: 'high_quality',
  technical: 'tune',
  subject: 'center_focus_strong',
  display: 'display_settings',
};

const DEFAULT_TAB: SidebarTabId = 'find';

export type SegmentRowId = 'decision' | 'rejected' | 'files' | 'bursts' | 'duplicates' | 'blinks' | 'brackets' | 'panoramas';

/**
 * The filter keys each segment of a Review row writes. "Only" clears the matching "hide" toggle (the
 * server suspends the hide toggles while an "only" flag is set), and a hide clears its "only", so a row
 * is always one of its segments. The rejected row reads the same keys as the old pair of checkboxes.
 */
export const SEGMENT_PATCHES: Record<Exclude<SegmentRowId, 'decision'>, Record<string, Partial<GalleryFilters>>> = {
  rejected: {
    hide: { hide_rejected: true, show_rejected: false },
    show: { hide_rejected: false, show_rejected: false },
    only: { hide_rejected: false, show_rejected: true },
  },
  bursts: { best: { hide_bursts: true }, all: { hide_bursts: false } },
  duplicates: {
    hide: { hide_duplicates: true, duplicates_only: false },
    all: { hide_duplicates: false, duplicates_only: false },
    only: { hide_duplicates: false, duplicates_only: true },
  },
  blinks: {
    hide: { hide_blinks: true, blinks_only: false },
    all: { hide_blinks: false, blinks_only: false },
    only: { hide_blinks: false, blinks_only: true },
  },
  brackets: { base: { hide_brackets: true }, all: { hide_brackets: false } },
  panoramas: { lead: { hide_panoramas: true }, all: { hide_panoramas: false } },
  // Gone and All show rejects whatever the Rejected row says, so choosing either also clears
  // show_rejected: left on, it would restrict the view to rejects while the row reads Shown.
  files: { on_disk: { file_state: '' }, gone: { file_state: 'gone', show_rejected: false }, all: { file_state: 'all', show_rejected: false } },
};

/** One choice of a Review row: a short value label, and the sentence that says what it does. */
export interface SegmentOption { value: string; labelKey: string; descKey: string }
export interface SegmentRow {
  id: SegmentRowId;
  icon: string;
  labelKey: string;
  helpKey: string;
  value: string;
  /** The label of the option `value` selects, shown on the row and in its accessible name. */
  valueLabelKey: string;
  /** Why the row cannot be changed right now, as a help key; null while it can. */
  lockedKey: string | null;
  options: SegmentOption[];
}

const COMPOSITION_SECTION = 'gallery.sidebar.composition';

/**
 * The panel a filter control (see `filterUnit`) is counted under. One map feeds the
 * panel badges, the tab badges and the header total, so a range counts once everywhere.
 * A unit absent from the map (the filename search, `similar_to`, the unexposed `topiq`
 * range) lives outside the tabs and is counted by the header only.
 */
export const UNIT_PANEL: Record<string, string> = {
  score_presence: 'score_presence',
  person_id: 'persons', faces_need_names: 'persons',
  date_from: 'date', date_to: 'date', no_capture_date: 'date',
  type: 'content', tag: 'content', album_set: 'content', photographer: 'content', keyword_branch: 'content', tag_groups: 'tag_rules',
  composition_pattern: COMPOSITION_SECTION,
  camera: 'equipment', lens: 'equipment', file_type: 'equipment', raw_companion: 'equipment',
  review_status: 'refine', file_state: 'refine', favorites_only: 'refine', is_monochrome: 'refine', show_rejected: 'refine',
  blinks_only: 'refine', duplicates_only: 'refine', sequence_override: 'refine', manual_faces_need_review: 'refine',
  path_prefix: 'folder',
  gps: 'location',
  color_temp: 'color_quality', hue_bucket: 'color_quality', quality_tier: 'color_quality',
  semanticQuery: 'semantic',
  ...Object.fromEntries(ADDITIONAL_FILTERS.map(d => [filterUnit(d.minKey), d.sectionKey])),
};

/** Units of the metric rows; only these drop from a panel's count when the licensing policy hides them. */
const METRIC_UNITS = new Set(ADDITIONAL_FILTERS.map(def => filterUnit(def.minKey)));
const COUNT_SCOPE_HELP = [I18N.gallery.sidebar.count_scope_options, I18N.gallery.sidebar.count_scope_types, I18N.gallery.sidebar.count_scope_badges];
const SEMANTIC_HELP = [I18N.gallery.semantic_search_info, I18N.gallery.semantic_search_threshold_hint];
const TAG_RULES_HELP = [I18N.gallery.tag_groups.hint];
const PINS_HELP = [I18N.gallery.sidebar.pins.hint];

const SIDEBAR_SECTIONS_KEY = 'facet_sidebar_sections';
const SIDEBAR_TAB_KEY = 'facet_sidebar_tab';
// One-time cleanup of legacy localStorage key from v3.x.
try { localStorage.removeItem('facet_active_filters'); } catch { /* ignore */ }

function readStored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch { /* ignore */ }
  return null;
}

function writeStored(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch { /* ignore */ }
}

function loadSectionStates(): Record<string, boolean> {
  try {
    const raw = readStored(SIDEBAR_SECTIONS_KEY);
    if (raw) return JSON.parse(raw) as Record<string, boolean>;
  } catch { /* ignore */ }
  return {};
}

function saveSectionStates(states: Record<string, boolean>): void {
  writeStored(SIDEBAR_SECTIONS_KEY, JSON.stringify(states));
}

/** The stored tab id, or the default for a missing or unknown one. */
export function loadActiveTab(): SidebarTabId {
  const raw = readStored(SIDEBAR_TAB_KEY);
  return TAB_IDS.find(id => id === raw) ?? DEFAULT_TAB;
}

type RatingOption = 'any' | '1' | '2' | '3' | '4' | '5' | 'zero';

@Component({
  selector: 'app-gallery-filter-sidebar',
  standalone: true,
  host: { class: 'contents' },
  // A tooltip on its default touch gestures sets touch-action: none on its host on a phone, so a
  // swipe that starts on a tab, a title or any help button would not scroll the sidebar. Every
  // tooltip in here, including those of child components, keeps native panning instead.
  providers: [{
    provide: MAT_TOOLTIP_DEFAULT_OPTIONS,
    useFactory: () => ({ ...inject(MAT_TOOLTIP_DEFAULT_OPTIONS, { skipSelf: true }), touchGestures: 'off' }),
  }],
  imports: [
    AlbumTagFiltersComponent,
    ContextHelpComponent,
    MarkTonePipe,
    SectionOpenPipe,
    DecimalPipe,
    MetricSparklineComponent,
    NgTemplateOutlet,
    FormsModule,
    MatSelectModule,
    MatSliderModule,
    MatIconModule,
    MatBadgeModule,
    MatButtonModule,
    MatFormFieldModule,
    MatCheckboxModule,
    MatInputModule,
    MatTooltipModule,
    HelpTooltipDirective,
    MatAutocompleteModule,
    MatExpansionModule,
    MatTabsModule,
    MatMenuModule,
    MatRippleModule,
    MatDatepickerModule,
    MatDialogModule,
    TranslatePipe,
    FileTypeTokensPipe,
    FilterDisplayPipe,
    CountSuffixPipe,
    TagGroupsComponent, KeywordCatalogComponent, KeywordTreeComponent,
    ScorePresenceComponent,
    PersonThumbnailUrlPipe, FaceFallbackDirective,
  ],
  changeDetection: ChangeDetectionStrategy.Eager,
  template: `
<ng-template #bodyContent><div class="flex flex-col h-full bg-[var(--mat-sys-surface-container-lowest)] [&_.mat-expansion-panel]:!shadow-none [&_.mat-expansion-panel]:!rounded-none [&_.mat-expansion-panel]:!bg-transparent [&_.mat-expansion-panel]:!mx-0 [&_.mat-expansion-panel]:!my-0 [&_.mat-expansion-panel]:border-b [&_.mat-expansion-panel]:border-[var(--mat-sys-outline-variant)]">
<div class="shrink-0 px-4 border-b border-[var(--mat-sys-outline-variant)]">

      <div class="relative py-2 flex items-center gap-2">
        <span class="text-sm font-medium leading-9 opacity-80">{{ I18N.gallery.filters | translate }}</span>
        @if (totalActiveCount()) {
          <span data-test="active-count" class="text-xs rounded min-w-5 h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-surface-container-high)] text-[var(--mat-sys-on-surface)] tabular-nums leading-none">{{ totalActiveCount() }}</span>
        }
        <span class="flex-1"></span>
        <app-context-help data-count-help [iconOnly]="true" [label]="I18N.gallery.sidebar.count_scope" [keys]="countScopeHelp" />
        <button mat-icon-button data-test="close" class="shrink-0 pointer-coarse:!h-11 pointer-coarse:!w-11"
          [matTooltip]="I18N.dialog.close | translate"
          [attr.aria-label]="I18N.dialog.close | translate"
          (click)="store.setFilterDrawerOpen(false)">
          <mat-icon class="!text-xl !w-5 !h-5 !leading-5">close</mat-icon>
        </button>
      </div>

      <!-- Smart album filter notice -->
      @if (store.currentAlbum()?.is_smart && auth.isEdition()) {
        <div class="flex items-start gap-2 rounded-lg bg-[var(--mat-sys-tertiary-container)] text-[var(--mat-sys-on-tertiary-container)] text-xs px-3 py-2 mb-2">
          <mat-icon class="!text-base !w-4 !h-4 !leading-4 shrink-0 mt-0.5">info</mat-icon>
          <span>{{ I18N.gallery.sidebar.smart_album_filter_notice | translate }}</span>
        </div>
      }

      <!-- Search (visible below 2xl, hidden on 2xl+ where header search is shown) -->
      <details class="2xl:!hidden mb-1">
        <summary class="cursor-pointer py-2 text-sm text-[var(--mat-sys-on-surface-variant)]">{{ I18N.ui.filters.search | translate }}</summary>
        <label class="sr-only" for="sidebar-filename-search">{{ I18N.gallery.search_placeholder | translate }}</label>
        <div class="relative min-w-0">
          <input #sidebarSearch id="sidebar-filename-search" type="text" role="searchbox" enterkeyhint="search"
            class="min-h-11 w-full min-w-0 rounded border border-[var(--mat-sys-outline)] bg-[var(--mat-sys-surface-container-lowest)] pl-3 pr-10 text-base text-[var(--mat-sys-on-surface)] focus-visible:outline-2 focus-visible:outline-[var(--mat-sys-primary)]"
            [placeholder]="I18N.gallery.search_placeholder | translate" [value]="store.filters().search"
            (input)="onSidebarSearchChange($event)" (keyup.enter)="onSidebarSearchCommit($event)" />
          @if (store.filters().search) {
            <button type="button" class="absolute inset-y-0 right-0 flex w-10 cursor-pointer items-center justify-center rounded hover:bg-[var(--mat-sys-surface-container-high)] focus-visible:outline-2"
              (click)="clearSidebarSearch()" [attr.aria-label]="I18N.gallery.clear_search | translate">
              <mat-icon class="!text-xl !w-5 !h-5">close</mat-icon>
            </button>
          }
        </div>
      </details>

      <!-- Find a filter, and the Active filters view toggle -->
      <div class="mb-2 flex items-center gap-2">
      <div class="relative min-w-0 flex-1">
        <label class="sr-only" for="filter-finder-input">{{ I18N.gallery.sidebar.find_filter | translate }}</label>
        <input #filterFinder id="filter-finder-input" [placeholder]="I18N.gallery.sidebar.find_filter | translate"
               type="text" role="searchbox" autocomplete="off"
               class="min-h-11 w-full min-w-0 rounded border border-[var(--mat-sys-outline)] bg-[var(--mat-sys-surface-container-lowest)] py-2 pl-3 pr-10 text-base text-[var(--mat-sys-on-surface)] placeholder:text-[var(--mat-sys-on-surface-variant)] focus-visible:outline-2 focus-visible:outline-[var(--mat-sys-primary)]"
               [value]="filterQuery()" (input)="filterQuery.set($any($event.target).value)" />
        @if (filterQuery()) {
          <button type="button" class="absolute inset-y-0 right-0 flex w-10 cursor-pointer items-center justify-center rounded hover:bg-[var(--mat-sys-surface-container-high)] focus-visible:outline-2"
            (click)="clearFilterQuery()" [attr.aria-label]="I18N.gallery.sidebar.clear_find_filter | translate">
            <mat-icon class="!text-xl !w-5 !h-5">close</mat-icon>
          </button>
        }
      </div>
        <button type="button" mat-icon-button data-active-view class="shrink-0"
                [class.!bg-[var(--mat-sys-secondary-container)]]="activeView()" [attr.aria-pressed]="activeView()"
                [matBadge]="activeViewCount() || null" matBadgeColor="primary" matBadgeSize="medium"
                [attr.aria-label]="activeViewCount() ? (I18N.gallery.sidebar.tabs.active_count | translate:{ label: (I18N.gallery.sidebar.active_view.label | translate), count: activeViewCount() }) : (I18N.gallery.sidebar.active_view.label | translate)"
                [matTooltip]="I18N.gallery.sidebar.active_view.show | translate" (click)="toggleActiveView()">
          <mat-icon aria-hidden="true">filter_list</mat-icon>
        </button>
      </div>

      @if (!filterQuery().trim()) {
        <nav mat-tab-nav-bar mat-stretch-tabs="true" animationDuration="0ms" [tabPanel]="tabPanel"
             [attr.aria-label]="I18N.gallery.sidebar.tabs.aria_label | translate"
             class="[&_.mdc-tab]:!min-w-0 [&_.mdc-tab]:!px-1 [&_.mdc-tab--active_mat-icon]:!text-[var(--mat-sys-primary)]">
          @for (tab of tabItems(); track tab.id) {
            <button type="button" mat-tab-link [active]="tab.active" (click)="selectTab(tab.id)"
               [matTooltip]="tab.labelKey | translate"
               [attr.aria-label]="tab.count ? (I18N.gallery.sidebar.tabs.active_count | translate:{ label: (tab.labelKey | translate), count: tab.count }) : (tab.labelKey | translate)">
              <span class="inline-flex flex-col items-center gap-0.5 min-w-0 py-1">
                <span class="inline-flex h-6 items-center justify-center gap-1">
                <mat-icon aria-hidden="true">{{ tab.icon }}</mat-icon>
                @if (tab.count) {
                  <span data-filter-tab-count aria-hidden="true" class="text-[0.625rem] rounded-full min-w-4 h-4 px-1 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ tab.count }}</span>
                }
                </span>
                <span data-filter-tab-label class="max-w-14 truncate text-[11px] leading-4">{{ tab.labelKey | translate }}</span>
              </span>
            </button>
          }
        </nav>
      }
    </div>

    <mat-tab-nav-panel #tabPanel class="flex-1 min-h-0 flex flex-col [--mat-expansion-header-collapsed-state-height:40px] [--mat-expansion-header-expanded-state-height:44px] [&_.mat-expansion-panel-body]:!px-2">
    <div data-scroll #scrollArea class="flex-1 min-h-0 overflow-y-auto px-2 pt-3 pb-4">

      @if (!filterQuery().trim() && pinnedFilters().length) {
        <section data-pinned-filters class="mb-3 border-b border-[var(--mat-sys-outline-variant)] pb-2" [attr.aria-label]="I18N.gallery.sidebar.pins.title | translate">
          <div class="mb-1 flex items-center gap-1 px-1">
            <span class="text-xs font-semibold">{{ I18N.gallery.sidebar.pins.title | translate }}</span>
            <app-context-help data-pins-help [iconOnly]="true" [label]="I18N.gallery.sidebar.pins.help" [keys]="pinsHelp" [params]="pinsHelpParams" />
          </div>
          @for (def of pinnedFilters(); track def.id) {
            <ng-container [ngTemplateOutlet]="metricRow" [ngTemplateOutletContext]="{ $implicit: def }" />
          }
        </section>
      }
      @if (filterQuery().trim()) {
        @if (noFilterMatches()) {
          <p class="text-xs text-[var(--mat-sys-on-surface-variant)] px-2 py-3">{{ I18N.gallery.sidebar.no_filters_match | translate }}</p>
        }
        @for (group of metricFilterGroups(); track group.sectionKey) {
          <div class="px-1 pt-2 pb-1">
            <div class="flex items-center gap-2 text-xs font-medium text-[var(--mat-sys-on-surface-variant)] mb-1">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80" [class]="group.sectionKey | markTone">{{ sectionIcons[group.sectionKey] || 'tune' }}</mat-icon>
              {{ group.sectionKey | translate }}
            </div>
            @for (def of group.filters; track def.id) {
              <ng-container [ngTemplateOutlet]="metricRow" [ngTemplateOutletContext]="{ $implicit: def }" />
            }
          </div>
        }
      } @else {
        @if (activeView() && !shownPanels().length) {
          <p data-active-view-empty class="text-xs text-[var(--mat-sys-on-surface-variant)] px-2 py-3">{{ activeViewEmptyKey() | translate }}</p>
        }
        <!-- Each tab, and the Active filters view, lists its panels in TAB_SECTIONS order. -->
        @for (panel of shownPanels(); track panel) {
        @switch (panel) {
          @case ('semantic') {
      <!-- Semantic Search (top of sidebar) -->
      @if (store.config()?.features?.show_semantic_search) {
        <div class="relative">
        <!-- The help sits on the header row as a sibling: a button inside the header would toggle the panel. -->
        <app-context-help data-section-help="semantic" class="absolute end-10 top-1.5 z-10 pointer-coarse:top-0" [iconOnly]="true" [label]="I18N.gallery.semantic_search_help" [keys]="semanticHelp" />
        @let openSemantic = sectionStates() | sectionOpen:'semantic':false:activeView();
        <mat-expansion-panel class="!mb-1" [expanded]="openSemantic"
                             (opened)="onSectionToggle('semantic', true)"
                             (closed)="onSectionToggle('semantic', false)"
                             [style.background-color]="openSemantic ? 'var(--mat-sys-surface-container)' : null">
          <mat-expansion-panel-header class="!px-2 [&_.mat-content]:pe-11">
            <mat-panel-title class="flex min-w-0 items-center gap-2">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80 shrink-0">image_search</mat-icon>
              @let semanticTitle = I18N.gallery.sidebar.semantic_search | translate;
              <!-- The help icon sits on the right of this row: a long title is cut with an ellipsis, the tooltip carries it whole. -->
              <span class="min-w-0 truncate" [matTooltip]="semanticTitle">{{ semanticTitle }}</span>
            </mat-panel-title>
          </mat-expansion-panel-header>
          <div class="flex min-w-0 flex-col gap-1 pb-1" data-semantic-search>
            <div class="flex min-w-0 items-center gap-1">
              <label class="sr-only" for="semantic-search-input">{{ I18N.gallery.semantic_search | translate }}</label>
              <div class="relative min-w-0 flex-1">
                <input #semanticSearchInput id="semantic-search-input" type="text" role="searchbox" enterkeyhint="search"
                  class="min-h-11 w-full min-w-0 rounded border border-[var(--mat-sys-outline)] bg-[var(--mat-sys-surface-container-lowest)] pl-3 pr-10 text-base text-[var(--mat-sys-on-surface)] focus-visible:outline-2 focus-visible:outline-[var(--mat-sys-primary)]"
                  [value]="store.filters().semanticQuery" (input)="onSemanticSearch($event)"
                  [placeholder]="I18N.gallery.semantic_search_placeholder | translate" />
                @if (store.filters().semanticQuery) {
                  <button type="button" class="absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded cursor-pointer hover:bg-[var(--mat-sys-surface-container-high)] focus-visible:outline-2"
                    (click)="clearSemanticSearch()" [attr.aria-label]="I18N.gallery.clear_semantic_search | translate">
                    <mat-icon class="!text-xl !w-5 !h-5">close</mat-icon>
                  </button>
                }
              </div>
            </div>
            <div class="flex min-w-0 items-center gap-2">
              <span class="shrink-0 text-xs text-[var(--mat-sys-on-surface-variant)]">{{ I18N.gallery.semantic_search_threshold | translate }}</span>
              <mat-slider [min]="0" [max]="SEARCH_THRESHOLD_MAX" [step]="1" [displayWith]="formatThresholdPercent" class="!mx-1 min-w-0 flex-1">
                <input matSliderThumb [value]="searchThresholdValue()" (valueChange)="onSearchThresholdChange($event)"
                  [attr.aria-label]="I18N.gallery.semantic_search_threshold | translate" aria-describedby="semantic-search-threshold-hint" />
              </mat-slider>
              <span class="w-8 shrink-0 text-right text-xs tabular-nums">{{ searchThresholdValue() }}%</span>
            </div>
            <p id="semantic-search-threshold-hint" class="sr-only">{{ I18N.gallery.semantic_search_threshold_hint | translate }}</p>
          </div>
        </mat-expansion-panel>
        </div>
      }
          }
          @case ('persons') {
      <!-- Persons -->
        @let openPersons = sectionStates() | sectionOpen:'persons':true:activeView();
        <mat-expansion-panel class="!mb-1 mt-1" [expanded]="openPersons"
                             (opened)="onSectionToggle('persons', true)"
                             (closed)="onSectionToggle('persons', false)"
                             [style.background-color]="openPersons ? 'var(--mat-sys-surface-container)' : null">
          <mat-expansion-panel-header class="!px-2">
            <mat-panel-title class="flex items-center gap-2">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80">people</mat-icon>
              {{ I18N.gallery.sidebar.persons | translate }}
              @if (sectionActiveCounts()['persons']) {
                <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ sectionActiveCounts()['persons'] }}</span>
              }
            </mat-panel-title>
          </mat-expansion-panel-header>
          <div class="flex flex-col gap-2 pb-2">
            <mat-checkbox
              [aria-describedby]="store.filters().faces_need_names ? 'face-naming-hint' : ''"
              [checked]="store.filters().faces_need_names"
              (change)="store.updateFilter('faces_need_names', $event.checked)"
            >{{ I18N.gallery.faces_need_names | translate }}</mat-checkbox>
            @if (store.filters().faces_need_names) {
              <p id="face-naming-hint" class="text-xs text-gray-500 dark:text-gray-400">{{ (auth.isEdition() ? I18N.gallery.faces_need_names_hint : I18N.gallery.faces_need_names_readonly_hint) | translate }}</p>
            }
            <mat-form-field subscriptSizing="dynamic" class="w-full">
              <mat-label>{{ I18N.gallery.person | translate }}</mat-label>
              <input matInput #sidebarPersonInput
                     [matAutocomplete]="sidebarPersonAuto" [attr.aria-describedby]="selectedPersonIds().length >= personFilterLimit ? 'person-filter-limit' : null"
                     [value]="sidebarPersonQuery()"
                     [placeholder]="selectedPersons().length ? (I18N.gallery.person_add | translate) : ''"
                     (input)="sidebarPersonQuery.set($any($event.target).value)"
                     (focus)="sidebarPersonQuery.set('')" />
              <mat-autocomplete #sidebarPersonAuto="matAutocomplete"
                                (optionSelected)="onSidebarPersonSelected($event)"
                                [hideSingleSelectionIndicator]="true">
                @for (p of filteredPersons(); track p.id) {
                  <mat-option [value]="p.id" [disabled]="selectedPersonIds().length >= personFilterLimit">
                    <div class="flex items-center gap-2">
                      <img appFaceFallback [src]="p.id | personThumbnailUrl" class="w-8 h-8 rounded-full object-cover shrink-0" [alt]="p.name || (I18N.gallery.unknown_person | translate)" loading="lazy" />
                      <span class="text-sm">{{ p.name || (I18N.gallery.unknown_person | translate) }} ({{ p.face_count }})</span>
                    </div>
                  </mat-option>
                }
              </mat-autocomplete>
            </mat-form-field>
            @if (selectedPersonIds().length >= personFilterLimit) { <p id="person-filter-limit" role="status" class="m-0 text-xs">{{ I18N.gallery.people_match.limit | translate:{ max: personFilterLimit } }}</p> }
            @if (selectedPersonIds().length > 1) {
              <fieldset class="m-0 border-0 p-0" [attr.aria-describedby]="'person-match-help'">
                <legend class="text-xs font-medium">{{ I18N.gallery.people_match.title | translate }}</legend>
                <div class="flex gap-3">
                  <label class="inline-flex min-h-11 items-center gap-2"><input type="radio" name="person-match" data-person-match="all" value="all" [checked]="store.filters().person_match === 'all'" (change)="store.updateFilter('person_match', 'all')" />{{ I18N.gallery.people_match.all | translate }}</label>
                  <label class="inline-flex min-h-11 items-center gap-2"><input type="radio" name="person-match" data-person-match="any" value="any" [checked]="store.filters().person_match === 'any'" (change)="store.updateFilter('person_match', 'any')" />{{ I18N.gallery.people_match.any | translate }}</label>
                </div>
                <p id="person-match-help" class="m-0 text-xs text-[var(--mat-sys-on-surface-variant)]">{{ I18N.gallery.people_match.hint | translate }}</p>
              </fieldset>
            }
            @if (selectedPersons().length) {
              <div class="flex flex-wrap gap-1.5">
                @for (p of selectedPersons(); track p.id) {
                  <button class="relative shrink-0 group/person cursor-pointer" [matTooltip]="p.name || (I18N.gallery.unknown_person | translate)" (click)="removePersonChip(p.id)">
                    <img appFaceFallback [src]="p.id | personThumbnailUrl" class="w-9 h-9 rounded-full object-cover" [alt]="p.name || (I18N.gallery.unknown_person | translate)" />
                    <div class="absolute inset-0 rounded-full bg-black/50 flex items-center justify-center opacity-0 group-hover/person:opacity-100 transition-opacity">
                      <mat-icon class="!text-sm !w-4 !h-4 !leading-4 text-white">close</mat-icon>
                    </div>
                  </button>
                }
              </div>
            }
          </div>
        </mat-expansion-panel>
          }
          @case ('date') {
      <!-- Date Range -->
      @let openDate = sectionStates() | sectionOpen:'date':true:activeView();
      <mat-expansion-panel class="!mb-1" [expanded]="openDate"
                           (opened)="onSectionToggle('date', true)"
                           (closed)="onSectionToggle('date', false)"
                           [style.background-color]="openDate ? 'var(--mat-sys-surface-container)' : null">
        <mat-expansion-panel-header class="!px-2">
          <mat-panel-title class="flex items-center gap-2">
            <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80">calendar_today</mat-icon>
            {{ I18N.gallery.sidebar.date | translate }}
            @if (sectionActiveCounts()['date']) {
              <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ sectionActiveCounts()['date'] }}</span>
            }
          </mat-panel-title>
        </mat-expansion-panel-header>
        <div class="flex flex-col gap-2 pb-2">
          <mat-form-field subscriptSizing="dynamic" class="w-full">
            <mat-label>{{ I18N.gallery.date_from | translate }}</mat-label>
            <input matInput [matDatepicker]="fromDp" [value]="store.filters().date_from" (dateChange)="onDateChange('date_from', $event)" />
            <mat-datepicker-toggle matIconSuffix [for]="fromDp" />
            <mat-datepicker #fromDp />
          </mat-form-field>
          <mat-form-field subscriptSizing="dynamic" class="w-full">
            <mat-label>{{ I18N.gallery.date_to | translate }}</mat-label>
            <input matInput [matDatepicker]="toDp" [value]="store.filters().date_to" (dateChange)="onDateChange('date_to', $event)" />
            <mat-datepicker-toggle matIconSuffix [for]="toDp" />
            <mat-datepicker #toDp />
          </mat-form-field>
          <mat-checkbox [checked]="!!store.filters().no_capture_date"
                        (change)="onMissingDateChange($event.checked)">
            {{ I18N.gallery.no_capture_date | translate }}
          </mat-checkbox>
        </div>
      </mat-expansion-panel>
          }
          @case ('content') {
      <!-- Content -->
        @let openContent = sectionStates() | sectionOpen:'content':true:activeView();
        <mat-expansion-panel class="!mb-1" [expanded]="openContent"
                             (opened)="onSectionToggle('content', true)"
                             (closed)="onSectionToggle('content', false)"
                             [style.background-color]="openContent ? 'var(--mat-sys-surface-container)' : null">
          <mat-expansion-panel-header class="!px-2">
            <mat-panel-title class="flex items-center gap-2">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80">label</mat-icon>
              {{ I18N.gallery.sidebar.content | translate }}
              @if (sectionActiveCounts()['content']) {
                <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ sectionActiveCounts()['content'] }}</span>
              }
            </mat-panel-title>
          </mat-expansion-panel-header>
          <div class="flex flex-col gap-2 pb-2">
            @if (typeOptions().length) {
              <mat-form-field subscriptSizing="dynamic" class="w-full">
                <mat-label>{{ I18N.ui.filters.type | translate }}</mat-label>
                <mat-select panelWidth="auto" panelClass="nowrap-panel !max-h-[70vh]" [value]="store.filters().type" (selectionChange)="store.updateFilter('type', $event.value)">
                  <mat-option value="">{{ I18N.gallery.all_photos | translate }}</mat-option>
                  @for (t of typeOptions(); track t.value) {
                    <mat-option [value]="t.value">{{ (t.value === 'top_picks' ? 'photo_types.top_picks' : 'category_names.' + t.value) | translate }} {{ t.count | countSuffix }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
            }
            @if (tagOptions().length || albumTagOptions().length) {
              <mat-form-field subscriptSizing="dynamic" class="w-full">
                <mat-label>{{ (store.selectedTagIsAlbumTag() ? I18N.album_tags.label : I18N.gallery.tag) | translate }}</mat-label>
                <mat-select [value]="store.filters().tag" (selectionChange)="store.updateFilter('tag', $event.value)">
                  <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                  <!-- Declared after "All": the arrow keys follow the place of this template, not of its outlets. -->
                  <ng-template #tagList let-options>
                    @for (t of options; track t.value) {
                      <mat-option [value]="t.value">{{ t.value }} {{ t.count | countSuffix }}</mat-option>
                    }
                  </ng-template>
                  @if (albumTagOptions().length) {
                    <mat-optgroup data-testid="album-tag-group" [label]="I18N.album_tags.group | translate">
                      <ng-container [ngTemplateOutlet]="tagList" [ngTemplateOutletContext]="{ $implicit: albumTagOptions() }" />
                    </mat-optgroup>
                    <mat-optgroup data-testid="content-tag-group" [label]="I18N.album_tags.content_group | translate">
                      <ng-container [ngTemplateOutlet]="tagList" [ngTemplateOutletContext]="{ $implicit: tagOptions() }" />
                    </mat-optgroup>
                  } @else {
                    <ng-container [ngTemplateOutlet]="tagList" [ngTemplateOutletContext]="{ $implicit: tagOptions() }" />
                  }
                </mat-select>
              </mat-form-field>
            }
            <app-album-tag-filters />
            <app-keyword-catalog />
            <app-keyword-tree />
          </div>
        </mat-expansion-panel>
          }
          @case ('tag_rules') {
      <!-- Tag rules -->
        <div class="relative">
        <app-context-help data-section-help="tag_rules" class="absolute end-10 top-1.5 z-10 pointer-coarse:top-0" [iconOnly]="true" [label]="I18N.gallery.tag_groups.help" [keys]="tagRulesHelp" />
        @let tagRulesPanelOpen = activeView() || tagRulesOpen();
        <mat-expansion-panel class="!mb-1" [expanded]="tagRulesPanelOpen"
                             (opened)="onTagRulesToggle(true)"
                             (closed)="onTagRulesToggle(false)"
                             [style.background-color]="tagRulesPanelOpen ? 'var(--mat-sys-surface-container)' : null">
          <mat-expansion-panel-header class="!px-2 [&_.mat-content]:pe-11">
            <mat-panel-title class="flex min-w-0 items-center gap-2">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80 shrink-0">sell</mat-icon>
              @let tagRulesTitle = I18N.gallery.tag_groups.title | translate;
              <span class="min-w-0 truncate" [matTooltip]="tagRulesTitle">{{ tagRulesTitle }}</span>
              @if (sectionActiveCounts()['tag_rules']) {
                <span class="shrink-0 text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ sectionActiveCounts()['tag_rules'] }}</span>
              }
            </mat-panel-title>
          </mat-expansion-panel-header>
          <app-tag-groups />
        </mat-expansion-panel>
        </div>
          }
          @case ('albums') {
      <!-- Albums -->
      @if (store.config()?.features?.show_albums && albums().length) {
        @let openAlbums = sectionStates() | sectionOpen:'albums':false:activeView();
        <mat-expansion-panel class="!mb-1" [expanded]="openAlbums"
                             (opened)="onSectionToggle('albums', true)"
                             (closed)="onSectionToggle('albums', false)"
                             [style.background-color]="openAlbums ? 'var(--mat-sys-surface-container)' : null">
          <mat-expansion-panel-header class="!px-2">
            <mat-panel-title class="flex items-center gap-2">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80">photo_album</mat-icon>
              {{ I18N.albums.title | translate }}
            </mat-panel-title>
          </mat-expansion-panel-header>
          <div class="flex flex-col gap-2 pb-2">
            <mat-form-field subscriptSizing="dynamic" class="w-full">
              <mat-label>{{ I18N.albums.title | translate }}</mat-label>
              <mat-select [value]="store.filters().album_id" (selectionChange)="store.updateFilter('album_id', $event.value)">
                <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                @for (a of albums(); track a.id) {
                  <mat-option [value]="'' + a.id">{{ a.name }}@if (a.photo_count !== null) { ({{ a.photo_count }})}</mat-option>
                }
              </mat-select>
            </mat-form-field>
          </div>
        </mat-expansion-panel>
      }
          }
          @case ('location') {
      <!-- Location filter -->
      @let openLocation = sectionStates() | sectionOpen:'location':false:activeView();
      <mat-expansion-panel class="!mb-1" [expanded]="openLocation"
                           (opened)="onSectionToggle('location', true)"
                           (closed)="onSectionToggle('location', false)"
                           [style.background-color]="openLocation ? 'var(--mat-sys-surface-container)' : null">
        <mat-expansion-panel-header class="!px-2">
          <mat-panel-title class="flex items-center gap-2">
            <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80">place</mat-icon>
            {{ I18N.gallery.sidebar.location | translate }}
            @if (sectionActiveCounts()['location']) {
              <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ sectionActiveCounts()['location'] }}</span>
            }
          </mat-panel-title>
        </mat-expansion-panel-header>
        <div class="flex flex-col gap-2 pb-2">
          <mat-checkbox [checked]="!!store.filters().no_gps" (change)="store.updateFilter('no_gps', $event.checked ? '1' : '')">
            {{ I18N.gallery.no_geolocation | translate }}
          </mat-checkbox>
          @if (store.filters().gps_lat) {
            <div class="text-xs text-[var(--mat-sys-on-surface-variant)] px-1">
              @if (store.gpsLocationName()) {
                {{ store.gpsLocationName() }} — {{ store.filters().gps_radius_km }} km
              } @else {
                {{ +store.filters().gps_lat | number:'1.4-4' }}, {{ +store.filters().gps_lng | number:'1.4-4' }}
                — {{ store.filters().gps_radius_km }} km
              }
            </div>
            <button mat-stroked-button class="w-full" (click)="clearGpsFilter()">
              <mat-icon>close</mat-icon>
              {{ I18N.gallery.gps_clear | translate }}
            </button>
          }
          @if (store.config()?.features?.show_map) {
            <button mat-stroked-button class="w-full" (click)="openGpsFilterMap()">
              <mat-icon>map</mat-icon>
              {{ I18N.gallery.select_on_map | translate }}
            </button>
          }
        </div>
      </mat-expansion-panel>
          }
          @case ('folder') {
      <!-- Folder filter -->
      @if (store.config()?.features?.show_folders || store.filters().path_prefix) {
        @let openFolder = sectionStates() | sectionOpen:'folder':false:activeView();
        <mat-expansion-panel class="!mb-1" [expanded]="openFolder"
                             (opened)="onSectionToggle('folder', true)"
                             (closed)="onSectionToggle('folder', false)"
                             [style.background-color]="openFolder ? 'var(--mat-sys-surface-container)' : null">
          <mat-expansion-panel-header class="!px-2">
            <mat-panel-title class="flex items-center gap-2">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80">folder</mat-icon>
              {{ I18N.gallery.sidebar.folder | translate }}
              @if (sectionActiveCounts()['folder']) {
                <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ sectionActiveCounts()['folder'] }}</span>
              }
            </mat-panel-title>
          </mat-expansion-panel-header>
          <div class="flex flex-col gap-2 pb-2">
            @if (store.filters().path_prefix) {
              <div class="flex items-center gap-1">
                <button mat-stroked-button class="flex-1 min-w-0 !justify-start" [matTooltip]="store.filters().path_prefix"
                        [attr.aria-label]="I18N.gallery.choose_folder | translate" (click)="openFolderPicker()">
                  <mat-icon>folder</mat-icon>
                  <span class="truncate">{{ currentFolderName() }}</span>
                </button>
                <button mat-icon-button [matTooltip]="I18N.gallery.folder_clear | translate"
                        [attr.aria-label]="I18N.gallery.folder_clear | translate" (click)="clearFolderFilter()">
                  <mat-icon>close</mat-icon>
                </button>
              </div>
            } @else {
              <button mat-stroked-button class="w-full" (click)="openFolderPicker()">
                <mat-icon>folder_open</mat-icon>
                {{ I18N.gallery.choose_folder | translate }}
              </button>
            }
          </div>
        </mat-expansion-panel>
      }
          }
          @case ('equipment') {
      <!-- Equipment (always shown: the file-type filters need no library data) -->
        @let openEquipment = sectionStates() | sectionOpen:'equipment':true:activeView();
        <mat-expansion-panel class="!mb-1" [expanded]="openEquipment"
                             (opened)="onSectionToggle('equipment', true)"
                             (closed)="onSectionToggle('equipment', false)"
                             [style.background-color]="openEquipment ? 'var(--mat-sys-surface-container)' : null">
          <mat-expansion-panel-header class="!px-2">
            <mat-panel-title class="flex items-center gap-2">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80">photo_camera</mat-icon>
              {{ I18N.gallery.sidebar.equipment | translate }}
              @if (sectionActiveCounts()['equipment']) {
                <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ sectionActiveCounts()['equipment'] }}</span>
              }
            </mat-panel-title>
          </mat-expansion-panel-header>
          <div class="flex flex-col gap-2 pb-2">
            @if (cameraOptions().length) {
              <mat-form-field subscriptSizing="dynamic" class="w-full">
                <mat-label>{{ I18N.gallery.camera | translate }}</mat-label>
                <mat-select [value]="store.filters().camera" (selectionChange)="store.updateFilter('camera', $event.value)">
                  <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                  @for (c of cameraOptions(); track c.value) {
                    <mat-option [value]="c.value">{{ c.value }} {{ c.count | countSuffix }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
            }
            @if (lensOptions().length) {
              <mat-form-field subscriptSizing="dynamic" class="w-full">
                <mat-label>{{ I18N.gallery.lens | translate }}</mat-label>
                <mat-select [value]="store.filters().lens" (selectionChange)="store.updateFilter('lens', $event.value)">
                  <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                  @for (l of lensOptions(); track l.value) {
                    <mat-option [value]="l.value">{{ l.value }} {{ l.count | countSuffix }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
            }
            <mat-form-field subscriptSizing="dynamic" class="w-full" data-test="file-type-filter">
              <mat-label [appHelpTip]="I18N.gallery.sidebar.metric_help.file_type | translate">{{ I18N.gallery.file_type | translate }}</mat-label>
              <mat-select multiple [value]="store.filters().file_type | fileTypeTokens" aria-describedby="metric-help-file_type"
                          [placeholder]="I18N.gallery.all | translate"
                          (selectionChange)="store.updateFilter('file_type', $event.value.join(','))">
                @for (t of fileTypes; track t) {
                  <mat-option [value]="t">{{ ('gallery.file_types.' + t) | translate }}</mat-option>
                }
              </mat-select>
            </mat-form-field>
            <span class="sr-only" id="metric-help-file_type">{{ I18N.gallery.sidebar.metric_help.file_type | translate }}</span>
            <mat-form-field subscriptSizing="dynamic" class="w-full" data-test="raw-companion-filter">
              <mat-label [appHelpTip]="I18N.gallery.sidebar.metric_help.raw_companion | translate">{{ I18N.gallery.raw_companion | translate }}</mat-label>
              <mat-select [value]="store.filters().raw_companion" aria-describedby="metric-help-raw_companion" (selectionChange)="store.updateFilter('raw_companion', $event.value)">
                <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                @for (v of rawCompanionValues; track v) {
                  <mat-option [value]="v">{{ ('gallery.raw_companions.' + v) | translate }}</mat-option>
                }
              </mat-select>
            </mat-form-field>
            <span class="sr-only" id="metric-help-raw_companion">{{ I18N.gallery.sidebar.metric_help.raw_companion | translate }}</span>
          </div>
        </mat-expansion-panel>
          }
          @case ('refine') { <ng-container [ngTemplateOutlet]="reviewSettings" /> }
          <!-- Ratings render inside the Review settings above. -->
          @case ('gallery.sidebar.ratings') {}
          @case ('color_quality') {
      <!-- Color & Quality tier -->
      @if (colorTempOptions().length || hueOptions().length || qualityTiers.length) {
        @let openColorQuality = sectionStates() | sectionOpen:'color_quality':false:activeView();
        <mat-expansion-panel class="!mb-1" [expanded]="openColorQuality"
                             (opened)="onSectionToggle('color_quality', true)"
                             (closed)="onSectionToggle('color_quality', false)"
                             [style.background-color]="openColorQuality ? 'var(--mat-sys-surface-container)' : null">
          <mat-expansion-panel-header class="!px-2">
            <mat-panel-title class="flex items-center gap-2">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80">palette</mat-icon>
              {{ I18N.gallery.sidebar.color_quality | translate }}
              @if (sectionActiveCounts()['color_quality']) {
                <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ sectionActiveCounts()['color_quality'] }}</span>
              }
            </mat-panel-title>
          </mat-expansion-panel-header>
          <div class="flex flex-col gap-2 pb-2">
            <!-- Quality tier -->
            <mat-form-field subscriptSizing="dynamic" class="w-full">
              <mat-label [appHelpTip]="I18N.gallery.sidebar.metric_help.quality_tier | translate">{{ I18N.gallery.quality_tier | translate }}</mat-label>
              <mat-select [value]="store.filters().quality_tier" aria-describedby="metric-help-quality_tier" (selectionChange)="store.updateFilter('quality_tier', $event.value)">
                <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                @for (t of qualityTiers; track t) {
                  <mat-option [value]="t">{{ ('gallery.quality_tiers.' + t) | translate }}</mat-option>
                }
              </mat-select>
            </mat-form-field>
            <span class="sr-only" id="metric-help-quality_tier">{{ I18N.gallery.sidebar.metric_help.quality_tier | translate }}</span>
            <!-- Color temperature -->
            @if (colorTempOptions().length) {
              <mat-form-field subscriptSizing="dynamic" class="w-full">
                <mat-label [appHelpTip]="I18N.gallery.sidebar.metric_help.color_temp | translate">{{ I18N.gallery.color_temp | translate }}</mat-label>
                <mat-select [value]="store.filters().color_temp" aria-describedby="metric-help-color_temp" (selectionChange)="store.updateFilter('color_temp', $event.value)">
                  <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                  @for (c of colorTempOptions(); track c.value) {
                    <mat-option [value]="c.value">{{ ('gallery.color_temps.' + c.value) | translate }} {{ c.count | countSuffix }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
              <span class="sr-only" id="metric-help-color_temp">{{ I18N.gallery.sidebar.metric_help.color_temp | translate }}</span>
            }
            <!-- Hue buckets as colour chips -->
            @if (hueOptions().length) {
              <span class="text-xs text-[var(--mat-sys-on-surface-variant)] px-1" [appHelpTip]="I18N.gallery.sidebar.metric_help.hue_bucket | translate">{{ I18N.gallery.hue | translate }}</span>
              <span class="sr-only" id="metric-help-hue_bucket">{{ I18N.gallery.sidebar.metric_help.hue_bucket | translate }}</span>
              <div class="flex flex-wrap gap-1.5" role="group" [attr.aria-label]="I18N.gallery.hue | translate" aria-describedby="metric-help-hue_bucket">
                @for (h of hueOptions(); track h.value) {
                  <button type="button"
                    class="flex items-center gap-1.5 rounded-full pl-1.5 pr-2.5 py-1 text-xs border border-[var(--mat-sys-outline-variant)] cursor-pointer"
                    [class.!border-[var(--mat-sys-primary)]]="store.filters().hue_bucket === h.value"
                    [class.bg-[var(--mat-sys-primary-container)]]="store.filters().hue_bucket === h.value"
                    [attr.aria-pressed]="store.filters().hue_bucket === h.value"
                    [matTooltip]="('gallery.hue_buckets.' + h.value | translate) + (h.count | countSuffix)"
                    (click)="toggleHueBucket(h.value)">
                    <span class="w-3.5 h-3.5 rounded-full shrink-0 border border-black/10" [style.background-color]="hueSwatches[h.value]"></span>
                    {{ ('gallery.hue_buckets.' + h.value) | translate }}
                  </button>
                }
              </div>
            }
          </div>
        </mat-expansion-panel>
      }
          }
          @case ('score_presence') {
      @let openScorePresence = sectionStates() | sectionOpen:'score_presence':false:activeView();
      <mat-expansion-panel class="!mb-1" data-section="score_presence" [expanded]="openScorePresence"
                           (opened)="onSectionToggle('score_presence', true)"
                           (closed)="onSectionToggle('score_presence', false)"
                           [style.background-color]="openScorePresence ? 'var(--mat-sys-surface-container)' : null">
        <mat-expansion-panel-header class="!px-2">
          <mat-panel-title class="flex items-center gap-2">
            <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80">fact_check</mat-icon>
            {{ I18N.gallery.measurements.title | translate }}
            @if (sectionActiveCounts()['score_presence']) {
              <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ sectionActiveCounts()['score_presence'] }}</span>
            }
          </mat-panel-title>
        </mat-expansion-panel-header>
        <app-score-presence [metrics]="scorePresenceMetrics" />
      </mat-expansion-panel>
          }
          @case ('view') { <ng-container [ngTemplateOutlet]="displayLayoutSettings" /><ng-container [ngTemplateOutlet]="displaySettings" /> }
          @default {
            @if (panel === compositionSection ? compositionPanel() : metricGroupsByKey()[panel]; as group) {
              <ng-container [ngTemplateOutlet]="metricPanel" [ngTemplateOutletContext]="{ $implicit: group }" />
            }
          }
        }
        }
      }

      <ng-template #metricPanel let-group>
        @let openGroup = sectionStates() | sectionOpen:group.sectionKey:false:activeView();
        <mat-expansion-panel class="!mb-1" [expanded]="openGroup"
                             (opened)="onSectionToggle(group.sectionKey, true)"
                             (closed)="onSectionToggle(group.sectionKey, false)"
                             [style.background-color]="openGroup ? 'var(--mat-sys-surface-container)' : null">
          <mat-expansion-panel-header class="!px-2">
            <mat-panel-title class="flex items-center gap-2">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-none opacity-80" [class]="group.sectionKey | markTone">{{ sectionIcons[group.sectionKey] || 'tune' }}</mat-icon>
              {{ group.sectionKey | translate }}
              @if (sectionActiveCounts()[group.sectionKey]) {
                <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ sectionActiveCounts()[group.sectionKey] }}</span>
              }
            </mat-panel-title>
          </mat-expansion-panel-header>
          <div class="flex flex-col gap-1 pb-1">
            @if (group.sectionKey === compositionSection && patternOptions().length) {
              <mat-form-field subscriptSizing="dynamic" class="w-full">
                <mat-label>{{ I18N.gallery.composition_pattern | translate }}</mat-label>
                <mat-select [value]="store.filters().composition_pattern" (selectionChange)="store.updateFilter('composition_pattern', $event.value)">
                  <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                  @for (p of patternOptions(); track p.value) {
                    <mat-option [value]="p.value">{{ ('composition_patterns.' + p.value) | translate }} {{ p.count | countSuffix }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
            }
            @for (def of group.filters; track def.id) {
              <ng-container [ngTemplateOutlet]="metricRow" [ngTemplateOutletContext]="{ $implicit: def }" />
            }
          </div>
        </mat-expansion-panel>
      </ng-template>

      <span id="filter-pin-limit" class="sr-only">{{ I18N.gallery.sidebar.pins.limit | translate:{ max: pinLimit } }}</span>
      <ng-template #metricRow let-def>
        <div class="flex flex-col gap-0" [attr.data-metric]="def.id">
          <div class="flex min-h-11 items-center gap-1">
            <span class="min-w-0 flex-1 text-xs px-1" [appHelpTip]="def.helpKey | translate">{{ def.labelKey | translate }}</span>
            <button #metricPin type="button" mat-icon-button [attr.data-pin-filter]="def.id" class="shrink-0"
                    [disabled]="!pinnedIds().has(def.id) && pinLimitReached()"
                    [attr.aria-pressed]="pinnedIds().has(def.id)"
                    [attr.aria-label]="(pinnedIds().has(def.id) ? I18N.gallery.sidebar.pins.remove : I18N.gallery.sidebar.pins.add) | translate:{ name: (def.labelKey | translate) }"
                    [attr.aria-describedby]="pinLimitReached() ? 'filter-pin-limit' : null" (click)="togglePin(def)">
              <mat-icon>{{ pinnedIds().has(def.id) ? 'star' : 'star_border' }}</mat-icon>
            </button>
          </div>
          <span class="sr-only" [id]="'metric-help-' + def.id">{{ def.helpKey | translate }}</span>
          <div class="flex items-center gap-1">
            <div class="flex-1 flex flex-col">
              @if (store.metricRanges()[def.minKey]; as range) {
                <app-metric-sparkline [range]="range" />
              }
              <mat-slider [min]="def.sliderMin" [max]="def.sliderMax" [step]="def.step" class="w-full">
                <input matSliderStartThumb
                  [value]="$any(store.filters())[def.minKey] ? +$any(store.filters())[def.minKey] : def.sliderMin"
                  (valueChange)="onDynamicRangeChange(def, 'min', $event)"
                  [attr.aria-label]="(def.labelKey | translate) + ' min'" [attr.aria-describedby]="'metric-help-' + def.id" />
                <input matSliderEndThumb
                  [value]="$any(store.filters())[def.maxKey] ? +$any(store.filters())[def.maxKey] : def.sliderMax"
                  (valueChange)="onDynamicRangeChange(def, 'max', $event)"
                  [attr.aria-label]="(def.labelKey | translate) + ' max'" [attr.aria-describedby]="'metric-help-' + def.id" />
              </mat-slider>
            </div>
            <span class="text-xs text-[var(--mat-sys-on-surface-variant)] text-right" [class]="def.spanWidth">
              @if ($any(store.filters())[def.minKey] || $any(store.filters())[def.maxKey]) {
                {{ store.filters() | filterDisplay:def }}
              } @else {
                {{ I18N.gallery.sidebar.any | translate }}
              }
            </span>
          </div>
        </div>
      </ng-template>
    </div>
    </mat-tab-nav-panel>


    <!-- Save as smart album (pinned footer, shown only when relevant) -->
    @if (store.config()?.features?.show_albums && auth.isEdition() && store.activeFilterCount() > 0 && !store.filters().album_id) {
      <div class="shrink-0 px-2 py-2 border-t border-[var(--mat-sys-outline-variant)] bg-[var(--mat-sys-surface)]">
        <button mat-stroked-button class="w-full" [matTooltip]="I18N.albums.save_smart_tooltip | translate" (click)="saveAsSmartAlbum()">
          <mat-icon>bookmark_add</mat-icon>
          {{ I18N.albums.save_smart | translate }}
        </button>
      </div>
    }
</div></ng-template>
<ng-template #reviewSettings>
      <div data-section="review" class="flex flex-col gap-2 px-1 pt-1 pb-2">
        <div class="flex flex-col">
          @for (row of reviewRows(); track row.id) {
            @if ($index === 1) {
              <span class="text-xs uppercase text-[var(--mat-sys-on-surface-variant)] mt-2 mb-1 px-2">{{ I18N.gallery.sidebar.review.sets | translate }}</span>
            }
            <button type="button" matRipple class="flex w-full min-h-10 items-center gap-3 rounded-md px-2 py-1 text-left hover:bg-[var(--mat-sys-surface-container-high)] focus-visible:outline-2 focus-visible:outline-[var(--mat-sys-primary)] aria-disabled:opacity-50"
              [attr.data-row]="row.id" aria-haspopup="menu"
              [matMenuTriggerFor]="row.lockedKey ? null : menu" [attr.aria-disabled]="row.lockedKey ? true : null"
              [attr.aria-label]="I18N.gallery.sidebar.review.value_aria | translate:{ label: (row.labelKey | translate), value: (row.valueLabelKey | translate) }"
              [appHelpTip]="(row.lockedKey ?? row.helpKey) | translate">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-5 shrink-0 opacity-80">{{ row.icon }}</mat-icon>
              <span class="flex-1 min-w-0 text-sm break-words">{{ row.labelKey | translate }}</span>
              <span class="shrink-0 text-xs text-[var(--mat-sys-on-surface-variant)]" data-value>{{ row.valueLabelKey | translate }}</span>
              <mat-icon class="!text-xl !w-5 !h-5 !leading-5 shrink-0 opacity-70">expand_more</mat-icon>
            </button>
            <mat-menu #menu="matMenu">
              <ng-template matMenuContent>
              @for (option of row.options; track option.value) {
                <button type="button" mat-menu-item role="menuitemradio" [attr.data-option]="option.value"
                  [attr.aria-checked]="option.value === row.value"
                  [appHelpTip]="option.descKey | translate"
                  (click)="onSegment(row.id, option.value)">
                  <mat-icon [class.invisible]="option.value !== row.value">check</mat-icon>
                  <span class="flex flex-col py-1">
                    <span class="text-sm">{{ option.labelKey | translate }}</span>
                    <span class="text-xs text-[var(--mat-sys-on-surface-variant)] whitespace-normal leading-snug">{{ option.descKey | translate }}</span>
                  </span>
                </button>
              }
              </ng-template>
            </mat-menu>
          }
        </div>

        <div class="flex flex-col" data-row="quick">
          <span class="text-xs uppercase text-[var(--mat-sys-on-surface-variant)] mt-2 mb-1 px-2" data-test="quick-title">{{ I18N.gallery.sidebar.review.quick | translate }}</span>
          @if (!pinnedIds().has('star_rating_range')) {
            <button #reviewRating type="button" matRipple class="flex w-full min-h-10 items-center gap-3 rounded-md px-2 py-1 text-left hover:bg-[var(--mat-sys-surface-container-high)] focus-visible:outline-2 focus-visible:outline-[var(--mat-sys-primary)]"
              data-row="rating" aria-haspopup="menu" [matMenuTriggerFor]="ratingMenu"
              [attr.aria-label]="I18N.gallery.sidebar.review.value_aria | translate:{ label: (I18N.gallery.star_rating_range | translate), value: (ratingValue().key | translate:ratingValue().vars) }"
              [appHelpTip]="I18N.gallery.sidebar.review.rating_help | translate">
              <mat-icon class="!text-xl !w-5 !h-5 !leading-5 shrink-0 opacity-80">{{ ratingOption() === 'any' ? 'star_border' : 'star' }}</mat-icon>
              <span class="flex-1 min-w-0 text-sm break-words">{{ I18N.gallery.star_rating_range | translate }}</span>
              <span class="shrink-0 text-xs text-[var(--mat-sys-on-surface-variant)]" data-value>{{ ratingValue().key | translate:ratingValue().vars }}</span>
              <mat-icon class="!text-xl !w-5 !h-5 !leading-5 shrink-0 opacity-70">expand_more</mat-icon>
            </button>
            <mat-menu #ratingMenu="matMenu">
              @for (option of ratingOptions; track option.id) {
                <button type="button" mat-menu-item role="menuitemradio" [attr.data-option]="option.id"
                  [attr.aria-checked]="ratingOption() === option.id" (click)="setRating(option.id)">
                  <mat-icon [class.invisible]="ratingOption() !== option.id">check</mat-icon>{{ option.key | translate:option.vars }}
                </button>
              }
            </mat-menu>
          }
          <mat-checkbox data-toggle="favorites_only" [checked]="store.filters().favorites_only"
            [appHelpTip]="I18N.gallery.sidebar.refine_help.favorites_only | translate"
            (change)="store.updateFilter('favorites_only', $event.checked)">{{ I18N.gallery.favorites_only | translate }}</mat-checkbox>
          <mat-checkbox data-toggle="is_monochrome" [checked]="store.filters().is_monochrome"
            [appHelpTip]="I18N.gallery.sidebar.refine_help.monochrome_only | translate"
            (change)="store.updateFilter('is_monochrome', $event.checked)">{{ I18N.gallery.monochrome_only | translate }}</mat-checkbox>
        </div>

        <!-- A correction is invisible in the labels until the detector runs
             again, so without this the only record of one still pending is
             the user's memory. Edition-only: nobody else can make one. -->
        @if (auth.isEdition()) {
          <span class="text-xs uppercase text-[var(--mat-sys-on-surface-variant)] mt-2">{{ I18N.gallery.sidebar.review.edition | translate }}</span>
          <mat-checkbox data-toggle="manual_faces_need_review" [checked]="store.filters().manual_faces_need_review"
            [appHelpTip]="I18N.gallery.sidebar.refine_help.manual_faces_need_review | translate"
            (change)="store.updateFilter('manual_faces_need_review', $event.checked)">{{ I18N.gallery.manual_faces_need_review | translate }}</mat-checkbox>
          @if (store.filters().manual_faces_need_review) {
            <p class="text-xs text-gray-500 dark:text-gray-400">{{ I18N.gallery.manual_faces_review_hint | translate }}</p>
          }
          <mat-form-field appearance="outline" subscriptSizing="dynamic" class="w-full">
            <mat-label>{{ I18N.gallery.sequence_override.label | translate }}</mat-label>
            <mat-select [value]="store.filters().sequence_override"
                        [appHelpTip]="I18N.gallery.sidebar.refine_help.sequence_override | translate"
                        (selectionChange)="store.updateFilter('sequence_override', $event.value)">
              <mat-option value="">{{ I18N.gallery.sequence_override.all | translate }}</mat-option>
              <mat-option value="any">{{ I18N.gallery.sequence_override.any | translate }}</mat-option>
              <mat-option value="suppressed">{{ I18N.gallery.sequence_override.suppressed | translate }}</mat-option>
              <mat-option value="forced">{{ I18N.gallery.sequence_override.forced | translate }}</mat-option>
            </mat-select>
          </mat-form-field>
        }
      </div>
</ng-template>
<ng-template #displayLayoutSettings>
        <div data-section="view-layout" class="flex flex-col gap-2 px-1 pt-1">
          <div class="flex items-center gap-2">
            <span class="text-sm text-[var(--mat-sys-on-surface-variant)] shrink-0">{{ I18N.gallery.layout_mode | translate }}</span>
            <div class="ml-auto flex gap-1"><ng-container [ngTemplateOutlet]="layoutControls()" /></div>
          </div>
          @if (sliderConfig(); as sc) {
            <div class="flex items-center gap-2">
              <span class="text-sm text-[var(--mat-sys-on-surface-variant)] shrink-0" [matTooltip]="I18N.gallery.display_tips.thumbnail_size | translate">{{ I18N.gallery.thumbnail_size | translate }}</span>
              <span id="display-tip-thumbnail-size" class="sr-only">{{ I18N.gallery.display_tips.thumbnail_size | translate }}</span>
              <mat-slider [min]="thumbnailSliderMin()" [max]="sc.max_px" [step]="sc.step_px" class="flex-1">
                <input matSliderThumb #thumb="matSliderThumb" aria-describedby="display-tip-thumbnail-size" [value]="store.cardWidth()" (input)="store.previewCardWidth(thumb.value)" (valueChange)="store.setCardWidth($event)" [attr.aria-label]="I18N.gallery.thumbnail_size | translate" />
              </mat-slider>
              <span class="text-xs text-[var(--mat-sys-on-surface-variant)] w-10 text-right">{{ store.cardWidth() }}px</span>
            </div>
          }
        </div>
</ng-template>
<ng-template #displaySettings>
      <!-- View (display preferences, not filters): the tab's only section, so no panel around it -->
        <div data-section="view" class="flex flex-col gap-2 px-1 pt-1 pb-2">
          <mat-checkbox data-face-outline-toggle [checked]="faceOutlines.enabled()" (change)="faceOutlines.setEnabled($event.checked)"
            aria-describedby="display-tip-face-outlines" [matTooltip]="I18N.gallery.display_tips.face_outlines | translate">{{ I18N.gallery.face_outlines | translate }}</mat-checkbox>
          <span id="display-tip-face-outlines" class="sr-only">{{ I18N.gallery.display_tips.face_outlines | translate }}</span>
          @if (store.galleryMode() !== 'mosaic') {
            <mat-checkbox
              [checked]="store.filters().hide_details"
              (change)="store.updateFilter('hide_details', $event.checked)"
              [matTooltip]="I18N.gallery.display_tips.hide_details | translate"
            >{{ I18N.gallery.hide_details | translate }}</mat-checkbox>
          }
          <mat-checkbox
            [checked]="store.virtualScroll()"
            (change)="store.setVirtualScroll($event.checked)"
            [matTooltip]="I18N.gallery.display_tips.fast_scrolling | translate"
          >{{ I18N.gallery.sidebar.virtual_scroll | translate }}</mat-checkbox>
          <button mat-button data-card-actions class="!min-h-11 !w-full !justify-start" (click)="openCardActionsDialog()"
                  [matTooltip]="I18N.gallery.display_tips.card_buttons | translate">
            <mat-icon>tune</mat-icon>{{ I18N.gallery.card_actions.open | translate }}
          </button>
        </div>
<ng-container [ngTemplateOutlet]="displayExtras()" /></ng-template>
@if (!portSettings()) { <ng-container [ngTemplateOutlet]="bodyContent" /> }
  `,
})
export class GalleryFilterSidebarComponent {
  protected readonly faceOutlines = inject(FaceOutlinePreferences);
  readonly portSettings = input(false);
  readonly bodyContent = viewChild<TemplateRef<unknown>>('bodyContent');
  readonly reviewSettings = viewChild<TemplateRef<unknown>>('reviewSettings');
  readonly displaySettings = viewChild<TemplateRef<unknown>>('displaySettings');
  readonly displayLayoutSettings = viewChild<TemplateRef<unknown>>('displayLayoutSettings');
  readonly displayExtras = input<TemplateRef<unknown> | null>(null);
  readonly effectiveTab = computed(() => this.portSettings() && ['review', 'display'].includes(this.activeTab()) ? DEFAULT_TAB : this.activeTab());
  readonly layoutControls = input<TemplateRef<unknown> | null>(null);
  protected readonly scorePresenceMetrics = [
    ...ADDITIONAL_FILTERS.filter(def => SCORE_PRESENCE_KEYS.has(def.minKey)),
    { minKey: 'min_topiq', labelKey: 'gallery.topiq_range' },
  ];
  protected readonly I18N = i18nKeys();
  readonly store = inject(GalleryStore);
  readonly auth = inject(AuthService);
  private dialog = inject(MatDialog);
  private readonly loadAction = injectLazyAction();
  private albumService = inject(AlbumService);
  private readonly filterPins = inject(FilterPinsService);
  private readonly injector = inject(Injector);
  private readonly metricPins = viewChildren<unknown, ElementRef<HTMLButtonElement>>('metricPin', { read: ElementRef });
  private readonly reviewRating = viewChild<unknown, ElementRef<HTMLButtonElement>>('reviewRating', { read: ElementRef });
  protected readonly pinLimit = FILTER_PIN_LIMIT;
  protected readonly pinsHelpParams = { max: FILTER_PIN_LIMIT };
  private readonly pinnableIds = computed(() => Object.values(this.filtersBySection()).flat().map(def => def.id));
  readonly pinnedIds = computed(() => new Set(this.filterPins.ids(this.pinnableIds())));
  readonly pinLimitReached = computed(() => this.pinnedIds().size >= FILTER_PIN_LIMIT);
  readonly pinnedFilters = computed(() => {
    const available = new Map(Object.values(this.filtersBySection()).flat().map(def => [def.id, def]));
    return [...this.pinnedIds()].flatMap(id => {
      const def = available.get(id);
      return def ? [this.clampDef(def)] : [];
    });
  });

  togglePin(def: AdditionalFilterDef): void {
    if (!Object.values(this.filtersBySection()).flat().some(item => item.id === def.id)) return;
    const trigger = this.metricPins().find(pin => pin.nativeElement.dataset['pinFilter'] === def.id)?.nativeElement;
    const owner = this.auth.identity();
    const restoreFocus = trigger && trigger.ownerDocument.activeElement === trigger;
    const wasPinned = this.pinnedIds().has(def.id);
    if (!this.filterPins.toggle(def.id, this.pinnableIds())) return;
    if (wasPinned && !this.filterQuery().trim()) {
      const tab = TAB_IDS.find(id => TAB_SECTIONS[id].includes(def.sectionKey));
      // In the Active filters view, a filter whose panel is shown there stays in the view.
      if (tab && !(this.activeView() && this.activeViewPanels().includes(def.sectionKey))) this.selectTab(tab);
      this.onSectionToggle(def.sectionKey, true);
    }
    if (restoreFocus) afterNextRender(() => {
      const focused = trigger.ownerDocument.activeElement;
      if (this.auth.identity() !== owner || (focused !== trigger && focused !== trigger.ownerDocument.body)) return;
      const destination = this.metricPins().find(pin => pin.nativeElement.dataset['pinFilter'] === def.id)?.nativeElement
        ?? (def.id === 'star_rating_range' ? this.reviewRating()?.nativeElement : null);
      destination?.focus();
    }, { injector: this.injector });
  }

  readonly albums = signal<Album[]>([]);
  readonly sectionStates = signal<Record<string, boolean>>(loadSectionStates());
  readonly activeTab = signal<SidebarTabId>(loadActiveTab());
  private readonly scrollArea = viewChild<ElementRef<HTMLElement>>('scrollArea');
  private readonly coarsePointer = useCoarsePointerSignal();
  readonly sliderConfig = computed(() => this.store.config()?.display?.thumbnail_slider ?? null);

  protected readonly SEARCH_THRESHOLD_MAX = SEARCH_THRESHOLD_MAX;

  /** MatSlider's own `aria-valuetext` host binding wins over an `[attr.]` one on
   *  the thumb, so the unit has to come through `displayWith` -- a bare "5" is
   *  what a screen reader announced otherwise. */
  protected readonly formatThresholdPercent = (value: number): string => `${value}%`;

  /** Open the hover-button customiser: reorder and show/hide what the photo
   *  cards' top row offers. Writes go through CardActionsService on save. */
  protected openCardActionsDialog(): void {
    this.dialog.open(CardActionsDialogComponent, { width: '26rem', autoFocus: false });
  }

  /** The value being dragged right now, before the 400ms debounce commits it.
   *
   *  Without it the percent readout reads the committed filter, so it stays
   *  frozen at the old number for the whole drag and only catches up 400ms
   *  after the thumb is released -- the slider looked dead while in use. */
  private readonly thresholdDraft = signal<number | null>(null);

  /** Numeric mirror of the string filter for the `<input matSliderThumb [value]>`
   *  binding, and for the percent readout next to it -- a computed, never a
   *  template method call (per project rule).
   *
   *  Unseeded ('') must NOT render as 0: the server only omits `threshold`
   *  entirely when the client sends nothing, then gates at its own calibrated
   *  default (`config.search_threshold_default`) -- so the thumb and readout
   *  fall back to that same effective value rather than lying about a 0%
   *  gate. Falls back to 0 only if config itself hasn't loaded yet. */
  protected readonly searchThresholdValue = computed(() => {
    const draft = this.thresholdDraft();
    if (draft !== null) return draft;
    const raw = this.store.filters().search_threshold;
    if (raw) return Number(raw);
    const seeded = seededSearchThreshold(this.store.config()?.search_threshold_default);
    return seeded ? Number(seeded) : 0;
  });

  /**
   * Lowest card width the thumbnail slider offers.
   *
   * On a touch device the server minimum is below the mobile column floor for
   * the whole of the slider's travel, so every stop renders the same 3 columns
   * and the control is inert; MOBILE_MIN_CARD_WIDTH_PX is the first width that
   * clears the floor on a 390px screen. A mouse-driven window keeps the server's
   * minimum: there the floor never applies and the existing travel already works.
   */
  readonly thumbnailSliderMin = computed(() => {
    const configured = this.sliderConfig()?.min_px ?? MOBILE_MIN_CARD_WIDTH_PX;
    return this.coarsePointer.isCoarsePointer()
      ? Math.min(configured, MOBILE_MIN_CARD_WIDTH_PX)
      : configured;
  });

  // Person autocomplete (multi-select with search)
  protected readonly personFilterLimit = PERSON_FILTER_LIMIT;
  readonly sidebarPersonQuery = signal('');
  private readonly sidebarPersonInput = viewChild<ElementRef<HTMLInputElement>>('sidebarPersonInput');

  readonly typeOptions = computed(() => this.withSelected(
    this.store.shownTypes().map(({ id, count }) => ({ value: id, count })), this.store.filters().type));
  readonly albumTagOptions = computed(() => this.withSelected(
    this.store.shownAlbumTags(), this.store.selectedTagIsAlbumTag() ? this.store.filters().tag : ''));
  /** A chosen album tag stays in its own group: the content tags must not list it a second time. */
  readonly tagOptions = computed(() => {
    const { tag } = this.store.filters();
    return this.withSelected(this.store.shownTags(), this.albumTagOptions().some(t => t.value === tag) ? '' : tag);
  });
  readonly cameraOptions = computed(() => this.withSelected(this.store.shownCameras(), this.store.filters().camera));
  readonly lensOptions = computed(() => this.withSelected(this.store.shownLenses(), this.store.filters().lens));
  readonly patternOptions = computed(() => this.withSelected(this.store.shownPatterns(), this.store.filters().composition_pattern));
  readonly colorTempOptions = computed(() => this.withSelected(this.store.shownColorTemps(), this.store.filters().color_temp));
  readonly hueOptions = computed(() => this.withSelected(this.store.shownHueBuckets(), this.store.filters().hue_bucket));

  /** A folder list is cut and may miss the selected value: keep it, without a count it cannot vouch for. */
  private withSelected(options: FilterOption[], value: string): { value: string; count: number | null }[] {
    if (!this.store.filters().path_prefix || !value || options.some(o => o.value === value)) return options;
    return [...options, { value, count: null }];
  }

  readonly selectedPersonIds = computed(() => {
    const raw = this.store.filters().person_id;
    return raw ? raw.split(',') : [];
  });

  readonly selectedPersons = computed(() => {
    const ids = new Set(this.selectedPersonIds());
    if (!ids.size) return [];
    return this.store.knownPersons().filter(p => ids.has(String(p.id)));
  });

  readonly filteredPersons = computed(() => {
    const query = this.sidebarPersonQuery().toLowerCase().trim();
    const selected = new Set(this.selectedPersonIds());
    const all = this.store.shownPersons().filter(p => !selected.has(String(p.id)));
    if (!query) return all;
    return all.filter(p => p.name?.toLowerCase().includes(query));
  });

  removePersonChip(id: number): void {
    const ids = this.selectedPersonIds().filter(pid => pid !== String(id));
    this.store.updateFilter('person_id', ids.join(','));
  }

  onSidebarPersonSelected(event: MatAutocompleteSelectedEvent): void {
    const id = String(event.option.value);
    const current = this.selectedPersonIds();
    if (!current.includes(id) && current.length < PERSON_FILTER_LIMIT) {
      this.store.updateFilter('person_id', [...current, id].join(','));
    }
    this.sidebarPersonQuery.set('');
    const el = this.sidebarPersonInput()?.nativeElement;
    if (el) el.value = '';
  }

  readonly currentFolderName = computed(() => folderDisplayName(this.store.filters().path_prefix));

  readonly sectionIcons = SECTION_ICONS;
  private i18n = inject(I18nService);

  // Quality tiers (on-the-fly, derived server-side from aggregate thresholds).
  readonly qualityTiers = ['excellent', 'good', 'fair', 'poor'] as const;
  readonly fileTypes = FILE_TYPES;
  readonly rawCompanionValues = RAW_COMPANION_VALUES;

  // Representative swatch colour per hue bucket (mid-hue, full saturation).
  readonly hueSwatches: Record<string, string> = {
    red: '#e53935', orange: '#fb8c00', yellow: '#fdd835', green: '#43a047',
    cyan: '#00acc1', blue: '#1e88e5', purple: '#8e24aa', magenta: '#d81b60',
  };


  toggleHueBucket(value: string): void {
    const current = this.store.filters().hue_bucket;
    this.store.updateFilter('hue_bucket', current === value ? '' : value);
  }

  readonly filterQuery = signal('');

  private readonly translatedDefs = computed(() => {
    this.i18n.translations();
    const m: Record<string, { label: string; section: string }> = {};
    for (const d of ADDITIONAL_FILTERS) {
      m[d.id] = { label: this.i18n.t(d.labelKey).toLowerCase(), section: this.i18n.t(d.sectionKey).toLowerCase() };
    }
    return m;
  });

  private clampDef(def: AdditionalFilterDef): AdditionalFilterDef {
    const r = this.store.metricRanges()[def.minKey];
    if (!r) return def;
    let lo = Number((Math.floor(r.min / def.step + 1e-9) * def.step).toFixed(6));
    let hi = Number((Math.ceil(r.max / def.step - 1e-9) * def.step).toFixed(6));
    if (!(hi > lo)) return def;
    // Never clamp away an active filter value: if a persisted/URL value sits
    // outside the data-driven bounds, widen the bounds so the slider can still
    // represent and reach it. Otherwise the thumb pins to the edge while the
    // effective filter (and its display text + active-count badge) keep the old
    // out-of-range value, with no way to drag back to it.
    const f = this.store.filters() as unknown as Record<string, unknown>;
    const activeMin = Number(f[def.minKey]);
    const activeMax = Number(f[def.maxKey]);
    if (f[def.minKey] && Number.isFinite(activeMin)) lo = Math.min(lo, activeMin);
    if (f[def.maxKey] && Number.isFinite(activeMax)) hi = Math.max(hi, activeMax);
    return { ...def, sliderMin: lo, sliderMax: hi };
  }

  /** Filters whose metric the licensing policy hides (commercial mode) are dropped entirely. */
  private readonly filtersBySection = computed((): Record<string, AdditionalFilterDef[]> => {
    const hidden = unavailableSet(this.store.config()?.unavailable_metrics);
    if (!hidden.size) return FILTERS_BY_SECTION;
    return Object.fromEntries(
      Object.entries(FILTERS_BY_SECTION).map(([k, defs]) => [k, defs.filter(d => !isUnavailableKey(d.minKey, hidden))])
    );
  });

  private matchGroups(order: string[]): FilterGroup[] {
    const bySection = this.filtersBySection();
    const q = this.filterQuery().trim().toLowerCase();
    const tr = q ? this.translatedDefs() : null;
    const out: FilterGroup[] = [];
    for (const sectionKey of order) {
      const all = bySection[sectionKey];
      let defs = q ? all : all.filter(def => !this.pinnedIds().has(def.id));
      if (q && tr) {
        const sectionMatches = all.length > 0 && tr[all[0].id].section.includes(q);
        defs = sectionMatches ? all : all.filter(d => tr[d.id].label.includes(q));
      }
      if (!defs.length) continue;
      out.push({ sectionKey, filters: defs.map(d => this.clampDef(d)) });
    }
    return out;
  }

  readonly commonFilterGroups = computed(() => this.matchGroups(COMMON_SECTION_ORDER));
  readonly advancedFilterGroups = computed(() => this.matchGroups(ADVANCED_SECTION_ORDER));
  readonly metricFilterGroups = computed(() => [...this.commonFilterGroups(), ...this.advancedFilterGroups()]);
  readonly noFilterMatches = computed(() => !!this.filterQuery().trim() && this.metricFilterGroups().length === 0);

  readonly metricGroupsByKey = computed((): Record<string, FilterGroup> =>
    Object.fromEntries(this.metricFilterGroups().map(group => [group.sectionKey, group])));
  protected readonly compositionSection = COMPOSITION_SECTION;
  /** Composition also holds the pattern select, so it stays when every composition score is hidden. */
  readonly compositionPanel = computed((): FilterGroup | null =>
    this.metricGroupsByKey()[COMPOSITION_SECTION] ?? (this.patternOptions().length ? { sectionKey: COMPOSITION_SECTION, filters: [] } : null));
  readonly zeroStars = computed(() => hasZeroStarFilter(this.store.filters()));
  protected readonly ratingOptions: { id: RatingOption; key: string; vars: Record<string, number> }[] = [
    { id: 'any', key: I18N.gallery.sidebar.review.rating_any, vars: {} },
    ...[1, 2, 3, 4, 5].map(count => ({ id: String(count) as RatingOption, key: I18N.gallery.sidebar.review.rating_min, vars: { count } })),
    { id: 'zero', key: I18N.gallery.zero_stars, vars: {} },
  ];
  /** The menu entry matching the current bounds; `custom` for a min/max pair a link or smart album set. */
  readonly ratingOption = computed((): RatingOption | 'custom' => {
    const { min_star_rating: min, max_star_rating: max } = this.store.filters();
    if (this.zeroStars()) return 'zero';
    if (min === '' && max === '') return 'any';
    if (max === '' && ['1', '2', '3', '4', '5'].includes(min)) return min as RatingOption;
    return 'custom';
  });
  readonly ratingValue = computed(() => {
    const option = this.ratingOption();
    if (option !== 'custom') return this.ratingOptions.find(({ id }) => id === option)!;
    const { min_star_rating: min, max_star_rating: max } = this.store.filters();
    return { id: option, key: this.I18N.gallery.sidebar.review.rating_range, vars: { min: Number(min) || 0, max: max === '' ? 5 : Number(max) } };
  });

  /**
   * The Review tab's menu rows: the decision first, then the sets. A stale "hide"
   * and "only" together read as "only", as the server treats them.
   */
  readonly reviewRows = computed((): SegmentRow[] => {
    const f = this.store.filters();
    const I18N = this.I18N;
    const rv = I18N.gallery.sidebar.review;
    const vals = rv.values;
    const desc = rv.desc;
    const help = I18N.gallery.sidebar.refine_help;
    const triState = (only: boolean, hide: boolean, fallback: string): string => {
      if (only) return 'only';
      if (hide) return 'hide';
      return fallback;
    };
    const rejectsForced = f.file_state === 'gone' || f.file_state === 'all';
    const rows: Omit<SegmentRow, 'valueLabelKey'>[] = [
      {
        id: 'decision', icon: 'rule', labelKey: rv.decision, helpKey: help.review_status,
        value: f.review_status || 'all', lockedKey: null,
        options: [
          { value: 'all', labelKey: vals.all, descKey: desc.decision_all },
          { value: 'undecided', labelKey: vals.undecided, descKey: desc.decision_undecided },
          { value: 'kept', labelKey: vals.kept, descKey: desc.decision_kept },
          { value: 'rejected', labelKey: vals.rejected, descKey: desc.decision_rejected },
        ],
      },
      {
        id: 'bursts', icon: 'burst_mode', labelKey: rv.bursts, helpKey: help.hide_bursts,
        value: f.hide_bursts ? 'best' : 'all', lockedKey: null,
        options: [
          { value: 'best', labelKey: vals.best_frame, descKey: desc.bursts_best },
          { value: 'all', labelKey: vals.all_frames, descKey: desc.bursts_all },
        ],
      },
      {
        id: 'duplicates', icon: 'content_copy', labelKey: rv.duplicates, helpKey: help.hide_duplicates,
        value: triState(f.duplicates_only, f.hide_duplicates, 'all'), lockedKey: null,
        options: [
          { value: 'hide', labelKey: vals.hidden, descKey: desc.duplicates_hide },
          { value: 'all', labelKey: vals.shown, descKey: desc.duplicates_show },
          { value: 'only', labelKey: vals.only_these, descKey: desc.duplicates_only },
        ],
      },
      {
        id: 'blinks', icon: 'visibility_off', labelKey: rv.blinks, helpKey: help.hide_blinks,
        value: triState(f.blinks_only, f.hide_blinks, 'all'), lockedKey: null,
        options: [
          { value: 'hide', labelKey: vals.hidden, descKey: desc.blinks_hide },
          { value: 'all', labelKey: vals.shown, descKey: desc.blinks_show },
          { value: 'only', labelKey: vals.only_these, descKey: desc.blinks_only },
        ],
      },
      {
        id: 'brackets', icon: 'exposure', labelKey: rv.brackets, helpKey: help.hide_brackets,
        value: f.hide_brackets ? 'base' : 'all', lockedKey: null,
        options: [
          { value: 'base', labelKey: vals.base_exposure, descKey: desc.brackets_base },
          { value: 'all', labelKey: vals.all_frames, descKey: desc.brackets_all },
        ],
      },
      {
        id: 'panoramas', icon: 'panorama', labelKey: rv.panoramas, helpKey: help.hide_panoramas,
        value: f.hide_panoramas ? 'lead' : 'all', lockedKey: null,
        options: [
          { value: 'lead', labelKey: vals.middle_frame, descKey: desc.panoramas_middle },
          { value: 'all', labelKey: vals.all_frames, descKey: desc.panoramas_all },
        ],
      },
      {
        id: 'rejected', icon: 'block', labelKey: rv.rejected, helpKey: help.hide_rejected,
        // The gone and all-files views show rejects whatever this row says, so it reads Shown there.
        value: rejectsForced ? 'show' : triState(f.show_rejected, f.hide_rejected, 'show'),
        lockedKey: f.review_status ? rv.rejected_locked
          : f.file_state === 'gone' ? rv.rejected_locked_gone : f.file_state === 'all' ? rv.rejected_locked_all : null,
        options: [
          { value: 'hide', labelKey: vals.hidden, descKey: desc.rejected_hide },
          { value: 'show', labelKey: vals.shown, descKey: desc.rejected_show },
          { value: 'only', labelKey: vals.only_rejected, descKey: desc.rejected_only },
        ],
      },
      {
        id: 'files', icon: 'delete_sweep', labelKey: rv.files, helpKey: help.file_state,
        value: f.file_state || 'on_disk', lockedKey: null,
        options: [
          { value: 'on_disk', labelKey: vals.on_disk, descKey: desc.files_on_disk },
          { value: 'gone', labelKey: vals.gone, descKey: desc.files_gone },
          { value: 'all', labelKey: vals.all, descKey: desc.files_all },
        ],
      },
    ];
    return rows.map(row => ({ ...row, valueLabelKey: row.options.find(o => o.value === row.value)?.labelKey ?? row.options[0].labelKey }));
  });


  onSegment(row: SegmentRowId, value: string): void {
    if (row === 'decision') void this.store.updateFilter('review_status', value === 'all' ? '' : value as GalleryFilters['review_status']);
    else void this.store.updateFilters(SEGMENT_PATCHES[row][value]);
  }

  /** Applies the star-rating bounds of the chosen menu entry. */
  setRating(option: RatingOption): void {
    void this.store.updateFilters({
      min_star_rating: option === 'any' || option === 'zero' ? '' : option,
      max_star_rating: option === 'zero' ? '0' : '',
    });
  }

  /** Active controls per panel, from `UNIT_PANEL`; a range counts once. Hidden metrics never count. */
  readonly sectionActiveCounts = computed((): Record<string, number> => {
    const bySection = this.filtersBySection();
    const counts: Record<string, number> = {};
    for (const panels of Object.values(TAB_SECTIONS)) for (const panel of panels) counts[panel] = 0;
    for (const unit of activeFilterUnits(this.store.filters())) {
      const panel = UNIT_PANEL[unit];
      if (!panel) continue;
      if (bySection[panel] && METRIC_UNITS.has(unit) && !bySection[panel].some(d => filterUnit(d.minKey) === unit)) continue;
      counts[panel]++;
    }
    return counts;
  });

  /** Tag rules open by default while rules are set (they may come from a photo's tag), unless the user closed them. */
  readonly tagRulesOpen = computed(() => {
    const state = this.sectionStates()['tag_rules'];
    return state === true || (state !== false && this.sectionActiveCounts()['tag_rules'] > 0);
  });

  /** Each tab's badge: the sum of its panels' counts. */
  readonly tabActiveCounts = computed((): Record<SidebarTabId, number> => {
    const counts = this.sectionActiveCounts();
    return Object.fromEntries(
      TAB_IDS.map(id => [id, TAB_SECTIONS[id].reduce((sum, panel) => sum + (counts[panel] ?? 0), 0)]),
    ) as Record<SidebarTabId, number>;
  });

  /** Active controls outside every panel (the filename search, similar-to): header-only. */
  readonly fixedAreaCount = computed(() => activeFilterUnits(this.store.filters()).filter(unit => !UNIT_PANEL[unit]).length);

  /** The header badge and Reset: every active control, a hidden metric's included, so Reset can always clear it. */
  readonly totalActiveCount = computed(() => countActiveFilters(this.store.filters()));

  /** The tabs the drawer shows: Review and Display live in their own popovers when the gallery ports them. */
  readonly visibleTabIds = computed(() => TAB_IDS.filter(id => !this.portSettings() || (id !== 'review' && id !== 'display')));

  readonly tabItems = computed(() => this.visibleTabIds().map(id => ({
    id,
    icon: TAB_ICONS[id],
    labelKey: this.I18N.gallery.sidebar.tabs[id],
    count: this.tabActiveCounts()[id],
    active: !this.activeView() && this.effectiveTab() === id,
  })));

  /** The Active filters view: every visible tab's panels that hold an active filter, in tab order, shown open. */
  readonly activeView = signal(false);
  /** The panels the view opened with stay until it is left, so clearing a filter never removes the panel holding focus. */
  private readonly activeViewKept = signal<readonly string[]>([]);
  readonly activeViewCount = computed(() => this.visibleTabIds().reduce((sum, id) => sum + this.tabActiveCounts()[id], 0));
  readonly activeViewPanels = computed(() => {
    const counts = this.sectionActiveCounts();
    const kept = this.activeViewKept();
    // The Review settings render as one block from their first panel id.
    return this.visibleTabIds().flatMap(id => id === 'review'
      ? (this.tabActiveCounts().review || kept.includes(TAB_SECTIONS.review[0]) ? [TAB_SECTIONS.review[0]] : [])
      : TAB_SECTIONS[id].filter(panel => counts[panel] > 0 || kept.includes(panel)));
  });
  readonly shownPanels = computed(() => this.activeView() ? this.activeViewPanels() : TAB_SECTIONS[this.effectiveTab()]);
  /** Filters outside the visible tabs (Review, the filename search) still count in the header, so the view must not say none apply. */
  readonly activeViewEmptyKey = computed((): string => this.totalActiveCount()
    ? I18N.gallery.sidebar.active_view.elsewhere
    : I18N.gallery.sidebar.active_view.none);

  toggleActiveView(): void {
    this.activeViewKept.set([]);
    this.activeView.update(on => !on);
    if (this.activeView()) this.activeViewKept.set(this.activeViewPanels());
    const el = this.scrollArea()?.nativeElement;
    if (el) el.scrollTop = 0;
  }

  selectTab(id: SidebarTabId): void {
    this.activeView.set(false);
    if (id === this.activeTab()) return;
    this.activeTab.set(id);
    writeStored(SIDEBAR_TAB_KEY, id);
    this.sidebarPersonQuery.set('');
    const el = this.scrollArea()?.nativeElement;
    if (el) el.scrollTop = 0;
  }

  /** Save only the user's own toggle: opening because rules were set, or closing because they were cleared, is not a choice. */
  onTagRulesToggle(isOpen: boolean): void {
    if (isOpen !== this.tagRulesOpen()) this.onSectionToggle('tag_rules', isOpen);
  }

  onSectionToggle(sectionId: string, isOpen: boolean): void {
    // The Active filters view opens its panels itself; that is not the user's choice for the tabs.
    if (this.activeView()) return;
    this.sectionStates.update(s => {
      const next = { ...s, [sectionId]: isOpen };
      saveSectionStates(next);
      return next;
    });
  }

  onDynamicRangeChange(def: AdditionalFilterDef, side: 'min' | 'max', value: number): void {
    const { key, value: filterValue } = computeRangeFilterUpdate(
      def, side, value, (this.store.filters() as Record<string, any>)[def.minKey],
    );
    this.store.updateFilterDebounced(key as 'min_score', filterValue);
  }

  onDateChange(key: 'date_from' | 'date_to', event: MatDatepickerInputEvent<Date>): void {
    const value = toIsoDateString(event.value);
    const filters = this.store.filters();
    // A start after the end (or an end before the start) would filter
    // everything out and read as "no photos match": the other bound moves
    // along, as the shared date-range filter's inputs do.
    const update: Partial<GalleryFilters> = { [key]: value, no_capture_date: '' };
    if (value && key === 'date_from' && filters.date_to && value > filters.date_to) update.date_to = value;
    if (value && key === 'date_to' && filters.date_from && value < filters.date_from) update.date_from = value;
    void this.store.updateFilters(update);
  }

  onMissingDateChange(checked: boolean): void {
    this.store.updateFilters(checked
      ? { no_capture_date: '1', date_from: '', date_to: '' }
      : { no_capture_date: '' });
  }

  protected readonly countScopeHelp = COUNT_SCOPE_HELP;
  protected readonly semanticHelp = SEMANTIC_HELP;
  protected readonly tagRulesHelp = TAG_RULES_HELP;
  protected readonly pinsHelp = PINS_HELP;

  private readonly semanticSearchInput = viewChild<ElementRef<HTMLInputElement>>('semanticSearchInput');
  private searchTimeout: ReturnType<typeof setTimeout> | null = null;
  // Kept separate from searchTimeout so a slider drag can't cancel a pending
  // text search (or vice versa) -- they debounce independent filter keys.
  private thresholdTimeout: ReturnType<typeof setTimeout> | null = null;
  // The filename box's own debounce: sharing searchTimeout with the semantic
  // box let a keystroke in one cancel the other's pending update.
  private filenameTimeout: ReturnType<typeof setTimeout> | null = null;
  private albumsLoaded = false;

  constructor() {
    this.coarsePointer.setup();
    effect(() => {
      if (this.store.config()?.features?.show_albums && !this.albumsLoaded) {
        this.albumsLoaded = true;
        this.refreshAlbums();
      }
    });
    inject(DestroyRef).onDestroy(() => {
      this.cancelPendingSearch();
      this.coarsePointer.cleanup();
    });
  }

  private readonly tooltips = viewChildren(MatTooltip);
  private readonly selects = viewChildren(MatSelect);
  private readonly menuTriggers = viewChildren(MatMenuTrigger);
  private readonly helps = viewChildren(ContextHelpComponent);
  private readonly tagGroups = viewChild(TagGroupsComponent);

  /** Hide every tooltip the sidebar owns, for a gallery parking behind a photo page. */
  hideTooltips(): void {
    closeOverlayDirectives(this.tooltips());
    for (const help of this.helps()) help.hideTooltips();
  }

  /** Close overlays before the gallery parks behind a photo. */
  closeOverlays(): void {
    for (const help of this.helps()) {
      help.close();
      help.hideTooltips();
    }
    this.tagGroups()?.closeOverlays();
    closeOverlayDirectives(this.tooltips(), this.menuTriggers(), this.selects());
  }

  cancelPendingSearch(): void {
    if (this.searchTimeout) clearTimeout(this.searchTimeout);
    if (this.thresholdTimeout) clearTimeout(this.thresholdTimeout);
    if (this.filenameTimeout) clearTimeout(this.filenameTimeout);
    this.searchTimeout = null;
    this.thresholdTimeout = null;
    this.filenameTimeout = null;
    this.thresholdDraft.set(null);
    const filenameInput = this.sidebarSearch()?.nativeElement;
    if (filenameInput) filenameInput.value = this.store.filters().search;
    const input = this.semanticSearchInput()?.nativeElement;
    if (input) input.value = this.store.filters().semanticQuery;
  }

  private refreshAlbums(): void {
    firstValueFrom(this.albumService.list()).then(res =>
      this.albums.set(res.albums),
    ).catch(() => {});
  }

  private readonly sidebarSearch = viewChild<ElementRef<HTMLInputElement>>('sidebarSearch');

  /** The `/` shortcut's target when the toolbar search is hidden (below 1360 px). */
  focusSearch(): void {
    const input = this.sidebarSearch()?.nativeElement;
    const disclosure = input?.closest('details');
    if (disclosure) disclosure.open = true;
    input?.focus();
    input?.select();
  }

  onSidebarSearchChange(event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    // Debounced live filtering on every keystroke: waiting for Enter/blur
    // made typing feel dead, with the grid frozen and no hint that a commit
    // was pending. Enter still commits immediately through the same path.
    if (this.filenameTimeout) clearTimeout(this.filenameTimeout);
    this.filenameTimeout = setTimeout(() => {
      this.filenameTimeout = null;
      this.store.updateFilter('search', value);
    }, 400);
  }

  onSidebarSearchCommit(event: Event): void {
    if (this.filenameTimeout) {
      clearTimeout(this.filenameTimeout);
      this.filenameTimeout = null;
    }
    this.store.updateFilter('search', (event.target as HTMLInputElement).value);
  }

  clearSidebarSearch(): void {
    if (this.filenameTimeout) clearTimeout(this.filenameTimeout);
    this.filenameTimeout = null;
    const input = this.sidebarSearch()?.nativeElement;
    if (input) { input.value = ''; input.focus(); }
    this.store.updateFilter('search', '');
  }

  private readonly filterFinder = viewChild<ElementRef<HTMLInputElement>>('filterFinder');

  protected clearFilterQuery(): void {
    this.filterQuery.set('');
    const input = this.filterFinder()?.nativeElement;
    if (input) { input.value = ''; input.focus(); }
  }

  onSemanticSearch(event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    if (this.searchTimeout) clearTimeout(this.searchTimeout);
    this.searchTimeout = setTimeout(() => {
      this.searchTimeout = null;
      this.store.updateFilter('semanticQuery', value);
    }, 400);
  }

  clearSemanticSearch(): void {
    if (this.searchTimeout) clearTimeout(this.searchTimeout);
    this.searchTimeout = null;
    const input = this.semanticSearchInput()?.nativeElement;
    if (input) { input.value = ''; input.focus(); }
    this.store.updateFilter('semanticQuery', '');
  }

  onSearchThresholdChange(value: number): void {
    this.thresholdDraft.set(value);
    if (this.thresholdTimeout) clearTimeout(this.thresholdTimeout);
    this.thresholdTimeout = setTimeout(() => {
      this.thresholdTimeout = null;
      this.thresholdDraft.set(null);
      this.store.updateFilter('search_threshold', String(value));
    }, 400);
  }

  openGpsFilterMap(): void {
    this.loadAction(() => import('./gps-filter-map-dialog.component')).then(m => {
      if (!m) return;
      const ref = this.dialog.open(m.GpsFilterMapDialogComponent, {
        width: '95vw',
        maxWidth: '600px',
        data: {
          lat: this.store.filters().gps_lat ? +this.store.filters().gps_lat : undefined,
          lng: this.store.filters().gps_lng ? +this.store.filters().gps_lng : undefined,
          radius_km: this.store.filters().gps_radius_km ? +this.store.filters().gps_radius_km : undefined,
        },
      });
      ref.afterClosed().subscribe(result => {
        if (result) {
          this.store.updateFilters({
            no_gps: '',
            gps_lat: String(result.lat),
            gps_lng: String(result.lng),
            gps_radius_km: String(result.radius_km),
          });
        }
      });
    });
  }

  clearGpsFilter(): void {
    this.store.updateFilters({ gps_lat: '', gps_lng: '', gps_radius_km: '' });
  }

  openFolderPicker(): void {
    this.loadAction(() => import('./folder-picker-dialog.component')).then(m => {
      if (!m) return;
      const ref = this.dialog.open(m.FolderPickerDialogComponent, {
        width: '95vw',
        maxWidth: '600px',
        data: { path_prefix: this.store.filters().path_prefix },
      });
      ref.afterClosed().subscribe((result?: string) => {
        if (result !== undefined && result !== this.store.filters().path_prefix) {
          this.store.updateFilter('path_prefix', result);
        }
      });
    });
  }

  clearFolderFilter(): void {
    this.store.updateFilter('path_prefix', '');
  }

  saveAsSmartAlbum(): void {
    const ref = this.dialog.open(SaveSmartAlbumDialogComponent, {
      width: '400px',
      data: { filterJson: smartAlbumFilterJson(this.store.filters()) },
    });
    ref.afterClosed().subscribe(result => {
      if (result) {
        this.refreshAlbums();
      }
    });
  }
}
