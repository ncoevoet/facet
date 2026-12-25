import { injectLazyAction } from '../../core/services/lazy-action';
import { ControlPopoverComponent } from '../../shared/components/control-popover/control-popover.component';
import { PanelResizeHandleComponent } from '../../shared/components/panel-resize-handle/panel-resize-handle.component';
import { closeDetailsOnEscape, closeOverlayDirectives } from '../../shared/utils/overlays';
import { PanelSide, PanelWidth } from '../../shared/utils/panel-width';
import { GalleryPanel, PANEL_DEFAULT_WIDTH_PX, PANEL_MIN_WIDTH_PX, panelLimits, panelsSideBySide } from './panel-layout.util';
import { GallerySelectionActions, refreshBlockedReason } from './gallery-selection-actions';
import { selectionCommands } from './gallery-selection-commands';
import { GalleryVisitPositions, GalleryHistoryPosition } from './gallery-visit-positions.service';
import { TagNavigation } from '../../shared/models/tag-navigation';
import { refineTagQuery } from './tag-query.util';
import { MovableToolbarDirective, TOOLBAR_POSITION_EVENT } from '../../shared/directives/movable-toolbar.directive';
import { GalleryReviewNavigationService } from './gallery-review-navigation.service';
import { GalleryViewControlsComponent } from './gallery-view-controls.component';
import { GalleryCriteriaComponent } from './gallery-criteria.component';
import { StackActionsService } from './stack-actions.service';
import { AssistantChangesService } from '../../core/agent/assistant-changes.service';
import { STACK_EDITOR_HISTORY } from './stack-editor-history';
import {
  Component,
  ChangeDetectorRef,
  inject,
  computed,
  signal,
  OnInit,
  OnDestroy,
  viewChild,
  viewChildren,
  afterEveryRender,
  afterNextRender,
  effect,
  untracked,
  DestroyRef,
  Injector,
  ElementRef,
  NgZone,
  ChangeDetectionStrategy
} from '@angular/core';
import { DOCUMENT, NgTemplateOutlet } from '@angular/common';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { LiveAnnouncer } from '@angular/cdk/a11y';
import { MatSidenav, MatSidenavContainer, MatSidenavModule, MatSidenavContent } from '@angular/material/sidenav';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatInputModule } from '@angular/material/input';
import { MatSliderModule } from '@angular/material/slider';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatBottomSheet, MatBottomSheetModule } from '@angular/material/bottom-sheet';
import { HttpErrorResponse } from '@angular/common/http';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatMenuModule, MatMenuTrigger } from '@angular/material/menu';
import { MatDividerModule } from '@angular/material/divider';
import { MatTooltip, MatTooltipModule } from '@angular/material/tooltip';
import { ActivatedRoute, NavigationStart, Router, RouterOutlet } from '@angular/router';
import { filter, firstValueFrom, takeUntil } from 'rxjs';
import { ComparisonSessionService } from './comparison-session.service';
import { GalleryStore, HiddenFilterFlags, REVIEW_RESUME_NAVIGATION } from './gallery.store';
import { NoticeDismissals, NoticeKind, readNoticeDismissals, saveNoticeDismissals, withDismissal } from './notice-dismiss.util';
import { Photo } from '../../shared/models/photo.model';
import { chordLetter, isCommandChord, isCtrlOrCmd, isImeOrRepeat, isPageShortcutBlocked, isShortcutContextBlocked } from '../../shared/utils/keyboard';
import { KeyboardMappingService } from '../../core/services/keyboard-mapping.service';
import {
  PageAction, PageActions, PageCommand, pageCommands, PageCommandsService, runPageAction,
} from '../../core/services/page-commands.service';
import { GALLERY_REVISIT, PHOTO_PATH } from '../../core/gallery-reuse.strategy';
import { SequenceKindIconPipe } from '../../shared/pipes/sequence-kind.pipe';
import { IsSelectedPipe, isPathSelected } from '../../shared/pipes/selection.pipe';
import { PhotoSetKindIconPipe, PhotoSetKindLabelPipe } from '../../shared/pipes/photo-set-kind.pipe';
import { AuthService } from '../../core/services/auth.service';
import { StalenessGuardFactory } from '../../core/services/staleness-guard.service';
import { ScanService } from '../../core/services/scan.service';
import { useDesktopSignal, useHoverCapableSignal, DETAILS_RAIL_MIN_WIDTH_PX, LG_BREAKPOINT_PX } from '../../shared/utils/media-query';
import { privateImageSessionKey } from '../../shared/utils/private-image-session';
import { I18nService } from '../../core/services/i18n.service';
import { UndoService } from '../../core/services/undo.service';
import { PluralKeyPipe } from '../../shared/pipes/plural-key.pipe';
import { ShortcutHintPipe } from '../../shared/pipes/shortcut-hint.pipe';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';
import { STACK_MAX_MEMBERS, STACK_MIN_MEMBERS } from './stack-limits';
import { PhotoStackService } from '../../core/services/photo-stack.service';
import { PhotoTooltipComponent } from './photo-tooltip.component';
import { ConfirmDialogComponent } from '../../shared/components/confirm-dialog/confirm-dialog.component';
import { PhotoActionsService } from '../../core/services/photo-actions.service';
import { CardActionsService } from './card-actions.service';
import { LazySlideshowComponent } from './lazy-slideshow.component';
import { GalleryFilterSidebarComponent } from './gallery-filter-sidebar.component';
import { GalleryPhotoMenuComponent, PhotoMenuAction, PhotoMenuActionEvent, isSheetAction } from './gallery-photo-menu.component';
import type { GalleryActionsSheetData, SheetAction } from './gallery-actions-sheet.component';
import { PhotoCardComponent } from '../../shared/components/photo-card/photo-card.component';
import { PhotoSkeletonComponent } from '../../shared/components/photo-skeleton/photo-skeleton.component';
import {
  GalleryRow, aspectOf, buildGridRows, buildMosaicRows, buildListRows, metadataRowHeight,
  gridColumnCount, rowOneScreenAway, totalRowsHeight, windowRange, MOBILE_MIN_COLUMNS, MOBILE_DETAILS_MIN_COLUMNS,
} from './gallery-rows.util';
import { FirstScanHintComponent } from './first-scan-hint.component';
import { noticeLiftPx } from './selection-bar-layout.util';
import { GalleryFilters, applyQueryParams, applySavedAlbumFilters, loadDisplayOptionsFromStorage, nextGalleryMode, inAlbum, resolveAlbumId } from './gallery-filters.util';
import { nextTooltipPlace, TOOLTIP_PLACE_LABELS, tooltipRoom } from './tooltip-place.util';
import { AlbumService, Album } from '../../core/services/album.service';
import { InfiniteScrollDirective } from '../../shared/directives/infinite-scroll.directive';
import { I18N, i18nKeys } from '../../core/i18n/keys';
import { PageHelpService } from '../../core/services/page-help.service';
import { MAX_COMPARE_QUEUE } from './comparison-slots.util';
import { HistogramMode, isHistogramMode } from '../../shared/utils/histogram';

function assertNever(action: never): never {
  throw new Error(`Unhandled photo menu action: ${JSON.stringify(action)}`);
}

/** The part of a card that takes the focus. */
function cardTile(card: HTMLElement): HTMLElement {
  return card.querySelector<HTMLElement>('[tabindex]') ?? card;
}

/** Where the focused card sat in the viewport when the gallery parked. */
interface ReturnAnchor { offset: number; width: number; height: number }



/** What the gallery restores on return; an anchor implies a photo path to re-anchor to. */
type ReturnTarget = { scroll: number; focus: Element | null } & (
  | { path: string | null; anchor: null }
  | { path: string; anchor: ReturnAnchor });

/** The hide toggle that collapses each kind of set; any other sequence kind is a panorama variant. */
const SET_KIND_TOGGLE: Record<string, keyof HiddenFilterFlags> = {
  burst: 'hide_bursts', duplicate: 'hide_duplicates', bracket: 'hide_brackets', panorama: 'hide_panoramas',
};

/** A panel of the gallery's row. */
interface SidePanel {
  id: GalleryPanel;
  label: string;
  resizeLabel: string;
  size: PanelWidth;
}

/** A photo to keep in place, and how far under the top of the view it starts. No path: the page is at its top. */
interface EdgeAnchor {
  path: string;
  offset: number;
  held: boolean;
  stop: () => void;
}

@Component({
  selector: 'app-gallery',
  imports: [ControlPopoverComponent,
    PanelResizeHandleComponent,
    FirstScanHintComponent,
    MovableToolbarDirective,
    NgTemplateOutlet,
    MatSidenavModule,
    MatProgressSpinnerModule,
    MatIconModule,
    MatButtonModule,
    MatCheckboxModule,
    MatInputModule,
    MatSliderModule,
    MatDialogModule,
    MatMenuModule,
    MatDividerModule,
    MatTooltipModule,
    MatBottomSheetModule,
    PluralKeyPipe,
    ShortcutHintPipe,
    TranslatePipe,
    SequenceKindIconPipe,
    IsSelectedPipe,
    PhotoSetKindIconPipe,
    PhotoSetKindLabelPipe,
    MatSnackBarModule,
    PhotoTooltipComponent,
    LazySlideshowComponent,
    GalleryFilterSidebarComponent,
    GalleryViewControlsComponent, GalleryCriteriaComponent,
    PhotoCardComponent,
    GalleryPhotoMenuComponent,
    PhotoSkeletonComponent,
    InfiniteScrollDirective,
  ],
  template: `
    <!-- Collection controls stay with the photo workspace at every width.
         Existing handlers retain debounce, pin and parked-route protections. -->
    <ng-template #galleryToolbar>
      @if (!pinned()) {
        <!-- Exact text search commits through the existing debounced handler. -->
        <label class="relative block min-w-40 flex-1 @min-[480px]:@max-[639px]:min-w-0">
          <span class="sr-only">{{ I18N.gallery.search_placeholder | translate }}</span>
          <input
            #toolbarSearch
            matInput
            type="search"
            autocomplete="off"
            class="h-10 w-full min-w-0 rounded border border-[var(--mat-sys-outline)] bg-[var(--mat-sys-surface-container-lowest)] py-2 pl-3 pr-11 text-base text-[var(--mat-sys-on-surface)] placeholder:text-[var(--mat-sys-on-surface-variant)] [&::-webkit-search-cancel-button]:hidden"
            [placeholder]="I18N.ui.filters.search | translate"
            [title]="I18N.gallery.search_placeholder | translate"
            [value]="store.filters().search"
            (input)="onSearchInput($event)"
            (keyup.enter)="onSearchChange($event)"
            (keydown.escape)="closeMobileSearch($event)"
            (blur)="onSearchChange($event)"
          />
          @if (store.filters().search) {
            <button type="button" class="!absolute right-0 top-0" mat-icon-button (click)="clearSearch()" [attr.aria-label]="I18N.gallery.clear_search | translate">
              <mat-icon>close</mat-icon>
            </button>
          } @else {
            <mat-icon class="pointer-events-none !absolute right-3 top-2 text-[var(--mat-sys-on-surface-variant)]" aria-hidden="true">search</mat-icon>
          }
        </label>
      }

    </ng-template>
    <ng-template #collectionStackControls>
      @if (!pinned()) {
        <button mat-button class="!min-h-11 !w-full !justify-start" data-stack-collapse (click)="store.toggleStackCollapse()"
          [matTooltip]="(store.collapseStacks() ? I18N.stacks.expand_all : I18N.stacks.collapse) | translate"
          [attr.aria-label]="(store.collapseStacks() ? I18N.stacks.expand_all : I18N.stacks.collapse) | translate"><mat-icon>{{ store.collapseStacks() ? 'unfold_more' : 'unfold_less' }}</mat-icon>{{ (store.collapseStacks() ? I18N.stacks.expand_all : I18N.stacks.collapse) | translate }}</button>
      }
    </ng-template>
    <ng-template #collectionReviewCommands>
      @if (auth.isEdition() && store.canScopeSelectionToView()) {
        <button mat-button class="!min-h-11 !w-full !justify-start" data-stack-suggestions (click)="openStackSuggestions()"
          [matTooltip]="I18N.stacks.suggestions | translate" [attr.aria-label]="I18N.stacks.suggestions | translate">
          <mat-icon>auto_awesome_motion</mat-icon>{{ I18N.stacks.suggestions | translate }}
        </button>
      }
      <!-- Keep top N%: server-rank the current view by the current sort and
           select the bottom (100-N)% for review/rejection via the selection bar. -->
      @if (auth.isEdition() && store.total() > 0 && store.canScopeSelectionToView()) {
        <details #keepTopDetails data-keep-top-controls tabindex="-1" class="group/keep-top rounded border border-[var(--mat-sys-outline-variant)]" (keydown.escape)="closeDisclosure($event, keepTopDetails, keepTopSummary)">
          <summary #keepTopSummary class="flex min-h-11 cursor-pointer list-none items-center gap-2 px-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
            <mat-icon aria-hidden="true">content_cut</mat-icon>{{ I18N.gallery.keep_top.label | translate }}
            <mat-icon aria-hidden="true" class="ml-auto group-open/keep-top:rotate-180">expand_more</mat-icon>
          </summary>
          <div class="p-3" >
            <div class="text-xs text-[var(--mat-sys-on-surface-variant)] mb-2">{{ I18N.gallery.keep_top.help | translate }}</div>
            <div class="flex items-center gap-2">
              <mat-slider class="flex-1 !min-w-0" [min]="5" [max]="95" [step]="5" [discrete]="true">
                <input matSliderThumb [value]="keepPercent()" (valueChange)="keepPercent.set($event)"
                       [attr.aria-label]="I18N.gallery.keep_top.label | translate" />
              </mat-slider>
              <span class="text-sm font-medium w-9 text-right">{{ keepPercent() }}%</span>
            </div>
            <div class="text-xs text-[var(--mat-sys-on-surface-variant)] my-2">
              {{ I18N.gallery.keep_top.preview | translate:{ keep: keepPreviewKeep(), cut: keepPreviewCut(), total: store.photoTotal() } }}
            </div>
            <button mat-flat-button class="w-full" [disabled]="keepApplying() || keepPreviewCut() === 0" (click)="applyKeepTop()">
              @if (keepApplying()) {
                <mat-spinner diameter="18" class="!inline-block !align-baseline" [attr.aria-label]="I18N.ui.labels.loading | translate" ></mat-spinner>
              } @else {
                <mat-icon>checklist</mat-icon>
              }
              {{ I18N.gallery.keep_top.apply | translate }}
            </button>
          </div>
        </details>
      }
    </ng-template>


    <!-- Side by side (see sideBySide) the filters and the photo details are two panels of this row, each on the
         side the user chose. Their order here is the order on screen and the one the Tab key walks. Everywhere
         else the row holds the photos alone, and the two share the end drawer inside. -->
    <div #panelRow class="flex h-full">
    @for (panel of leftPanels(); track panel) {
      <ng-container [ngTemplateOutlet]="sidePanel" [ngTemplateOutletContext]="{ $implicit: panel, side: 'left' }" />
    }
    <div #noticeHost class="relative h-full min-w-0 flex-1">
    <mat-sidenav-container class="h-full !overflow-clip">
      <!-- One end drawer, two occupants. Material allows a single drawer per
           side, which is also the behaviour we want where the window has no room
           for both: the details rail and the filters compete for the same strip,
           so opening the filters hides the rail and closing them brings it back,
           without either changing how much room the grid gets. -->
      <app-gallery-view-controls #collectionViewControls (slideshowRequested)="closeCollectionPopovers(true)" [portPrimary]="true" [portFilters]="true" [portDisplay]="true" (displayReset)="resetPanelWidths()" class="contents" />
      <app-gallery-filter-sidebar #collectionSettings [portSettings]="true"
         [layoutControls]="collectionViewControls.sidebarLayoutControls() ?? null"
         [displayExtras]="collectionViewControls.displayControls() ?? null" />
      <mat-sidenav #filterDrawer [disableClose]="detailsRailVisible()" [mode]="isDesktop() ? 'side' : 'over'" position="end" class="w-[min(320px,100vw)] p-0"
        (closedStart)="onFilterDrawerChange(false)" (openedChange)="onFilterDrawerChange($event)">
        @if (!sideBySide()) {
          @if (detailsRailVisible()) {
            <ng-container [ngTemplateOutlet]="detailsBody" />
          } @else {
            <!-- Usually closed, and heavy enough that building it eagerly holds up the grid's first paint. -->
            @defer (on idle; when store.filterDrawerOpen()) {
              <div class="contents" role="presentation" (keydown.escape)="onDrawerFiltersEscape($event)"><ng-container [ngTemplateOutlet]="collectionSettings.bodyContent()" /></div>
            }
          }
        }
      </mat-sidenav>

      <!-- Main content. The drawer reserves its own strip, so the grid gets
           exactly the width it has whenever the filters are open. -->
      <!-- The padding is what the sticky header hides: a photo that takes the focus stops below it. The header
           hides nothing from itself: with the padding, the browser takes its buttons for hidden ones and
           scrolls the photos each time a button gets the focus, for example when its menu closes. -->
      <mat-sidenav-content [style.scroll-padding-top.px]="collectionHeaderHeight()"
          class="[scrollbar-gutter:stable] has-[header:focus-within]:scroll-pt-0! lg:has-[app-gallery-criteria:focus-within]:scroll-pt-0!">
        <header #collectionHeader data-collection-header class="sticky top-0 z-40 @container border-b border-[var(--mat-sys-outline-variant)] bg-[var(--mat-sys-surface-container-lowest)] px-2 md:px-4">
          <div data-collection-bar class="-mx-2 flex flex-wrap items-center gap-x-2 gap-y-1 bg-[var(--mat-sys-surface-container)] px-2 py-2 md:-mx-4 md:px-4 @min-[480px]:@max-[639px]:grid @min-[480px]:@max-[639px]:grid-cols-[minmax(0,1fr)_auto]">
          <div class="min-w-40 flex-1 @min-[960px]:max-w-52 @min-[960px]:min-w-32 @min-[960px]:basis-0 @min-[1280px]:max-w-64 @min-[480px]:@max-[639px]:col-start-1 @min-[480px]:@max-[639px]:col-span-2 @min-[480px]:@max-[639px]:row-start-1 @min-[480px]:@max-[639px]:pr-48">
          <h1 class="m-0 min-w-0 text-lg font-medium leading-6 text-[var(--mat-sys-on-surface)] truncate" [title]="collectionTitle()">
            {{ collectionTitle() }}
          </h1>
          <p role="status" class="m-0 text-xs leading-5 tabular-nums text-[var(--mat-sys-on-surface-variant)]">
            @if (firstPagePending()) {
            } @else if (!pinned() && store.photoTotal() !== store.total()) {
              {{ I18N.gallery.collection_totals_compact | translate:{ photos: store.photoTotal(), items: store.total() } }}
            } @else {
              {{ (pinned() ? store.total() : store.photoTotal()) | pluralKey:I18N.gallery.photo_count_one:I18N.gallery.photo_count | translate:{ count: pinned() ? store.total() : store.photoTotal() } }}
            }
          </p>
          </div>
          <div data-collection-query role="search" [attr.aria-label]="I18N.gallery.search_placeholder | translate" class="order-last flex w-full min-w-0 flex-wrap items-center gap-1 @min-[960px]:order-none @min-[960px]:w-auto @min-[960px]:min-w-44 @min-[1120px]:min-w-56 @min-[960px]:flex-1 @min-[1280px]:max-w-[32rem] @min-[1600px]:max-w-[40rem] @min-[480px]:@max-[639px]:col-start-1 @min-[480px]:@max-[639px]:row-start-2" [class.!hidden]="compactCollectionControls() && !mediumCollectionControls() && !mobileSearchOpen() && !store.filters().search">
            <ng-container [ngTemplateOutlet]="galleryToolbar" />
          </div>
          <div data-collection-actions class="ml-auto flex shrink-0 items-center gap-0.5 @min-[960px]:gap-1 @max-[639px]:contents">
            @if (!pinned() && compactCollectionControls() && !mediumCollectionControls()) {
              <button #mobileSearchToggle mat-icon-button class="!min-h-11 !min-w-11 @max-[639px]:order-1" [attr.aria-label]="I18N.ui.filters.search | translate" [attr.aria-expanded]="mobileSearchOpen() || !!store.filters().search" (click)="focusCollectionSearch()"><mat-icon>search</mat-icon></button>
            }
            <button #collectionSelect mat-button data-mobile-select class="!min-h-11 !min-w-0 !px-2 @max-[639px]:order-1 @min-[480px]:@max-[639px]:col-start-2 @min-[480px]:@max-[639px]:row-start-1 @min-[480px]:@max-[639px]:justify-self-end" [class.!bg-[var(--mat-sys-secondary-container)]]="selectingPhotos()"
                    [attr.aria-label]="selectingPhotos() ? ((I18N.ui.buttons.cancel | translate) + ': ' + (I18N.gallery.selection.count | translate:{ count: selectionCount() })) : (I18N.gallery.selection.select | translate)"
                    [matTooltip]="I18N.ui.buttons.cancel | translate" [matTooltipDisabled]="!selectingPhotos()"
                    [attr.aria-pressed]="selectingPhotos()" (click)="toggleMobileSelection()">
              <mat-icon aria-hidden="true">{{ selectingPhotos() ? 'close' : 'check_box_outline_blank' }}</mat-icon>
              {{ selectingPhotos() ? (I18N.gallery.selection.count | translate:{ count: selectionCount() }) : (I18N.gallery.selection.select | translate) }}
            </button>
            <div data-collection-settings class="flex items-center gap-0.5 @min-[960px]:gap-1 @max-[639px]:order-3 @max-[479px]:basis-full @max-[639px]:justify-end @min-[480px]:@max-[639px]:col-start-2 @min-[480px]:@max-[639px]:row-start-2">
            @if (!compactCollectionControls()) {
              <div data-collection-primary-controls class="flex items-center gap-1">
                <ng-container [ngTemplateOutlet]="collectionViewControls.primaryControls()" />
              </div>
            }
            <ng-container [ngTemplateOutlet]="collectionViewControls.filterControls()" />
            <span aria-hidden="true" class="mx-1 h-5 border-l border-[var(--mat-sys-outline-variant)]"></span>
            <app-control-popover data-collection-review #collectionReview [keepOnQueryChange]="true" icon="rule" [disclosure]="true" [hint]="auth.isEdition() ? (I18N.gallery.review_controls_hint | translate) : ''"
                [label]="I18N.gallery.sidebar.tabs.review | translate" [content]="reviewSettings" (opened)="onCollectionReviewOpened()" (closed)="onCollectionReviewClosed()" />
            <ng-template #reviewSettings>
              <ng-container [ngTemplateOutlet]="collectionReviewCommands" />
              <ng-container [ngTemplateOutlet]="collectionSettings.reviewSettings()" />
              <mat-checkbox data-review-progress-toggle [checked]="reviewProgressToggleOn()"
                            (change)="onReviewProgressToggle($event.checked)">{{ I18N.gallery.review_progress.show_toggle | translate }}</mat-checkbox>
            </ng-template>
            <app-control-popover data-collection-options [keepOnQueryChange]="true" icon="tune" [disclosure]="true" [hint]="pinned() ? '' : (I18N.gallery.display_controls_hint | translate)"
                [label]="I18N.gallery.sidebar.tabs.display | translate" [content]="displaySettings" />
            </div>
            <ng-template #displaySettings>
              @if (compactCollectionControls()) {
                <div data-compact-collection-controls class="flex items-center gap-1">
                  <ng-container [ngTemplateOutlet]="collectionViewControls.primaryControls()" [ngTemplateOutletContext]="{ inPopover: true }" />
                </div>
              }
              <ng-container [ngTemplateOutlet]="collectionSettings.displayLayoutSettings()" />
              <ng-container [ngTemplateOutlet]="collectionStackControls" />
              <ng-container [ngTemplateOutlet]="collectionSettings.displaySettings()" />
              <ng-container [ngTemplateOutlet]="collectionCriteria.shortcuts()" />
            </ng-template>
          </div>
          </div>
        </header>
        <!-- The criteria row is the header's second half but not its sticky one: it can grow to several
             wrapped rows, which below lg would bury the grid under the pinned chrome. It carries the
             marker too, so the focus guards that treat the header as part of the gallery see it. -->
        <app-gallery-criteria #collectionCriteria data-collection-header [portShortcuts]="true" [consolidatedSettings]="true" [searchPresented]="true"
            [style.top.px]="collectionBarHeight()"
            class="block min-w-0 border-[var(--mat-sys-outline-variant)] bg-[var(--mat-sys-surface-container-lowest)] px-2 md:px-4 lg:sticky lg:z-40 has-[>:not(:empty)]:border-b has-[>:not(:empty)]:pb-1" />

        <!-- Set-scope chip: the photo-detail "open this set in the gallery" action.
             Never reflected in the URL (sequence_group_id is renumbered on every
             detection pass), so this is the only affordance out of it. -->
        @if (setScopeKind(); as kind) {
          <div class="mx-2 md:mx-4 mt-2 md:mt-4 px-3 py-2 rounded-md bg-[var(--mat-sys-surface-container-high)] border border-[var(--mat-sys-outline-variant)] flex items-center gap-3 text-sm">
            <mat-icon class="opacity-70 !text-base !w-5 !h-5">{{ kind | photoSetKindIcon }}</mat-icon>
            <span class="flex-1">
              {{ I18N.gallery.set_scope.message | translate:{ kind: (kind | photoSetKindLabel | translate) } }}
              <!-- The hide toggles still apply inside a set (blinks above all), so say
                   what is missing rather than list fewer frames than the photo page counted. -->
              @if (setBarCounts().hidden > 0) {
                · {{ I18N.gallery.set_scope.partial | translate:{ shown: setBarCounts().shown, total: setBarCounts().total, reasons: hiddenReasons() } }}
              }
            </span>
            @if (setBarCounts().hidden > 0) {
              <button mat-button class="!min-w-0" (click)="showWholeSet()">
                {{ I18N.gallery.hidden_banner.show_all | translate }}
              </button>
            }
            <button mat-button class="!min-w-0" (click)="clearSetScope()">
              {{ I18N.ui.buttons.clear | translate }}
            </button>
          </div>
        }

        <!-- Pinned-list chip: the assistant's ui_show_photos list replaces the filtered
             view; this is the way back to it (any filter change drops the list too). -->
        @if (store.pinnedPaths() !== null) {
          <div data-pinned-summary role="status" class="mx-2 md:mx-4 mt-2 md:mt-4 px-3 py-2 rounded-md bg-[var(--mat-sys-surface-container-high)] border border-[var(--mat-sys-outline-variant)] flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <mat-icon class="opacity-70 !text-base !w-5 !h-5">auto_awesome</mat-icon>
            <span class="min-w-[12rem] flex-1">
              {{ store.total() | pluralKey:I18N.gallery.pinned.chip:I18N.gallery.pinned.chip_plural | translate:{ count: store.total() } }}
            </span>
            <button mat-button class="!min-w-0" (click)="store.clearPinned()">
              {{ I18N.gallery.pinned.clear | translate }}
            </button>
          </div>
        }

        <!-- Album-scoped actions (album detail view). The scenes browse is open to
             all authenticated users; culling stays edition-only. -->
        @if (store.currentAlbum(); as album) {
          @if (!album.is_smart) {
            <div class="mx-2 md:mx-4 mt-2 md:mt-4 px-3 py-2 rounded-md bg-[var(--mat-sys-surface-container-high)] border border-[var(--mat-sys-outline-variant)] flex items-center gap-3 text-sm">
              <mat-icon class="opacity-70 !text-base !w-5 !h-5">photo_library</mat-icon>
              <span class="flex-1 truncate">{{ album.name }}</span>
              <button mat-button class="!min-w-0" [matTooltip]="I18N.albums.scenes | translate"
                      (click)="openAlbumScoped('/scenes', album.id)">
                <mat-icon>movie_filter</mat-icon> {{ I18N.albums.scenes | translate }}
              </button>
              @if (auth.isEdition()) {
                <button mat-button class="!min-w-0" [matTooltip]="I18N.albums.cull | translate"
                        (click)="openAlbumScoped('/culling', album.id)">
                  <mat-icon>auto_delete</mat-icon> {{ I18N.albums.cull | translate }}
                </button>
              }
            </div>
          }
        }

        <!-- Photo grid / mosaic -->
        @if (store.photos().length) {
          @if (virtualOn()) {
            <!-- Windowed rendering: only rows near the viewport are in the DOM,
                 spacers preserve the scroll geometry -->
            <div
              id="gallery-rows-host"
              data-photo-collection
              [attr.role]="listMode() ? 'list' : 'grid'"
              tabindex="0"
              [attr.aria-label]="(listMode() ? I18N.gallery.layout_list : I18N.gallery.photo_grid) | translate"
              [attr.aria-rowcount]="listMode() ? null : rowsModel().length"
              class="flex flex-col p-2 md:p-4 outline-none"
              (keydown)="onGridKeydown($event)"
              (focusout)="onGridFocusOut($event)"
            >
              <div [style.height.px]="topSpacer()" aria-hidden="true"></div>
              @for (row of visibleRows(); track row.photos[0].path) {
              <div class="flex gap-[8px] mb-[8px]" [class.items-start]="naturalGridFit()" [style.height.px]="row.height">
                @for (photo of row.photos; track photo.path; let i = $index) {
                  <app-photo-card
                [clickOpens]="!selectingPhotos()"
                [collapsedSetKinds]="collapsedSetKinds()"
                [burstFramesVisible]="burstFramesVisible()"
                    [tabStop]="photo.path === tabStopPath()"
                    [photo]="photo"
                    [attr.data-pidx]="row.startIndex + i"
                    [style.width.px]="row.widths[i]"
                    [style.height.px]="row.heights?.[i] ?? row.height"
                    [style.content-visibility]="'auto'"
                    class="shrink-0"
                    [naturalFit]="naturalGridFit()"
                    [hideDetails]="rowCardHideDetails()"
                    [mosaicMode]="effectiveGalleryMode() === 'mosaic'"
                    [listMode]="listMode()"
                    [inAlbum]="inAlbumScope()"
                    [attr.aria-setsize]="listMode() ? store.photos().length : null"
                    [attr.aria-posinset]="listMode() ? row.startIndex + i + 1 : null"
                    [config]="store.config()"
                    [isSelected]="photo.path | isSelected:viewScoped():selectedPaths():excludedPaths()"
                    [showSelectionIndicators]="showSelectionIndicators()"
                    [isActive]="row.startIndex + i === activeIndex()"
                    [gridHasActiveCard]="hasActivePhoto()"
                    [currentSort]="store.filters().sort"
                    [metricRanges]="store.metricRangesByColumn()"
                    [thumbSize]="thumbSize()"
                    [isEditionMode]="auth.isEdition()"
                    [personFilterId]="store.filters().person_id"
                    [tooltipMode]="cardTooltipMode()"
                    [panelActivation]="panelActivation()"
                    (selectionChange)="toggleSelection($event.photo, $event.event, row.startIndex + i)"
                    (tooltipShow)="showTooltip($event.event, $event.photo)"
                    (tooltipHide)="hideTooltip()"
                    [filterLinks]="!pinned()"
                [tagCollectionAvailable]="!store.filters().similar_to" (tagClicked)="navigateTag($event)"
                    (personFilterClicked)="filterByPerson($event)"
                    (personRemoveClicked)="removePerson($event.photo, $event.personId)"
                    (openSimilarClicked)="openSimilar($event.photo, $event.mode)"
                    (openCritiqueClicked)="openCritique($event)"
                    (embedMetadataClicked)="embedMetadata($event)"
                    (openAddPersonClicked)="openAddPerson($event)"
                    [cardActions]="cardActions()"
                    (openStackClicked)="openStack($event)"
                    (openSetClicked)="store.scopeToSet($event.photo, $event.kind)"
                    (openDetailClicked)="downloadPhoto($event)"
                    (favoriteToggled)="store.toggleFavorite($event)"
                    (rejectedToggled)="store.toggleRejected($event)"
                    (starClicked)="store.setRating($event.photo.path, $event.star)"
                    [matContextMenuTriggerFor]="photoMenu.menu()"
                    [matContextMenuTriggerData]="{ photo: photo, index: row.startIndex + i, bulk: (photo.path | isSelected:viewScoped():selectedPaths():excludedPaths()) && selectionCount() > 1 }"
                    [matContextMenuTriggerDisabled]="touchOnly()"
                    [matContextMenuTriggerRestoreFocus]="false"
                    (contextmenu)="onCardContextMenu(row.startIndex + i)"
                    (doubleClicked)="downloadPhoto($event)"
                  />
                }
              </div>
              }
              <div [style.height.px]="bottomSpacer()" aria-hidden="true"></div>
            </div>
          } @else if (effectiveGalleryMode() === 'grid' || listMode()) {
            <div
              data-photo-collection
              [attr.role]="listMode() ? 'list' : 'grid'"
              tabindex="0"
              [attr.aria-label]="(listMode() ? I18N.gallery.layout_list : I18N.gallery.photo_grid) | translate"
              class="grid grid-cols-1 gap-[8px] p-2 md:p-4 outline-none"
              [class.items-start]="naturalGridFit()"
              [style.grid-template-columns]="listMode() ? 'minmax(0,1fr)' : galleryColsStyle()"
              (keydown)="onGridKeydown($event)"
              (focusout)="onGridFocusOut($event)"
            >
              @for (photo of store.photos(); track photo.path; let i = $index) {
                <app-photo-card
                  [clickOpens]="!selectingPhotos()"
                  [collapsedSetKinds]="collapsedSetKinds()"
                  [burstFramesVisible]="burstFramesVisible()"
                  [tabStop]="photo.path === tabStopPath()"
                    [photo]="photo"
                  [attr.data-pidx]="i"
                  [config]="store.config()"
                  [isSelected]="photo.path | isSelected:viewScoped():selectedPaths():excludedPaths()"
                  [showSelectionIndicators]="showSelectionIndicators()"
                  [isActive]="i === activeIndex()"
                  [gridHasActiveCard]="hasActivePhoto()"
                  [naturalFit]="naturalGridFit()"
                  [hideDetails]="effectiveHideDetails()"
                  [listMode]="listMode()"
                  [inAlbum]="inAlbumScope()"
                  [style.height.px]="listMode() ? listRowHeight() : null"
                  [attr.aria-setsize]="listMode() ? store.photos().length : null"
                  [attr.aria-posinset]="listMode() ? i + 1 : null"
                  [currentSort]="store.filters().sort"
                  [metricRanges]="store.metricRangesByColumn()"
                  [thumbSize]="thumbSize()"
                  [isEditionMode]="auth.isEdition()"
                  [personFilterId]="store.filters().person_id"
                  [tooltipMode]="cardTooltipMode()"
                      [panelActivation]="panelActivation()"
                  (selectionChange)="toggleSelection($event.photo, $event.event, i)"
                  (tooltipShow)="showTooltip($event.event, $event.photo)"
                  (tooltipHide)="hideTooltip()"
                  [filterLinks]="!pinned()"
                      [tagCollectionAvailable]="!store.filters().similar_to" (tagClicked)="navigateTag($event)"
                  (personFilterClicked)="filterByPerson($event)"
                  (personRemoveClicked)="removePerson($event.photo, $event.personId)"
                  (openSimilarClicked)="openSimilar($event.photo, $event.mode)"
                  (openCritiqueClicked)="openCritique($event)"
                  (embedMetadataClicked)="embedMetadata($event)"
                  (openAddPersonClicked)="openAddPerson($event)"
                  [cardActions]="cardActions()"
                  (openStackClicked)="openStack($event)"
                  (openSetClicked)="store.scopeToSet($event.photo, $event.kind)"
                  (openDetailClicked)="downloadPhoto($event)"
                  (favoriteToggled)="store.toggleFavorite($event)"
                  (rejectedToggled)="store.toggleRejected($event)"
                  (starClicked)="store.setRating($event.photo.path, $event.star)"
                  [matContextMenuTriggerFor]="photoMenu.menu()"
                  [matContextMenuTriggerData]="{ photo: photo, index: i, bulk: (photo.path | isSelected:viewScoped():selectedPaths():excludedPaths()) && selectionCount() > 1 }"
                  [matContextMenuTriggerDisabled]="touchOnly()"
                  [matContextMenuTriggerRestoreFocus]="false"
                  (contextmenu)="onCardContextMenu(i)"
                  (doubleClicked)="downloadPhoto($event)"
                />
              }
            </div>
          } @else {
            <div
              data-photo-collection
              role="grid"
              tabindex="0"
              [attr.aria-label]="I18N.gallery.photo_grid | translate"
              class="flex flex-col gap-[8px] p-2 md:p-4 outline-none"
              (keydown)="onGridKeydown($event)"
              (focusout)="onGridFocusOut($event)"
            >
              @for (row of mosaicRows(); track row.photos[0]?.path ?? $index) {
                <!-- Fixed row dimensions retain the layout; the current-photo
                     marker stays on the card host outside its clipped tile. -->
                <div class="flex gap-[8px]">
                  @for (photo of row.photos; track photo.path; let i = $index) {
                    <app-photo-card
                  [clickOpens]="!selectingPhotos()"
                  [collapsedSetKinds]="collapsedSetKinds()"
                  [burstFramesVisible]="burstFramesVisible()"
                      [tabStop]="photo.path === tabStopPath()"
                    [photo]="photo"
                      [attr.data-pidx]="row.startIndex + i"
                      [style.width.px]="row.widths[i]"
                      [style.height.px]="row.height"
                      [style.content-visibility]="'auto'"
                      [hideDetails]="true"
                      [mosaicMode]="true"
                      [config]="store.config()"
                      [isSelected]="photo.path | isSelected:viewScoped():selectedPaths():excludedPaths()"
                      [showSelectionIndicators]="showSelectionIndicators()"
                      [isActive]="row.startIndex + i === activeIndex()"
                      [gridHasActiveCard]="hasActivePhoto()"
                      [currentSort]="store.filters().sort"
                      [metricRanges]="store.metricRangesByColumn()"
                      [thumbSize]="thumbSize()"
                      [isEditionMode]="auth.isEdition()"
                      [personFilterId]="store.filters().person_id"
                      [tooltipMode]="cardTooltipMode()"
                      [panelActivation]="panelActivation()"
                      (selectionChange)="toggleSelection($event.photo, $event.event, row.startIndex + i)"
                      (tooltipShow)="showTooltip($event.event, $event.photo)"
                      (tooltipHide)="hideTooltip()"
                      [filterLinks]="!pinned()"
                      [tagCollectionAvailable]="!store.filters().similar_to" (tagClicked)="navigateTag($event)"
                      (personFilterClicked)="filterByPerson($event)"
                      (personRemoveClicked)="removePerson($event.photo, $event.personId)"
                      (openSimilarClicked)="openSimilar($event.photo, $event.mode)"
                      (openCritiqueClicked)="openCritique($event)"
                      (embedMetadataClicked)="embedMetadata($event)"
                      (openAddPersonClicked)="openAddPerson($event)"
                      [cardActions]="cardActions()"
                      (openStackClicked)="openStack($event)"
                      (openSetClicked)="store.scopeToSet($event.photo, $event.kind)"
                      (openDetailClicked)="downloadPhoto($event)"
                      (favoriteToggled)="store.toggleFavorite($event)"
                      (rejectedToggled)="store.toggleRejected($event)"
                      (starClicked)="store.setRating($event.photo.path, $event.star)"
                      [matContextMenuTriggerFor]="photoMenu.menu()"
                      [matContextMenuTriggerData]="{ photo: photo, index: row.startIndex + i, bulk: (photo.path | isSelected:viewScoped():selectedPaths():excludedPaths()) && selectionCount() > 1 }"
                      [matContextMenuTriggerDisabled]="touchOnly()"
                      [matContextMenuTriggerRestoreFocus]="false"
                      (contextmenu)="onCardContextMenu(row.startIndex + i)"
                      (doubleClicked)="downloadPhoto($event)"
                    />
                  }
                </div>
              }
            </div>
          }
        }

        <!-- Loading skeletons -->
        @if (store.loading() || firstPagePending()) {
          <div role="status" [attr.aria-label]="I18N.gallery.loading_photos | translate" aria-busy="true">
            @if (!store.photos().length) {
              <div
                class="grid grid-cols-1 gap-2 p-2 md:p-4"
                [style.grid-template-columns]="galleryColsStyle()"
              >
                @for (i of skeletonItems(); track i) {
                  <app-photo-skeleton [height]="cardWidth()" />
                }
              </div>
            } @else {
              <div class="flex gap-2 p-2 md:p-4">
                @for (i of appendSkeletonItems(); track i) {
                  <app-photo-skeleton class="flex-1" [height]="cardWidth()" />
                }
              </div>
            }
          </div>
        }

        <!-- Load error state -->
        @if (!store.loading() && !firstPagePending() && store.loadError()) {
          <div class="flex flex-col items-center justify-center gap-4 p-16" role="alert">
            <mat-icon class="!text-6xl !w-16 !h-16 text-[var(--mat-sys-error)]">cloud_off</mat-icon>
            @if (store.loadErrorKey(); as key) {
              <p class="text-lg text-center max-w-xl">{{ key | translate }}</p>
            } @else {
              <p class="text-lg text-center">{{ I18N.gallery.load_error.message | translate }}</p>
            }
            <button mat-flat-button color="primary" (click)="store.reloadPhotos()">
              <mat-icon>refresh</mat-icon>
              {{ I18N.gallery.load_error.retry | translate }}
            </button>
          </div>
        }

        <!-- Empty state -->
        @if (!store.loading() && !firstPagePending() && !store.loadError() && store.photos().length === 0 && store.total() === 0) {
          <div class="flex flex-col items-center justify-center gap-4 p-16 @max-[639px]:px-4">
            <mat-icon class="!text-6xl !w-16 !h-16 opacity-60">photo_library</mat-icon>
            <p class="text-lg opacity-60">{{ I18N.gallery.no_photos | translate }}</p>
            @if (store.activeFilterCount()) {
              <button mat-stroked-button (click)="store.resetFilters()">
                {{ I18N.gallery.reset_filters | translate }}
              </button>
            } @else if (scan.canLaunch()) {
              <button mat-flat-button color="primary" id="gallery-scan" (click)="openScanLauncher()">
                <mat-icon>add_photo_alternate</mat-icon>
                {{ I18N.scan.get_started | translate }}
              </button>
            } @else if (showFirstScanHint()) {
              <app-first-scan-hint />
            }
          </div>
        }

        <!-- Room for the floating selection card (its measured height plus margin) so the last row can scroll clear of it -->
        @if (selectionCount()) {
          <div aria-hidden="true" [style.height.px]="selectionBarReservePx()"></div>
        }
        <!-- Infinite scroll sentinel -->
        <div appInfiniteScroll (scrollReached)="onScrollReached()" class="h-1"></div>
      </mat-sidenav-content>

    </mat-sidenav-container>
      <!-- Advisory notices: floating, bottom-right, out of the layout flow. Anchored to the
           sidenav container (not the scrolling content) so they stay put with few photos,
           and the right offset is measured so the column clears an open end drawer / details rail
           and the content's own scrollbar.
           The container is its own stacking context, so a notice outside it cannot sit under the
           mobile 'over' drawer; it steps aside while that drawer is open instead.
           Lifted above the floating selection card, only when the two overlap horizontally. Order: review
           progress, the remembered review queue, the hidden-photos notice, the active-filters notice, then the
           thumbnail-migration notice. The migration notice is the only place the command that regenerates RAW thumbnails is
           surfaced: the grid shows the stored thumbnails, so browsing never regenerates it. -->
      @if (noticeStackVisible()) {
        <div data-gallery-notices animate.leave="motion-safe:animate-notice-stack-out pointer-events-none [&_*]:!pointer-events-none" class="pointer-events-none absolute z-10 flex flex-col gap-2 w-[min(26rem,calc(100%-1rem))]"
             (pointerenter)="noticePointerChange(true)" (pointerleave)="noticePointerChange(false)"
             (focusout)="noticeFocusLeft($event)"
             [style.bottom.px]="noticeBottomPx()" [style.right.px]="noticeRightPx()" [style.maxWidth]="noticeMaxWidth()">
          @if (scrollTopShown()) {
            <ng-container *ngTemplateOutlet="scrollTopFab; context: { $implicit: 'pointer-events-auto self-end' }" />
          }
          @if (lgDesktop.isDesktop()) {
            @if (shownNoticeCount() > 1 || noticesCollapsed()) {
              <div class="flex flex-wrap items-center justify-end gap-2">
                @if (shownNoticeCount() > 1) {
                  <ng-container *ngTemplateOutlet="noticesDismissAll; context: { $implicit: 'pointer-events-auto self-end rounded-full border border-[var(--mat-sys-outline-variant)] bg-[var(--mat-sys-surface-container-high)] shadow-sm' }" />
                }
                @if (noticesCollapsed()) {
                  <ng-container *ngTemplateOutlet="noticesPill; context: { $implicit: 'pointer-events-auto self-end py-1.5 rounded-full bg-[var(--mat-sys-surface-container-high)] border border-[var(--mat-sys-outline-variant)] shadow-lg' }" />
                }
              </div>
            }
          } @else {
            <!-- Below lg the stack is one bar whenever it shows, collapsed or not: the label toggles
                 it and Dismiss all is a sibling button (never nested), so the two never float apart
                 over the grid, and a single expanded notice can always be folded back. -->
            <div data-notice-bar class="pointer-events-auto flex min-h-11 w-fit max-w-full self-end items-stretch overflow-hidden rounded-full border border-[var(--mat-sys-outline-variant)] bg-[var(--mat-sys-surface-container-high)] shadow-lg">
              @if (noticesCollapsed()) {
                <ng-container *ngTemplateOutlet="noticesPill; context: { $implicit: 'min-w-0 text-left' }" />
              } @else {
                <button type="button" data-notices-collapse
                        class="flex min-h-11 min-w-0 items-center gap-1.5 px-3 text-left text-xs"
                        (click)="collapseNotices($event)">
                  <mat-icon class="!text-base !w-4 !h-4 !leading-4 shrink-0">expand_more</mat-icon>
                  <span class="truncate">{{ I18N.gallery.notices.collapse | translate }}</span>
                </button>
              }
              @if (shownNoticeCount() > 1) {
                <ng-container *ngTemplateOutlet="noticesDismissAll; context: { $implicit: 'shrink-0 border-l border-[var(--mat-sys-outline-variant)]' }" />
              }
            </div>
          }
          @if (!noticesCollapsed()) {
            @if (reviewProgressShown()) {
              @if (store.reviewProgress(); as progress) {
                <section data-review-progress data-notice-kind="review_progress" animate.enter="motion-safe:animate-notice-in" animate.leave="motion-safe:animate-notice-out pointer-events-none [&_*]:!pointer-events-none" [class]="NOTICE_CARD_CLASS" [attr.aria-label]="I18N.gallery.review_progress.title | translate">
                  <mat-icon class="opacity-70 !text-base !w-5 !h-5 self-start">fact_check</mat-icon>
                  <div class="flex-1 min-w-0 flex flex-col gap-1">
                    <span id="notice-text-review_progress" class="flex flex-wrap gap-x-3 gap-y-0.5" role="status" aria-live="polite" aria-atomic="true">
                      <span>{{ I18N.gallery.review_progress.counts | translate:{ undecided: progress.undecided, kept: progress.kept, rejected: progress.rejected } }}</span>
                      <span class="text-[var(--mat-sys-on-surface-variant)]">{{ I18N.gallery.review_progress.complete | translate:{ percent: store.reviewPercent(), total: progress.total } }}</span>
                    </span>
                    <progress class="w-full h-1" max="100" [value]="store.reviewPercent()" [attr.aria-label]="I18N.gallery.review_progress.title | translate"></progress>
                    @if (progress.undecided > 0 && store.filters().review_status !== 'undecided') {
                      <button mat-button class="!min-w-0 self-start -ml-3" (click)="store.startReviewQueue()">{{ I18N.gallery.review_progress.start | translate }}</button>
                    }
                  </div>
                  <ng-container *ngTemplateOutlet="noticeClose; context: { $implicit: 'review_progress', alignTop: true }" />
                </section>
              }
            }
            @if (reviewBookmarkShown()) {
              <div data-notice-kind="review_bookmark" animate.enter="motion-safe:animate-notice-in" animate.leave="motion-safe:animate-notice-out pointer-events-none [&_*]:!pointer-events-none" [class]="NOTICE_CARD_CLASS">
                <mat-icon class="opacity-70 !text-base !w-5 !h-5">bookmark</mat-icon>
                <span id="notice-text-review_bookmark" class="flex-1 opacity-80">{{ I18N.gallery.review_progress.browser | translate }}</span>
                <button mat-button class="!min-w-0" [disabled]="store.loading()" (click)="continueReview()">{{ I18N.gallery.review_progress.resume | translate }}</button>
                <ng-container *ngTemplateOutlet="noticeClose; context: { $implicit: 'review_bookmark' }" />
              </div>
            }
            @if (hiddenNoticeShown()) {
              <div role="status" data-notice-kind="hidden" animate.enter="motion-safe:animate-notice-in" animate.leave="motion-safe:animate-notice-out pointer-events-none [&_*]:!pointer-events-none" [class]="NOTICE_CARD_CLASS">
                <mat-icon class="opacity-70 !text-base !w-5 !h-5">visibility_off</mat-icon>
                <span id="notice-text-hidden" class="flex-1">
                  {{ I18N.gallery.hidden_banner.message | translate:{ n: store.hiddenSummary().total } }}
                  @if (hiddenReasons()) { ({{ hiddenReasons() }}) }
                </span>
                <button mat-button class="!min-w-0" (click)="showHiddenPhotos()">
                  {{ I18N.gallery.hidden_banner.show_all | translate }}
                </button>
                <ng-container *ngTemplateOutlet="noticeClose; context: { $implicit: 'hidden' }" />
              </div>
            } @else if (restoreNoticeShown()) {
              <div role="status" data-notice-kind="restore_hidden" animate.enter="motion-safe:animate-notice-in" animate.leave="motion-safe:animate-notice-out pointer-events-none [&_*]:!pointer-events-none" [class]="NOTICE_CARD_CLASS">
                <mat-icon class="opacity-70 !text-base !w-5 !h-5">visibility</mat-icon>
                <span id="notice-text-restore_hidden" class="flex-1">
                  {{ I18N.gallery.hidden_banner.showing_all | translate }}
                </span>
                <button mat-button class="!min-w-0" (click)="store.restoreHidden()">
                  {{ I18N.gallery.hidden_banner.restore | translate }}
                </button>
                <ng-container *ngTemplateOutlet="noticeClose; context: { $implicit: 'restore_hidden' }" />
              </div>
            }
            @if (showRenderMigrationBanner()) {
              <div role="status" data-notice-kind="render_migration" animate.enter="motion-safe:animate-notice-in" animate.leave="motion-safe:animate-notice-out pointer-events-none [&_*]:!pointer-events-none" [class]="NOTICE_CARD_CLASS">
                <mat-icon class="opacity-70 !text-base !w-5 !h-5">auto_fix_high</mat-icon>
                <span id="notice-text-render_migration" class="flex-1">
                  {{ I18N.gallery.render_migration.message | translate:{ n: renderMigrationPending() } }}
                  <span data-render-migration-command class="mt-1 block text-xs text-[var(--mat-sys-on-surface-variant)]">{{ I18N.gallery.render_migration.command_hint | translate:{ command: REFRESH_THUMBNAILS_COMMAND } }}</span>
                </span>
                <ng-container *ngTemplateOutlet="noticeClose; context: { $implicit: 'render_migration' }" />
              </div>
            }
          }
        </div>
      }

      <!-- Selection card: floats bottom-left inside the host (absolute, never over the end drawer).
           Its right edge stops at the same measured inset the notices use, so it wraps instead of
           running under an open drawer. Hidden while the mobile 'over' drawer is open: the drawer
           container is its own stacking context and a z-20 card would paint over it. -->
      @if (selectionCount() && !overDrawerOpen()) {
        <div #selectionBar data-selection-bar appMovableToolbar
             [toolbarBoundary]="selectionToolbarBoundary()" [toolbarRightInset]="noticeRightPx()" [toolbarOwner]="auth.identity()"
             role="region" [attr.aria-label]="selectionStatus().key | translate:selectionStatus().params" [attr.aria-describedby]="viewScoped() ? 'whole-view-target-note' : null"
             class="absolute bottom-2 md:bottom-4 left-2 md:left-4 z-20 w-fit group/selection flex flex-wrap items-center gap-1 px-2 py-1 rounded-lg bg-[var(--mat-sys-surface-container)] border border-[var(--mat-sys-primary)] shadow-lg max-md:mb-[env(safe-area-inset-bottom)]"
             [style.right.px]="noticeRightPx()">
          <!-- Every loaded photo is selected, but the view runs past the pages
               fetched so far. Offer the rest explicitly on its own line (w-full
               in a wrapping row) rather than silently widening what was asked. -->
          @if (offerWholeView()) {
            <div class="w-full flex flex-wrap items-center gap-2 text-xs opacity-80 px-1">
              <span>{{ I18N.gallery.selection.view_scope_offer | translate:{ count: store.photos().length } }}</span>
              <button mat-button class="!text-xs" (click)="selectWholeView()">{{ I18N.gallery.selection.view_scope_select_all | translate:{ total: store.photoTotal() } }}</button>
            </div>
          }
          @if (viewScoped()) {
            <p id="whole-view-target-note" class="sr-only">{{ I18N.stacks.folded_scope | translate }}</p>
            @if (excludedPaths().size) {
              <p data-selection-exclusions class="[contain:inline-size] text-xs basis-full m-0">{{ I18N.gallery.selection.exclusions | translate:{ count: excludedPaths().size } }}</p>
            }
          } @else if (selectionOutsideLoaded()) {
            <p data-selection-outside class="[contain:inline-size] text-xs basis-full m-0" aria-live="polite">{{ I18N.gallery.selection.outside_loaded | translate:{ count: selectionOutsideLoaded() } }}</p>
          }
          @if (!viewScoped() && selectedStackTiles()) {
            <p data-selection-cover-only class="[contain:inline-size] text-xs basis-full m-0">{{ I18N.gallery.selection.cover_only | translate }}</p>
          }
          <button mat-icon-button type="button" data-toolbar-drag-handle class="!h-11 !w-11 !min-w-11 touch-none cursor-grab active:cursor-grabbing shrink-0"
                  [attr.aria-label]="I18N.gallery.selection.move_bar | translate" aria-describedby="selection-bar-move-help"
                  [matTooltip]="I18N.gallery.selection.move_bar | translate">
            <mat-icon>drag_indicator</mat-icon>
          </button>
          <span id="selection-bar-move-help" class="sr-only">{{ I18N.gallery.selection.move_bar_help | translate }}</span>
          <span data-selection-status tabindex="-1" class="text-sm font-medium shrink-0 px-1">{{ selectionStatus().key | translate:selectionStatus().params }}</span>
          @if (viewScoped() || selectionGroupTargets().total) {
            <details #selectionTargets #selectionDisclosure data-selection-targets
              (keydown.escape)="closeDisclosure($event, selectionTargets, targetsSummary)">
              <summary #targetsSummary class="flex min-h-11 cursor-pointer list-none items-center gap-1 rounded-md px-2 text-sm focus-visible:outline-2 focus-visible:outline-[var(--mat-sys-primary)]"><mat-icon aria-hidden="true">ads_click</mat-icon>{{ I18N.gallery.selection.targets.title | translate }}</summary>
              <div data-toolbar-panel class="absolute bottom-full left-0 mb-3 group-data-[toolbar-down=true]/selection:bottom-auto group-data-[toolbar-down=true]/selection:top-full group-data-[toolbar-down=true]/selection:mb-0 group-data-[toolbar-down=true]/selection:mt-3 max-h-[60vh] w-full max-w-160 overflow-y-auto rounded-lg border border-[var(--mat-sys-outline-variant)] bg-[var(--mat-sys-surface-container)] p-3 shadow-lg text-sm">
                <p class="mt-0">{{ (viewScoped() ? I18N.gallery.selection.targets.view : I18N.gallery.selection.targets.explicit) | translate }}</p>
                @if (!viewScoped()) {
                  <p class="text-xs text-[var(--mat-sys-on-surface-variant)]">{{ I18N.gallery.selection.targets.loaded | translate:{ shown: selectionGroupTargets().rows.length, total: selectionGroupTargets().total } }}</p>
                  @for (target of selectionGroupTargets().rows; track target.photo.path) {
                    <div class="border-t border-[var(--mat-sys-outline-variant)] py-2">
                      <div class="font-medium truncate" [title]="target.photo.filename">{{ target.photo.filename }}</div>
                      <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                        @if (target.photo.stack_id) {
                          <button mat-button class="!px-1 !text-xs" (click)="openStack(target.photo)"><mat-icon>layers</mat-icon>{{ I18N.gallery.selection.targets.manual | translate }}</button>
                          @if (target.photo.stack_count !== null && target.photo.stack_count !== undefined && target.photo.stack_total_count !== null && target.photo.stack_total_count !== undefined) {
                            <span>{{ I18N.gallery.selection.targets.stack_count | translate:{ matching: target.photo.stack_count, total: target.photo.stack_total_count } }}</span>
                          }
                        }
                        @for (kind of target.kinds; track kind) {
                          <span class="inline-flex items-center gap-1"><mat-icon class="!text-base !w-4 !h-4" aria-hidden="true">{{ kind | photoSetKindIcon }}</mat-icon>{{ kind | photoSetKindLabel | translate }}</span>
                        }
                      </div>
                    </div>
                  }
                }
              </div>
            </details>
          }
          <button mat-button disabledInteractive class="max-md:!min-h-11 max-md:!min-w-11 max-md:!w-11 max-md:!px-2" (click)="clearSelection()" [matTooltip]="I18N.gallery.selection.clear | translate" [attr.aria-label]="I18N.gallery.selection.clear | translate"><mat-icon class="max-md:!m-0">close</mat-icon><span class="hidden md:inline">{{ I18N.gallery.selection.clear | translate }}</span></button>
          @if (selectionCount() >= 2) {
            <button mat-button disabledInteractive class="max-md:!min-h-11 max-md:!min-w-11 max-md:!w-11 max-md:!px-2" [disabled]="!canCompareSelection()" (click)="compareSelection()" [matTooltip]="canCompareSelection() ? (I18N.gallery.selection.compare | translate) : ((selectionCount() > compareQueueLimit ? I18N.gallery.selection.compare_queue_limit : I18N.gallery.selection.compare_queue_requirements) | translate:{ max: compareQueueLimit })" [attr.aria-label]="I18N.gallery.selection.compare | translate" [attr.aria-describedby]="canCompareSelection() ? null : 'compare-selection-requirements'"><mat-icon class="max-md:!m-0">compare</mat-icon><span class="hidden md:inline">{{ I18N.gallery.selection.compare | translate }}</span></button>
            @if (!canCompareSelection()) {
              <span id="compare-selection-requirements" class="sr-only">{{ (selectionCount() > compareQueueLimit ? I18N.gallery.selection.compare_queue_limit : I18N.gallery.selection.compare_queue_requirements) | translate:{ max: compareQueueLimit } }}</span>
            }
          }
          @if (auth.isEdition()) {
            <button mat-button data-selection-keep class="max-md:!min-h-11 max-md:!min-w-11 max-md:!w-11 max-md:!px-2" [matTooltip]="I18N.review.keep | translate" (click)="selectionActions.batchReview('kept')" [attr.aria-label]="I18N.review.keep | translate"><mat-icon class="max-md:!m-0">check_circle</mat-icon><span class="hidden md:inline">{{ I18N.review.keep | translate }}</span></button>
            <button mat-button data-selection-reject class="max-md:!min-h-11 max-md:!min-w-11 max-md:!w-11 max-md:!px-2" [matTooltip]="I18N.gallery.selection.reject | translate" (click)="selectionActions.batchReject()" [attr.aria-label]="I18N.gallery.selection.reject | translate"><mat-icon class="max-md:!m-0">thumb_down</mat-icon><span class="hidden md:inline">{{ I18N.gallery.selection.reject | translate }}</span></button>
          }
          <button mat-icon-button class="md:!hidden !h-11 !w-11 !min-w-11 !p-2.5" (click)="openActionsSheet()" [disabled]="selectionActions.downloading()" [matTooltip]="I18N.gallery.selection.actions | translate" [attr.aria-label]="I18N.gallery.selection.actions | translate">
            @if (selectionActions.downloading()) { <mat-spinner diameter="18" [attr.aria-label]="I18N.ui.labels.loading | translate"></mat-spinner> } @else { <mat-icon>more_horiz</mat-icon> }
          </button>
          <button type="button" data-selection-more [matMenuTriggerFor]="selectionActionsMenu" (menuOpened)="closeSelectionDisclosures()"
                  class="max-md:hidden flex min-h-11 cursor-pointer items-center gap-1 rounded-md px-2 text-sm font-medium hover:bg-[var(--mat-sys-surface-container-high)] focus-visible:outline-2 focus-visible:outline-[var(--mat-sys-primary)]"><mat-icon aria-hidden="true">more_horiz</mat-icon>{{ I18N.gallery.selection.actions | translate }}</button>
          <!-- Desktop Actions: one menu, two levels at most. Commands a whole-view selection cannot
               drive stay focusable (disabledInteractive) so their tooltip can say why; downloads are
               natively disabled while one runs, as a second click would start a second download. -->
          <mat-menu #selectionActionsMenu="matMenu">
            <ng-template matMenuContent>
              <!-- Submenus are declared unconditionally: a template reference does not escape an
                   @if block, and an unopened mat-menu renders nothing. -->
              <mat-menu #selectionReviewMenu="matMenu">
                <button mat-menu-item (click)="selectionActions.batchFavorite()"><mat-icon>favorite</mat-icon><span>{{ I18N.gallery.selection.favorite | translate }}</span></button>
                <button mat-menu-item (click)="selectionActions.batchReview('undecided')"><mat-icon>restart_alt</mat-icon><span>{{ I18N.review.reset | translate }}</span></button>
                <mat-divider />
                @for (rating of ratings; track rating.value) {
                  <button mat-menu-item [attr.aria-label]="(I18N.gallery.selection.rate | translate) + ' ' + rating.value" (click)="selectionActions.batchRate(rating.value)"><span>{{ rating.label }}</span></button>
                }
                <button mat-menu-item (click)="selectionActions.batchRate(0)"><span>{{ I18N.gallery.selection.clear_rating | translate }}</span></button>
              </mat-menu>
              <mat-menu #selectionAlbumMenu="matMenu">
                @for (album of albumOptions(); track album.id) {
                  <button mat-menu-item (click)="selectionActions.addToAlbum(album.id)"><span>{{ album.name }}</span></button>
                }
                <button mat-menu-item (click)="selectionActions.createAlbumAndAdd()"><mat-icon>add</mat-icon><span>{{ I18N.albums.create | translate }}</span></button>
              </mat-menu>
              <!-- The other half of the panorama correction: culling can only fix a
                   set the detector found, and an undetected sweep appears in no
                   culling group at all. Here the frames are in front of the user. -->
              <mat-menu #selectionSetMenu="matMenu">
                <button mat-menu-item (click)="selectionActions.markAsPanorama('panorama')"><mat-icon>{{ 'panorama' | sequenceKindIcon }}</mat-icon><span>{{ I18N.gallery.selection.mark_panorama | translate }}</span></button>
                <button mat-menu-item (click)="selectionActions.markAsPanorama('hdr_panorama')"><mat-icon>{{ 'hdr_panorama' | sequenceKindIcon }}</mat-icon><span>{{ I18N.gallery.selection.mark_hdr_panorama | translate }}</span></button>
                <button mat-menu-item (click)="selectionActions.markAsPanorama('bracket')"><mat-icon>{{ 'bracket' | sequenceKindIcon }}</mat-icon><span>{{ I18N.gallery.selection.mark_bracket | translate }}</span></button>
              </mat-menu>
              <mat-menu #selectionMetadataMenu="matMenu">
                <button mat-menu-item (click)="selectionActions.openCaptureDateDialog()"><mat-icon>edit_calendar</mat-icon><span>{{ I18N.capture_date.title | translate }}</span></button>
                <button mat-menu-item (click)="selectionActions.openBatchGpsDialog()"><mat-icon>location_on</mat-icon><span>{{ I18N.photo_detail.gps.batch_title | translate }}</span></button>
                <button mat-menu-item (click)="selectionActions.openManualTagsDialog()"><mat-icon>sell</mat-icon><span>{{ I18N.gallery.selection.edit_tags | translate }}</span></button>
              </mat-menu>
              <mat-menu #selectionDownloadMenu="matMenu">
                <button mat-menu-item (click)="selectionActions.downloadSelected()"><mat-icon>image</mat-icon><span>{{ I18N.download.type_original | translate }}</span></button>
                @for (profile of auth.downloadProfiles(); track profile) {
                  <button mat-menu-item (click)="selectionActions.downloadSelected('darktable', profile)"><mat-icon>photo_filter</mat-icon><span>{{ profile }}</span></button>
                }
                <button mat-menu-item (click)="selectionActions.downloadSelected('raw')"><mat-icon>raw_on</mat-icon><span>{{ I18N.download.type_raw | translate }}</span></button>
              </mat-menu>

              @if (!allLoadedSelected()) {
                <button mat-menu-item (click)="selectAll()"><mat-icon>select_all</mat-icon><span>{{ I18N.gallery.selection.select_all | translate }}</span></button>
              }
              <button mat-menu-item (click)="invertSelection()"><mat-icon>flip</mat-icon><span>{{ I18N.gallery.selection.invert | translate }}</span></button>
              <mat-divider />
              @if (auth.isEdition()) {
                <button mat-menu-item [matMenuTriggerFor]="selectionReviewMenu"><mat-icon>rate_review</mat-icon><span>{{ I18N.gallery.sidebar.tabs.review | translate }}</span></button>
                @if (store.config()?.features?.show_albums) {
                  <button mat-menu-item [matMenuTriggerFor]="selectionAlbumMenu"><mat-icon>photo_library</mat-icon><span>{{ I18N.albums.add_photos | translate }}</span></button>
                }
                <button mat-menu-item [matMenuTriggerFor]="selectionSetMenu"><mat-icon>panorama_photosphere</mat-icon><span>{{ I18N.gallery.selection.mark_sequence | translate }}</span></button>
                <button mat-menu-item [matMenuTriggerFor]="selectionMetadataMenu"><mat-icon>edit_note</mat-icon><span>{{ I18N.gallery.selection.edit_metadata | translate }}</span></button>
              }
              @if (auth.downloadProfiles().length) {
                <button mat-menu-item [matMenuTriggerFor]="selectionDownloadMenu" [disabled]="selectionActions.downloading()">
                  @if (selectionActions.downloading()) { <mat-spinner matMenuItemIcon class="mr-4" diameter="24" [attr.aria-label]="I18N.ui.labels.loading | translate"></mat-spinner> } @else { <mat-icon>download</mat-icon> }
                  <span>{{ (selectionActions.downloading() ? I18N.photo_detail.downloading : I18N.gallery.selection.download) | translate }}</span>
                </button>
              } @else {
                <button mat-menu-item (click)="selectionActions.downloadSelected()" [disabled]="selectionActions.downloading()">
                  @if (selectionActions.downloading()) { <mat-spinner matMenuItemIcon class="mr-4" diameter="24" [attr.aria-label]="I18N.ui.labels.loading | translate"></mat-spinner> } @else { <mat-icon>download</mat-icon> }
                  <span>{{ (selectionActions.downloading() ? I18N.photo_detail.downloading : I18N.gallery.selection.download) | translate }}</span>
                </button>
              }
              <mat-divider />
              @if (auth.isEdition()) {
                <button mat-menu-item data-create-stack disabledInteractive [disabled]="!canCreateStack()" (click)="createStack()"
                        [matTooltip]="canCreateStack() ? (I18N.stacks.create | translate | shortcutHint:'stack') : (I18N.stacks.explicit_only | translate)"
                        matTooltipPosition="right"><mat-icon>photo_library</mat-icon><span>{{ I18N.stacks.create | translate }}</span></button>
              }
              <button mat-menu-item (click)="selectionActions.copyPaths()"><mat-icon>content_copy</mat-icon><span>{{ I18N.gallery.selection.copy_filenames | translate }}</span></button>
              @if (auth.isEdition()) {
                <button mat-menu-item (click)="selectionActions.openExportDialog()"><mat-icon>drive_file_move</mat-icon><span>{{ I18N.export.action | translate }}</span></button>
                <button mat-menu-item (click)="selectionActions.openCullDialog()"><mat-icon>move_to_inbox</mat-icon><span>{{ I18N.cull.action | translate }}</span></button>
                <button mat-menu-item disabledInteractive [disabled]="!!refreshBlocked()" (click)="refreshSelectedPhotos()"
                        [matTooltip]="refreshBlocked() ? (refreshBlocked() | translate) : ''"
                        matTooltipPosition="right"><mat-icon>refresh</mat-icon><span>{{ I18N.photo_refresh.title | translate }}</span></button>
                <mat-divider />
                <button mat-menu-item disabledInteractive [disabled]="viewScoped()" (click)="selectionActions.removeSelectedFromCatalog()"
                        [matTooltip]="viewScoped() ? (I18N.gallery.selection.explicit_required | translate) : ''"
                        matTooltipPosition="right"><mat-icon>hide_image</mat-icon><span>{{ I18N.photo_detail.remove_catalog.action | translate }}</span></button>
                @if (store.config()?.cull?.trash_available) {
                  <button mat-menu-item disabledInteractive [disabled]="viewScoped()" (click)="selectionActions.deleteSelected()"
                          [matTooltip]="viewScoped() ? (I18N.cull.delete_disabled_view_scope_tooltip | translate) : ''"
                          matTooltipPosition="right"><mat-icon>delete</mat-icon><span>{{ I18N.cull.delete_action | translate }}</span></button>
                }
              }
            </ng-template>
          </mat-menu>
        </div>
      }
      @if (scrollTopShown() && !noticeStackVisible()) {
        <ng-container *ngTemplateOutlet="scrollTopFab; context: { $implicit: sideBySide() ? '!absolute right-6 bottom-6 z-40' : '!fixed right-4 lg:right-6 bottom-[60px] lg:bottom-6 z-40' }" />
      }
    </div>
    @for (panel of rightPanels(); track panel) {
      <ng-container [ngTemplateOutlet]="sidePanel" [ngTemplateOutletContext]="{ $implicit: panel, side: 'right' }" />
    }
    </div>

    <!-- A panel of the row. The strip on its inner edge keeps the handle's 24 px target off the panel's own controls
         and off the photos' scrollbar: on a left panel the target reaches over the margin beside the photos, on a
         right one over the panel's own margin. -->
    <ng-template #sidePanel let-panel let-side="side">
      <aside [attr.data-side-panel]="panel.id" tabindex="-1" class="relative flex h-full shrink-0 border-[var(--mat-sys-outline-variant)]"
             [class]="panel.id === 'details' ? 'bg-[var(--facet-rail-bg)]' : 'bg-[var(--mat-sys-surface-container-lowest)]'"
             [class.border-l]="side === 'right'" [class.border-r]="side === 'left'" [style.width.px]="panel.size.width()"
             [attr.aria-label]="panel.label | translate" (keydown.escape)="onPanelEscape(panel.id, $event)">
        @if (side === 'right') { <ng-container [ngTemplateOutlet]="panelHandle" [ngTemplateOutletContext]="{ $implicit: panel, place: '-left-1 pl-0.5 pr-[18px]' }" /> }
        <div class="h-full min-w-0 flex-1"><ng-container [ngTemplateOutlet]="panel.id === 'details' ? detailsBody : (collectionSettings.bodyContent() ?? null)" /></div>
        @if (side === 'left') { <ng-container [ngTemplateOutlet]="panelHandle" [ngTemplateOutletContext]="{ $implicit: panel, place: 'left-0 px-2.5' }" /> }
      </aside>
    </ng-template>
    <ng-template #panelHandle let-panel let-place="place">
      <div class="relative w-3 shrink-0">
        <app-panel-resize-handle [panel]="panel.size" class="w-6 hover:bg-[var(--mat-sys-primary)]" [class]="place" [attr.aria-label]="panel.resizeLabel | translate" />
      </div>
    </ng-template>
    <!-- The photo details, in the drawer or in their own panel. -->
    <ng-template #detailsBody>
      <!-- Deselect stays put above the scrolling details; the tooltip
           background covers the whole rail instead of a rounded card. -->
      <div class="flex flex-col h-full bg-[var(--facet-rail-bg)]" data-details-rail tabindex="-1" (keydown.escape)="onRailEscape($event)"
           (focusout)="onGridFocusOut($event)">
        <header class="flex items-center gap-2 px-4 py-2 border-b border-[var(--mat-sys-outline-variant)] shrink-0">
          <div class="min-w-0 flex-1">
            <h2 class="m-0 text-sm font-medium text-[var(--mat-sys-on-surface)]">{{ I18N.gallery.tooltip_mode.details | translate }}</h2>
            @if (panelPhoto(); as owner) {
              <p data-inspector-owner class="m-0 truncate text-xs text-[var(--mat-sys-on-surface-variant)]" [title]="owner.filename">{{ owner.filename }}</p>
            }
          </div>
        </header>
        @if (hasActivePhoto()) {
          <button mat-button class="!min-w-0 !px-0 shrink-0 self-start mx-4 mt-2" (click)="deselectFromRail()">
            <mat-icon class="!ml-0">arrow_back</mat-icon> {{ I18N.gallery.tooltip_mode.panel_deselect | translate }}
          </button>
        }
        <div data-details-scroll class="min-h-0 flex-1 overflow-y-auto">
        @if (panelPhoto(); as p) {
          <app-photo-tooltip [photo]="p" [docked]="true" [pinned]="true"
                             [histogramDefaultMode]="tooltipHistogramDefaultMode()"
                             [indicatorPercent]="clippingIndicatorPercent()"
                             [explainable]="railCritiqueVisible()" (explain)="openRailCritique()"
                             [personLinks]="!pinned()" [tagCollectionAvailable]="!store.filters().similar_to" (tagSelected)="navigateTag($event)"
    (personSelected)="store.updateFilter('person_id', $event)" />
        } @else {
          <div class="p-4 text-sm text-[var(--mat-sys-on-surface-variant)] text-center">
            {{ I18N.gallery.tooltip_mode.panel_empty | translate }}
          </div>
        }
        </div>
      </div>
    </ng-template>

    <!-- Scroll-to-top button: rides on top of the notice stack while one is up, so the two never share the corner -->
    <ng-template #scrollTopFab let-fabClass>
      <button
        mat-mini-fab
        [class]="fabClass"
        [matTooltip]="I18N.gallery.scroll_to_top | translate"
        [attr.aria-label]="I18N.gallery.scroll_to_top | translate"
        (click)="scrollToTop()"
      >
        <mat-icon>arrow_upward</mat-icon>
      </button>
    </ng-template>
    <!-- The stack's folded pill and its Dismiss all: one markup each for the lg+ row and the bar below lg. -->
    <ng-template #noticesPill let-pillClass>
      <button type="button" data-gallery-notices-pill animate.enter="motion-safe:animate-notice-in" animate.leave="motion-safe:animate-notice-out pointer-events-none [&_*]:!pointer-events-none"
              class="flex min-h-11 items-center gap-1.5 px-3 text-xs" [class]="pillClass"
              (click)="expandNotices($event)">
        <mat-icon class="!text-base !w-4 !h-4 !leading-4 shrink-0">notifications</mat-icon>
        <span class="truncate">{{ shownNoticeCount() | pluralKey:I18N.gallery.notices.collapsed:I18N.gallery.notices.collapsed_plural | translate:{ count: shownNoticeCount() } }}</span>
      </button>
    </ng-template>
    <ng-template #noticesDismissAll let-dismissClass>
      <button type="button" data-notice-dismiss-all
              class="min-h-11 px-3 text-xs font-medium hover:bg-[var(--mat-sys-surface-container-highest)] focus-visible:outline-2 focus-visible:outline-[var(--mat-sys-primary)]" [class]="dismissClass"
              (click)="dismissAllNotices()">{{ I18N.gallery.notices.dismiss_all | translate }}</button>
    </ng-template>
    <ng-template #noticeClose let-kind let-alignTop="alignTop">
      <button mat-icon-button data-notice-close class="!w-7 !h-7 !min-w-0 !p-0 !inline-flex !items-center !justify-center -mr-1 shrink-0" [class.self-start]="alignTop" (click)="dismissNotice(kind)"
              [attr.aria-describedby]="'notice-text-' + kind"
              [matTooltip]="I18N.ui.buttons.dismiss | translate"
              [attr.aria-label]="I18N.ui.buttons.dismiss | translate">
        <mat-icon class="!text-base !w-4 !h-4 !leading-4">close</mat-icon>
      </button>
    </ng-template>

    <!-- Slideshow overlay -->
    @if (store.slideshowActive()) {
      <app-lazy-slideshow
        [photos]="store.photos()"
        [hasMore]="store.hasMore()"
        [loading]="store.loading()"
        (loadMore)="store.nextPage()"
        (closed)="store.slideshowActive.set(false)"
      />
    }

    <!-- Photo details tooltip (single instance, repositioned on hover). The docked
         rail renders its own, so the floating one stays away while the rail is up;
         wherever the rail cannot dock (narrow or touch viewports) the panel place
         falls back to this bubble, and hover mode still hides on pure touch. -->
    @if (!tooltipDisabled() && !panelMode() && (tooltipMode() === 'panel' || tooltipMode() === 'click' || tooltipRoom().hover)) {
      <app-photo-tooltip
        [photo]="tooltipPhoto()"
        [x]="tooltipX()"
        [y]="tooltipY()"
        [flipped]="tooltipFlipped()"
        [pinned]="tooltipMode() === 'click'"
        [histogramDefaultMode]="tooltipHistogramDefaultMode()"
        [indicatorPercent]="clippingIndicatorPercent()"
        [personLinks]="!pinned()" [tagCollectionAvailable]="!store.filters().similar_to" (tagSelected)="navigateTag($event)"
        (personSelected)="store.updateFilter('person_id', $event)"
      />
    }


    <!-- Right-click menu, shared by every card. Declared at the template root,
         outside every conditional block and loop, so the photoMenu reference is
         in scope of all three grid branches. -->
    <app-gallery-photo-menu
      #photoMenu
      [findSimilar]="!pinned()"
      [isEdition]="auth.isEdition()"
      [config]="store.config()"
      [albums]="albumOptions()"
      [downloadProfiles]="auth.downloadProfiles()"
      [canCompare]="canCompareSelection()"
      [viewScoped]="viewScoped()"
      [downloading]="selectionActions.downloading()"
      (action)="onPhotoMenuAction($event)"
      (closed)="onPhotoMenuClosed($event)"
    />
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: {
    class: 'block h-full',
    '(focusin)': 'onFocusIn()',
    '(document:keydown)': 'onGalleryShortcut($event)',
  },
})
export class GalleryComponent implements OnInit, OnDestroy {
  protected readonly I18N = i18nKeys();
  /** The Review submenu's star entries, labelled once rather than per change detection. */
  protected readonly ratings = [1, 2, 3, 4, 5].map(value => ({ value, label: '★'.repeat(value) }));
  protected readonly store = inject(GalleryStore);
  protected readonly auth = inject(AuthService);
  // A parked gallery can retain old rows across a credential change. Preserve
  // their original owner so opening one requires a fresh authorized detail read.
  private readonly photoSession = privateImageSessionKey();
  private readonly cardActionsService = inject(CardActionsService);
  private readonly keymap = inject(KeyboardMappingService);
  /** The user's hover-button layout for every card, from localStorage. */
  protected readonly cardActions = this.cardActionsService.config;
  protected readonly scan = inject(ScanService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly undoService = inject(UndoService);
  private readonly bottomSheet = inject(MatBottomSheet);
  private readonly i18n = inject(I18nService);
  private readonly dialog = inject(MatDialog);
  private readonly loadAction = injectLazyAction();
  private readonly comparisonSession = inject(ComparisonSessionService);
  private readonly albumService = inject(AlbumService);
  private readonly photoActions = inject(PhotoActionsService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly positions = inject(GalleryVisitPositions);
  private readonly visitOwner = this.auth.identity();
  private readonly historyPosition = this.readHistoryPosition();
  private positionInterrupted = false;

  // Router.currentNavigation may be cleared before ngOnInit's first render.
  private readonly revisit = this.router.currentNavigation?.()?.extras.info === GALLERY_REVISIT
    || this.router.currentNavigation?.()?.trigger === 'popstate';
  private readonly stacks = inject(PhotoStackService);
  private readonly stackActions = inject(StackActionsService);
  private readonly outlet = inject(RouterOutlet, { optional: true });
  private readonly changeDetector = inject(ChangeDetectorRef);
  private readonly ngZone = inject(NgZone);
  private readonly commands = inject(PageCommandsService);
  private releaseCommands: (() => void) | null = null;
  private parked = false;
  /** An assistant change arrived while parked: check the album on return. */
  private albumCheckDue = false;
  // Initial config/album setup cannot resume a previous visit's loaded pages.
  private awaitingInitialScope = false;
  private resumeInitialization: (() => void) | null = null;
  private readonly reviewNavigation = inject(GalleryReviewNavigationService);
  private keyboardDecisionPending = false;
  private cursorRevision = 0;
  private resumeNavigation = 0;
  // Detaching loses the DOM scroll position and focus.
  private returnTo: ReturnTarget | null = null;
  private readonly pageHelp = inject(PageHelpService);
  private readonly viewControls = viewChild(GalleryViewControlsComponent);
  private readonly collectionPopovers = viewChildren(ControlPopoverComponent);
  private readonly criteria = viewChild(GalleryCriteriaComponent);
  private readonly liveAnnouncer = inject(LiveAnnouncer);
  private reviewCloseFocus: (() => void) | null = null;
  private reviewGeneration = 0;
  private readonly collectionReview = viewChild<ControlPopoverComponent>('collectionReview');
  private readonly keepTopDetails = viewChild<ElementRef<HTMLDetailsElement>>('keepTopDetails');
  private readonly collectionSelect = viewChild<unknown, ElementRef<HTMLButtonElement>>('collectionSelect', { read: ElementRef });
  private readonly toolbarSearch = viewChild<ElementRef<HTMLInputElement>>('toolbarSearch');

  protected async navigateTag(choice: TagNavigation): Promise<void> {
    if (choice.scope === 'library') {
      const query = refineTagQuery('', choice.tag);
      if (query === null) return;
      const owner = this.auth.identity();
      // Make the departing visit explicit before a new visit overwrites the
      // session-query slot. Back to a bare root must not restore the new tag.
      const captured = await this.router.navigate([], { relativeTo: this.route, queryParams: this.store.galleryQueryParams(), replaceUrl: true, onSameUrlNavigation: 'reload' });
      if (!captured || this.auth.identity() !== owner || this.destroyRef.destroyed) return;
      await this.router.navigate(['/'], { queryParams: { tag_groups: query }, info: GALLERY_REVISIT, onSameUrlNavigation: 'reload' });
      return;
    }
    if (this.store.pinnedPaths() !== null || this.store.filters().similar_to) return;
    const query = refineTagQuery(this.store.filters().tag_groups, choice.tag);
    if (query === null) {
      this.snackBar.open(this.i18n.t(I18N.errors.action_failed), '', { duration: 3000 });
      return;
    }
    void this.store.updateFilter('tag_groups', query);
  }

  // Album options for "Add to album" menu
  protected readonly albumOptions = signal<Album[]>([]);
  readonly selectionActions = new GallerySelectionActions({
    isActive: () => !this.parked,
    clearSelection: () => this.clearSelection(),
    albumAdded: album => this.albumOptions.update(list => [album, ...list]),
  });

  // "Keep top N%" cull dial: keep the top N% of the current view, select the rest.
  protected readonly keepPercent = signal(20);
  protected readonly keepApplying = signal(false);
  protected readonly keepPreviewKeep = computed(() => Math.ceil(this.store.photoTotal() * this.keepPercent() / 100));
  protected readonly keepPreviewCut = computed(() => Math.max(0, this.store.photoTotal() - this.keepPreviewKeep()));

  private resizeObserver: ResizeObserver | null = null;
  private readonly collectionHeader = viewChild<ElementRef<HTMLElement>>('collectionHeader');
  private readonly collectionCriteria = viewChild('collectionCriteria', { read: ElementRef<HTMLElement> });
  private criteriaObserver: ResizeObserver | null = null;
  /** The sticky bar row alone: also where the criteria row pins itself below. */
  protected readonly collectionBarHeight = signal(0);
  protected readonly collectionCriteriaHeight = signal(0);
  /** What sticks over the top of the scrolling content, and so the scroll padding: the bar below lg, bar and criteria from lg. */
  protected readonly collectionHeaderHeight = computed(() =>
    this.collectionBarHeight() + (this.lgDesktop.isDesktop() ? this.collectionCriteriaHeight() : 0));
  private readonly scrollDirective = viewChild(InfiniteScrollDirective);
  private readonly filterSidebar = viewChild(GalleryFilterSidebarComponent);
  private readonly filterDrawer = viewChild<MatSidenav>('filterDrawer');
  private readonly selectionBar = viewChild<ElementRef<HTMLElement>>('selectionBar');
  private readonly selectionDisclosures = viewChildren<ElementRef<HTMLDetailsElement>>('selectionDisclosure');
  private readonly noticeHost = viewChild<ElementRef<HTMLElement>>('noticeHost');
  protected readonly selectionToolbarBoundary = computed(() => this.noticeHost()?.nativeElement ?? null);
  private readonly destroyRef = inject(DestroyRef);
  private readonly staleness = inject(StalenessGuardFactory);
  private readonly injector = inject(Injector);
  private readonly document = inject(DOCUMENT);
  private readonly scrollContent = viewChild(MatSidenavContent);
  private readonly sidenavContainer = viewChild(MatSidenavContainer);
  private readonly ownTooltips = viewChildren(MatTooltip);
  private readonly menus = viewChildren(MatMenuTrigger);
  private readonly photoTooltips = viewChildren(PhotoTooltipComponent);
  private readonly photoMenu = viewChild(GalleryPhotoMenuComponent);
  private readonly cards = viewChildren(PhotoCardComponent);

  /** Kept from the scroll events: when the page is destroyed its DOM is already detached and measures 0. */
  private lastScrollTop = 0;
  /** True once the gallery content is scrolled far enough to show the scroll-to-top button. */
  protected readonly showScrollTop = signal(false);
  /** The scroll-to-top FAB applies: scrolled down with no selection card in its corner. */
  protected readonly scrollTopShown = computed(() => this.showScrollTop() && !this.selectionCount());

  // Tooltip state
  protected readonly tooltipPhoto = signal<Photo | null>(null);
  protected readonly tooltipX = signal(0);
  protected readonly tooltipY = signal(0);
  protected readonly tooltipFlipped = signal(false);

  // Selection state lives in the store (survives navigation, visible to services)
  protected readonly selectedPaths = this.store.selectedPaths;
  private readonly selectionDetails = computed(() => {
    const selected = this.selectedPaths();
    const rows: { photo: Photo; kinds: string[] }[] = [];
    if (!selected.size) return { rows, total: 0, stackTiles: 0, outside: 0 };
    const matched = new Set<string>();
    let stackTiles = 0, total = 0;
    for (const photo of this.store.photos()) {
      if (!selected.has(photo.path)) continue;
      matched.add(photo.path);
      if (photo.stack_id && (photo.stack_count ?? 0) > 1) stackTiles++;
      const kinds = [
        ...(photo.sequence_kind && photo.sequence_group_id != null ? [photo.sequence_kind] : []),
        ...(photo.burst_group_id != null ? ['burst'] : []),
        ...(photo.duplicate_group_id != null ? ['duplicate'] : []),
      ];
      if (photo.stack_id || kinds.length) {
        total++;
        if (rows.length < 6) rows.push({ photo, kinds });
      }
    }
    return { rows, total, stackTiles, outside: selected.size - matched.size };
  });
  protected readonly selectionGroupTargets = computed(() => this.selectionDetails());
  protected readonly excludedPaths = this.store.excludedPaths;
  protected readonly selectionCount = this.store.selectionCount;
  protected readonly compareQueueLimit = MAX_COMPARE_QUEUE;
  protected readonly selectionOutsideLoaded = computed(() => {
    if (this.viewScoped()) return 0;
    return this.selectionDetails().outside;
  });
  /** True while the selection means "the whole filtered view", not a path list. */
  protected readonly viewScoped = this.store.viewScopeSelected;
  protected readonly refreshBlocked = computed(() => refreshBlockedReason(this.viewScoped(), this.selectionCount()));
  protected readonly selectedStackTiles = computed(() => this.selectionDetails().stackTiles);
  /** How the bar names its target: explicit photos, the whole view, or the whole view minus exclusions. */
  protected readonly selectionStatus = computed(() => {
    const count = this.selectionCount(), excluded = this.excludedPaths().size;
    const params: Record<string, number> = { count };
    if (!this.viewScoped()) return { key: I18N.gallery.selection.count, params };
    if (!excluded) return { key: I18N.gallery.selection.view_scope_active, params };
    return { key: I18N.gallery.selection.view_scope_except, params: { ...params, excluded } };
  });

  /** True when every loaded photo is already selected. */
  protected readonly allLoadedSelected = computed(() => {
    const photos = this.store.photos();
    if (!photos.length) return false;
    if (this.viewScoped()) {
      const excluded = this.excludedPaths();
      return photos.every(photo => !excluded.has(photo.path));
    }
    const selected = this.selectedPaths();
    return photos.every(photo => selected.has(photo.path));
  });

  /**
   * Whether to offer widening the selection to the whole filtered view.
   *
   * Only when it would actually add something: the loaded photos are all
   * selected, the view holds more than those, and the selection is not already
   * view-scoped. Withheld under a similarity/semantic view, where there is no
   * filter payload that reproduces what is on screen.
   */
  protected readonly offerWholeView = computed(() =>
    !this.viewScoped()
    && this.store.canScopeSelectionToView()
    && this.allLoadedSelected()
    && this.store.photoTotal() > this.store.photos().length,
  );

  /** True when the device has no hover capability (touch device) */
  protected readonly isTouchDevice = computed(() => !this.hoverCapable.isHoverCapable());
  /** Touch-first device: the right-click menu stays off so the native
   *  long-press behaviour is kept. Read once, unlike the looser
   *  `isTouchDevice`, which steers the tooltip and the thumbnail size. */
  protected readonly touchOnly = signal(false);
  protected readonly selectionAffordance = signal(false);
  protected readonly mobileSearchOpen = signal(false);
  private readonly mobileSearchToggle = viewChild<unknown, ElementRef<HTMLButtonElement>>('mobileSearchToggle', { read: ElementRef });
  protected readonly selectingPhotos = computed(() => this.selectionAffordance() || this.selectionCount() > 0);
  /** Grid index of the card the photo menu was opened on, for focus hand-back. */
  private photoMenuIndex = -1;

  /** Thumbnail request size derived from card width (2x for retina, capped at 640). Returns 640 on mobile (full-width cards). */
  readonly thumbSize = computed(() => {
    if (this.isTouchDevice()) return 640;
    return Math.min(this.store.thumbnailWidth() * 2, 640);
  });

  /** Card min-width from store for the responsive grid */
  readonly cardWidth = computed(() => this.store.cardWidth() || 168);

  /** Inline `grid-template-columns` for the plain (non-virtualized) CSS grid:
   * auto-fill by the density slider on desktop, an explicit column count on
   * mobile so a narrow viewport never floors below MOBILE_MIN_COLUMNS (keeps
   * this grid in sync with the virtualized row model and keyboard navigation). */
  readonly galleryColsStyle = computed(() =>
    this.isDesktop()
      ? `repeat(auto-fill, minmax(${this.cardWidth()}px, 1fr))`
      : `repeat(${this.gridColumns()}, minmax(0, 1fr))`,
  );

  /** Skeleton placeholders for the initial load (matches a typical first page). */
  protected readonly skeletonItems = computed(() => Array.from({ length: 24 }, (_, i) => i));
  /** Skeleton placeholders for an appended page (single row). */
  protected readonly appendSkeletonItems = computed(() => {
    const width = this.containerWidth() || 1200;
    const cols = Math.max(1, Math.floor(width / (this.cardWidth() + 8)));
    return Array.from({ length: cols }, (_, i) => i);
  });

  /** Whether the viewport is md+ (768px) — drives the side/over drawer, container padding and hover tooltips */
  private readonly desktop = useDesktopSignal({
    onChange: matches => { if (!matches) this.dropHeldPhoto(); },
  });
  protected readonly isDesktop = this.desktop.isDesktop;

  /**
   * Whether the viewport is wide enough to give up a 320px strip permanently.
   *
   * The details rail is not merely a desktop feature: at the md breakpoint the
   * drawer would take more than a third of the window and leave the grid too
   * narrow to browse, so it wants its own, higher bar.
   */
  private readonly railWide = useDesktopSignal({ breakpointPx: DETAILS_RAIL_MIN_WIDTH_PX });
  private readonly hoverCapable = useHoverCapableSignal();

  /** The filters and the photo details are two panels beside the photos, each with its own side and width,
   *  instead of taking turns in the end drawer. */
  protected readonly sideBySide = computed(() => panelsSideBySide(this.railWide.isDesktop(), this.hoverCapable.isHoverCapable()));

  /** Where the photo details can show now. */
  protected readonly tooltipRoom = computed(() =>
    tooltipRoom({ desktop: this.isDesktop(), wide: this.railWide.isDesktop(), canHover: this.hoverCapable.isHoverCapable() }));

  /** Whether the viewport is lg+ (1024px): the notice stack floats as cards above it and is one bar below it,
   *  and the criteria row only sticks under the header from there up. */
  protected readonly lgDesktop = useDesktopSignal({ breakpointPx: LG_BREAKPOINT_PX });

  /** Effective gallery mode: grid until the container has been measured, then the user's choice at every width */
  readonly effectiveGalleryMode = computed(() =>
    this.store.galleryMode() === 'list' || this.containerWidth() > 0 ? this.store.galleryMode() : 'grid',
  );

  readonly listMode = computed(() => this.effectiveGalleryMode() === 'list');
  protected readonly inAlbumScope = computed(() => inAlbum(this.store.filters()));
  protected readonly showSelectionIndicators = computed(() =>
    this.selectionAffordance() || (this.selectingPhotos() && !this.isDesktop()),
  );
  protected readonly cardTooltipMode = computed(() =>
    this.selectingPhotos() && !this.isDesktop() ? 'off' : this.tooltipMode(),
  );

  /** Whether to hide photo details below the thumbnails */
  readonly effectiveHideDetails = computed(() => this.store.filters().hide_details);

  /** Tooltip mode signal — 'hover' | 'click' | 'off' */
  readonly tooltipMode = computed(() => this.store.filters().tooltip_mode);
  /** Leaving panel mode releases the held photo: the docked rail is going away
   *  (the Side panel switch hands the surface back to hover bubbles), so the dimming
   *  and the framed card cannot outlive the panel they belong to. Only a
   *  'panel' -> other transition releases: activeIndex is the keyboard cursor in every mode. */
  private readonly releaseOnModeLeave = (() => {
    let previous: string | undefined;
    return effect(() => {
      const mode = this.tooltipMode();
      untracked(() => {
        const left = previous === 'panel' && mode !== 'panel';
        previous = mode;
        if (left && this.hasActivePhoto()) this.releasePanel(false);
      });
    });
  })();
  /** Which gesture(s) retarget the docked panel — only meaningful when tooltipMode is 'panel'. */
  readonly panelActivation = computed(() => this.store.filters().panel_activation);
  /** Whether tooltip is fully disabled (off mode) — used for skipping rendering and hover handlers */
  readonly tooltipDisabled = computed(() => this.tooltipMode() === 'off' || (this.selectingPhotos() && !this.isDesktop()));

  /** Docked rail needs real width, not merely "not a phone". */
  readonly panelMode = computed(() => this.tooltipMode() === 'panel' && this.railWide.isDesktop());

  /** An assistant-pinned list is shown: the filter controls are hidden so no edit can drop it. */
  protected readonly pinned = computed(() => this.store.pinnedPaths() !== null);

  /** Whether the user has the filters open and they may show. */
  private readonly filtersOpen = computed(() => this.store.filterDrawerOpen() && !this.pinned());
  private readonly detailsSide = computed(() => this.store.panelSides().details);

  /**
   * Whether the photo details are docked: in their own panel, or in the end drawer.
   *
   * In the drawer the filters win while they are open: they are an explicit, transient
   * action, and the rail is a standing preference to come back to once they are closed.
   *
   * On the left they keep their column, with or without a photo: a panel that opened there on a hover would
   * push every photo sideways, and the click that follows would open the neighbour of the one hovered.
   * Only the details key closes that column.
   */
  readonly detailsRailVisible = computed(() => this.panelMode() && (this.sideBySide()
    ? this.railOpen() || (this.detailsSide() === 'left' && !this.railHeldShut())
    : this.railOpen() && !this.filtersOpen()));

  /** The panels of the row that are open. Empty while the two share the end drawer. */
  private readonly openPanels = computed<Record<GalleryPanel, boolean>>(() => ({
    filters: this.sideBySide() && this.filtersOpen(),
    details: this.sideBySide() && this.detailsRailVisible(),
  }));
  private readonly panelRow = viewChild<ElementRef<HTMLElement>>('panelRow');
  /** Width of the row the panels and the photos share; 0 until it is measured. */
  private readonly panelRoom = signal(0);
  private readonly widestPanels = computed<Record<GalleryPanel, number>>(() =>
    panelLimits(this.panelRoom(), this.openPanels(), this.filtersPanel.size.chosen()));
  private readonly filtersPanel: SidePanel = {
    id: 'filters', label: I18N.gallery.filters, resizeLabel: I18N.gallery.panel_side.resize_filters,
    size: this.panelWidth('filters', 'facet_gallery_filters_width'),
  };
  private readonly detailsPanel: SidePanel = {
    id: 'details', label: I18N.gallery.tooltip_mode.details, resizeLabel: I18N.gallery.panel_side.resize_details,
    size: this.panelWidth('details', 'facet_gallery_details_width'),
  };
  private panelWidth(panel: GalleryPanel, storageKey: string): PanelWidth {
    return new PanelWidth({
      storageKey, defaultWidth: PANEL_DEFAULT_WIDTH_PX, min: PANEL_MIN_WIDTH_PX,
      max: computed(() => this.widestPanels()[panel]), side: computed(() => this.store.panelSides()[panel]),
    });
  }

  private panelsOn(side: PanelSide, order: SidePanel[]): SidePanel[] {
    return order.filter(({ id }) => this.openPanels()[id] && this.store.panelSides()[id] === side);
  }
  /** On one side the filters sit at the edge of the window and the details next to the photos. */
  protected readonly leftPanels = computed(() => this.panelsOn('left', [this.filtersPanel, this.detailsPanel]));
  protected readonly rightPanels = computed(() => this.panelsOn('right', [this.detailsPanel, this.filtersPanel]));

  /** Before the store resets the layout, the thumbnail size and the sides: they all move the photos too. */
  protected resetPanelWidths(): void {
    this.keepAnchorDuring(false);
    this.filtersPanel.size.reset();
    this.detailsPanel.size.reset();
  }

  /** A panel that moves or comes back is a new element, and a browser may forget the scroll position of a hidden
   *  drawer: hand the filters the last position they were seen at. */
  private filterScroll = 0;
  private keepPanelState(): void {
    for (const { id, size } of [this.filtersPanel, this.detailsPanel]) if (!this.openPanels()[id]) size.cancel();
    const row = this.panelRow()?.nativeElement;
    if (!row) return;
    const scroller = (panel: GalleryPanel) => row.querySelector(panel === 'filters' ? '[data-scroll]' : '[data-details-scroll]');
    const filters = scroller('filters');
    // In the closed drawer they have no height and read 0, wherever they were scrolled to.
    if (filters?.clientHeight) this.filterScroll = filters.scrollTop;
    const detailsScroll = scroller('details')?.scrollTop ?? 0;
    const focused = this.document.activeElement;
    const inDrawer = !!focused?.closest('mat-sidenav') && !focused.closest('[data-details-rail]');
    const focusLost = focused?.closest('[data-side-panel="filters"]') ? !this.openPanels().filters : inDrawer && !this.filtersOpen();
    const focusMoves = inDrawer && this.openPanels().filters;
    const restore = (element: Element | null, top: number) => { if (element) element.scrollTop = top; };
    afterNextRender(() => {
      const shown = scroller('filters');
      if (!shown?.scrollTop) restore(shown, this.filterScroll);
      restore(scroller('details'), detailsScroll);
      if (focusLost) this.focusFiltersToggle();
      if (focusMoves) row.querySelector<HTMLElement>('[data-side-panel="filters"]')?.focus({ preventScroll: true });
    }, { injector: this.injector });
  }

  private focusFiltersToggle(): void {
    this.panelRow()?.nativeElement.querySelector<HTMLElement>('[data-filters-toggle]')?.focus({ preventScroll: true });
  }

  /**
   * Whether the rail has been opened (on the left it does not need to be, see `detailsRailVisible`).
   * The strip takes room from the grid, so it stays
   * closed until a photo first enters it (a hover or a click in panel mode) and then
   * stays until the user dismisses it or the view it belongs to is reset. The latch,
   * not the held photo, drives the drawer: a hover that crosses the gap between two
   * cards, or leaves the grid, never opens or closes anything. Nor does a reload of the
   * results (a re-sort, a filter, the next page): when it drops the held photo the rail
   * shows its empty state, because closing would widen the grid under a still pointer
   * and the card landing under it would reopen the rail on a photo nobody chose.
   */
  private readonly railOpen = signal(false);

  /** The details key closed the rail: no photo opens it again until that key does, or Display gives the details
   *  another side or place. */
  private readonly railHeldShut = signal(false);

  /** A photo enters the rail: hovered, clicked, or under the keyboard cursor. */
  private openRail(): void {
    if (this.panelMode() && !this.railHeldShut()) this.railOpen.set(true);
  }

  /** The details key: closes the rail, or docks the details and opens it. The held photo and the selection stay. */
  private toggleDetailsRail(): void {
    if (this.detailsRailVisible()) {
      const focusInside = this.focusInDetails();
      this.railHeldShut.set(true);
      this.railOpen.set(false);
      if (focusInside) this.focusAfterRail(this.railPhotoIndex());
      return;
    }
    const open = () => {
      this.railHeldShut.set(false);
      this.railOpen.set(true);
      // The filters win the shared drawer while they are open.
      if (!this.detailsRailVisible()) this.store.setFilterDrawerOpen(false);
    };
    if (this.tooltipMode() === 'panel') {
      open();
      return;
    }
    void this.store.updateFilter('tooltip_mode', 'panel');
    // Changing the place drops the held photo and the rail with it: open once that has run.
    afterNextRender(open, { injector: this.injector });
  }

  /** Whether the focus is in the details or on their handle, and goes with them when a key closes them. */
  private focusInDetails(): boolean {
    return !!this.document.activeElement?.closest('[data-details-rail], [data-side-panel="details"]');
  }

  private cycleTooltipPlace(): void {
    const place = nextTooltipPlace(this.tooltipMode(), this.tooltipRoom());
    if (this.focusInDetails()) {
      const index = this.railPhotoIndex();
      // Leaving the panel drops the held photo: focus its card once that has run.
      afterNextRender(() => this.focusAfterRail(index), { injector: this.injector });
    }
    void this.store.updateFilter('tooltip_mode', place);
    // A message would take the place of an Undo still on offer.
    if (!this.undoService.isShowing()) this.snackBar.open(`${this.i18n.t(I18N.gallery.tooltip_mode.details)}: ${this.i18n.t(TOOLTIP_PLACE_LABELS[place])}`, '', { duration: 2000 });
  }

  /** A view or collection reset drops the hovered photo; the rail closes with it unless the keyboard cursor still holds one. */
  private dropHeldPhoto(): void {
    this.tooltipPhoto.set(null);
    if (!this.hasActivePhoto()) this.railOpen.set(false);
  }

  /** Set kinds whose sets are currently collapsed behind one frame.
   *
   *  A tile only earns its set badge while the matching toggle is hiding the
   *  rest of the set. With the toggle off every frame is on screen in its own
   *  right, and badging all of them would say nothing.
   */
  readonly collapsedSetKinds = computed(() => {
    const f = this.store.filters();
    const kinds: string[] = [];
    if (f.hide_bursts) kinds.push('burst');
    if (f.hide_duplicates) kinds.push('duplicate');
    if (f.hide_brackets) kinds.push('bracket');
    if (f.hide_panoramas) kinds.push('panorama', 'hdr_panorama');
    return kinds;
  });

  /** Whether a burst's non-lead frames are on screen.
   *
   *  Drives the "best" badge, and is the mirror of the rule above: with
   *  `hide_bursts` on -- the default -- every burst photo in the grid is
   *  already its group's lead, so badging each of them would say nothing. */
  readonly burstFramesVisible = computed(() => !this.store.filters().hide_bursts);

  /** Percent of clipped pixels a channel must exceed to earn a histogram marker. */
  readonly clippingIndicatorPercent = computed(
    () => this.store.config()?.clipping?.indicator_percent ?? 1);

  /** House default for the tooltip's OWN histogram channel mode -- independent
   *  of the detail panel's `viewer.clipping.histogram_mode`. A stale/unrecognised
   *  config value degrades to 'luma' rather than the widget rendering nothing. */
  readonly tooltipHistogramDefaultMode = computed<HistogramMode>(() => {
    const configured = this.store.config()?.clipping?.tooltip_histogram_mode;
    return isHistogramMode(configured) ? configured : 'luma';
  });

  /** The mobile filter drawer overlays the content (and anything outside the sidenav container). */
  protected readonly overDrawerOpen = computed(() => !this.isDesktop() && this.store.filterDrawerOpen());

  /** How far the notices must rise to clear the floating selection card: non-zero only while the
   *  card exists AND overlaps the notice stack horizontally (see `noticeLiftPx`). */
  private readonly selectionBarOverlap = signal(0);

  /** Card height plus its bottom margin (distance from the host bottom to the card top); sizes the
   *  grid's end spacer. Floored so a single-row card still leaves the last row clear. */
  protected readonly selectionBarReservePx = signal(112);

  /** Shared bottom margin of the card and the notices: 16px md+, 8px below. */
  private readonly floatMarginPx = computed(() => this.isDesktop() ? 16 : 8);

  /** Bottom offset of the floating notices: the shared margin, plus the card's reach when they overlap it. */
  protected readonly noticeBottomPx = computed(() => this.floatMarginPx() + this.selectionBarOverlap());

  /** Track the selection card's geometry for as long as the card exists. */
  private readonly trackSelectionBar = effect(onCleanup => {
    const bar = this.selectionBar()?.nativeElement;
    const host = this.noticeHost()?.nativeElement;
    const content = this.scrollContent()?.getElementRef().nativeElement;
    // Re-measure when the drawer opens/closes (changes the card's right cap and wrap).
    this.noticeRightPx();
    // The notice stack renders after this effect runs; re-measure once it is in the DOM.
    const noticesShown = this.noticesShown();
    if (!bar || !host || typeof ResizeObserver === 'undefined') {
      this.selectionBarOverlap.set(0);
      return;
    }
    const measure = () => {
      const hostRect = host.getBoundingClientRect();
      const barRect = bar.getBoundingClientRect();
      const notices = host.querySelector('[data-gallery-notices]')?.getBoundingClientRect() ?? null;
      this.selectionBarReservePx.set(Math.max(112, Math.ceil(barRect.height + this.floatMarginPx())));
      this.selectionBarOverlap.set(noticeLiftPx({
        hostBottom: hostRect.bottom,
        barTop: barRect.top,
        barBottom: barRect.bottom,
        noticeTop: notices ? hostRect.bottom - this.floatMarginPx() - notices.height : null,
        noticeBottom: notices ? hostRect.bottom - this.floatMarginPx() : null,
        barLeft: barRect.left - hostRect.left,
        barRight: barRect.right - hostRect.left,
        noticeLeft: notices ? notices.left - hostRect.left : null,
        noticeRight: notices ? notices.right - hostRect.left : null,
      }));
    };
    measure();
    if (noticesShown) afterNextRender(measure, { injector: this.injector });
    bar.addEventListener(TOOLBAR_POSITION_EVENT, measure);
    const observer = new ResizeObserver(measure);
    observer.observe(bar);
    observer.observe(host);
    if (content) observer.observe(content);
    onCleanup(() => {
      observer.disconnect();
      bar.removeEventListener(TOOLBAR_POSITION_EVENT, measure);
      this.selectionBarOverlap.set(0);
    });
  });

  /** Keeps the stack's left edge at least one margin from the host's left edge when the right inset is large. */
  protected readonly noticeMaxWidth = computed(() => `calc(100% - ${this.noticeRightPx() + this.floatMarginPx()}px)`);

  /** Gap between the gallery content's right edge (end drawer and scrollbar excluded) and the host's. */
  private readonly noticeInsetPx = signal(0);

  /** Right offset of the floating notices: a margin (16px md+, 8px below) plus the drawer/scrollbar gap. */
  protected readonly noticeRightPx = computed(() => {
    // ResizeObserver can retain the previous side-drawer inset after a viewport
    // or presentation change. An over drawer never reserves photo-canvas width.
    const reservesSpace = this.isDesktop() && (this.store.filterDrawerOpen() || this.detailsRailVisible());
    return (reservesSpace ? this.noticeInsetPx() : 0) + this.floatMarginPx();
  });

  /** Re-measure the drawer/scrollbar gap whenever the host or the content box resizes. */
  private readonly trackNoticeInset = effect(onCleanup => {
    const host = this.noticeHost()?.nativeElement;
    const content = this.scrollContent()?.getElementRef().nativeElement;
    if (!host || !content || typeof ResizeObserver === 'undefined') {
      this.noticeInsetPx.set(0);
      return;
    }
    const measure = () => this.noticeInsetPx.set(Math.max(0, Math.ceil(
      host.getBoundingClientRect().right - (content.getBoundingClientRect().left + content.clientWidth))));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(host);
    observer.observe(content);
    onCleanup(() => {
      observer.disconnect();
      this.noticeInsetPx.set(0);
    });
  });

  /** Why photos are hidden, in words: "287 burst repeat(s), 23 blink(s)...". The summary counts
   *  every kind in scope, so a kind whose toggle is off is left out: an opened burst would
   *  otherwise list its own repeats as hidden while all of them are on screen. */
  protected readonly hiddenReasons = computed(() => {
    this.i18n.translations();
    const h = this.store.hiddenSummary();
    const f = this.store.filters();
    const reasons: [boolean, number, string][] = [
      [f.hide_bursts, h.bursts, I18N.gallery.hidden_banner.reason_bursts],
      [f.hide_blinks, h.blinks, I18N.gallery.hidden_banner.reason_blinks],
      [f.hide_duplicates, h.duplicates, I18N.gallery.hidden_banner.reason_duplicates],
      [f.hide_brackets, h.brackets, I18N.gallery.hidden_banner.reason_brackets],
      [f.hide_panoramas, h.panoramas, I18N.gallery.hidden_banner.reason_panoramas],
      [f.hide_rejected, h.rejected ?? 0, I18N.gallery.hidden_banner.reason_rejected],
    ];
    return reasons.filter(([on, n]) => on && n > 0).map(([, n, key]) => this.i18n.t(key, { n })).join(', ');
  });

  /** The set-scope bar's "showing X of Y": the summary's total plus the rejected frames, which
   *  count only while `hide_rejected` is on (the summary reports them apart from its total). */
  protected readonly setBarCounts = computed(() => {
    const hidden = this.store.hiddenSummary().total + (this.store.filters().hide_rejected ? (this.store.hiddenSummary().rejected ?? 0) : 0);
    return { hidden, shown: this.store.photoTotal(), total: this.store.photoTotal() + hidden };
  });

  /** Show the hidden-photos banner when filters are hiding rows and at least one is on. */
  readonly showHiddenBanner = computed(() => {
    const f = this.store.filters();
    return this.store.hiddenSummary().total > 0
      && (f.hide_blinks || f.hide_bursts || f.hide_duplicates || f.hide_brackets || f.hide_panoramas);
  });

  /** Offer the restore only while all five are still off, so it never fights a manual change.
   *  The stash itself (and showAllHidden()/restoreHidden()) lives on GalleryStore — the
   *  timeline's reachability banner offers the same affordance and needs the same state.
   *  Suppressed under an "only X" filter too: that view shows a subset by design, so the
   *  banner's "showing all photos" sentence would be false while one is up. The stash
   *  survives, so turning the only-filter off brings the offer back. */
  readonly canRestoreHidden = computed(() => {
    const stash = this.store.hiddenFiltersStash();
    if (!stash) return false;
    const f = this.store.filters();
    return !f.hide_blinks && !f.hide_bursts && !f.hide_duplicates && !f.hide_brackets
      && !f.hide_panoramas
      && !f.blinks_only && !f.duplicates_only && !f.show_rejected;
  });

  /** Notices closed in this tab, with the signatures each had when closed. */
  private readonly noticeDismissals = signal<NoticeDismissals>(readNoticeDismissals());

  /** What makes each notice "the same one": its scope (never its sort) or its count, never the live review counts. */
  private readonly noticeSignatures = computed<Record<NoticeKind, string>>(() => ({
    review_progress: this.store.reviewProgressKey(),
    review_bookmark: JSON.stringify(this.store.reviewBookmark()?.filters ?? null),
    hidden: JSON.stringify([this.store.reviewProgressKey(), this.store.hiddenSummary().total]),
    restore_hidden: JSON.stringify(this.store.hiddenFiltersStash()),
    render_migration: String(this.renderMigrationPending()),
  }));

  private noticeClosed(kind: NoticeKind): boolean {
    return this.noticeDismissals()[kind]?.includes(this.noticeSignatures()[kind]) ?? false;
  }

  /** Close one notice for this tab, for as long as it stays the same notice. Nothing else changes. */
  protected dismissNotice(kind: NoticeKind): void {
    this.dismissNotices([kind]);
  }

  protected dismissAllNotices(): void {
    this.dismissNotices(this.shownNoticeKinds());
  }

  private dismissNotices(kinds: readonly NoticeKind[]): void {
    const host = this.noticeHost()?.nativeElement;
    const hadFocus = !!host?.contains(document.activeElement);
    const owner = this.auth.identity();
    let next = this.noticeDismissals();
    for (const kind of kinds) next = withDismissal(next, kind, this.noticeSignatures()[kind]);
    this.noticeDismissals.set(next);
    saveNoticeDismissals(next);
    if (hadFocus) afterNextRender(() => {
      if (this.destroyRef.destroyed || this.parked || owner !== this.auth.identity()) return;
      // Leaving cards remain in the DOM during their animation; never focus one.
      const visible = new Set(this.shownNoticeKinds());
      const close = Array.from(host?.querySelectorAll<HTMLElement>('[data-notice-close]') ?? [])
        .find(button => visible.has(button.closest<HTMLElement>('[data-notice-kind]')?.dataset['noticeKind'] as NoticeKind));
      const target = close ?? this.scrollContent()?.getElementRef().nativeElement;
      if (!target) return;
      if (!target.hasAttribute('tabindex') && !target.matches('button')) target.setAttribute('tabindex', '-1');
      target.focus({ preventScroll: true });
    }, { injector: this.injector });
  }

  /** The review-progress card: on in the user menu, counts loaded, and not closed in this tab. */
  /** An empty scope has nothing to review, so it gets no "0 of 0" card. */
  protected readonly reviewProgressShown = computed(() =>
    this.store.reviewProgressVisible() && !!this.store.reviewProgress()?.total && !this.noticeClosed('review_progress'));
  /** The Review popover's checkbox: on while the banner is wanted and not closed for this scope in this tab. */
  protected readonly reviewProgressToggleOn = computed(() =>
    this.store.reviewProgressVisible() && !this.noticeClosed('review_progress'));

  protected onReviewProgressToggle(on: boolean): void {
    if (on) this.showReviewProgress();
    else this.store.setReviewProgressVisible(false);
  }

  /** Bring the banner back: the × only closed it for this scope in this tab, so that memory goes too. */
  protected showReviewProgress(): void {
    const signature = this.noticeSignatures()['review_progress'];
    const next = { ...this.noticeDismissals() };
    const kept = next['review_progress']?.filter(entry => entry !== signature);
    if (kept?.length) next['review_progress'] = kept;
    else delete next['review_progress'];
    this.noticeDismissals.set(next);
    saveNoticeDismissals(next);
    this.store.setReviewProgressVisible(true);
  }
  protected readonly reviewBookmarkShown = computed(() => !!this.store.reviewBookmark() && !this.noticeClosed('review_bookmark'));
  protected readonly hiddenNoticeShown = computed(() => this.showHiddenBanner() && !this.noticeClosed('hidden'));
  protected readonly restoreNoticeShown = computed(() => this.canRestoreHidden() && !this.noticeClosed('restore_hidden'));

  /** The cards that are up right now, in stack order: the one list the stack's presence,
   *  the collapsed pill's count and the collapse lifecycle all derive from. */
  private readonly shownNoticeKinds = computed<NoticeKind[]>(() => ([
    ['review_progress', this.reviewProgressShown()], ['review_bookmark', this.reviewBookmarkShown()],
    ['hidden', this.hiddenNoticeShown()], ['restore_hidden', this.restoreNoticeShown()],
    ['render_migration', this.showRenderMigrationBanner()],
  ] as [NoticeKind, boolean][]).filter(([, shown]) => shown).map(([kind]) => kind));

  /** Whether the floating notice stack has at least one card to show. */
  protected readonly noticesShown = computed(() => this.shownNoticeKinds().length > 0);

  /** The stack steps aside while the mobile 'over' drawer is open (see the template comment). */
  protected readonly noticeStackVisible = computed(() => !this.overDrawerOpen() && this.noticesShown());

  /** How many cards are up right now — the collapsed pill's count. */
  protected readonly shownNoticeCount = computed(() => this.shownNoticeKinds().length);

  /** Auto-collapse: after a few seconds the stack folds into a count pill so it
   *  stops covering the grid. Hovering the stack, a new or dismissed card, or a
   *  click on the pill expand it again and restart the countdown. Session-only:
   *  nothing is persisted, and parking the gallery pauses the countdown. */
  private static readonly NOTICE_COLLAPSE_MS = 6000;
  private noticeCollapseTimer: ReturnType<typeof setTimeout> | null = null;
  private noticePointerInside = false;
  private noticeSignatureSeen = '';
  private noticeDrawerSeen = false;
  protected readonly noticesCollapsed = signal(false);

  /** Which cards are up right now. Any change in this set is fresh activity:
   *  it re-expands the stack and grants a new full window. */
  private readonly noticesSignature = computed(() => this.shownNoticeKinds().join(','));

  private disarmNoticeCollapse(): void {
    if (this.noticeCollapseTimer !== null) {
      clearTimeout(this.noticeCollapseTimer);
      this.noticeCollapseTimer = null;
    }
  }

  /** Restart the collapse countdown, unless the pointer rests on the stack or the
   *  stack is not on screen (no cards, or the mobile drawer); keyboard focus on a
   *  card is checked when it fires. The app is zoneless, but the test build loads
   *  zone.js: the timer runs outside it so a pending 6 s timeout never holds
   *  whenStable, and the fold therefore runs its own change detection. */
  protected armNoticeCollapse(): void {
    this.disarmNoticeCollapse();
    // Below lg the bar never folds on its own: only a tap (or the stack emptying) changes it.
    if (this.noticePointerInside || !this.noticeStackVisible() || !this.lgDesktop.isDesktop()) return;
    this.noticeCollapseTimer = this.ngZone.runOutsideAngular(() => setTimeout(() => {
      this.noticeCollapseTimer = null;
      // Keyboard focus on a card holds the stack open; leaving it re-arms (noticeFocusLeft).
      if (this.noticeKeyboardFocused()) return;
      this.noticesCollapsed.set(true);
      this.changeDetector.detectChanges();
    }, GalleryComponent.NOTICE_COLLAPSE_MS));
  }

  protected noticePointerChange(inside: boolean): void {
    this.noticePointerInside = inside;
    this.armNoticeCollapse();
  }

  /** Whether a keyboard user is on a control in the stack. Read live rather than
   *  tracked from focusin/focusout: a focused card that leaves the DOM fires no
   *  focusout, and a flag would then hold the stack open for good. */
  private noticeKeyboardFocused(): boolean {
    const active = document.activeElement;
    return !!active && !!this.noticeHost()?.nativeElement.querySelector('[data-gallery-notices]')?.contains(active)
      && active.matches(':focus-visible');
  }

  /** Focus left a control of the stack: grant a fresh window once it has settled. */
  protected noticeFocusLeft(event: FocusEvent): void {
    if ((event.currentTarget as HTMLElement).contains(event.relatedTarget as Node | null)) return;
    this.armNoticeCollapse();
  }

  /** The pill replaces itself with the cards. When it held focus, hand focus to
   *  the first card's ×, as a dismissal does, so it never falls back to the page. */
  protected expandNotices(event: Event): void {
    const hadFocus = document.activeElement === event.currentTarget;
    this.noticesCollapsed.set(false);
    this.armNoticeCollapse();
    if (hadFocus) afterNextRender(() => {
      this.noticeHost()?.nativeElement.querySelector<HTMLElement>('[data-notice-close]')?.focus({ preventScroll: true });
    }, { injector: this.injector });
  }

  /** The bar's collapse: the pill's counterpart, tapped rather than timed. Focus follows to the pill. */
  protected collapseNotices(event: Event): void {
    const hadFocus = document.activeElement === event.currentTarget;
    this.disarmNoticeCollapse();
    this.noticesCollapsed.set(true);
    if (hadFocus) afterNextRender(() => {
      this.noticeHost()?.nativeElement.querySelector<HTMLElement>('[data-gallery-notices-pill]')?.focus({ preventScroll: true });
    }, { injector: this.injector });
  }

  private noticeLayoutWide: boolean | undefined;
  /** Fold/unfold the stack as its card set changes: the first cards arm the
   *  countdown, a new or dismissed card re-expands with a fresh window, an
   *  emptied stack resets so the next arrival starts expanded. The mobile
   *  'over' drawer hides the stack entirely, so the countdown waits and starts
   *  afresh when it closes. A stack that leaves the DOM fires no pointerleave,
   *  so it also clears the pointer hold. */
  private readonly noticeCollapseLifecycle = effect(() => {
    const signature = this.noticesSignature();
    const drawerOpen = this.overDrawerOpen();
    const wide = this.lgDesktop.isDesktop();
    const becameNarrow = !wide && this.noticeLayoutWide !== false;
    const becameWide = wide && this.noticeLayoutWide === false;
    this.noticeLayoutWide = wide;
    untracked(() => {
      const previous = this.noticeSignatureSeen;
      const drawerWasOpen = this.noticeDrawerSeen;
      this.noticeDrawerSeen = drawerOpen;
      if (!signature || drawerOpen) {
        this.noticePointerInside = false;
        this.disarmNoticeCollapse();
        // Behind the drawer the set is not "seen": a card that joined meanwhile
        // still re-expands the stack once the drawer closes.
        if (!signature) {
          this.noticeSignatureSeen = '';
          this.noticesCollapsed.set(false);
        }
        return;
      }
      this.noticeSignatureSeen = signature;
      if (wide) {
        if (signature !== previous) {
          this.noticesCollapsed.set(false);
          this.armNoticeCollapse();
        } else if ((drawerWasOpen || becameWide) && !this.noticesCollapsed()) {
          this.armNoticeCollapse();
        }
      } else if (!previous || becameNarrow) {
        // Below lg the bar starts collapsed and then stays as the user left it, through any
        // change of the card set, until the stack empties.
        this.noticesCollapsed.set(true);
        this.disarmNoticeCollapse();
      }
    });
  });

  /** The active set-scope kind (from photo-detail's "open this set"), or null. */
  readonly setScopeKind = computed(() => {
    const f = this.store.filters();
    if (f.sequence_kind && f.sequence_group_id) return f.sequence_kind;
    if (f.burst_group_id) return 'burst';
    if (f.duplicate_group_id) return 'duplicate';
    return null;
  });

  /** The command that migrates the whole library in one go. */
  protected readonly REFRESH_THUMBNAILS_COMMAND = 'python facet.py --refresh-thumbnails';
  /** Shell shared by the cards of the floating notice stack. */
  protected readonly NOTICE_CARD_CLASS = 'pointer-events-auto px-3 py-2 rounded-md bg-[var(--mat-sys-surface-container-high)] border border-[var(--mat-sys-outline-variant)] shadow-lg flex items-center gap-3 text-sm';

  /** RAW rows still on the pre-fix rendering, as of the last config load. */
  readonly renderMigrationPending = computed(
    () => this.store.config()?.render_migration?.pending ?? 0,
  );

  readonly showRenderMigrationBanner = computed(
    () => this.renderMigrationPending() > 0 && !this.noticeClosed('render_migration'),
  );

  clearSetScope(): void {
    const kind = this.setScopeKind();
    if (!kind) return;
    const own = SET_KIND_TOGGLE[kind] ?? 'hide_panoramas';
    const updates: Partial<GalleryFilters> = {
      sequence_group_id: '', sequence_kind: '', burst_group_id: '', duplicate_group_id: '',
    };
    const stored = loadDisplayOptionsFromStorage();
    const defaults = this.store.config()?.defaults;
    // Opening the set and its Show all lifted options for the set alone: leaving puts them back,
    // each only while still at its lifted value, so a toggle the user turned back on in the
    // meantime is never overwritten (the rule canRestoreHidden applies). Nothing of it is saved.
    Object.assign(updates, { [own]: stored[own] ?? (defaults?.[own] ?? true) }, this.endSetShowAll());
    void this.store.updateFilters(updates, { persist: false });
  }

  private readonly rootFontSize = signal(16);
  private readonly listContentWidth = computed(() => Math.max(0, this.containerWidth() - this.rootFontSize() * (this.isDesktop() ? 2 : 1)));
  protected readonly listRowHeight = computed(() => metadataRowHeight(this.listContentWidth(), this.rootFontSize()));

  /** Ends a set-bar Show all and returns the updates that undo it. */
  private endSetShowAll(): Partial<GalleryFilters> {
    const setShowAll = this.setShowAll;
    this.setShowAll = null;
    if (setShowAll && this.store.hiddenFiltersStash() === setShowAll.stash) this.store.hiddenFiltersStash.set(null);
    return this.store.takeTransientRestore();
  }

  /** The stash a set-bar Show all left in the store, to drop it together with the lift. */
  private setShowAll: { stash: HiddenFilterFlags | null } | null = null;

  /** Leaving the set by any other route (back, a sidebar change) ends its Show all too. */
  private readonly endSetShowAllOnLeave = effect(() => {
    if (this.setScopeKind()) return;
    untracked(() => {
      const restore = this.endSetShowAll();
      if (Object.keys(restore).length > 0) void this.store.updateFilters(restore, { persist: false });
    });
  });

  /** Show every frame of the open set, blinks and rejected frames included, until the set is
   *  cleared. Nothing is saved to the display preferences: a reload must not keep the lift. */
  showWholeSet(): void {
    this.store.showAllHidden({ persist: false, includeRejected: true });
    this.setShowAll = { stash: this.store.hiddenFiltersStash() };
  }

  /** Container width for mosaic layout (updated via ResizeObserver) */
  protected readonly containerWidth = signal(0);
  protected readonly compactCollectionControls = computed(() => this.containerWidth() - (this.isDesktop() ? 32 : 16) < 960);
  protected readonly mediumCollectionControls = computed(() => {
    const available = this.containerWidth() - (this.isDesktop() ? 32 : 16);
    return available >= 480 && available < 640;
  });

  // --- Virtual scrolling (row windowing with top/bottom spacers) ---

  /** Gap between cards/rows in pixels (matches gap-[8px] / mb-[8px], including enlarged root fonts). */
  private static readonly ROW_GAP = 8;
  /** Pixels rendered beyond the viewport in both directions. */
  private static readonly OVERSCAN = 1200;

  /** Scroll offset relative to the rows container, and viewport height. */
  protected readonly relScrollTop = signal(0);
  protected readonly viewportH = signal(0);

  /**
   * Windowing active: user flag on, AND heights are deterministic - mosaic
   * always is; grid only with details hidden (the default). Grid with
   * details shown falls back to full rendering.
   */
  readonly virtualOn = computed(() =>
    this.store.virtualScroll()
    && this.containerWidth() > 0
    && (this.effectiveGalleryMode() !== 'grid' || this.effectiveHideDetails()),
  );

  /** Cards in the row branch hide their details except in grid mode with details switched on. */
  protected readonly rowCardHideDetails = computed(
    () => this.effectiveGalleryMode() === 'mosaic' || this.effectiveHideDetails(),
  );

  /**
   * The natural tile fit as the grid renders it: grid mode with details hidden
   * only. Mosaic justifies every row to one height by construction, and cards
   * with details keep their equal-height rows, so both ignore the preference
   * (its menu entry is disabled in either case).
   */
  protected readonly naturalGridFit = computed(
    () => this.effectiveGalleryMode() === 'grid' && this.effectiveHideDetails()
      && this.store.filters().tile_fit === 'natural',
  );

  /** Unified row model for the active mode. */
  readonly rowsModel = computed<GalleryRow[]>(() => {
    const photos = this.store.photos();
    // Rows live inside the p-2 md:p-4 container - subtract its padding
    const width = this.listMode() ? this.listContentWidth() : this.containerWidth() - (this.isDesktop() ? 32 : 16);
    if (!photos.length || width <= 0) return [];
    const gap = GalleryComponent.ROW_GAP;
    if (this.listMode()) return buildListRows(photos, width, this.listRowHeight(), gap);
    const build = this.effectiveGalleryMode() === 'mosaic'
      ? (ps: Photo[]) => buildMosaicRows(ps, width, this.cardWidth(), gap)
      : (ps: Photo[]) => buildGridRows(ps, width, this.cardWidth(), gap, this.effectiveHideDetails(), this.isDesktop(), this.store.filters().tile_fit);
    return build(photos);
  });

  readonly totalRowsHeight = computed(() => totalRowsHeight(this.rowsModel()));

  private readonly visibleRange = computed(() => {
    const rows = this.rowsModel();
    if (!this.virtualOn()) return { first: 0, last: rows.length - 1 };
    return windowRange(rows, this.relScrollTop(), this.viewportH() || 900, GalleryComponent.OVERSCAN);
  });

  readonly visibleRows = computed(() => {
    const { first, last } = this.visibleRange();
    return last < first ? [] : this.rowsModel().slice(first, last + 1);
  });

  readonly topSpacer = computed(() => {
    const { first, last } = this.visibleRange();
    const rows = this.rowsModel();
    return last < first || !rows.length ? 0 : rows[first].offset;
  });

  readonly bottomSpacer = computed(() => {
    const { last } = this.visibleRange();
    const rows = this.rowsModel();
    if (!rows.length || last < 0 || last >= rows.length) return 0;
    const bottomEdge = rows[last].offset + rows[last].height;
    return Math.max(0, this.totalRowsHeight() - bottomEdge);
  });

  /** Update the window position from the live DOM geometry (rAF-throttled). */
  private updateWindowPosition(): void {
    const viewport = this.scrollContent()?.getElementRef().nativeElement as HTMLElement | undefined;
    const rowsHost = document.getElementById('gallery-rows-host');
    if (!viewport) return;
    this.viewportH.set(viewport.clientHeight);
    if (rowsHost) {
      const rel = viewport.getBoundingClientRect().top - rowsHost.getBoundingClientRect().top;
      this.relScrollTop.set(Math.max(0, rel));
    }
  }

  /** Mosaic row layout: justified rows of photos preserving aspect ratios */
  readonly mosaicRows = computed(() => {
    const photos = this.store.photos();
    // Rows live inside the p-2 md:p-4 container - subtract its padding
    const width = this.containerWidth() - (this.isDesktop() ? 32 : 16);
    if (!photos.length || width <= 0) return [];
    return buildMosaicRows(photos, width, this.store.cardWidth() || 168, GalleryComponent.ROW_GAP);
  });

  constructor() {
    let previousMode: string | null = null;
    effect(() => {
      const mode = this.effectiveGalleryMode();
      if (previousMode !== null && previousMode !== mode) untracked(() => this.preserveLayoutAnchor());
      previousMode = mode;
    });
    // Before the first paint: the panels must not start out in the drawer and move.
    this.railWide.setup();
    this.hoverCapable.setup();
    effect(() => {
      this.sideBySide();
      this.filtersOpen();
      this.leftPanels();
      this.rightPanels();
      untracked(() => this.keepPanelState());
    });
    let shown: Record<GalleryPanel, boolean> | null = null;
    effect(() => {
      const sizes = [this.filtersPanel.size, this.detailsPanel.size];
      const moving = [this.drawerSliding(), ...sizes.map(size => size.dragging())].includes(true);
      for (const size of sizes) size.chosen();
      this.leftPanels();
      this.rightPanels();
      const before = shown;
      shown = this.openPanels();
      const detailsOpened = shown.details && !before?.details;
      if (before) untracked(() => this.keepAnchorDuring(moving, detailsOpened ? this.panelPhoto()?.path : undefined));
    });
    afterNextRender(() => {
      this.touchOnly.set(window.matchMedia('(hover: none) and (pointer: coarse)').matches);
      this.desktop.setup();
      this.lgDesktop.setup();
      this.setupResizeObserver();
      this.setupScrollTracking();
    });

    // Capture before the outlet detaches the DOM and loses scroll and focus.
    this.router.events.pipe(filter(e => e instanceof NavigationStart), takeUntilDestroyed()).subscribe(event => {
      // A filter change only rewrites the query string: keep the popover that made it open.
      if (event.url.split(/[?#]/)[0] !== this.router.url.split(/[?#]/)[0]) this.closeCollectionPopovers();
      this.closeSelectionDisclosures();
      if (!this.router.currentNavigation?.()?.extras?.state?.[REVIEW_RESUME_NAVIGATION]) this.resumeNavigation++;
      if (this.parked) return;
      this.returnTo = this.captureReturnTarget();
      // On popstate the browser already points at the destination entry.
      if (event.navigationTrigger !== 'popstate') this.saveHistoryPosition(this.returnTo);
    });
    if (this.historyPosition) {
      const interrupt = () => { this.positionInterrupted = true; };
      this.watchRestorationInput(interrupt);
    }
    this.outlet?.detachEvents.pipe(takeUntilDestroyed()).subscribe(component => {
      if (component !== this) return;
      this.parked = true;
      this.store.parkListingReads();
      this.disarmNoticeCollapse();
      // Pending filter edits would otherwise replace the photo URL.
      this.filterSidebar()?.cancelPendingSearch();
      this.cancelToolbarSearch();
      if (this.store.slideshowActive()) {
        this.store.slideshowActive.set(false);
        // Detached views need an explicit render to release slideshow timers and listeners.
        this.changeDetector.detectChanges();
      }
      // A tooltip left showing would sit over the photo page and swallow its first Escape.
      closeOverlayDirectives(this.ownTooltips(), this.menus());
      // Context-menu triggers are separate from MatMenuTrigger; all cards share this panel.
      this.photoMenu()?.menu().closed.emit();
      for (const card of this.cards()) card.closeOverlays();
      for (const tooltip of this.photoTooltips()) tooltip.closeOverlays();
      this.filterSidebar()?.closeOverlays();
      this.setGalleryChrome(false);
    });
    inject(AssistantChangesService).batch$.pipe(filter(batch => batch.paths === null), takeUntilDestroyed())
      .subscribe(() => void this.leaveDeletedAlbum());
    this.outlet?.attachEvents.pipe(takeUntilDestroyed()).subscribe(component => {
      if (component !== this) return;
      this.parked = false;
      if (this.albumCheckDue) void this.leaveDeletedAlbum();
      this.resumeInitialization?.();
      if (!this.awaitingInitialScope) void this.store.resumeListingReads();
      // Returning from a photo restarts the notice countdown: the reviewer is
      // looking again, so the stack earns a fresh window before folding.
      if (!this.noticesCollapsed()) this.armNoticeCollapse();
      this.setGalleryChrome(true);
      this.dropHeldPhoto();
      // A resize while parked measured the detached drawer as 0 and zeroed the content margin.
      this.sidenavContainer()?.updateContentMargins();
      const back = this.returnTo;
      this.returnTo = null;
      if (back) {
        this.scrollContent()?.scrollTo({ top: back.scroll });
        // The photo page's arrows replace its URL, so the page being left names the photo viewed last.
        const left = this.router.currentNavigation()?.previousNavigation?.finalUrl;
        const viewed = left?.root.children['primary']?.segments[0]?.path === PHOTO_PATH ? left.queryParamMap.get('path') : null;
        const viewedAt = viewed && viewed !== back.path ? this.indexOfPath(viewed) : -1;
        if (viewedAt >= 0) {
          this.setCursor(viewedAt);
          this.focusCard(viewedAt);
        } else {
          // The detach blurred the focused card and `onGridFocusOut` cleared the cursor, so put it back first.
          const at = back.path === null ? -1 : this.indexOfPath(back.path);
          this.setCursor(at);
          const onCard = !!back.focus?.closest('[data-pidx]');
          // A card whose photo is gone is about to be destroyed: do not focus it.
          if (back.focus instanceof HTMLElement && back.focus.isConnected && (!onCard || at >= 0)) {
            back.focus.focus({ preventScroll: true });
          }
          if (at >= 0 && !onCard) this.restoreCursorFocus();
          if (at >= 0 && back.anchor) this.restoreReturnAnchor(back.path, back.anchor);
        }
      }
      if (!this.awaitingInitialScope) this.refreshSideData();
    });

    // Sync store.filterDrawerOpen signal → mat-sidenav. The details rail shares
    // this drawer, so it keeps the strip open on its own once the filters close.
    // Side by side, neither uses it.
    let wide: boolean | null = null;
    effect(() => {
      // The persisted flag is left alone while pinned: the drawer only stays shut.
      const open = !this.sideBySide() && (this.filtersOpen() || this.detailsRailVisible());
      const drawer = this.filterDrawer();
      if (!drawer) return;
      this.drawerAskedOpen = open;
      // Untracked: both read whether the drawer is open, and tracking that would undo a close of its own.
      const still = untracked(() => open ? drawer.open() : drawer.close());
      const crossed = wide !== null && wide !== this.sideBySide();
      wide = this.sideBySide();
      if (!crossed) return;
      this.drawerSliding.set(true);
      void still.then(() => this.drawerSliding.set(false));
    });

    // Re-check sentinel whenever photos, card width, gallery mode, or hide_details change
    effect(() => {
      const photos = this.store.photos(); // track dependency
      this.store.cardWidth(); // track dependency
      this.store.galleryMode(); // track dependency
      this.effectiveHideDetails(); // track dependency — toggling details changes card height
      this.scrollDirective()?.recheck();
      // Keep a docked photo while its row remains in the collection, including
      // when an appended page replaces the photos array.
      untracked(() => {
        const current = this.tooltipPhoto();
        const updated = this.panelMode() && current ? photos.find(photo => photo.path === current.path) : null;
        if (updated) this.tooltipPhoto.set(updated);
        else if (current) this.tooltipPhoto.set(null);
      });
      // Re-measure the virtual window once the new rows are in the DOM
      requestAnimationFrame(() => this.updateWindowPosition());
    });

    // A tooltip shown under one mode's semantics (hover tracks the cursor,
    // click toggles on the same photo, panel docks and keeps the last one on
    // mouse-out) must not carry over into another's. Most visibly: a photo
    // left in tooltipPhoto by hover survives a switch to click mode, so the
    // FIRST click on that same photo matches showTooltip's toggle condition
    // and hides instead of shows. A dedicated effect rather than folding this
    // into the one above: that one also recomputes scroll/virtual-window
    // layout, which a mode switch has no reason to trigger.
    // A view change clears the selection in the store; the Select affordance goes with it.
    effect(() => {
      this.store.viewChangeClears();
      untracked(() => this.selectionAffordance.set(false));
    });
    effect(() => {
      this.tooltipMode(); // track dependency
      this.panelMode(); // the rail breakpoint flips panel mode without a mode change
      untracked(() => this.dropHeldPhoto());
    });
    effect(() => {
      this.tooltipMode();
      this.detailsSide();
      this.railHeldShut.set(false);
    });
  }

  /** This visit is still reading its scope or its first page: nothing to show yet, which is not "no photos". */
  protected readonly firstPagePending = computed(() => this.store.initializing() && !this.store.photos().length);
  /** The album's name; while an album route is still reading it, a neutral title rather than the plain gallery's. */
  protected readonly collectionTitle = computed(() => this.store.currentAlbum()?.name
    || this.i18n.t(this.firstPagePending() && this.targetAlbumId()
      ? I18N.gallery.loading_photos : I18N.gallery.all_photos));

  /** The album this address opens, '' for none. */
  private targetAlbumId(): string {
    const { queryParams, paramMap } = this.route.snapshot;
    return resolveAlbumId(queryParams['album_id'], paramMap.get('albumId'));
  }

  /** Whether this address lists other photos than the ones the store still holds. */
  private opensAnotherListing(): boolean {
    if (this.store.listedAlbumId() !== this.targetAlbumId()) return true;
    const shown = this.store.filters();
    // The album is compared above, where a path, a query and '0' name it in different ways.
    const asked = { ...applyQueryParams(shown, this.route.snapshot.queryParams), album_id: shown.album_id };
    return this.store.filterKey(asked) !== this.store.filterKey();
  }

  async ngOnInit(): Promise<void> {
    this.store.galleryMounts.update(n => n + 1);
    const mount = this.store.galleryMounts();
    const owner = this.auth.identity(), token = this.auth.token;
    // A detached gallery still owns its visit; a destroyed/replaced one does not.
    const current = () => !this.destroyRef.destroyed && mount === this.store.galleryMounts()
      && owner === this.auth.identity() && token === this.auth.token;
    this.setGalleryChrome(true);
    // Validate before any asynchronous load or set-scope fast path: the root
    // store outlives the gallery, so another account must not inherit its rows.
    const previousView = this.store.viewSnapshot();
    if (previousView && previousView.photoSession !== this.photoSession) {
      this.store.viewSnapshot.set(null);
      // Without a word: the notice would tell this account about another one's selection.
      this.store.clearSelection();
      this.store.clearListing();
    }
    // Read (and clear) BEFORE tryRestoreView: a scoped "open this set" request
    // means the user wants that new scoped view, never a resumed previous one.
    const setScope = this.consumeSetScopeState();
    // A parameterless landing on `/` is the nav icon's return from another
    // page (a reload carries its own query params, an album route its
    // albumId). The session's last gallery query is merged into the filters
    // AFTER loadConfig rebuilds them -- directly, not through a navigation:
    // the ActivatedRoute snapshot does not refresh for same-component
    // param-only navigations, so a navigate-then-read silently lost the
    // restored filters (the album-route return hit exactly that).
    const savedQuery = (!setScope && !this.route.snapshot.paramMap.get('albumId')
      && !Object.keys(this.route.snapshot.queryParams).length)
      ? this.store.readGallerySessionQuery()
      : null;
    const routeAlbumId = this.route.snapshot.paramMap.get('albumId');
    if (this.revisit) this.store.viewSnapshot.set(null);
    if (!setScope && !this.revisit && this.tryRestoreView()) return;
    // The root store still holds the rows of the view shown last. This visit reloads them, but only
    // after the config and album reads: until then they would show, and open, under another view.
    // Back can lead to a wider view, whose address no longer names the filter to drop.
    if (setScope || this.revisit || this.opensAnotherListing()) this.store.clearListing();
    // Reset album state to avoid stale singleton data; loadConfig() resets filters from scratch
    this.store.currentAlbum.set(null);
    this.store.holdFilterChanges(current);
    this.store.initializing.set(true);
    this.awaitingInitialScope = true;
    try {
      if (!await this.store.loadConfig(current)) return;
      if (!current()) return;
      // Record what THIS init resolved to: a plain URL entry must write its own
      // filters (syncUrl never runs for one); startup also loads defaults
      // but must never touch this memory. An album route skips the
      // write -- its filters belong to the album view, not the plain gallery.
      if (!routeAlbumId) {
        this.store.saveSessionQuery();
      }
      if (savedQuery) {
        this.store.applySessionQuery(savedQuery);
      }
      // Apply the ephemeral set scope AFTER loadConfig, which replaces `filters`
      // wholesale -- applying it before would just be discarded. Never in the
      // URL: sequence_group_id is renumbered on every detection pass, so a
      // bookmarked/shared/reloaded link must never resolve to a different set.
      if (setScope) {
        this.store.applySetScope(setScope);
      }
      // Set album_id from route path param (for /album/:albumId route)
      const albumId = resolveAlbumId(this.store.filters().album_id, routeAlbumId);
      if (albumId) {
        try {
          const album = await firstValueFrom(this.albumService.get(+albumId).pipe(takeUntilDestroyed(this.destroyRef)));
          if (!current()) return;
          if (album.smart_filter_json) {
            // Apply saved filters BEFORE setting currentAlbum (avoids effect saving defaults)
            const savedJson = album.smart_filter_json;
            this.store.filters.update(current => applyQueryParams(applySavedAlbumFilters(current, savedJson, albumId), this.route.snapshot.queryParams));
          } else {
            this.store.filters.update(current => ({ ...current, album_id: albumId }));
          }
          this.store.currentAlbum.set(album);
        } catch {
          if (!current()) return;
          this.store.filters.update(current => ({ ...current, album_id: albumId }));
        }
      }
      // Scope setup may finish after the outlet detached us. The first listing
      // belongs to this visit, but must wait for its own attachment to start.
      while (this.parked && current()) await new Promise<void>(resolve => { this.resumeInitialization = resolve; });
      this.resumeInitialization = null;
      if (!current()) return;
      this.awaitingInitialScope = false;
      this.store.releaseFilterChanges();
      // Photos first — a slow filter-option endpoint must never hold back the grid
      const firstPage = this.store.loadPhotos(current);
      // The sidebar's type list is on screen with the grid, and only now are the hide toggles it counts under known.
      void this.store.loadTypeCounts();
      await firstPage;
      if (!current()) return;
      this.store.initializing.set(false);
      void this.store.loadFilterOptions();
      void this.followRunningScan(current);
      await this.restoreHistoryPosition();
      if (!current()) return;
      // IntersectionObserver fires too early before DOM paint — defer recheck
      requestAnimationFrame(() => setTimeout(() => this.scrollDirective()?.recheck()));
      if (this.store.config()?.features?.show_albums) {
        firstValueFrom(this.albumService.list().pipe(takeUntilDestroyed(this.destroyRef))).then(res => {
          if (current()) this.albumOptions.set(res.albums.filter(a => !a.is_smart));
        }).catch(() => {});
      }
    } finally {
      this.awaitingInitialScope = false;
      this.resumeInitialization = null;
      if (mount === this.store.galleryMounts()) {
        this.store.initializing.set(false);
        if (this.store.releaseFilterChanges()) void this.store.loadPhotos(current);
      }
    }
  }

  private indexOfPath(path: string): number {
    return this.store.photos().findIndex(photo => photo.path === path);
  }

  /** The rendered card of a photo index, or null when it is not in the DOM. */
  private cardHost(index: number): HTMLElement | null {
    return this.document.querySelector(`[data-pidx="${index}"]`);
  }

  private cardRect(index: number): DOMRect | null {
    return this.cardHost(index)?.getBoundingClientRect() ?? null;
  }

  /** The photo to hold on to while the rows change: `path` (the current one) when it is in view, else the first one
   *  below the top `covered` pixels of the view. `offset` is how far under the top of the view it starts. */
  private visibleAnchor(covered = 0, path = this.activePath()): { path: string; offset: number } | null {
    const viewport = this.scrollContent()?.getElementRef().nativeElement;
    if (!viewport) return null;
    const box = viewport.getBoundingClientRect();
    const candidates = [...viewport.querySelectorAll<HTMLElement>('[data-pidx]')]
      .filter(node => { const rect = node.getBoundingClientRect(); return rect.bottom > box.top + covered && rect.top < box.bottom; });
    const pathOf = (node: HTMLElement | undefined) => this.store.photos()[this.indexOfCard(node ?? null)]?.path;
    const node = candidates.find(node => pathOf(node) === path) ?? candidates[0];
    const found = pathOf(node);
    return found && box.height > 0 ? { path: found, offset: node.getBoundingClientRect().top - box.top } : null;
  }

  /** The photo held in place while the panels take or give room. `held` turns false when the user turns the wheel. */
  private edgeAnchor: EdgeAnchor | null = null;
  private edgeAnchorEnd: number | null = null;
  /** The window went from two panels to the drawer or back: the photos change width until the drawer is in or out. */
  private readonly drawerSliding = signal(false);
  /** Whether the store last asked for an open drawer. Closed all the same, the drawer did it by itself. */
  private drawerAskedOpen = false;

  /** A panel opens, closes, changes sides or width: hold the photo at the top of the view (or the current one, or
   *  the one that opened the details) where it is, until the move is over and the last width is laid out. A wheel turn
   *  in between wins: an edge then holds the photo the user scrolled to. `preserveLayoutAnchor` cannot do this: the
   *  pointer and the keys that move an edge would end it. */
  private keepAnchorDuring(moving: boolean, path = this.activePath()): void {
    if (this.edgeAnchorEnd !== null) cancelAnimationFrame(this.edgeAnchorEnd);
    this.edgeAnchorEnd = null;
    if (!this.edgeAnchor?.held) {
      this.edgeAnchor?.stop();
      this.edgeAnchor = null;
      const anchor = this.parked ? null : this.visibleAnchor(this.collectionHeaderHeight(), path);
      if (!anchor) return;
      // Unscrolled, the page keeps its top by itself, as long as the focus does not scroll it: see `keepsCardFocus`.
      if (this.scrollContent()?.measureScrollOffset('top') === 0 && anchor.path !== this.activePath()) anchor.path = '';
      const hold: EdgeAnchor = { ...anchor, held: true, stop: this.watchRestorationInput(() => { hold.held = false; }, ['wheel']) };
      this.edgeAnchor = hold;
    }
    if (moving) return;
    // The next frame lays the last width out. The one after it puts the photo back also where the photos kept their
    // width and the observer has nothing to report, as when Reset display only changes the thumbnail size.
    this.edgeAnchorEnd = requestAnimationFrame(() => {
      this.edgeAnchorEnd = requestAnimationFrame(() => {
        this.edgeAnchorEnd = null;
        if (this.edgeAnchor) this.holdEdgeAnchor(this.edgeAnchor);
        this.edgeAnchor?.stop();
        this.edgeAnchor = null;
        // One more render: the focus may still wait for its card, see `keepsCardFocus`.
        this.changeDetector.markForCheck();
      });
    });
  }

  private scrollContentBy(content: MatSidenavContent, delta: number): void {
    if (Math.abs(delta) >= 1) content.scrollTo({ top: Math.max(0, content.measureScrollOffset('top') + delta) });
  }

  /** Lay the rows out for the new width and scroll the held photo back to its place, before the browser paints them. */
  private holdEdgeAnchor(anchor: EdgeAnchor): void {
    const index = anchor.held && !this.parked && !this.destroyRef.destroyed ? this.indexOfPath(anchor.path) : -1;
    const content = this.scrollContent();
    if (index < 0 || !content) return;
    const row = this.virtualOn() ? this.rowsModel().find(row => row.photos.some(photo => photo.path === anchor.path)) : null;
    // The window of rows to draw follows the photo, which can be far from where the old rows had it.
    if (row) this.relScrollTop.set(Math.max(0, row.offset - anchor.offset));
    this.changeDetector.detectChanges();
    const card = this.cardRect(index);
    if (!card) return;
    const delta = card.top - content.getElementRef().nativeElement.getBoundingClientRect().top - anchor.offset;
    this.scrollContentBy(content, delta);
    this.updateWindowPosition();
  }

  /** Keep a visible photo in place when changing presentation, without taking
   * focus away from the View control that the user is operating. */
  private preserveLayoutAnchor(): void {
    if (this.parked || this.store.initializing()) return;
    const content = this.scrollContent(); const viewport = content?.getElementRef().nativeElement;
    // Reset display can change the layout and the panels at once: one photo to hold for both.
    const anchor = this.edgeAnchor?.held && this.edgeAnchor.path ? this.edgeAnchor : this.visibleAnchor();
    if (!content || !viewport || !anchor) return;
    const { path, offset } = anchor; const box = viewport.getBoundingClientRect(); const photos = this.store.photos();
    const active = this.activePath(); const mode = this.effectiveGalleryMode(); const navigation = this.resumeNavigation;
    const route = this.router.url.split('?')[0]; const query = this.store.filterKey();
    let interacted = false;
    const veto = () => { interacted = true; };
    const cleanup = this.watchRestorationInput(veto);
    const current = () => !interacted && !this.parked && !this.destroyRef.destroyed
      && (navigation === this.resumeNavigation || (!this.router.currentNavigation() && this.router.url.split('?')[0] === route))
      && query === this.store.filterKey() && mode === this.effectiveGalleryMode() && photos === this.store.photos();
    requestAnimationFrame(() => {
      if (!current()) { cleanup(); return; }
      if (this.virtualOn()) {
        this.updateWindowPosition();
        const row = this.rowsModel().find(row => row.photos.some(photo => photo.path === path));
        if (row) {
          const targetOffset = Math.max(24 - row.height, Math.min(offset, box.height - 24));
          content.scrollTo({ top: Math.max(0, content.measureScrollOffset('top') + row.offset - this.relScrollTop() - targetOffset) });
          this.updateWindowPosition();
        }
      }
      requestAnimationFrame(() => {
        try {
          if (!current()) return;
          const rect = this.cardRect(this.indexOfPath(path)); const now = viewport.getBoundingClientRect();
          if (!rect || now.height <= 0) return;
          const targetOffset = Math.max(24 - rect.height, Math.min(offset, now.height - 24));
          const delta = rect.top - now.top - targetOffset;
          this.scrollContentBy(content, delta);
          if (active && this.activePath() === null) this.setCursor(this.indexOfPath(active));
        } finally { cleanup(); }
      });
    });
  }

  /** User input cancels automatic positioning; listeners end on completion or destruction. */
  private watchRestorationInput(
    interrupt: () => void, events: readonly (keyof DocumentEventMap)[] = ['pointerdown', 'keydown', 'wheel', 'touchstart'],
  ): () => void {
    const remove = () => {
      for (const event of events) this.document.removeEventListener(event, interrupt, true);
    };
    for (const event of events) this.document.addEventListener(event, interrupt, { capture: true, passive: true });
    const unregister = this.destroyRef.onDestroy(remove);
    return () => { remove(); unregister(); };
  }

  /** Re-anchor after drawer margins and card heights settle, including parked resizes. */
  private restoreReturnAnchor(path: string, anchor: ReturnAnchor, current: () => boolean = () => true): void {
    const url = this.router.url;
    const navigation = this.resumeNavigation;
    let interacted = false;
    const veto = () => { interacted = true; };
    const cleanup = this.watchRestorationInput(veto);
    requestAnimationFrame(() => requestAnimationFrame(() => {
      try {
        if (interacted || !current() || this.parked || this.destroyRef.destroyed || navigation !== this.resumeNavigation
          || this.visitOwner !== this.auth.identity() || this.router.url !== url) return;
        // Responsive DOM removal can passively clear the cursor; explicit new input vetoes restoration.
        if (this.activePath() !== null && this.activePath() !== path) return;
        const index = this.indexOfPath(path);
        if (index < 0) return;
        const focus = document.activeElement;
        if (focus && focus !== document.body && focus !== document.documentElement
          && !focus.closest(`[data-pidx="${index}"]`)) return;
        const content = this.scrollContent();
        const viewport = content?.getElementRef().nativeElement.getBoundingClientRect();
        const card = this.cardRect(index);
        if (!content || !viewport || !card || viewport.height <= 0) return;
        const resized = viewport.width !== anchor.width || viewport.height !== anchor.height;
        const offset = resized ? Math.max(0, Math.min(anchor.offset, viewport.height - card.height)) : anchor.offset;
        const delta = card.top - viewport.top - offset;
        this.scrollContentBy(content, delta);
        this.setCursor(index);
        this.focusCard(index, false);
      } finally { cleanup(); }
    }));
  }

  protected onCollectionReviewOpened(): void {
    this.reviewGeneration++;
  }

  protected onCollectionReviewClosed(): void {
    const focus = this.reviewCloseFocus;
    this.reviewCloseFocus = null;
    if (focus) queueMicrotask(focus);
  }

  protected closeCollectionPopovers(restoreFocus = false): void {
    for (const popover of this.collectionPopovers()) popover.open.set(false);
    // The slideshow must capture a durable return target, not a button in the dismissed panel.
    if (restoreFocus) this.noticeHost()?.nativeElement.querySelector<HTMLElement>('[data-collection-options] button')?.focus({preventScroll: true});
  }

  private setGalleryChrome(active: boolean): void {
    if (!active) {
      this.closeCollectionPopovers();
    }
    this.pageHelp.setDescription(active ? I18N.gallery.help : null);
    this.viewControls()?.setActive(active);
    this.criteria()?.setActive(active);
    this.releaseCommands?.();
    this.releaseCommands = active ? this.commands.provide(this.paletteCommands) : null;
  }

  private refreshSideData(): void {
    void this.store.loadTypeCounts();
    void this.store.loadFilterOptions();
  }

  ngOnDestroy(): void {
    this.store.slideshowActive.set(false);
    this.resumeInitialization?.();
    this.cancelToolbarSearch();
    this.disarmNoticeCollapse();
    this.setGalleryChrome(false);
    this.saveViewSnapshot();
    this.resizeObserver?.disconnect();
    this.criteriaObserver?.disconnect();
    this.desktop.cleanup();
    this.railWide.cleanup();
    this.hoverCapable.cleanup();
    this.lgDesktop.cleanup();
  }

  private captureReturnTarget(geometry = true): ReturnTarget {
    const focus = this.document.activeElement;
    const index = Number((focus?.closest('[data-pidx]') as HTMLElement | null)?.dataset['pidx']);
    const path = Number.isInteger(index) ? this.store.photos()[index]?.path ?? null : this.activePath();
    const viewport = geometry ? this.scrollContent()?.getElementRef().nativeElement.getBoundingClientRect() : null;
    const card = !geometry || path === null ? null : this.cardRect(this.indexOfPath(path));
    const scroll = this.scrollContent()?.measureScrollOffset('top') ?? 0;
    return path !== null && viewport && card && viewport.width > 0 && viewport.height > 0
      ? { scroll, focus, path, anchor: { offset: card.top - viewport.top, width: viewport.width, height: viewport.height } }
      : { scroll, focus, path, anchor: null };
  }

  protected saveCurrentHistoryPosition(geometry = false): void {
    if (this.parked || this.destroyRef.destroyed || this.router.currentNavigation?.()) return;
    this.saveHistoryPosition(this.captureReturnTarget(geometry));
  }

  private readHistoryPosition(): GalleryHistoryPosition | null {
    const navigation = this.router.currentNavigation?.();
    if (navigation?.trigger !== 'popstate') return null;
    return this.positions.restore(this.visitOwner, this.router.serializeUrl(navigation.extractedUrl), navigation.id);
  }

  private saveHistoryPosition(back: ReturnTarget): void {
    if (this.visitOwner !== this.auth.identity() || this.store.initializing() || this.store.loading()) return;
    const position: GalleryHistoryPosition = { owner: this.visitOwner, url: this.router.url,
      scroll: back.scroll, path: back.path, page: this.store.filters().page, anchor: back.anchor };
    this.positions.remember(position);
  }

  private async restoreHistoryPosition(): Promise<void> {
    const position = this.historyPosition;
    if (!position) return;
    const revision = this.resumeNavigation;
    const current = () => !this.positionInterrupted && !this.destroyRef.destroyed && !this.parked
      && revision === this.resumeNavigation && this.visitOwner === this.auth.identity() && this.router.url === position.url;
    // A fresh visit must reload its authorized collection. Fetch only as far as
    // its former anchor, never beyond the pages that visit had already loaded.
    while (current() && position.path && this.indexOfPath(position.path) < 0
      && this.store.hasMore() && this.store.filters().page < position.page) {
      const page = this.store.filters().page;
      await this.store.nextPage();
      if (this.store.filters().page <= page || this.store.loadError()) return;
    }
    if (!current() || this.store.loadError()) return;
    afterNextRender(() => {
      if (!current()) return;
      this.scrollContent()?.scrollTo({ top: position.scroll });
      this.updateWindowPosition();
      requestAnimationFrame(() => {
        if (!current()) return;
        const at = position.path === null ? -1 : this.indexOfPath(position.path);
        this.setCursor(at);
        if (at >= 0) {
          this.focusCard(at, false);
          if (position.anchor) this.restoreReturnAnchor(position.path!, position.anchor, current);
        }
      });
    }, { injector: this.injector });
  }

  /** Capture scroll + query state so back-navigation can skip the reload. */
  private saveViewSnapshot(): void {
    if (!this.store.photos().length) return;
    this.store.viewSnapshot.set({
      scrollTop: this.parked ? this.returnTo?.scroll ?? 0 : this.lastScrollTop,
      albumId: this.route.snapshot.paramMap.get('albumId'),
      filterKey: this.store.addressKey(),
      photoSession: this.photoSession,
    });
  }

  /**
   * Read, and immediately clear, the ephemeral set-scope filters carried from
   * photo-detail's "open this set in the gallery" action via router
   * navigation `state` rather than the URL -- `sequence_group_id` is
   * renumbered on every detection pass, so it must never be bookmarkable or
   * shareable. Browsers keep `history.state` for the current history entry
   * across a reload, so it is cleared right after being read: a reload of a
   * scoped gallery must fall back to the normal unscoped view, not silently
   * resolve to a possibly-different set.
   */
  private consumeSetScopeState(): Partial<GalleryFilters> | null {
    const state = history.state as Record<string, unknown> | undefined;
    const scope = state?.['setScope'] as Partial<GalleryFilters> | undefined;
    if (!scope) return null;
    const rest: Record<string, unknown> = { ...state };
    delete rest['setScope'];
    history.replaceState(rest, '', location.href);
    return scope;
  }

  /**
   * Restore the previous gallery view if the route + filters are unchanged.
   * Skips loadConfig/loadPhotos entirely; background data stays fresh via
   * loadTypeCounts/loadFilterOptions.
   */
  private tryRestoreView(): boolean {
    const snap = this.store.viewSnapshot();
    this.store.viewSnapshot.set(null);
    if (!snap || snap.photoSession !== this.photoSession || !this.store.photos().length) return false;
    if (snap.albumId !== this.route.snapshot.paramMap.get('albumId')) return false;
    if (snap.filterKey !== this.store.addressKey(this.route.snapshot.queryParams)) return false;
    afterNextRender(() => {
      this.scrollContent()?.scrollTo({ top: snap.scrollTop });
      requestAnimationFrame(() => setTimeout(() => this.scrollDirective()?.recheck()));
    }, { injector: this.injector });
    void this.store.resumeListingReads();
    this.refreshSideData();
    return true;
  }

  /** Tell the store what the drawer did: on Escape and on a tap beside it, it closes by itself. Heard as soon as
   *  the closing starts, so the focus moves and the filters can open again at once. */
  onFilterDrawerChange(open: boolean): void {
    // Side by side the drawer stays shut: what it still reports is its own closing, not the user's choice.
    if (this.sideBySide()) return;
    // openedChange fires when an animation ends, so a close() followed quickly by
    // open() reports the stale close after the drawer is open again. Recording it
    // would make the sync effect close the drawer, whose pending open would then
    // reopen it -- an endless open/close loop.
    if (open !== this.filterDrawer()?.opened) return;
    // The details rail holds this drawer open by itself, so an `open` it caused
    // must not be recorded as "the user asked for filters" — otherwise closing
    // the filters would immediately re-open them and the toggle would be stuck.
    if (open && this.detailsRailVisible()) return;
    // A close caused by the pin is not the user's choice; keep the persisted flag.
    if (this.pinned()) return;
    // What the store asked for is no news to it: reported late, it would undo the filters button pressed meanwhile.
    if (open !== this.drawerAskedOpen) {
      this.store.setFilterDrawerOpen(open);
      this.focusFiltersToggle();
    }
  }

  /** Selecting a photo with the pointer also moves the grid's cursor onto it,
   *  so the next rating keystroke lands on the photo the user just clicked
   *  rather than on wherever the arrow keys were left. The index comes from the
   *  template because that is where it is already known -- it is the same
   *  expression each call site feeds `data-pidx`, which is what `focusCard`
   *  looks a card up by, so the cursor, the marker and the focus target cannot
   *  drift apart. Deriving it here from the path would be a second answer to a
   *  question the caller has already answered.
   *
   *  Focus is moved explicitly rather than left to the browser. A pointer click
   *  does land focus on the card by itself, but only because `onSelect` lets
   *  the default through, and only for a caller that really is a click; saying
   *  it out loud makes the rule hold for any caller. It is also what lifts the
   *  newly current card clear of the action bar that this very selection has
   *  just raised over it. */
  protected toggleSelection(photo: Photo, event: MouseEvent | undefined, index: number): void {
    this.store.toggleSelection(photo, event);
    const selected = this.viewScoped() ? !this.excludedPaths().has(photo.path) : this.selectedPaths().has(photo.path);
    if (this.panelMode() && !selected) {
      this.tooltipPhoto.set(photo);
      this.openRail();
      this.setCursor(-1);
    } else this.setCursor(index);
    this.focusCard(index);
  }

  protected clearSelection(): void {
    this.store.clearSelection();
    this.selectionAffordance.set(false);
    this.restoreCursorFocus();
  }

  protected toggleMobileSelection(): void {
    if (this.parked || this.router.currentNavigation?.() || this.overDrawerOpen() || this.dialog.openDialogs.length || this.store.slideshowActive()) return;
    if (this.selectingPhotos()) {
      this.store.clearSelection();
      this.selectionAffordance.set(false);
    } else {
      this.tooltipPhoto.set(null);
      this.selectionAffordance.set(true);
    }
  }

  /** Keep DOM focus wherever the marker is, so that a drawn marker always means
   *  a live keyboard.
   *
   *  `onGridKeydown` is bound on the grid containers, so the arrows and the
   *  rating keys only reach this component while focus is inside one of them.
   *  The marker is component state and outlives focus, which is where the two
   *  come apart: every route that empties the selection is driven from the
   *  action bar, and the bar unmounts the instant the count reaches zero, so
   *  the control that was just clicked takes focus down with it and the browser
   *  falls back to `<body>`. The photo stays framed in tertiary while nothing
   *  typed at it does anything -- the marker promising a keyboard that is no
   *  longer listening.
   *
   *  Nothing is taken while focus is already inside a grid. That leaves Escape
   *  alone: it is the one route in from the inside, standing on the very card
   *  it would be sent to, so handling it here would only re-focus and re-scroll
   *  a card the user has not left. And nothing is taken when the cursor is not
   *  on a photo that is actually in the results, because then no marker is
   *  drawn and there is no promise to keep -- the card still sitting at that
   *  index until the grid re-renders is not the photo the cursor means.
   *
   *  Nothing is scrolled, either. The card is still exactly where the user left
   *  it; an action bar unmounting is not a reason to move the viewport under
   *  them. That also settles the windowed-out case: a card that is not in the
   *  DOM holds no focus to hand back, so the retry that would page it in is
   *  deliberately not entered. */
  private restoreCursorFocus(): void {
    if (!this.hasActivePhoto()) return;
    if (document.activeElement?.closest('[role="grid"], [data-photo-collection], [data-collection-header]')) return;
    this.focusCard(this.activeIndex(), false);
  }

  /**
   * Both of these branch on whether anything is selected yet — an empty
   * selection widens to the whole filtered view, a partial one to the loaded
   * photos. The branch lives in the store rather than here so the three entry
   * points (this bar, the mobile actions sheet, Ctrl+A) cannot drift apart.
   */
  protected selectAll(): void {
    this.store.selectAll();
    this.anchorFocusAndAnnounceSelectionStatus();
  }

  protected invertSelection(): void {
    this.store.invertSelection();
    this.announceSelectionStatus();
  }

  protected selectWholeView(): void {
    this.store.selectWholeView();
    this.anchorFocusAndAnnounceSelectionStatus();
  }

  /**
   * Announce the selection the way the bar states it, reusing the count span's
   * own translated text rather than adding a string all six language bundles
   * would need. Every widening action announces; only the two that destroy
   * their own button also move focus, below.
   */
  private announceSelectionStatus(): void {
    const { key, params } = this.selectionStatus();
    void this.liveAnnouncer.announce(this.i18n.t(key, params));
  }

  /**
   * Both whole-view toggle buttons ("select all in view" and its sibling
   * "select all") live inside an `@if` keyed on the very selection state their
   * own click flips (`offerWholeView()` / `allLoadedSelected()`), so Angular
   * removes the still-focused button on the same tick and focus falls back to
   * `document.body` with nothing announced. The selection-count span right
   * after them states the new count either way and is never removed by either
   * toggle, so it serves as the focus anchor (`tabindex="-1"` keeps it out of
   * the tab order).
   *
   * Invert deliberately does NOT come through here: its button survives its own
   * click, so moving focus would cost a keyboard user the place they need to
   * press it again.
   */
  private anchorFocusAndAnnounceSelectionStatus(): void {
    document.querySelector<HTMLElement>('[data-selection-status]')?.focus();
    this.announceSelectionStatus();
  }

  /** Capture only a bounded explicit loaded queue; the workspace separately limits visible panes. */
  protected readonly canCompareSelection = computed(
    () => !this.viewScoped() && this.selectionCount() >= 2 && this.selectionCount() <= MAX_COMPARE_QUEUE
      && this.selectionOutsideLoaded() === 0,
  );

  protected async compareSelection(): Promise<void> {
    if (!this.canCompareSelection()) return;
    const selected = new Set(this.store.selectedLoadedPaths());
    // Keep the grid's order rather than selection order: comparing left-to-right
    // as they are laid out is what the user is already looking at.
    const photos = this.store.photos().filter(p => selected.has(p.path));
    if (photos.length < 2) return;
    if (this.parked || this.router.currentNavigation?.() || !this.comparisonSession.start(photos, this.router.url)) return;
    const browserUrl = location.pathname + location.search + location.hash;
    const originId = browserUrl === this.router.url ? history.state?.navigationId ?? null : null;
    if (!await this.router.navigateByUrl('/photo-compare', {
      state: { comparisonReturn: this.router.url, comparisonOriginId: originId },
    })) this.comparisonSession.clear();
  }

  /**
   * "Keep top N%": ask the server for the bottom (100-N)% of the current view by
   * the current sort, select them, and let the user reject via the selection bar.
   */
  protected async applyKeepTop(): Promise<void> {
    if (this.keepApplying()) return;
    const identity = this.auth.identity();
    const details = this.keepTopDetails()?.nativeElement;
    const review = this.collectionReview();
    const generation = this.reviewGeneration;
    const live = () => !this.parked && !this.router.currentNavigation?.() && !this.destroyRef.destroyed && this.auth.identity() === identity;
    this.keepApplying.set(true);
    try {
      const res = await this.store.selectBottomPercent(this.keepPercent());
      if (!res || !live()) return;
      if (details?.open && details === this.keepTopDetails()?.nativeElement && review?.open() && generation === this.reviewGeneration) {
        this.reviewCloseFocus = () => { if (live() && !this.collectionPopovers().some(popover => popover.open())) this.collectionSelect()?.nativeElement.focus({ preventScroll: true }); };
        details.open = false;
        review.open.set(false);
      }
      const msg = res.truncated
        ? this.i18n.t(I18N.gallery.keep_top.truncated, { count: res.paths.length, cut: res.cut })
        : this.i18n.t(I18N.gallery.keep_top.selected, { count: res.cut });
      this.snackBar.open(msg, '', { duration: 3000, horizontalPosition: 'right', verticalPosition: 'bottom' });
    } finally {
      this.keepApplying.set(false);
    }
  }

  /** Records which card the photo menu opened on, and drops the floating
   *  tooltip so it does not sit on top of the menu. */
  protected onCardContextMenu(index: number): void {
    this.photoMenuIndex = index;
    this.hideTooltip();
  }

  /** `'keydown'` is Escape/arrow-out and `'click'` is an item picked: both hand
   *  focus back to the card. A backdrop click or Tab leaves focus where the
   *  user put it. */
  protected onPhotoMenuClosed(reason: 'click' | 'keydown' | 'tab' | void): void {
    if (reason === 'keydown' || reason === 'click') this.focusCard(this.photoMenuIndex, false);
  }

  protected async onPhotoMenuAction(e: PhotoMenuActionEvent): Promise<void> {
    if (e.bulk) {
      if (isSheetAction(e.action)) await this.runSelectionAction(e.action);
      return;
    }
    await this.runSinglePhotoAction(e.action, e.photo);
  }

  /** The right-click menu's single-photo actions. The favorite, reject and
   *  rating ones go to the same store calls the card's own buttons make, so
   *  optimistic update, in-flight de-dup and revert-on-error come with them. */
  private async runSinglePhotoAction(action: PhotoMenuAction, photo: Photo): Promise<void> {
    const paths = [photo.path];
    switch (action.kind) {
      case 'review': await this.selectionActions.reviewSingle(photo.path, action.decision); break;
      case 'toggle-favorite': this.store.toggleFavorite(photo.path); break;
      case 'toggle-reject': this.store.toggleRejected(photo.path); break;
      case 'rate': this.store.setRating(photo.path, action.rating); break;
      case 'open': this.downloadPhoto(photo); break;
      case 'similar': this.openSimilar(photo, action.mode); break;
      case 'critique': this.openCritique(photo); break;
      case 'refresh': await this.photoActions.refreshPhotos(paths); break;
      case 'embed': this.embedMetadata(photo); break;
      case 'assign-face': this.openAddPerson(photo); break;
      case 'album': await this.selectionActions.addToAlbum(action.albumId, paths); break;
      case 'create-album': await this.selectionActions.createAlbumAndAdd(paths); break;
      case 'copy': await this.selectionActions.copyPaths(paths); break;
      case 'export': this.selectionActions.openExportDialog(paths); break;
      case 'cull': await this.selectionActions.openCullDialog(paths); break;
      case 'delete': await this.selectionActions.deleteSelected(paths); break;
      case 'download': await this.selectionActions.downloadSelected(action.type, action.profile, paths); break;
      // Selection-wide kinds: the single-photo menu never offers them.
      case 'stack':
      case 'favorite':
      case 'reject':
      case 'invert':
      case 'compare':
      case 'mark-panorama':
      case 'capture-date':
      case 'tags':
      case 'gps':
      case 'select-all':
      case 'remove-catalog':
        break;
      default: return assertNever(action);
    }
  }

  protected async continueReview(): Promise<void> {
    const navigation = this.resumeNavigation;
    const ownsView = () => !this.destroyRef.destroyed && !this.parked && navigation === this.resumeNavigation;
    const path = await this.store.continueReview(ownsView);
    if (!ownsView()) return;
    const photo = path ? this.store.photos().find(p => p.path === path) : null;
    if (photo) this.downloadPhoto(photo);
  }

  protected readonly canCreateStack = computed(() => this.auth.isEdition() && !this.viewScoped() && this.selectionCount() >= STACK_MIN_MEMBERS && this.selectionCount() <= STACK_MAX_MEMBERS);

  private stackOpening = false;

  protected async quickStack(): Promise<void> {
    if (!this.canOpenStackFlow()) return;
    const selection = this.selectedPaths();
    const paths = [...selection];
    const session = this.stacks.context();
    const live = () => !this.destroyRef.destroyed && !this.parked && this.stacks.isLive(session);
    const selectionClear = this.store.captureSelectionClear(paths);
    this.stackOpening = true;
    try {
      const preview = await firstValueFrom(this.stacks.previewRegroup(paths, 'selected').pipe(takeUntil(this.router.events.pipe(filter(event => event instanceof NavigationStart))), takeUntilDestroyed(this.destroyRef)));
      if (!live() || this.selectedPaths() !== selection || this.viewScoped()) return;
      if (preview.source_stacks.length) {
        this.stackOpening = false;
        await this.createStack();
        return;
      }
      // Create refuses newly stacked members too, closing the race after preview.
      const applied = await this.stackActions.commit(this.stacks.create(paths, paths[0]), {
        paths, action: 'create', session, live, labelKey: I18N.stacks.stacked, labelParams: { count: paths.length },
        onUndone: selectionClear.restore,
      });
      if (applied && live()) selectionClear.clear();
    } catch (error) {
      // A preview failure is not a membership conflict; 401/403/429 already have the interceptor's toast.
      if (!live() || error instanceof HttpErrorResponse && [401, 403, 429].includes(error.status)) return;
      const conflict = error instanceof HttpErrorResponse && error.status === 409;
      this.snackBar.open(this.i18n.t(conflict ? I18N.stacks.stack_failed : I18N.errors.action_failed), '', { duration: 5000 });
    } finally { this.stackOpening = false; }
  }

  private canOpenStackFlow(): boolean {
    return this.canCreateStack() && !this.stackOpening && !this.parked && !this.store.slideshowActive() && !this.dialog.openDialogs.length;
  }

  protected async createStack(): Promise<void> {
    if (!this.canOpenStackFlow()) return;
    this.stackOpening = true;
    try {
      const paths = [...this.selectedPaths()];
      const focused = this.store.focusedPath();
      await this.router.navigate(['/stacks/edit'], { state: { [STACK_EDITOR_HISTORY]: {
        version: 1, identity: this.auth.identity(), paths, activePath: focused && paths.includes(focused) ? focused : undefined, returnUrl: this.router.url,
      } } });
    } finally { this.stackOpening = false; }
  }

  protected async openStack(photo: Photo): Promise<void> {
    if (!photo.stack_id) return;
    this.downloadPhoto(photo);
  }

  protected async openStackSuggestions(): Promise<void> {
    const filters = this.store.filterPayload();
    if (!filters || !this.auth.isEdition()) return;
    if (!this.store.canScopeSelectionToView() || this.pinned()) return;
    await this.router.navigate(['/culling'], {
      queryParams: { mode: 'stacks', filters: JSON.stringify(filters), return: this.router.url },
    });
  }

  protected downloadPhoto(photo: Photo): void {
    if (this.parked || this.router.currentNavigation?.() || this.store.slideshowActive()) return;
    this.router.navigate(['/photo'], {
      queryParams: { path: photo.path },
      state: { photo, photoSession: this.photoSession },
    });
  }

  /** Open the mobile bulk-actions bottom sheet and dispatch the chosen action. */
  protected async openActionsSheet(): Promise<void> {
    const loadedAction = await this.loadAction(() => import('./gallery-actions-sheet.component'));
    if (!loadedAction) return;
    const { GalleryActionsSheetComponent } = loadedAction;
    const ref = this.bottomSheet.open(GalleryActionsSheetComponent, { data: this.selectionActionsData() });
    const action = await firstValueFrom(ref.afterDismissed());
    if (!action) return;
    await this.runSelectionAction(action);
  }

  /** What the selection allows now, for the mobile sheet and the command palette. */
  private selectionActionsData(): GalleryActionsSheetData {
    return {
      count: this.selectionCount(),
      isEdition: this.auth.isEdition(),
      showAlbums: !!this.store.config()?.features?.show_albums,
      albums: this.albumOptions(),
      downloadProfiles: this.auth.downloadProfiles(),
      canCompare: this.canCompareSelection(),
      canStack: this.canCreateStack(),
      canSelectAll: !this.allLoadedSelected(),
      viewScoped: this.viewScoped(),
      downloading: this.selectionActions.downloading(),
      trashAvailable: this.store.config()?.cull?.trash_available ?? false,
    };
  }

  /** Runs one bulk action on the current selection. Shared by the mobile
   *  sheet and the right-click menu's bulk mode so the two cannot drift. */
  protected async refreshSelectedPhotos(): Promise<void> {
    if (!this.viewScoped()) await this.photoActions.refreshPhotos([...this.selectedPaths()]);
  }

  private async runSelectionAction(action: SheetAction): Promise<void> {
    switch (action.kind) {
      case 'refresh': await this.refreshSelectedPhotos(); break;
      case 'stack': await this.createStack(); break;
      case 'review': await this.selectionActions.batchReview(action.decision); break;
      case 'favorite': await this.selectionActions.batchFavorite(); break;
      case 'reject': await this.selectionActions.batchReject(); break;
      case 'rate': await this.selectionActions.batchRate(action.rating); break;
      case 'album': await this.selectionActions.addToAlbum(action.albumId); break;
      case 'create-album': await this.selectionActions.createAlbumAndAdd(); break;
      case 'select-all': this.selectAll(); break;
      case 'invert': this.invertSelection(); break;
      case 'compare': await this.compareSelection(); break;
      case 'export': this.selectionActions.openExportDialog(); break;
      case 'cull': await this.selectionActions.openCullDialog(); break;
      case 'capture-date': await this.selectionActions.openCaptureDateDialog(); break;
      case 'tags': await this.selectionActions.openManualTagsDialog(); break;
      case 'gps': await this.selectionActions.openBatchGpsDialog(); break;
      case 'delete': await this.selectionActions.deleteSelected(); break;
      case 'remove-catalog': await this.selectionActions.removeSelectedFromCatalog(); break;
      case 'copy': await this.selectionActions.copyPaths(); break;
      case 'mark-panorama': await this.selectionActions.markAsPanorama(action.sequenceKind); break;
      case 'download': await this.selectionActions.downloadSelected(action.type, action.profile); break;
    }
  }


  /** Go to the album list when the open album is gone: a refresh keeps the old photos, a smart album's does not even fail. */
  private async leaveDeletedAlbum(): Promise<void> {
    this.albumCheckDue = this.parked;
    const album = this.store.currentAlbum();
    if (this.parked || !album) return;
    try {
      await firstValueFrom(this.albumService.get(album.id).pipe(takeUntilDestroyed(this.destroyRef)));
    } catch (error) {
      if (!(error instanceof HttpErrorResponse) || error.status !== 404 || this.store.currentAlbum() !== album) return;
      this.albumCheckDue = this.parked;
      if (!this.parked) void this.router.navigate(['/albums'], { replaceUrl: true });
    }
  }

  protected openAlbumScoped(path: string, albumId: number): void {
    void this.router.navigate([path], { queryParams: { album: albumId } });
  }


  /** An empty listing of the whole library, on a single-user install whose scan button is off or still locked. */
  protected readonly showFirstScanHint = computed(() => {
    const filters = this.store.filters();
    return !this.auth.isMultiUser() && this.store.pinnedPaths() === null && !this.store.hiddenSummary().total
      && !inAlbum(filters) && !filters.similar_to && !filters.semanticQuery && !filters.path_prefix;
  });

  async openScanLauncher(): Promise<void> {
    if (await this.scan.openLauncher()) {
      await this.store.loadTypeCounts();
      await this.store.reloadPhotos();
    }
  }

  /** An empty library while a scan the viewer started runs (the first scan, or one from another
   *  tab or the macOS menu bar) shows that scan's progress instead of "No photos found"; the launcher
   *  reloads the grid when the scan finishes. */
  private async followRunningScan(current: () => boolean): Promise<void> {
    if (this.store.total() !== 0 || this.store.loadError() || this.store.activeFilterCount()
      || this.store.currentAlbum() || !this.scan.canLaunch()) return;
    if (await this.scan.isRunning() && current()) await this.openScanLauncher();
  }


  openCritique(photo: Photo): void {
    this.photoActions.openCritique(photo);
  }

  /** The docked rail's score-explainer button (on the assessment line) renders only while the rail
   *  holds a photo and the install shows the explainer at all — the same show_critique
   *  flag the card's hover bar and the photo detail toolbar gate theirs on. */
  protected readonly railCritiqueVisible = computed(
    () => !!this.panelPhoto() && !!this.store.config()?.features?.show_critique,
  );

  /** The docked rail's score-explainer entry: explains the photo the rail holds. */
  protected openRailCritique(): void {
    const p = this.panelPhoto();
    if (p) this.openCritique(p);
  }

  embedMetadata(photo: Photo): void {
    this.photoActions.embedMetadata(photo);
  }

  showTooltip(event: MouseEvent, photo: Photo): void {
    const mode = this.tooltipMode();
    if (mode === 'off') return;
    // The rail is parked, so none of the placement maths below applies to it.
    // Only while it is actually shown, though: with the mode selected on a
    // viewport too narrow for the rail, skipping the maths left the floating
    // tooltip to render at a stale coordinate in the middle of the page.
    if (mode === 'panel' && this.panelMode()) {
      this.tooltipPhoto.set(photo);
      this.openRail();
      return;
    }
    // Hover mode is meaningless on touch (mouseenter fires once on tap and
    // sticks) so we suppress it there. Click mode is the intended touch path
    // and must work — only block hover on touch devices.
    if (mode === 'hover' && this.isTouchDevice()) return;
    // In click mode, toggle: clicking the same photo hides the tooltip.
    if (mode === 'click' && this.tooltipPhoto() === photo) {
      this.hideTooltip();
      return;
    }
    const card = (event.currentTarget as HTMLElement)?.closest('.relative.rounded-lg') as HTMLElement ?? event.currentTarget as HTMLElement;
    const rect = card.getBoundingClientRect();
    const padding = 16;
    const isLandscape = aspectOf(photo) > 1;
    const vh = window.innerHeight;
    const vw = window.innerWidth;

    const thumbImg = (card.querySelector('img') as HTMLImageElement | null);
    const thumbAspect = (thumbImg?.naturalWidth && thumbImg.naturalHeight)
      ? thumbImg.naturalWidth / thumbImg.naturalHeight
      : aspectOf(photo);
    const tooltipNatH = thumbAspect > 1 ? 640 / thumbAspect : 640;

    let tooltipWidth: number;
    let tooltipHeight: number;
    if (isLandscape) {
      const imgH = Math.min(tooltipNatH, vh * 0.35);
      const imgW = imgH * thumbAspect;
      tooltipWidth = Math.ceil(imgW) + 24;
      // 260 = scoring panel (~160) + tech/EXIF row (~60) + tags row (~40)
      tooltipHeight = Math.ceil(imgH) + 260;
    } else {
      const imgH = Math.min(tooltipNatH, vh * 0.5);
      const imgW = imgH * thumbAspect;
      tooltipWidth = Math.ceil(imgW) + 260 + 12 + 24;
      // 100 = tech/EXIF row (~60) + tags row (~40)
      tooltipHeight = Math.max(Math.ceil(imgH), 300) + 100;
    }

    const wouldOverflowRight = rect.right + padding + tooltipWidth > vw - padding;
    let x: number;
    if (wouldOverflowRight) {
      x = rect.left - tooltipWidth - padding;
    } else {
      x = rect.right + padding;
    }

    let y = rect.top + rect.height / 2 - tooltipHeight / 2;
    y = Math.max(padding, Math.min(y, vh - tooltipHeight - padding));

    this.tooltipFlipped.set(wouldOverflowRight);
    this.tooltipX.set(x);
    this.tooltipY.set(y);
    this.tooltipPhoto.set(photo);

    setTimeout(() => {
      if (this.tooltipPhoto() !== photo) return;
      const el = document.querySelector('app-photo-tooltip > div') as HTMLElement | null;
      if (!el) return;
      const { width: actualWidth, height: actualHeight } = el.getBoundingClientRect();
      const wouldOverflowRightActual = rect.right + padding + actualWidth > vw - padding;
      const newX = wouldOverflowRightActual
        ? rect.left - actualWidth - padding
        : rect.right + padding;
      if (Math.abs(newX - this.tooltipX()) > 1) this.tooltipX.set(newX);
      if (wouldOverflowRightActual !== this.tooltipFlipped()) this.tooltipFlipped.set(wouldOverflowRightActual);

      let newY = rect.top + rect.height / 2 - actualHeight / 2;
      newY = Math.max(padding, Math.min(newY, vh - actualHeight - padding));
      if (Math.abs(newY - this.tooltipY()) > 1) this.tooltipY.set(newY);
    }, 0);
  }

  hideTooltip(): void {
    // A docked rail keeps the last photo on mouse-out. Blanking it every time
    // the cursor crossed a gap would undo the reason for docking it.
    if (this.panelMode()) return;
    this.tooltipPhoto.set(null);
  }

  // --- Card action handlers ---

  openSimilar(photo: Photo, mode: 'visual' | 'color' | 'person'): void {
    this.hideTooltip();
    this.store.updateFilters({ similar_to: photo.path, similarity_mode: mode, min_similarity: '70' });
  }

  openAddPerson(photo: Photo): void {
    this.photoActions.openAddPerson(photo);
  }

  async removePerson(photo: Photo, personId: number): Promise<void> {
    const ref = this.dialog.open(ConfirmDialogComponent, {
      data: {
        title: this.i18n.t(I18N.manage_persons.remove_person_title),
        message: this.i18n.t(I18N.manage_persons.confirm_remove_person),
      },
    });
    const confirmed = await firstValueFrom(ref.afterClosed());
    if (confirmed) {
      this.store.unassignPerson(photo.path, personId);
    }
  }

  filterByPerson(personId: number): void {
    this.store.updateFilter('person_id', String(personId));
  }

  private searchTimeout: ReturnType<typeof setTimeout> | null = null;

  /** Debounced live filtering for the toolbar search box: waiting for
   *  Enter/blur made typing feel dead (the grid froze with no hint that a
   *  commit was pending). Enter and blur still commit immediately via the
   *  same updateFilter path. */
  protected onSearchInput(event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    if (this.searchTimeout) clearTimeout(this.searchTimeout);
    this.searchTimeout = setTimeout(() => {
      this.searchTimeout = null;
      if (value !== this.store.filters().search) this.store.updateFilter('search', value);
    }, 400);
  }

  protected onSearchChange(event: Event): void {
    if (this.searchTimeout) clearTimeout(this.searchTimeout);
    this.searchTimeout = null;
    const value = (event.target as HTMLInputElement).value;
    if (value !== this.store.filters().search) this.store.updateFilter('search', value);
  }

  /** What the keys of the gallery do, whatever has the focus. The keys themselves come from the user's
   *  key mapping (the keyboard settings dialog). A pinned list hides the filters, so it has no key for them either,
   *  and a key that switches a saved setting has nothing to switch from until the settings are read. */
  private readonly viewActions: PageActions = {
    focusSearch: { enabled: () => !!this.toolbarSearch(), run: () => this.focusCollectionSearch() },
    toggleSidebar: { enabled: () => !this.pinned(), run: () => this.store.setFilterDrawerOpen(!this.store.filterDrawerOpen()) },
    swapLayout: { enabled: () => true, run: () => this.store.setGalleryMode(nextGalleryMode(this.effectiveGalleryMode())) },
    detailsPanel: { enabled: () => !this.store.filtersHeld() && this.railWide.isDesktop(), run: () => this.toggleDetailsRail() },
    tooltipPlace: { enabled: () => !this.store.filtersHeld(), run: () => this.cycleTooltipPlace() },
    hideBursts: {
      enabled: () => !this.store.filtersHeld() && !this.pinned(),
      run: () => void this.store.updateFilter('hide_bursts', !this.store.filters().hide_bursts),
    },
    showHidden: {
      enabled: () => !this.store.filtersHeld() && !this.pinned() && (this.canRestoreHidden() || this.showHiddenBanner()),
      run: () => this.toggleHiddenPhotos(),
    },
    stack: { enabled: () => this.canCreateStack(), run: () => void this.createStack() },
    addToAlbum: {
      enabled: () => this.canActOnTarget() && !!this.store.config()?.features?.show_albums,
      run: () => void this.selectionActions.pickAlbumAndAdd(this.targetPaths()),
    },
    manualTags: {
      enabled: () => this.canActOnTarget(),
      run: () => void this.selectionActions.openManualTagsDialog(this.targetPaths()),
    },
  };

  /** What only the grid's own key handler runs, on the focused card, or what has a chord of its own. The
   *  command palette offers it next to `viewActions`. */
  private readonly gridActions: PageActions = {
    favourite: this.cardAction(() => this.canDecide(), index => this.decideOnCard('favourite', this.store.photos(), index)),
    reject: this.cardAction(() => this.canDecide(), index => this.decideOnCard('reject', this.store.photos(), index)),
    keep: this.cardAction(() => this.canDecide(), index => this.decideOnCard('keep', this.store.photos(), index)),
    openPhoto: this.cardAction(() => true, index => this.downloadPhoto(this.store.photos()[index])),
    selectAll: { enabled: () => !!this.store.photos().length && !this.allLoadedSelected(), run: () => this.selectAll() },
    clearSelection: { enabled: () => this.selectionCount() > 0, run: () => this.clearSelection() },
    quickStack: { enabled: () => this.canCreateStack(), run: () => void this.quickStack() },
  };

  private cardAction(allowed: () => boolean, run: (index: number) => void): PageAction {
    return { enabled: () => this.targetIndex() >= 0 && allowed(), run: () => run(this.targetIndex()) };
  }

  /** The gallery's part of the command palette. */
  private readonly paletteCommands = (): PageCommand[] => [
    ...pageCommands(this.keymap.keymap(), { ...this.viewActions, ...this.gridActions }),
    ...selectionCommands(this.selectionActionsData()).map(({ labelKey, icon, detail, action }) => ({
      labelKey, icon, keys: [],
      detail: [detail, this.i18n.t(I18N.gallery.selection.count, { count: this.selectionCount() })].filter(Boolean).join(' · '),
      run: () => void this.runSelectionAction(action),
    })),
  ];

  /** The photo the keys of the grid act on, wherever they are handled: the marked one, else the one whose card
   *  has the focus (reached with Tab, it has no mark yet). -1 while the focus is outside the grid. */
  private targetIndex(): number {
    if (this.hasActivePhoto()) return this.activeIndex();
    const focused = this.document.activeElement;
    const index = this.photoGrid()?.contains(focused) ? this.indexOfCard(focused) : -1;
    return this.store.photos()[index] ? index : -1;
  }

  private canActOnTarget(): boolean {
    return this.auth.isEdition() && (this.selectionCount() > 0 || this.targetIndex() >= 0);
  }

  /** The focused card for a command on the selection when nothing is selected; undefined for the selection itself. */
  private targetPaths(): string[] | undefined {
    return this.selectionCount() ? undefined : [this.store.photos()[this.targetIndex()].path];
  }

  private toggleHiddenPhotos(): void {
    if (this.canRestoreHidden()) this.store.restoreHidden();
    else this.showHiddenPhotos();
  }

  protected showHiddenPhotos(): void {
    if (this.setScopeKind()) this.showWholeSet();
    else this.store.showAllHidden();
  }

  /** Typing contexts and open dialogs keep their keys, and so
   *  does the slideshow: it is an inline overlay, not a MatDialog, so the dialog query cannot see it. */
  protected onGalleryShortcut(event: KeyboardEvent): void {
    if (this.parked || this.store.slideshowActive() || event.defaultPrevented) return;
    if (isCtrlOrCmd(event) && !isShortcutContextBlocked(event)) {
      const letter = chordLetter(event);
      if (letter === 'a' && !event.shiftKey && this.store.photos().length) {
        event.preventDefault(); this.selectAll(); return;
      }
      if (letter === 's' && event.shiftKey && !isImeOrRepeat(event) && this.canOpenStackFlow()) {
        event.preventDefault(); void this.quickStack(); return;
      }
    }
    if (!isPageShortcutBlocked(event)) runPageAction(event, this.keymap, this.viewActions);
  }

  protected focusCollectionSearch(): void {
    if (this.parked || this.router.currentNavigation?.() || this.destroyRef.destroyed) return;
    const focus = () => {
      if (this.parked || this.router.currentNavigation?.() || this.destroyRef.destroyed) return;
      const input = this.toolbarSearch()?.nativeElement;
      input?.focus(); input?.select();
    };
    if (this.compactCollectionControls() && !this.mediumCollectionControls() && !this.mobileSearchOpen()) {
      this.mobileSearchOpen.set(true);
      afterNextRender(focus, { injector: this.injector });
    } else focus();
  }

  protected readonly closeDisclosure = closeDetailsOnEscape;

  /** The Targets panel and the Actions menu would stack over the same corner: opening one closes the other. */
  protected closeSelectionDisclosures(): void {
    for (const disclosure of this.selectionDisclosures()) disclosure.nativeElement.open = false;
  }

  protected closeMobileSearch(event: Event): void {
    if (!this.compactCollectionControls() || this.mediumCollectionControls()) return;
    event.preventDefault(); event.stopPropagation();
    this.mobileSearchOpen.set(false);
    this.mobileSearchToggle()?.nativeElement.focus();
  }

  protected clearSearch(): void {
    this.cancelToolbarSearch();
    this.store.updateFilter('search', '');
  }

  /** Drop a pending toolbar search and show the committed one again. A timer
   *  that fired on a parked or destroyed gallery would rewrite whatever URL is
   *  showing by then (the photo page's) with gallery query params. */
  private cancelToolbarSearch(): void {
    if (this.searchTimeout) clearTimeout(this.searchTimeout);
    this.searchTimeout = null;
    const input = this.toolbarSearch()?.nativeElement;
    if (input) input.value = this.store.filters().search;
  }

  private setupResizeObserver(): void {
    const measureListRow = () => {
      const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
      if (Number.isFinite(rem) && rem > 0) this.rootFontSize.set(rem);
    };
    measureListRow();
    // Created first: a second observer would otherwise be the last constructed, and tests (and any
    // reader) take the last callback for the one that measures the content width.
    this.criteriaObserver = new ResizeObserver(entries => {
      if (this.parked) return;
      for (const entry of entries) this.collectionCriteriaHeight.set(entry.target.getBoundingClientRect().height);
    });
    this.resizeObserver = new ResizeObserver(entries => {
      // A parked gallery measures 0; keep its layout for the return.
      if (this.parked) return;
      measureListRow();
      const header = this.collectionHeader()?.nativeElement;
      const row = this.panelRow()?.nativeElement;
      for (const entry of entries) {
        if (header && entry.target === header) {
          this.collectionBarHeight.set(entry.target.getBoundingClientRect().height);
        } else if (row && entry.target === row) {
          // A parked gallery measures 0: its panels keep the widths they come back with.
          if (entry.contentRect.width > 0) this.panelRoom.set(Math.floor(entry.contentRect.width));
        } else this.containerWidth.set(Math.floor(entry.contentRect.width));
      }
      this.updateWindowPosition();
      // Not in here: a change to the layout inside its own observer makes the browser report a resize loop.
      const anchor = this.edgeAnchor;
      if (!anchor) return;
      requestAnimationFrame(() => this.holdEdgeAnchor(anchor));
      // The photos can still be getting narrower when the drawer has arrived: the hold ends once their width stays.
      if (anchor.held && this.edgeAnchorEnd !== null) this.keepAnchorDuring(false);
    });
    const row = this.panelRow()?.nativeElement;
    if (row) {
      this.panelRoom.set(row.clientWidth);
      this.resizeObserver.observe(row);
    }

    // Observe the sidenav-content area for width changes
    const content = document.querySelector('mat-sidenav-content');
    if (content) {
      // Measure now so the first frame is laid out for the real width, not after the observer's first tick.
      const style = getComputedStyle(content);
      const measured = Math.floor(content.clientWidth - (parseFloat(style.paddingLeft) || 0) - (parseFloat(style.paddingRight) || 0));
      if (measured > 0) this.containerWidth.set(measured);
      this.resizeObserver.observe(content);
    }
    const header = this.collectionHeader()?.nativeElement;
    if (header) {
      this.collectionBarHeight.set(header.getBoundingClientRect().height);
      this.resizeObserver.observe(header);
    }
    const criteria = this.collectionCriteria()?.nativeElement;
    if (criteria) {
      this.collectionCriteriaHeight.set(criteria.getBoundingClientRect().height);
      this.criteriaObserver.observe(criteria);
    }
  }

  onScrollReached(): void {
    if (this.store.hasMore() && !this.store.loading() && !this.store.initializing()) {
      this.store.nextPage().then(() => this.scrollDirective()?.recheck());
    }
  }

  // --- Keyboard navigation (roving focus over the photo grid) ---

  /** Index of the keyboard-focused photo; -1 when keyboard nav is inactive. */
  protected readonly activeIndex = signal(-1);

  /** Path of the photo the cursor is standing on, kept in step with the index.
   *
   *  The index on its own only means anything against the list that was on
   *  screen when it was set. A filter change that yields a result set of the
   *  same length or longer keeps it in bounds, so the marker quietly reframes
   *  an unrelated photo -- and that is where the next rating keystroke lands. */
  private readonly activePath = signal<string | null>(null);

  /** Move the cursor onto `index`, keeping the photo it means in step with it.
   *  -1 -- or any index past the end -- clears both. */
  private setCursor(index: number): void {
    this.cursorRevision++;
    this.keyboardRange = null;
    const path = this.store.photos()[index]?.path ?? null;
    this.activeIndex.set(index);
    this.activePath.set(path);
    // The mirror outlives a blur: a drop with the window unfocused (the user went to the agent) keeps it.
    if (path !== null) {
      this.store.focusedPath.set(path);
      this.openRail();
    } else if (document.hasFocus()) this.store.focusedPath.set(null);
  }

  /** Re-find the marked photo whenever the result set changes, so the cursor
   *  follows the photo rather than the slot, and drops to nothing once the
   *  photo is no longer in the results. The scan is O(n) over the result set,
   *  but it runs once per list change, not once per keystroke.
   *
   *  Only the list is tracked. The effect writes both cursor signals, so
   *  reading them tracked would make it re-run on its own writes. */
  private readonly cursorFollowsPhoto = effect(() => {
    const photos = this.store.photos();
    untracked(() => {
      const focused = this.store.focusedPath();
      if (focused !== null && !photos.some(p => p.path === focused)) this.store.focusedPath.set(null);
      const path = this.activePath();
      if (path === null) return;
      const at = photos.findIndex(p => p.path === path);
      if (at === this.activeIndex()) return;
      this.activeIndex.set(at);
      if (at < 0) this.activePath.set(null);
    });
  });

  /** A new pin (or the pin ending) is a different list: the photo the docked rail holds and the
   *  keyboard cursor belong to the previous view, so both are dropped. The first run is skipped --
   *  mounting over an existing pin has nothing to reset -- and a filter reload that leaves the
   *  pin null does not notify. setCursor only writes signals; it never moves DOM focus. */
  private readonly resetOnPinChange = (() => {
    let previous: string[] | null | undefined;
    return effect(() => {
      const pin = this.store.pinnedPaths();
      untracked(() => {
        const first = previous === undefined;
        const changed = pin !== previous;
        previous = pin;
        if (first || !changed) return;
        this.setCursor(-1);
        this.focusedCard = null;
        this.dropHeldPhoto();
      });
    });
  })();

  /** Drop the cursor when focus genuinely leaves a grid.
   *
   *  The cards fade everything that is not the current photo, so a marker left
   *  standing while focus sits in the filter sidebar or a dialog dims the whole
   *  gallery for a keyboard that is no longer listening -- and a mouse-only
   *  user, who never puts focus back into a grid, would carry that from their
   *  first click to the end of the session.
   *
   *  Two destinations do not count as leaving. Another card in the same grid is
   *  the cursor moving, not going away. The selection action bar is where Clear
   *  lives, and `clearSelection` has to be able to hand focus back to the marked
   *  card afterwards, so the bar is excluded by name. The overlay container is
   *  the photo context menu taking focus, which is not leaving either, and the side panels and
   *  their handles are where the held photo is read and filtered around. A null relatedTarget --
   *  focus dropped to the body, or out to the browser chrome -- does count. */
  protected onGridFocusOut(event: FocusEvent): void {
    const next = event.relatedTarget as HTMLElement | null;
    if (next?.closest('[role="grid"], [data-photo-collection], [data-collection-header], [data-selection-bar], [data-details-rail], [data-side-panel], .cdk-overlay-container')) return;
    // Nothing else is about to be drawn, so the card was left, not taken out: the focus does not come back to it.
    if (this.drawn.photos === this.store.photos() && this.drawn.rows === this.rowsModel()) this.focusedCard = null;
    this.setCursor(-1);
  }

  /** The card that has the focus, as the last render left it, with the list and the rows it stood in. `noScroll`: it
   *  was taken out while the panels moved, so the focus that goes back to it leaves the photos where they are. */
  private focusedCard: { focus: Element; index: number; marked: boolean; revision: number; photos: Photo[]; rows: GalleryRow[]; noScroll?: boolean } | null = null;
  /** The list and the rows on screen: the signals may already hold the next ones when a card takes the focus. */
  private drawn: { photos: Photo[]; rows: GalleryRow[] } = { photos: [], rows: [] };

  protected onFocusIn(): void {
    this.noteFocusedCard();
    this.saveCurrentHistoryPosition();
  }

  private noteFocusedCard(): boolean {
    const focus = this.document.activeElement;
    const index = this.indexOfCard(focus);
    if (!this.drawn.photos[index] || !this.noticeHost()?.nativeElement.contains(focus)) return false;
    this.focusedCard = { focus: focus!, index, marked: this.activeIndex() === index, revision: this.cursorRevision, ...this.drawn };
    return true;
  }

  /** Drawing the grid again (another filter, layout or width) takes the focused card out of the page, and the
   *  keyboard with it. The focus goes back to the same photo, or to the nearest one left when that photo is
   *  gone now. It does not when the rows are the same: then the card was scrolled away, or left with the mouse.
   *  While `edgeAnchor` holds a photo in its place, the focus does not scroll, and waits for a card that is not drawn. */
  private readonly keepsCardFocus = afterEveryRender(() => {
    this.drawn = { photos: this.store.photos(), rows: this.rowsModel() };
    if (this.noteFocusedCard() || !this.focusedCard) return;
    const card = this.focusedCard;
    const unfocused = this.document.activeElement === this.document.body;
    // Not every browser blurs a card that is taken out, which clears the marker: `onGridFocusOut`.
    if (unfocused && !card.focus.isConnected && !this.parked && this.cursorRevision === card.revision) this.setCursor(-1);
    const dropped = unfocused && (card.photos !== this.drawn.photos || card.rows !== this.drawn.rows);
    // More photos at the end leave the photo where it is. In another list, the focus scrolls to it as ever.
    const samePlace = this.drawn.photos[card.index]?.path === card.photos[card.index].path;
    card.noScroll = samePlace && (card.noScroll || dropped && this.edgeAnchor !== null);
    const waits = this.store.loading() || (card.noScroll && this.edgeAnchor !== null && !this.cardHost(card.index));
    if (dropped && !this.parked && waits) return;
    this.focusedCard = null;
    if (!dropped || this.parked) return;
    // Not within the render: the focus has listeners, and what they change is drawn by the next one.
    queueMicrotask(() => {
      const next = this.nearestLeft(card.photos, card.index);
      if (next < 0 || this.destroyRef.destroyed || this.document.activeElement !== this.document.body) return;
      if (card.noScroll && !this.cardHost(next)) return;
      const path = this.store.photos()[next].path;
      // The browser blurs the card that is taken out, which clears the marker: `onGridFocusOut`. If that is
      // all that happened, a decision being saved goes on: `focusKept` checks that its photo has the focus.
      const onlyBlurred = this.activeIndex() < 0 && this.cursorRevision === card.revision + 1;
      if (card.marked && (this.activeIndex() !== next || this.activePath() !== path)) this.setCursor(next);
      if (onlyBlurred) this.cursorRevision = card.revision;
      this.focusCard(next, !card.noScroll);
    });
  });

  /** Where the photo that was at `index` of `before` is now. When it is gone: where the frame left of its burst
   *  is if bursts are hidden, else the photo that stood nearest to it, else the last one. -1 in an empty view. */
  private nearestLeft(before: Photo[], index: number): number {
    const photos = this.store.photos();
    const at = new Map(photos.map((photo, position) => [photo.path, position]));
    const same = at.get(before[index].path);
    if (same !== undefined) return same;
    const burst = this.burstFramesVisible() ? null : before[index].burst_group_id ?? null;
    const lead = burst === null ? -1 : photos.findIndex(photo => photo.burst_group_id === burst);
    if (lead >= 0) return lead;
    for (let distance = 1; distance < before.length; distance++) {
      const near = at.get(before[index + distance]?.path) ?? at.get(before[index - distance]?.path);
      if (near !== undefined) return near;
    }
    return Math.min(index, photos.length - 1);
  }

  /** Whether the cursor is actually standing on a photo that is on screen.
   *
   *  The cards fade everything that is not the current photo, so this has to be
   *  false in both of the cases where there is nothing to leave at full
   *  strength: before the cursor has ever moved (-1), and after a filter change
   *  has left it pointing past the end of a shorter result set. Either one
   *  would otherwise render the whole grid dimmed with nothing marked.
   *
   *  `cursorFollowsPhoto` normally resolves the second case to -1 outright, but
   *  it runs when effects are flushed; this reads straight off the signals, so
   *  it also covers the frame in between. */
  protected readonly hasActivePhoto = computed(() =>
    this.activeIndex() >= 0 && this.activeIndex() < this.store.photos().length);

  /** The one card in the page's tab order: the cursor's card, else the first. Arrow keys do the rest. */
  protected readonly tabStopPath = computed(() =>
    (this.hasActivePhoto() ? this.store.photos()[this.activeIndex()] : this.store.photos()[0])?.path ?? null);

  /** What the docked rail shows: the current photo while there is one, so
   *  crossing other cards on the way to the rail cannot retarget it, and the
   *  last hovered/clicked photo otherwise. */
  protected readonly panelPhoto = computed(() =>
    this.hasActivePhoto() ? this.store.photos()[this.activeIndex()] : this.tooltipPhoto());

  /** The rail's Deselect: drop the current photo, and with it the lock and the
   *  dimming, and take it out of the batch selection its click put it in.
   *  The rail keeps showing it until the next hover rather than jumping to
   *  whichever card the pointer crossed last. */
  protected releasePanel(deselect = true): void {
    const photo = this.panelPhoto();
    if (!this.hasActivePhoto() || !photo) return;
    this.tooltipPhoto.set(photo);
    // Same rule as IsSelectedPipe: a view-scoped selection is "all but excluded".
    const selected = this.viewScoped()
      ? !this.excludedPaths().has(photo.path)
      : this.selectedPaths().has(photo.path);
    if (selected && deselect) this.store.toggleSelection(photo);
    this.setCursor(-1);
  }

  protected deselectFromRail(): void {
    const index = this.railPhotoIndex();
    this.releasePanel();
    this.railOpen.set(false);
    this.focusAfterRail(index);
  }

  /** Where in the results the photo the rail holds sits: the cursor's, else the hovered one's; -1 when it left them. */
  private railPhotoIndex(): number {
    if (this.hasActivePhoto()) return this.activeIndex();
    const held = this.tooltipPhoto();
    return held ? this.indexOfPath(held.path) : -1;
  }

  /** The rail is closing with focus inside it: hand focus to the card of the photo it held, or, when that
   *  card is not in the DOM, to the photo collection itself, so it never drops to the page body. */
  private focusAfterRail(index: number): void {
    this.focusCard(index, false);
    if (document.activeElement?.closest('app-photo-card')) return;
    this.photoGrid()?.focus({ preventScroll: true });
  }

  /** Escape: with the docked rail, first what Deselect does -- the held photo,
   *  its frame and the dimming go -- then, as everywhere, the rest of the selection.
   *  A view-scoped selection is cleared even when the release emptied it (one photo in
   *  view), so the store does not keep a view scope with a leftover exclusion set. */
  private escapeSelection(): void {
    if (this.panelMode()) this.releasePanel();
    if (this.selectionCount() || this.viewScoped()) this.clearSelection();
  }

  /** Escape in the filters of the drawer closes it, and Material keeps the key there. While a list of theirs is
   *  open the key is for that list, which hears it only further up the page: the drawer lets this one pass. */
  protected onDrawerFiltersEscape(event: Event): void {
    const drawer = this.filterDrawer();
    if (!drawer || !(event.target as Element).closest('[aria-haspopup][aria-expanded="true"]')) return;
    drawer.disableClose = true;
    setTimeout(() => { drawer.disableClose = this.detailsRailVisible(); });
  }

  /** Escape from inside the rail. The drawer is kept open by `disableClose` while the
   *  rail occupies it (it would otherwise close and be reopened by the open/close
   *  effect, a flicker and a focus jump); propagation is left alone so an open
   *  tooltip's overlay handler still closes. The rail goes with the release, so focus
   *  moves back to the gallery rather than dropping to the body. */
  protected onRailEscape(event: Event): void {
    event.preventDefault();
    const index = this.railPhotoIndex();
    this.escapeSelection();
    this.railOpen.set(false);
    this.focusAfterRail(index);
  }

  /** Escape on the handle of the details does what it does inside them (`onRailEscape`). The filters stay open on it
   *  and let it through: an open list, menu or calendar of theirs closes on it, and hears it
   *  only further up the page than this. */
  protected onPanelEscape(panel: GalleryPanel, event: Event): void {
    if (panel === 'details' && !event.defaultPrevented) this.onRailEscape(event);
  }

  /** Columns per row in grid mode (mirrors the CSS auto-fill column math). */
  private gridColumns(): number {
    const width = this.containerWidth() - (this.isDesktop() ? 32 : 16);
    return gridColumnCount(width, this.cardWidth(), GalleryComponent.ROW_GAP, this.isDesktop(), this.effectiveHideDetails() ? MOBILE_MIN_COLUMNS : MOBILE_DETAILS_MIN_COLUMNS);
  }

  /** The photo in the column of `index` in another row, or in that row's last column when it is shorter. */
  private sameColumn(index: number, from: GalleryRow, to: GalleryRow): number {
    return to.startIndex + Math.min(index - from.startIndex, to.photos.length - 1);
  }

  /** Vertical step for the active index: grid = ±columns, mosaic = same offset in adjacent row. */
  private verticalTarget(index: number, dir: 1 | -1): number {
    const count = this.store.photos().length;
    if (this.listMode()) return Math.max(0, Math.min(count - 1, index + dir));
    if (this.effectiveGalleryMode() === 'grid' && !this.virtualOn()) {
      const next = index + dir * this.gridColumns();
      return Math.max(0, Math.min(count - 1, next));
    }
    const rows = this.virtualOn() ? this.rowsModel() : this.mosaicRows();
    const rowIdx = rows.findIndex(r => index >= r.startIndex && index < r.startIndex + r.photos.length);
    if (rowIdx < 0) return index;
    const targetRow = rows[rowIdx + dir];
    if (!targetRow) return index;
    return this.sameColumn(index, rows[rowIdx], targetRow);
  }

  /** One screen of rows from the active index, in the same column. */
  private pageTarget(index: number, dir: 1 | -1): number {
    const rows = this.rowsModel();
    const at = rows.findIndex(row => index < row.startIndex + row.photos.length);
    if (at < 0) return this.verticalTarget(index, dir);
    const gap = GalleryComponent.ROW_GAP;
    const room = (this.viewportH() || 900) - this.collectionHeaderHeight();
    let to: number;
    if (this.effectiveGalleryMode() === 'grid' && !this.effectiveHideDetails()) {
      // The model only estimates the text under these cards, so measure one.
      const height = this.cardHost(index)?.offsetHeight || rows[at].height;
      const count = Math.max(1, Math.floor((room + gap) / (height + gap)));
      to = Math.max(0, Math.min(rows.length - 1, at + dir * count));
    } else to = rowOneScreenAway(rows, at, dir, room, gap);
    // The end of what is loaded, not of the results: have the rest ready for the next press.
    if (dir > 0 && to === rows.length - 1) this.onScrollReached();
    return this.sameColumn(index, rows[at], rows[to]);
  }

  /** The run Shift+arrows is selecting: where it started, the selection it added to, and the one it left. */
  private keyboardRange: { start: string; base: ReadonlySet<string>; selection: ReadonlySet<string> } | null = null;

  /** Makes the selection reach from the start of the run to `to`, so that going back takes photos out again.
   *  A whole-view selection already holds every photo. */
  private extendSelection(from: number, to: number): GalleryComponent['keyboardRange'] {
    if (this.viewScoped()) return null;
    const photos = this.store.photos();
    let range = this.keyboardRange;
    // Anything else that changed the selection ended the run.
    if (!range || range.selection !== this.selectedPaths() || this.indexOfPath(range.start) < 0) {
      range = { start: photos[from].path, base: this.selectedPaths(), selection: this.selectedPaths() };
    }
    const start = this.indexOfPath(range.start);
    const run = photos.slice(Math.min(start, to), Math.max(start, to) + 1);
    this.store.restoreSelection([...range.base, ...run.map(photo => photo.path)]);
    return { ...range, selection: this.selectedPaths() };
  }

  /** Named by its attribute: the tag rules of the filter sidebar have the role of a grid too. */
  private photoGrid(): HTMLElement | null {
    return this.noticeHost()?.nativeElement.querySelector<HTMLElement>('[data-photo-collection]') ?? null;
  }

  /** The photo index of the card an event came from (`data-pidx`), -1 when it came from none. */
  private indexOfCard(target: EventTarget | null): number {
    const raw = (target as HTMLElement | null)?.closest?.('[data-pidx]')?.getAttribute('data-pidx');
    const parsed = raw == null ? NaN : Number(raw);
    return Number.isInteger(parsed) && parsed >= 0 ? parsed : -1;
  }

  /** The first photo below the header, where the keys that move start while no card has the focus. */
  private firstOnScreen(): number {
    const anchor = this.visibleAnchor(this.collectionHeaderHeight());
    return anchor ? this.indexOfPath(anchor.path) : 0;
  }

  protected onGridKeydown(event: KeyboardEvent): void {
    // Focus stays on the card for a moment after a dialog opens: a key typed then is the dialog's.
    if (isShortcutContextBlocked(event)) return;
    const photos = this.store.photos();
    if (!photos.length) return;
    // -1 when the grid itself has the focus: a decision acts on no photo then.
    const current = this.activeIndex() >= 0 ? this.activeIndex() : this.indexOfCard(event.target);
    const index = current >= 0 ? current : this.firstOnScreen();
    let next: number | null = null;

    switch (event.key) {
      case 'ArrowRight': next = Math.min(photos.length - 1, index + 1); break;
      case 'ArrowLeft': next = Math.max(0, index - 1); break;
      case 'ArrowDown': next = this.verticalTarget(index, 1); break;
      case 'ArrowUp': next = this.verticalTarget(index, -1); break;
      case 'Home': next = 0; break;
      case 'End': next = photos.length - 1; break;
      case 'PageDown':
      case 'PageUp':
        // With Ctrl or Cmd they switch browser tabs.
        if (isCommandChord(event)) return;
        next = this.pageTarget(index, event.key === 'PageDown' ? 1 : -1);
        break;
      case 'Escape':
        // A click-opened tooltip — and the panel place's floating fallback where
        // the rail cannot dock — is the innermost layer: close it before touching the selection.
        if ((this.tooltipMode() === 'click' || (this.tooltipMode() === 'panel' && !this.panelMode())) && this.tooltipPhoto()) {
          event.preventDefault();
          this.hideTooltip();
          return;
        }
        if (this.selectionCount() || (this.panelMode() && this.hasActivePhoto())) {
          event.preventDefault();
          this.escapeSelection();
        }
        return;
      default:
        this.handleRatingKey(event, photos, current);
        return;
    }

    event.preventDefault();
    const range = event.shiftKey ? this.extendSelection(index, next) : null;
    this.setCursor(next);
    this.keyboardRange = range;
    this.focusCard(next);
  }

  /** Rate-and-advance shortcuts on the focused card: 1-5 set stars, the mapped
   *  reject key (or 0) rejects, the mapped favourite and keep keys. */
  private handleRatingKey(event: KeyboardEvent, photos: Photo[], index: number): void {
    if (isPageShortcutBlocked(event) || isImeOrRepeat(event) || !photos[index] || !this.canDecide()) return;
    const decision = this.decisionFor(event);
    if (decision === null) return;
    event.preventDefault();
    this.decideOnCard(decision, photos, index);
  }

  private decisionFor(event: KeyboardEvent): number | 'keep' | 'reject' | 'favourite' | null {
    if (event.key >= '1' && event.key <= '5') return Number(event.key);
    if (this.keymap.matches(event, 'keep')) return 'keep';
    if (event.key === '0' || this.keymap.matches(event, 'reject')) return 'reject';
    return this.keymap.matches(event, 'favourite') ? 'favourite' : null;
  }

  /** Edition-only and gated on the rating-controls feature flag, mirroring the card's own template guards. */
  private canDecide(): boolean {
    return !this.parked && !this.router.currentNavigation?.() && !this.store.slideshowActive()
      && this.auth.isEdition() && !!this.store.config()?.features?.show_rating_controls;
  }

  /** Writes a decision on one card. A star rating (a number), a keep and a reject can move on to the
   *  next card once saved; a favorite stays put, as it is a tag-like toggle. */
  private decideOnCard(decision: number | 'keep' | 'reject' | 'favourite', photos: Photo[], index: number): void {
    const photo = photos[index];
    let write: () => Promise<unknown>;
    if (typeof decision === 'number') {
      write = () => this.store.setRating(photo.path, decision);
    } else if (decision === 'keep') {
      write = () => this.selectionActions.reviewSingle(photo.path, 'kept');
    } else if (decision === 'reject') {
      // On a card inside a multi-photo selection, reject the whole selection
      // (with Undo), the same rule the context menu uses to offer its bulk items.
      if (this.inMultiSelection(photo.path)) {
        // One batch at a time: a second press while the first saves would snapshot
        // the already-rejected state, and its Undo would then restore nothing.
        if (this.keyboardDecisionPending) return;
        this.keyboardDecisionPending = true;
        void this.selectionActions.batchReject().finally(() => { this.keyboardDecisionPending = false; });
        return;
      }
      write = () => this.store.toggleRejected(photo.path);
    } else {
      if (!this.keyboardDecisionPending) void this.store.toggleFavorite(photo.path);
      return;
    }
    if (this.keyboardDecisionPending || (this.store.loading() && !this.store.isPageAppending())) return;
    const token = this.auth.token;
    const query = () => JSON.stringify({ ...this.store.filters(), page: 1 });
    const filters = query();
    const cursor = this.cursorRevision;
    const focused = this.document.activeElement;
    // Drawing the grid again replaces the card, and the focus is on the page or back on that photo: on the
    // tile, as a button of the card has the focus only when the user went there.
    const focusKept = () => {
      const now = this.document.activeElement;
      const card = now?.closest<HTMLElement>('[data-pidx]');
      return focused === now || focused instanceof HTMLElement && !focused.isConnected
        && (now === this.document.body || !!card && cardTile(card) === now && this.store.photos()[this.indexOfCard(card)]?.path === photo.path);
    };
    const advance = this.reviewNavigation.capture();
    const guard = this.staleness.create(this.destroyRef, { track: 'status', valid: () =>
      !this.parked && token === this.auth.token && filters === query() && cursor === this.cursorRevision && focusKept() });
    this.keyboardDecisionPending = true;
    void this.liveAnnouncer.announce(this.i18n.t(I18N.ui.buttons.saving));
    void (async () => {
      try {
        const accepted = await write();
        if (!accepted || !guard.current() || this.store.loading() || this.store.loadError()) return;
        if (advance()) this.focusAfterDecision(photos, index);
        else {
          // Keep the rated photo, even after a sort rebuild moved its DOM node.
          // If filtering removed it, repair at its former position without an extra skip.
          const at = this.store.photos().findIndex(item => item.path === photo.path);
          this.moveOnTo(at >= 0 ? at : Math.min(index, this.store.photos().length - 1));
        }
      } finally {
        this.keyboardDecisionPending = false;
        guard.dispose();
      }
    })();
  }

  /** True when `path` is selected and the selection holds more than one photo. */
  private inMultiSelection(path: string): boolean {
    return this.selectionCount() >= 2 && isPathSelected(path, this.viewScoped(), this.selectedPaths(), this.excludedPaths());
  }

  private focusAfterDecision(photos: Photo[], index: number): void {
    const nextIndex = this.store.photos().findIndex(p => p.path === photos[index + 1]?.path);
    this.moveOnTo(nextIndex >= 0 ? nextIndex : Math.min(index, this.store.photos().length - 1));
  }

  /** Marks the photo a decision goes on to, and gives it the focus. When the decision has changed the list, the
   *  focus waits until the new one is drawn: the cards on screen are still those of the old list. */
  private moveOnTo(index: number): void {
    const path = this.store.photos()[index]?.path;
    if (path === undefined) return;
    this.setCursor(index);
    if (this.drawn.photos === this.store.photos()) { this.focusCard(index); return; }
    afterNextRender(() => {
      const at = this.indexOfPath(path);
      const now = this.document.activeElement;
      if (at < 0 || this.parked || now !== this.document.body && !this.photoGrid()?.contains(now)) return;
      this.setCursor(at);
      this.focusCard(at);
    }, { injector: this.injector });
  }

  /** Focus a card by photo index; if windowed out of the DOM, scroll its row
   * into view first and try again once the window has rendered it, `retries`
   * times at most; then clear the marker.
   *
   * The tile inside the card takes the focus -- it is what carries the tabindex
   * -- but the card itself is what gets scrolled: `scroll-margin` does not
   * inherit, and the clearance that lifts the current photo out from under the
   * action bar is declared on the card host. Asking the tile would ask an
   * element that has none.
   *
   * `scroll = false` places focus without moving the viewport, and gives up on
   * a card that is not in the DOM rather than paging it in. */
  private focusCard(index: number, scroll = true, retries = 2): void {
    const host = this.cardHost(index);
    if (host) {
      // Native focus scrolls toward the center first. Own the scroll once,
      // below, so moving the cursor cannot jump out and back into position.
      cardTile(host).focus({ preventScroll: true });
      if (scroll) host.scrollIntoView({ block: 'nearest' });
      return;
    }
    if (!scroll || !this.virtualOn()) return;
    // The layout changed each time. Without the marker, the keys do not act on a photo that is not on screen.
    if (!retries) { this.setCursor(-1); return; }
    const row = this.rowsModel().find(r =>
      index >= r.startIndex && index < r.startIndex + r.photos.length);
    const content = this.scrollContent();
    if (!row || !content) return;
    // The rows may have changed since the last scroll, and with them the length of the page.
    this.updateWindowPosition();
    // row.offset is relative to the rows host - convert to viewport scrollTop
    const absolute = content.measureScrollOffset('top') + row.offset - this.relScrollTop();
    // Scrolling takes the card that has the focus out of the page, and its blur would clear the marker:
    // the grid has the focus until the other card is drawn.
    if (this.document.activeElement?.closest('[data-pidx]')) this.photoGrid()?.focus({ preventScroll: true });
    content.scrollTo({ top: Math.max(0, absolute) });
    const revision = this.cursorRevision;
    const path = this.store.photos()[index]?.path;
    const owner = this.auth.identity();
    const url = this.router.url;
    const focused = this.document.activeElement;
    // A field that takes the focus meanwhile keeps it: what is typed there must not reach the photos.
    const focusFree = () => {
      const now = this.document.activeElement;
      return now === focused || now === this.document.body || !!this.photoGrid()?.contains(now);
    };
    const current = () => !this.destroyRef.destroyed && !this.parked && !this.router.currentNavigation?.()
      && this.cursorRevision === revision && this.auth.identity() === owner && this.router.url === url
      && this.store.photos()[index]?.path === path && focusFree();
    requestAnimationFrame(() => {
      if (!current()) return;
      this.updateWindowPosition();
      requestAnimationFrame(() => { if (current()) this.focusCard(index, true, retries - 1); });
    });
  }

  /** Track scrolling: scroll-to-top button + virtual window position. */
  private setupScrollTracking(): void {
    const content = this.scrollContent();
    if (!content) return;
    let rafPending = false;
    content.elementScrolled()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() => {
        this.lastScrollTop = content.measureScrollOffset('top');
        this.showScrollTop.set(this.lastScrollTop > 800);
        this.saveCurrentHistoryPosition();
        if (!rafPending) {
          rafPending = true;
          requestAnimationFrame(() => {
            rafPending = false;
            this.updateWindowPosition();
            this.saveCurrentHistoryPosition(true);
          });
        }
      });
    requestAnimationFrame(() => this.updateWindowPosition());
  }

  /** Smoothly scroll the gallery content back to the top. */
  protected scrollToTop(): void {
    this.scrollContent()?.scrollTo({ top: 0, behavior: 'smooth' });
  }
}
