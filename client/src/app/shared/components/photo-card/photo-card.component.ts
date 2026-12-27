import { PhotoListExtraComponent } from './photo-list-extra.component';
import { I18nService } from '../../../core/services/i18n.service';
import { i18nKeys } from '../../../core/i18n/keys';
import { sortLabelKey } from '../../utils/sort-label';
import { Component, computed, effect, inject, input, output, signal, untracked, viewChildren, ChangeDetectionStrategy } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltip, MatTooltipModule } from '@angular/material/tooltip';
import { MatMenuModule, MatMenuTrigger } from '@angular/material/menu';
import { TagNavigation } from '../../models/tag-navigation';
import { Photo } from '../../models/photo.model';
import { TranslatePipe } from '../../pipes/translate.pipe';
import { ThumbnailUrlPipe, PersonThumbnailUrlPipe, STORED_THUMBNAIL_EDGE } from '../../pipes/thumbnail-url.pipe';
import { FaceFallbackDirective } from '../../directives/face-fallback.directive';
import { SharedAlbumMediaScope } from '../../utils/shared-album-media';
import { SequenceOverrideBadgeKeyPipe } from '../../pipes/sequence-kind.pipe';
import { PhotoSetKindIconPipe, PhotoSetKindBestLabelPipe } from '../../pipes/photo-set-kind.pipe';
import { CARD_ACTION_META, CardActionId, CardActionsConfig, CardSetKind, DEFAULT_CARD_ACTIONS } from './card-actions';
import { FixedPipe } from '../../pipes/fixed.pipe';
import { CaptureDatePipe } from '../../pipes/capture-date.pipe';
import { TimestampPipe } from '../../pipes/timestamp.pipe';
import { ShutterSpeedPipe } from '../../pipes/shutter-speed.pipe';
import { SortScorePipe, sortScoreColumn } from '../../pipes/score.pipes';
import { SortPersonsPipe } from '../../pipes/sort-persons.pipe';
import { closeOverlayDirectives } from '../../utils/overlays';
import { MetricDistribution, topPercentOf } from '../../utils/metric-distribution';
import { KeyboardMappingService } from '../../../core/services/keyboard-mapping.service';
import { FaceFocusOverlayComponent } from './face-focus-overlay.component';

interface AppConfig {
  quality_thresholds?: { excellent: number; great: number; good: number };
  features?: {
    show_similar_button?: boolean;
    show_rating_controls?: boolean;
    show_critique?: boolean;
    show_embed_metadata?: boolean;
  };
  badges?: Partial<BadgeVisibility>;
  clipping?: { badge_percent?: number };
}

/** Which card badges are drawn, from `viewer.badges`. */
export interface BadgeVisibility {
  favorite: boolean;
  star_rating: boolean;
  rejected: boolean;
  sequence_kind: boolean;
  sequence_override_pending: boolean;
  stack: boolean;
  keeper_hint: boolean;
  best_of_burst: boolean;
  clipping_highlight: boolean;
  clipping_shadow: boolean;
}

/** Every badge that predates the config block stays on, so an install that
 *  says nothing about badges looks exactly as it did. Shadow clipping is the
 *  one default-off badge: crushed blacks are routinely deliberate. */
export const DEFAULT_BADGE_VISIBILITY: BadgeVisibility = {
  favorite: true,
  star_rating: true,
  rejected: true,
  sequence_kind: true,
  sequence_override_pending: true,
  stack: true,
  keeper_hint: true,
  best_of_burst: true,
  clipping_highlight: true,
  clipping_shadow: false,
};

const DEFAULT_CLIPPING_BADGE_PERCENT = 5;

const FILE_STATE_ICONS: Record<NonNullable<Photo['file_state']>, string> = {
  trashed: 'delete', moved: 'drive_file_move', missing: 'cloud_off',
};

@Component({
  selector: 'app-photo-card',
  standalone: true,
  host: {
    '[attr.role]': "listMode() ? 'listitem' : 'gridcell'",
    // Room for the scrollIntoView the grid's keyboard cursor performs on the
    // card it lands on. That call asks for `block: 'nearest'`, which is the
    // least scrolling that brings an edge of the card to an edge of the
    // scrollport and which takes no account of anything drawn over it -- and
    // the gallery floats a selection card over the bottom-left of the grid for
    // as long as anything is selected, which is exactly when the arrow keys are
    // in use. Arrowing downward therefore parked the current card underneath
    // it, star-rating badge and all, that badge sitting in the bottom-left
    // corner. The clearance is sized for the tallest case the card reaches:
    // three wrapped rows of 36px icon buttons plus the view-scope offer row, its
    // gaps, padding, border and 16px bottom margin (about 182px), plus the 6px
    // the marker's own outline occupies outside the card. That is why this is
    // 12rem (192px). One value rather than a binding on whether the card is up:
    // scroll-margin is inert until something calls scrollIntoView, and the only
    // caller runs synchronously inside the keydown handler, ahead of the change
    // detection that would have to apply a conditional class. The top asks for
    // nothing but that same outline kept off the scrollport's edge, since
    // nothing in the shell is fixed or sticky above the grid.
    class: 'min-w-0 scroll-mt-2 scroll-mb-48',
    // The current-photo marker stays separate from batch selection.
    // Both sit on the host rather than on the overflow-hidden tile below. The
    // host's outline reaches the 8px gutter, the only place a frame is
    // not competing with the photograph for contrast: a line on the tile's edge
    // loses to skin tones and blurred background, which is what the 2px
    // selection ring already demonstrates. offset-2 plus 4px lands it entirely
    // on the page background, 2px clear of the next card.
    '[class.outline-4]': 'isActive()',
    '[class.outline-[var(--mat-sys-tertiary)]]': 'isActive()',
    '[class.outline-offset-2]': 'isActive()',
    // Rounds the corners of the offset outline, which follows the host's radius
    // rather than the tile's, so it does not cut square corners past the tile.
    '[class.rounded-lg]': 'isActive()',
    // The hosts are flex/grid items, so this applies without positioning them.
    // Well under the action bar (z-50) and the scroll-to-top button (z-40).
    '[class.z-10]': 'isActive()',
  },
  imports: [PhotoListExtraComponent,
    FaceFocusOverlayComponent,
    MatIconModule,
    MatButtonModule,
    MatTooltipModule,
    MatMenuModule,
    TranslatePipe,
    ThumbnailUrlPipe,
    SequenceOverrideBadgeKeyPipe,
    PhotoSetKindIconPipe,
    PhotoSetKindBestLabelPipe,
    PersonThumbnailUrlPipe, FaceFallbackDirective,
    FixedPipe,
    CaptureDatePipe,
    TimestampPipe,
    ShutterSpeedPipe,
    SortScorePipe,
    SortPersonsPipe,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div
      role="button"
      [attr.tabindex]="tabStop() ? 0 : -1"
      class="relative rounded-sm overflow-hidden cursor-pointer bg-[var(--mat-sys-surface-container-lowest)] h-full focus-visible:outline-2 focus-visible:outline-[var(--mat-sys-primary)] focus-visible:outline-offset-2"
      [class]="listMode() ? '@container' : ''"
      [class.aspect-square]="!listMode() && hideDetails() && !mosaicMode() && !naturalFit()"
      [style.aspect-ratio]="naturalFit() ? ((photo().image_width || 1) + ' / ' + (photo().image_height || 1)) : null"
      [class.ring-2]="isSelected()"
      [class.ring-[var(--mat-sys-primary)]]="isSelected()"
      [class.md:hover:ring-2]="!isSelected()"
      [class.md:hover:ring-[var(--mat-sys-outline-variant)]]="!isSelected()"
      [attr.aria-label]="photo().keeper_hint?.has_better ? photo().filename + ', ' + ('culling.reason.better_shot' | translate) : photo().filename"
      [attr.aria-pressed]="clickOpens() ? null : isSelected()"
      [attr.aria-describedby]="listMode() ? listMetadataId : null"
      [attr.aria-current]="isActive() ? 'true' : null"
      (click)="onSelect($event)"
      (keydown.enter)="onKeyOpen($event)"
      (keydown.space)="onKeySelect($event)"
      (dblclick)="onDblClick($event)"
      (mouseenter)="onMouseEnter($event)"
      (mouseleave)="onMouseLeave()"
    >
      @if (listMode()) {
        <div data-metadata-row [id]="listMetadataId" class="grid h-full min-w-0 grid-cols-[4.5rem_minmax(0,1fr)_auto] items-center gap-3 border-b border-[var(--mat-sys-outline-variant)] p-2 @[36rem]:grid-cols-[4.5rem_minmax(0,2fr)_9rem_auto] @[60rem]:grid-cols-[4.5rem_minmax(0,2fr)_9rem_minmax(0,1fr)_minmax(0,1fr)_auto] @[80rem]:grid-cols-[4.5rem_minmax(0,2fr)_9rem_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.4fr)_auto] @[100rem]:grid-cols-[4.5rem_minmax(0,2fr)_9rem_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.4fr)_minmax(0,1.6fr)_auto]">
          <div class="relative h-[4.5rem] w-[4.5rem]">
            <img [src]="photo().path | thumbnailUrl:160:photo().preview_revision:sharedAlbum()" alt="" loading="lazy" decoding="async" class="h-full w-full object-contain bg-[var(--mat-sys-surface-container)]" />
            @if (isSelected()) { <mat-icon aria-hidden="true" class="absolute -left-1 -top-1 !text-[var(--mat-sys-primary)]">check_box</mat-icon> }
          </div>
          <div class="min-w-0 text-sm leading-5">
            <div class="truncate font-medium" [title]="photo().filename">{{ photo().filename }}</div>
            @if (currentSort() !== 'date_taken') {
              <div data-list-capture-date class="line-clamp-2 text-xs text-[var(--mat-sys-on-surface-variant)]" [title]="listCaptureDate() | captureDate: locale()">
                <span class="@[24rem]:hidden">{{ listCaptureDate() ? (listCaptureDay() | captureDate: locale()) : (I18N.gallery.no_capture_date | translate) }}</span>
                <span class="hidden @[24rem]:inline">{{ listCaptureDate() ? (listCaptureDate() | captureDate: locale()) : (I18N.gallery.no_capture_date | translate) }}</span>
              </div>
            }
            <div class="flex min-w-0 items-center gap-1 overflow-hidden text-xs text-[var(--mat-sys-on-surface-variant)]">
              @if (photo().stack_id) { <span class="!touch-auto inline-flex items-center gap-1" [matTooltip]="I18N.photoCard.stack_set | translate" [attr.aria-label]="I18N.photoCard.stack_set | translate"><mat-icon class="!h-4 !w-4 !text-base">layers</mat-icon>{{ photo().stack_count }}</span> }
              @if (collapsedSetKind()) { <span class="!touch-auto min-w-0 truncate" [matTooltip]="listGroupLabel() | translate" [attr.aria-label]="listGroupLabel() | translate">{{ listGroupLabel() | translate }}</span> }
              @if (photo().is_favorite) { <mat-icon class="!touch-auto !h-4 !w-4 !text-base" [matTooltip]="I18N.rating.favorite | translate" [attr.aria-label]="I18N.rating.favorite | translate">favorite</mat-icon> }
            </div>
          </div>
          <div data-list-sort class="min-w-0 whitespace-nowrap text-right text-xs tabular-nums">
            <div class="truncate text-[var(--mat-sys-on-surface-variant)]">{{ listSortLabel() | translate }}</div>
            <div class="font-semibold">
              @if (currentSort() === 'date_taken') {
                <span class="block text-xs">{{ photo().date_taken ? (photo().date_taken | captureDate: locale()) : (I18N.gallery.no_capture_date | translate) }}</span>
              } @else if (currentSort() === 'date_added') {
                <span class="block text-xs">{{ (photo().date_added | timestamp: locale()) || '—' }}</span>
              } @else if (currentSort() === 'shutter_speed') {
                <span class="block truncate">{{ (photo().shutter_speed | shutterSpeed) || '—' }}</span>
              } @else if (listSortText(); as text) { <span class="block truncate" [title]="text">{{ text }}</span> }
              @else { <span class="text-base">{{ listSortNumber() === null ? '—' : (listSortNumber() | fixed:1) }}</span> }
            </div>
          </div>
          <dl class="m-0 hidden min-w-0 text-xs leading-5 @[60rem]:block">
            <dt class="sr-only">{{ I18N.gallery.camera | translate }}</dt>
            <dd class="m-0 truncate" [title]="photo().camera_model || ''">{{ photo().camera_model || (I18N.gallery.metadata.not_recorded | translate) }}</dd>
            <dt class="sr-only">{{ I18N.gallery.metadata.lens | translate }}</dt>
            <dd class="m-0 truncate text-[var(--mat-sys-on-surface-variant)]" [title]="photo().lens_model || ''">{{ photo().lens_model || (I18N.gallery.metadata.not_recorded | translate) }}</dd>
          </dl>
          <div class="hidden min-w-0 text-xs leading-5 @[60rem]:block" [attr.aria-label]="I18N.gallery.exposure_range | translate">
            @if (listHasExposure()) {
              <div>@if (photo().f_stop) { f/{{ photo().f_stop }} } @if (photo().shutter_speed) { {{ photo().shutter_speed | shutterSpeed }} }</div>
              <div class="text-[var(--mat-sys-on-surface-variant)]">@if (photo().iso) { ISO {{ photo().iso }} } @if (photo().focal_length) { {{ photo().focal_length }}mm }</div>
            } @else { {{ I18N.gallery.metadata.not_recorded | translate }} }
          </div>
          <app-photo-list-extra [photo]="photo()" />
          <div class="col-span-3 flex items-center justify-between gap-1 @[36rem]:col-span-1" (click)="$event.stopPropagation()" (dblclick)="$event.stopPropagation()" (keydown)="$event.stopPropagation()" tabindex="-1" role="group" [attr.aria-label]="I18N.gallery.metadata.photo_actions | translate">
            <div class="min-w-0 text-right text-xs leading-5">
              <span class="flex min-w-0 items-center justify-end gap-1"><mat-icon aria-hidden="true" class="shrink-0 !h-4 !w-4 !text-base">{{ photo().is_rejected ? 'block' : photo().is_kept ? 'flag' : 'radio_button_unchecked' }}</mat-icon><span class="line-clamp-2 min-w-0 break-words">{{ listDecision() | translate }}</span></span>
              <span class="flex items-center justify-end gap-1 text-[var(--mat-sys-on-surface-variant)]">@if (photo().star_rating) { <mat-icon aria-hidden="true" class="!touch-auto !h-4 !w-4 !text-base" [matTooltip]="I18N.rating.stars_out_of_five | translate:{ stars: photo().star_rating ?? 0 }">star</mat-icon>{{ photo().star_rating }} } @else { {{ I18N.gallery.metadata.unrated | translate }} }</span>
            </div>
            <button mat-icon-button class="!touch-auto shrink-0 !h-11 !w-11" [matMenuTriggerFor]="listMenu" [matTooltip]="I18N.gallery.metadata.photo_actions | translate" [attr.aria-label]="I18N.gallery.metadata.photo_actions | translate"><mat-icon>more_horiz</mat-icon></button>
          </div>
          <mat-menu #listMenu="matMenu">
            <ng-template matMenuContent>
            <button mat-menu-item (click)="openDetailClicked.emit(photo())"><mat-icon>open_in_full</mat-icon>{{ I18N.photoCard.open_detail | translate }}</button>
            @if (isEditionMode()) {
              <button mat-menu-item (click)="favoriteToggled.emit(photo().path)"><mat-icon>favorite</mat-icon>{{ (photo().is_favorite ? I18N.rating.remove_favorite : I18N.rating.add_favorite) | translate }}</button>
              <button mat-menu-item (click)="rejectedToggled.emit(photo().path)"><mat-icon>block</mat-icon>{{ (photo().is_rejected ? I18N.rating.unmark_rejected : I18N.rating.mark_rejected) | translate }}</button>
              @if (showsRatingControls()) {
                <button mat-menu-item [matMenuTriggerFor]="listRatingMenu"><mat-icon>star</mat-icon>{{ I18N.rating.set_rating | translate }}</button>
              }
            }
            @for (id of visibleActions(); track id) {
              @if (id === 'similar') {
                <button mat-menu-item [matMenuTriggerFor]="listSimilarMenu"><mat-icon>image_search</mat-icon>{{ CARD_ACTION_META[id].labelKey | translate }}</button>
              } @else if (id !== 'open_detail') {
                <button mat-menu-item (click)="dispatchAction(id)"><mat-icon>{{ CARD_ACTION_META[id].icon }}</mat-icon>{{ CARD_ACTION_META[id].labelKey | translate }}</button>
              }
            }
            </ng-template>
          </mat-menu>
          <mat-menu #listRatingMenu="matMenu">
            <ng-template matMenuContent>
            @for (star of listRatings; track star) {
              <button mat-menu-item role="menuitemradio" [attr.aria-checked]="(photo().star_rating ?? 0) === star" (click)="starClicked.emit({ photo: photo(), star })">
                @if (star) { {{ I18N.rating.stars_out_of_five | translate: { stars: star } }} } @else { {{ I18N.gallery.rating_preview.clear | translate }} }
              </button>
            }
            </ng-template>
          </mat-menu>
          <mat-menu #listSimilarMenu="matMenu">
            <ng-template matMenuContent>
            <button mat-menu-item (click)="openSimilarClicked.emit({photo: photo(), mode: 'visual'})">{{ 'similar.mode_visual' | translate }}</button>
            <button mat-menu-item (click)="openSimilarClicked.emit({photo: photo(), mode: 'color'})">{{ 'similar.mode_color' | translate }}</button>
            <button mat-menu-item (click)="openSimilarClicked.emit({photo: photo(), mode: 'person'})">{{ 'similar.mode_person' | translate }}</button>
            </ng-template>
          </mat-menu>
        </div>
      } @else {
      <!-- Image wrapper with hover overlay scoped to image only -->
      <div class="group/img relative @container/photo"
           [class.h-full]="mosaicMode() || hideDetails()"
           [class.aspect-[4/3]]="!mosaicMode() && !hideDetails()">
        <img
          [src]="photo().path | thumbnailUrl:thumbSize():photo().preview_revision:sharedAlbum()"
          [alt]="photo().caption || photo().filename"
          loading="lazy"
          decoding="async"
          class="w-full h-full bg-[var(--mat-sys-surface-container)]"
          [class.object-contain]="naturalFit() || (!mosaicMode() && !hideDetails())"
          [class.object-cover]="!naturalFit() && (mosaicMode() || hideDetails())"
          [class.grayscale]="isEditionMode() && photo().is_rejected"
          [class.opacity-60]="isEditionMode() && photo().is_rejected"
          [style.opacity]="imageLoaded() ? (isEditionMode() && photo().is_rejected ? '0.6' : '1') : '0'"
          (load)="imageLoaded.set(true)"
        />
        @if (personFilterId()) {
          <app-face-focus-overlay
            [path]="photo().path"
            [personId]="personFilterId()"
            [imageWidth]="photo().image_width"
            [imageHeight]="photo().image_height"
            [cover]="mosaicMode() || hideDetails()" />
        }

        <!-- Persistent badges.
             Each one occupies the EXACT box of the hover-bar control it stands
             for -- same w-7 h-7, same bottom-1, same left-1.5 / right-1.5 /
             right-9 the bar's own px-1.5 py-1 and gap-0.5 produce. They were
             6px off before, which read as the icons jumping every time the
             pointer entered or left the tile.
             Every badge names itself in a tooltip. One that fades also stops
             taking the pointer, so the control that replaces it gets the click
             and shows its own tooltip; it fades only while that control is
             drawn. The touch-auto class undoes the touch-action none matTooltip
             sets, which would keep a swipe that starts on a badge from scrolling. -->
        @if (showsFavoriteBadge()) {
          <div class="absolute right-1.5 w-7 h-7 z-20 !touch-auto inline-flex items-center justify-center transition-opacity md:group-hover/img:opacity-0 md:group-hover/img:pointer-events-none bottom-1"
               role="img" [matTooltip]="I18N.rating.favorite | translate" [attr.aria-label]="I18N.rating.favorite | translate">
            <mat-icon class="!text-base !w-4 !h-4 !leading-4 !text-red-400 drop-shadow-md" aria-hidden="true">favorite</mat-icon>
          </div>
        }

        <!-- A rating the user set is a standing fact about the photo, so it
             should not take a hover to see it. Carries the same count bubble the
             control does. -->
        @if (badges().star_rating && isEditionMode() && photo().star_rating) {
          <div class="absolute left-1.5 w-7 h-7 z-20 !touch-auto inline-flex items-center justify-center transition-opacity bottom-1"
               [class]="showsRatingControls() ? 'md:group-hover/img:opacity-0 md:group-hover/img:pointer-events-none' : ''"
               role="img" [matTooltip]="'rating.rating_badge' | translate:{ stars: photo().star_rating ?? 0 }"
               [attr.aria-label]="'rating.rating_badge' | translate:{ stars: photo().star_rating ?? 0 }">
            <mat-icon class="!text-lg !w-[18px] !h-[18px] !leading-[18px] !text-yellow-400 drop-shadow-md"
                      aria-hidden="true">star</mat-icon>
            <span class="absolute -top-0.5 -right-0.5 min-w-3.5 h-3.5 rounded-full bg-yellow-500 text-black text-[10px] font-bold flex items-center justify-center leading-none">{{ photo().star_rating }}</span>
          </div>
        }

        <!-- This tile stands for a whole set, not one photo. With a hide
             toggle on, the other frames are collapsed behind it and nothing
             else on the tile would say so. Shown only while the matching hide
             toggle collapses this photo's set: with it off every frame is on
             screen in its own right, and badging all of them says nothing. It
             does NOT fade under the hover bar the way the rating badges do --
             those fade because the bar replaces them with their own controls,
             whereas this one states a fact the bar never repeats, so hiding it
             on hover just loses information. Sits above the bar's gradient.
             Position is packed against whichever of favorite/rejected is
             showing (setKindBadgePosition()): flush right when neither is up,
             next-slot-in when one is, and clear of both when rejected is up --
             and in edition mode it also steps clear on hover, since that is
             when the bar's own heart/reject buttons occupy those slots. -->
        @if (badges().sequence_kind && collapsedSetKind(); as kind) {
          <div [class]="'absolute w-7 h-7 z-30 inline-flex items-center justify-center bottom-1 rounded-full bg-black/60 ' + setKindBadgePosition()"
               [matTooltip]="kind | photoSetKindBestLabel | translate"
               [attr.aria-label]="kind | photoSetKindBestLabel | translate">
            <mat-icon class="!text-base !w-4 !h-4 !leading-4 !text-white drop-shadow-md"
                      aria-hidden="true">{{ kind | photoSetKindIcon }}</mat-icon>
          </div>
        }

        <!-- A manual stack: like the set-kind badge it states a standing fact
             the tile hides (the other members), so it does not fade on hover.
             It takes the bottom-left slot next to the rating, which the hover
             bar leaves free, and stays clickable so touch screens -- which never
             see the hover row's stack button -- can still open the stack. -->
        @if (badges().stack && photo().stack_id) {
          @let stackCount = photo().stack_count ?? 0;
          @let stackTotal = photo().stack_total_count ?? stackCount;
          @let stackLabel = (stackCount !== stackTotal ? I18N.stacks.badge_filtered : I18N.stacks.badge) | translate:{ count: stackCount, total: stackTotal };
          <button type="button" data-stack-badge [attr.tabindex]="innerTabIndex()"
            class="absolute left-9 w-7 h-7 z-30 inline-flex items-center justify-center bottom-1 rounded-full bg-black/60 hover:bg-black/80 text-white cursor-pointer"
            (click)="openStackClicked.emit(photo()); $event.stopPropagation()"
            (keydown)="$event.stopPropagation()"
            [matTooltip]="stackLabel"
            [attr.aria-label]="stackLabel">
            <mat-icon class="!text-base !w-4 !h-4 !leading-4 drop-shadow-md" aria-hidden="true">layers</mat-icon>
            <span class="absolute -top-0.5 -right-0.5 min-w-3.5 h-3.5 px-0.5 rounded-full bg-white text-black text-[10px] font-bold flex items-center justify-center leading-none" aria-hidden="true">{{ photo().stack_count }}</span>
          </button>
        }

        <!-- A pending panorama correction. Keyed on the override, never on
             sequence_kind: a set the detector never grouped has no kind at all
             until the next run, and that miss is exactly what was corrected.
             Unconditional, unlike the badge above -- a correction is not
             collapsed behind anything, so a hide toggle says nothing about it. -->
        @if (badges().sequence_override_pending && photo().sequence_override_pending && photo().sequence_override; as pending) {
          <div class="absolute left-[4.5rem] w-7 h-7 z-30 inline-flex items-center justify-center bottom-1"
               [matTooltip]="(pending | sequenceOverrideBadgeKey) | translate"
               [attr.aria-label]="(pending | sequenceOverrideBadgeKey) | translate">
            <mat-icon class="!text-base !w-4 !h-4 !leading-4 !text-amber-300 drop-shadow-md"
                      aria-hidden="true">schedule</mat-icon>
          </div>
        }

        @if (isEditionMode() && photo().is_kept && !photo().is_rejected) {
          <span data-photo-kept role="img" class="absolute inset-x-0 bottom-0 z-30 h-[3px] bg-emerald-500 shadow-[0_-1px_0_rgba(0,0,0,0.5)]"
                [attr.aria-label]="I18N.review.kept | translate" [matTooltip]="I18N.review.kept | translate"></span>
        }

        <!-- Persistent rejected badge (shape + desaturation, not color alone).
             Sits where the hover bar's own reject button sits, right of the
             heart. It does NOT yield to a star rating: the two occupy opposite
             corners so they never collided, and hiding it left desaturation as
             the only signal -- which conveys nothing to a screen reader and
             nothing at all on an already-monochrome photo. The hover bar has no
             reject button on a rated photo, so there the badge does not fade. -->
        @if (showsRejectedBadge()) {
          <div class="absolute right-9 w-7 h-7 z-20 !touch-auto inline-flex items-center justify-center transition-opacity bottom-1"
               [class]="photo().star_rating ? '' : 'md:group-hover/img:opacity-0 md:group-hover/img:pointer-events-none'"
               role="img" [matTooltip]="'rating.rejected_badge' | translate" [attr.aria-label]="'rating.rejected_badge' | translate">
            <mat-icon class="!text-base !w-4 !h-4 !leading-4 !text-red-400 drop-shadow-md" aria-hidden="true">thumb_down</mat-icon>
          </div>
        }

        <!-- The file is gone (trashed, moved or marked missing): the row stays for
             My Taste, so say plainly that only the stored thumbnail is left. -->
        @if (photo().file_state; as state) {
          <div data-file-state class="absolute top-1.5 left-1.5 z-30 !touch-auto flex items-center gap-1 px-1.5 py-0.5 rounded bg-black/70 text-white text-[11px] font-semibold"
               role="img" [matTooltip]="'gallery.file_state.' + state | translate" [attr.aria-label]="'gallery.file_state.' + state | translate">
            <mat-icon class="!text-sm !w-3.5 !h-3.5 !leading-[14px]" aria-hidden="true">{{ fileStateIcon() }}</mat-icon>
            <span aria-hidden="true">{{ 'gallery.file_state.' + state | translate }}</span>
          </div>
        }

        <!-- An AI edit: ✨ is kept for what an AI made or picked. Top centre, the one
             edge no other badge uses. The hover bar never repeats it, so it does not fade:
             the hover actions make room instead (hoverActionsInset()). -->
        @if (photo().ai_edit_of) {
          <div class="absolute top-1.5 left-1/2 -translate-x-1/2 z-20 !touch-auto flex items-center gap-1 px-1.5 py-0.5 rounded bg-black/60 text-white text-[11px] font-semibold"
               role="img" [matTooltip]="'photo_detail.ai_edit.badge' | translate" [attr.aria-label]="'photo_detail.ai_edit.badge' | translate">
            <mat-icon class="!text-sm !w-4 !h-4 !leading-4 !text-amber-300" aria-hidden="true">auto_awesome</mat-icon>
            <span aria-hidden="true">{{ 'photo_detail.ai_edit.badge_short' | translate }}</span>
          </div>
        }

        <!-- Keeper hint: a better shot exists in this group (learned keeper head) -->
        @if (showsKeeperHint()) {
          <div class="absolute top-1.5 left-3 z-20 !touch-auto flex items-center gap-1 px-1.5 py-0.5 rounded bg-black/60"
               role="img" [matTooltip]="'culling.reason.better_shot' | translate" [attr.aria-label]="'culling.reason.better_shot' | translate">
            <mat-icon class="!text-base !w-4 !h-4 !leading-4 !text-amber-300 drop-shadow-md" aria-hidden="true">arrow_circle_up</mat-icon>
          </div>
        }

        <!-- Clipping: a channel ran out of range and lost its detail. Top
             right; the hover actions leave it its corner (hoverActionsInset()).
             Highlight and shadow are separate badges because they are
             separate decisions -- a blown sky is usually a mistake, crushed
             blacks are routinely the point -- which is why shadow is off by
             default. A photo whose row was never measured has no percentage at
             all and is silent, rather than claiming to be clean. -->
        @if (clipping(); as clip) {
          <div class="absolute top-1.5 right-1.5 z-20 !touch-auto flex items-center gap-1 px-1.5 py-0.5 rounded bg-black/60"
               role="img" [matTooltip]="clip.label | translate:{ percent: clip.percentText }"
               [attr.aria-label]="clip.label | translate:{ percent: clip.percentText }">
            <mat-icon class="!text-base !w-4 !h-4 !leading-4 drop-shadow-md"
                      [class]="clip.colorClass" aria-hidden="true">{{ clip.icon }}</mat-icon>
          </div>
        }

        <!-- Hover overlay (image area only, md+ only, disabled when tooltip hidden) -->
        <div class="absolute inset-x-0 top-0 bottom-0 opacity-0 transition-opacity flex flex-col justify-between pointer-events-none z-10 md:group-hover/img:opacity-100 md:group-hover/img:pointer-events-auto">
          <!-- Top row: the configured hover actions, in the user's order -->
          <div data-hover-actions class="flex flex-wrap justify-end items-center gap-1" [class]="hoverActionsInset()">
            @for (id of visibleActions(); track id) {
              @switch (id) {
                @case ('similar') {
                  <button
                    [attr.tabindex]="innerTabIndex()"
                    class="w-7 h-7 shrink-0 rounded-full bg-black/50 inline-flex items-center justify-center hover:bg-black/80 transition-colors text-white cursor-pointer"
                    [matMenuTriggerFor]="similarMenu"
                    [matTooltip]="'similar.find_similar' | translate"
                    [attr.aria-label]="'similar.find_similar' | translate"
                    (click)="$event.stopPropagation()">
                    <mat-icon class="!text-base !w-4 !h-4 !leading-4">image_search</mat-icon>
                  </button>
                  <mat-menu #similarMenu="matMenu">
                    <button mat-menu-item (click)="openSimilarClicked.emit({photo: photo(), mode: 'visual'})">
                      <mat-icon>image_search</mat-icon>
                      {{ 'similar.mode_visual' | translate }}
                    </button>
                    <button mat-menu-item (click)="openSimilarClicked.emit({photo: photo(), mode: 'color'})">
                      <mat-icon>palette</mat-icon>
                      {{ 'similar.mode_color' | translate }}
                    </button>
                    <button mat-menu-item (click)="openSimilarClicked.emit({photo: photo(), mode: 'person'})">
                      <mat-icon>person_search</mat-icon>
                      {{ 'similar.mode_person' | translate }}
                    </button>
                  </mat-menu>
                }
                @default {
                  <button
                    [attr.tabindex]="innerTabIndex()"
                    class="w-7 h-7 shrink-0 rounded-full bg-black/50 inline-flex items-center justify-center hover:bg-black/80 transition-colors text-white cursor-pointer"
                    [matTooltip]="CARD_ACTION_META[id].labelKey | translate"
                    [attr.aria-label]="CARD_ACTION_META[id].labelKey | translate"
                    (click)="dispatchAction(id); $event.stopPropagation()">
                    <mat-icon class="!text-base !w-4 !h-4 !leading-4">{{ CARD_ACTION_META[id].icon }}</mat-icon>
                  </button>
                }
              }
            }
          </div>

          <!-- Bottom bar: star rating (left) + favorite/reject (right) -->
          @if (isEditionMode()) {
            <div class="flex items-center justify-between px-1.5 py-1 bg-gradient-to-t from-black/70 to-transparent">
              <!-- Left: compact star rating -->
              @if (showsRatingControls()) {
                <button
                  [attr.tabindex]="innerTabIndex()"
                  class="relative w-7 h-7 shrink-0 rounded-full inline-flex items-center justify-center hover:bg-white/20 transition-colors text-yellow-400 cursor-pointer"
                  [matTooltip]="'rating.set_rating' | translate"
                  [attr.aria-label]="'rating.set_rating' | translate"
                  (click)="cycleStarRating(); $event.stopPropagation()"
                  (dblclick)="$event.stopPropagation()">
                  <mat-icon class="!text-lg !w-[18px] !h-[18px] !leading-[18px]">{{ photo().star_rating ? 'star' : 'star_border' }}</mat-icon>
                  @if (photo().star_rating) {
                    <span class="absolute -top-0.5 -right-0.5 min-w-3.5 h-3.5 rounded-full bg-yellow-500 text-black text-[10px] font-bold flex items-center justify-center leading-none">{{ photo().star_rating }}</span>
                  }
                </button>
              }
              <!-- Right: reject + favorite -->
              <div class="flex items-center gap-0.5 ml-auto">
                @if (!photo().star_rating) {
                  <button
                    [attr.tabindex]="innerTabIndex()"
                    class="w-7 h-7 shrink-0 rounded-full inline-flex items-center justify-center hover:bg-white/20 transition-colors cursor-pointer"
                    [class.text-red-400]="photo().is_rejected"
                    [class.text-white]="!photo().is_rejected"
                    [matTooltip]="(photo().is_rejected ? 'rating.unmark_rejected' : 'rating.mark_rejected') | translate"
                    [attr.aria-label]="(photo().is_rejected ? 'rating.unmark_rejected' : 'rating.mark_rejected') | translate"
                    [attr.aria-pressed]="!!photo().is_rejected"
                    (click)="rejectedToggled.emit(photo().path); $event.stopPropagation()"
                    (dblclick)="$event.stopPropagation()">
                    <mat-icon class="!text-base !w-4 !h-4 !leading-4" aria-hidden="true">{{ photo().is_rejected ? 'thumb_down' : 'thumb_down_off_alt' }}</mat-icon>
                  </button>
                }
                <button
                  [attr.tabindex]="innerTabIndex()"
                  class="w-7 h-7 shrink-0 rounded-full inline-flex items-center justify-center hover:bg-white/20 transition-colors cursor-pointer"
                  [class.text-red-400]="photo().is_favorite"
                  [class.text-white]="!photo().is_favorite"
                  [matTooltip]="(photo().is_favorite ? 'rating.remove_favorite' : 'rating.add_favorite') | translate"
                  [attr.aria-label]="(photo().is_favorite ? 'rating.remove_favorite' : 'rating.add_favorite') | translate"
                  [attr.aria-pressed]="!!photo().is_favorite"
                  (click)="favoriteToggled.emit(photo().path); $event.stopPropagation()"
                  (dblclick)="$event.stopPropagation()">
                  <mat-icon class="!text-base !w-4 !h-4 !leading-4" aria-hidden="true">{{ photo().is_favorite ? 'favorite' : 'favorite_border' }}</mat-icon>
                </button>
              </div>
            </div>
          }
        </div>

        <!-- Selection checkmark -->
        @if (showSelectionIndicators() && !isSelected()) {
          <span data-selection-affordance class="@max-[95px]/photo:top-0.5 @max-[95px]/photo:left-0.5 @max-[95px]/photo:h-5 @max-[95px]/photo:w-5 pointer-events-none absolute top-1.5 left-1.5 z-20 flex h-7 w-7 items-center justify-center rounded bg-[var(--facet-image-canvas)] text-[var(--facet-image-ink)]" aria-hidden="true">
            <mat-icon class="!text-xl !w-5 !h-5">check_box_outline_blank</mat-icon>
          </span>
        }
        @if (isSelected()) {
          <div data-photo-selected class="@max-[95px]/photo:top-0.5 @max-[95px]/photo:left-0.5 @max-[95px]/photo:h-5 @max-[95px]/photo:w-5 absolute top-1.5 left-1.5 w-7 h-7 rounded bg-[var(--mat-sys-primary)] flex items-center justify-center z-20 shadow-sm" aria-hidden="true">
            <mat-icon class="!text-base !w-4 !h-4 !leading-4 !text-[var(--mat-sys-on-primary)]">check</mat-icon>
          </div>
        }

        <!-- Keyboard hint on the ONE focused card: the rating and view keys
             only help a user who knows they exist, and the ? reference is
             easy to never open. Rendered for keyboard-adjacent discovery on
             the single non-dimmed card, never per-hover across the grid. -->
        @if (isActive() && isEditionMode() && showsRatingControls() && gridHasActiveCard() && !mosaicMode()) {
          <div class="absolute bottom-10 left-1.5 z-20 px-1.5 py-0.5 rounded-md
                      bg-black/60 text-white/90 text-[10px] leading-4 pointer-events-none
                      hidden md:@[200px]/photo:block max-w-[calc(100%-0.75rem)] whitespace-normal break-words" aria-hidden="true">
            {{ 'photoCard.key_hint' | translate: keyHintVars() }}
          </div>
        }
      </div>

      <!-- Details below photo -->
      @if (!hideDetails()) {
        <div class="px-2 py-2 text-xs text-[var(--mat-sys-on-surface-variant)] leading-snug">
          <div class="flex items-center gap-1">
            <span class="font-medium text-[var(--mat-sys-on-surface)] truncate">{{ photo().filename }}</span>
            <span class="ml-auto flex items-center gap-1 shrink-0">
              @if (showsBestBadge()) {
                <span class="px-1 py-0.5 rounded text-[10px] font-bold bg-[var(--facet-accent-dim)] text-white">{{ 'ui.badges.best' | translate }}</span>
              }
              @if (currentSort() !== 'aggregate') {
                <span class="text-neutral-400 font-medium" [matTooltip]="'gallery.aggregate_score' | translate">{{ photo().aggregate | fixed:1 }}</span>
              }
              <span
                class="px-1.5 py-0.5 rounded-sm text-xs font-medium tabular-nums !bg-[var(--mat-sys-surface-container-high)] !text-[var(--mat-sys-on-surface)]"
                [matTooltip]="(currentSort() === 'aggregate' ? ('gallery.aggregate_score' | translate) : ('gallery.sort_score' | translate) + ' (' + currentSort() + ')')
                  + (badgeTopPercent() === null ? '' : ' · ' + ('photo_detail.distribution.top' | translate:{ pct: badgeTopPercent()! }))"
              >{{ (photo() | sortScore:currentSort()) | fixed:1 }}</span>
            </span>
          </div>
          @if (photo().date_taken) {
            <div class="text-[var(--mat-sys-on-surface-variant)]">{{ photo().date_taken | captureDate: locale() }}</div>
          } @else {
            <div class="text-[var(--mat-sys-on-surface-variant)]">{{ I18N.gallery.no_capture_date | translate }}</div>
          }
          <div class="text-[var(--mat-sys-on-surface-variant)]">
            @if (photo().focal_length) { {{ photo().focal_length }}mm }
            @if (photo().f_stop) { f/{{ photo().f_stop }} }
            @if (photo().shutter_speed) { {{ photo().shutter_speed | shutterSpeed }} }
            @if (photo().iso) { ISO {{ photo().iso }} }
          </div>
          @if (navigationTags().length) {
            <div class="relative -top-[1.5px] flex gap-0.5 flex-wrap mt-0.5">
              @for (tag of navigationTags(); track tag) {
                @if (filterLinks()) {
                  <button type="button" data-tag-chip class="relative after:absolute after:inset-x-0 after:-top-[1.5px] after:-bottom-[3.5px] after:content-[''] px-1.5 py-0.5 bg-[var(--facet-accent-badge)] text-[var(--facet-accent-text)] rounded text-[11px] cursor-pointer hover:bg-[var(--facet-accent-dim)] transition-colors"
                        role="button"
                        [attr.tabindex]="tabStop() ? 0 : -1"
                        [matMenuTriggerFor]="tagMenu" [matMenuTriggerData]="{ tag: tag }"
                        (click)="$event.stopPropagation()"
                        (keydown.enter)="$event.stopPropagation()"
                        (keydown.space)="$event.stopPropagation()">
                    {{ tag }}
                  </button>
                } @else {
                  <span data-tag-chip class="px-1.5 py-0.5 bg-[var(--facet-accent-badge)] text-[var(--facet-accent-text)] rounded text-[11px]">
                    {{ tag }}
                  </span>
                }
              }
            </div>
          }
          <!-- Person avatars in details -->
          @if (photo().persons.length) {
            <div class="flex items-center gap-1 mt-0.5">
              @for (person of photo().persons | sortPersons:personFilterId(); track person.id) {
                @if (isEditionMode() && personFilterId() === '' + person.id) {
                  <button
                    [attr.tabindex]="innerTabIndex()"
                    class="w-8 h-8 rounded-full bg-red-900/60 inline-flex items-center justify-center hover:bg-red-800 transition-colors cursor-pointer"
                    [matTooltip]="('ui.buttons.remove' | translate) + ': ' + person.name"
                    [attr.aria-label]="('ui.buttons.remove' | translate) + ': ' + person.name"
                    (click)="personRemoveClicked.emit({photo: photo(), personId: person.id}); $event.stopPropagation()">
                    <mat-icon class="!text-base !w-4 !h-4 !leading-4 text-red-300">close</mat-icon>
                  </button>
                } @else {
                  <img appFaceFallback [src]="person.id | personThumbnailUrl"
                       class="w-8 h-8 rounded-full border border-neutral-700 object-cover cursor-pointer"
                       [alt]="person.name"
                       [matTooltip]="person.name"
                       role="button"
                       [attr.tabindex]="tabStop() ? 0 : -1"
                       (click)="personFilterClicked.emit(person.id); $event.stopPropagation()"
                       (keydown.enter)="personFilterClicked.emit(person.id); $event.stopPropagation()"
                       (keydown.space)="personFilterClicked.emit(person.id); $event.preventDefault(); $event.stopPropagation()" />
                }
              }
            </div>
          }
        </div>
      }
      }
    </div>
    <mat-menu #tagMenu="matMenu">
      <ng-template matMenuContent let-tag="tag">
        @if (tagCollectionAvailable()) {
          <button mat-menu-item (click)="tagClicked.emit({ tag: tag, scope: 'collection' })"><mat-icon>filter_alt</mat-icon>{{ I18N.photo_detail.tag_refine_collection | translate }}</button>
        }
        <button mat-menu-item (click)="tagClicked.emit({ tag: tag, scope: 'library' })"><mat-icon>search</mat-icon>{{ I18N.photo_detail.tag_search_library | translate }}</button>
      </ng-template>
    </mat-menu>
  `,
})
export class PhotoCardComponent {
  /** The viewer's language, the argument of the date pipes. */
  protected readonly locale = inject(I18nService).locale;
  protected readonly I18N = i18nKeys();
  private readonly keymap = inject(KeyboardMappingService).keymap;
  /** The remappable keys the focused-card hint names, as the user set them. */
  protected readonly keyHintVars = computed(() => ({
    favourite: this.keymap().favourite.toUpperCase(),
    reject: this.keymap().reject.toUpperCase(),
  }));
  // Data
  readonly photo = input.required<Photo>();
  readonly sharedAlbum = input<SharedAlbumMediaScope | null>(null);
  readonly config = input<AppConfig | null>(null);

  /** Which badges this install draws, with every unset key left at its default. */
  protected readonly badges = computed<BadgeVisibility>(
    () => ({ ...DEFAULT_BADGE_VISIBILITY, ...(this.config()?.badges ?? {}) }));

  /** Single source of truth for the favorite badge's @if -- also drives
   *  setKindBadgePosition() so the set-kind badge packs against it rather
   *  than the two conditions drifting apart. */
  protected readonly showsFavoriteBadge = computed(() =>
    this.badges().favorite && this.isEditionMode() && !!this.photo().is_favorite);

  protected readonly fileStateIcon = computed(() => {
    const state = this.photo().file_state;
    return state ? FILE_STATE_ICONS[state] : '';
  });

  /** Single source of truth for the rejected badge's @if -- see
   *  showsFavoriteBadge(). */
  protected readonly showsRejectedBadge = computed(() =>
    this.badges().rejected && this.isEditionMode() && !!this.photo().is_rejected);

  /**
   * Tailwind position classes for the set-kind "Best of ..." badge, packed
   * against whichever of favorite/rejected is showing so it never overlaps
   * them: flush right (favorite's own slot) when neither is up, the
   * rejected slot when only favorite is up, and clear of both -- the
   * pre-existing right-[4.125rem] -- whenever rejected is up (with or
   * without favorite). In edition mode the hover bar redraws its own
   * heart/reject buttons in those same slots, so this also steps clear on
   * hover; outside edition mode there is no bar to clear, so no hover class.
   */
  protected readonly setKindBadgePosition = computed(() => {
    const hoverClear = this.isEditionMode() ? ' md:group-hover/img:right-[4.125rem]' : '';
    if (this.showsRejectedBadge()) return 'right-[4.125rem]' + hoverClear;
    if (this.showsFavoriteBadge()) return 'right-9' + hoverClear;
    return 'right-1.5' + hoverClear;
  });

  /**
   * The clipping badge for this photo, or null when it has not earned one.
   *
   * Highlights win when both directions clip: a blown highlight is
   * unrecoverable, while a crushed black usually still reads as black.
   * A null percentage means the photo was never measured (its stored
   * histogram predates the per-channel format) and is treated as unknown,
   * never as clean.
   */
  protected readonly clipping = computed(() => {
    const badges = this.badges();
    const threshold = this.config()?.clipping?.badge_percent ?? DEFAULT_CLIPPING_BADGE_PERCENT;
    const highlight = this.photo().channel_clip_highlight_pct;
    const shadow = this.photo().channel_clip_shadow_pct;
    if (badges.clipping_highlight && highlight != null && highlight > threshold) {
      return {
        label: 'gallery.clipping.badge_highlight',
        icon: 'flare',
        colorClass: '!text-amber-300',
        percentText: highlight.toFixed(1),
      };
    }
    if (badges.clipping_shadow && shadow != null && shadow > threshold) {
      return {
        label: 'gallery.clipping.badge_shadow',
        icon: 'brightness_low',
        colorClass: '!text-sky-300',
        percentText: shadow.toFixed(1),
      };
    }
    return null;
  });

  /** Whether the viewer draws rating controls: the hover bar's star button, and so the star badge's fade. */
  protected readonly showsRatingControls = computed(() => !!this.config()?.features?.show_rating_controls);

  /** Single source of truth for the "better shot" badge's @if and for the room it needs. */
  protected readonly showsKeeperHint = computed(() =>
    this.badges().keeper_hint && !!this.photo().keeper_hint?.has_better);

  /**
   * Padding of the hover actions, leaving the top badges they would otherwise
   * cover. A wide label, or a badge in each corner, moves the whole row down; a
   * single corner badge only takes its own side.
   */
  protected readonly hoverActionsInset = computed(() => {
    const photo = this.photo();
    const hint = this.showsKeeperHint();
    const clip = this.clipping() !== null;
    if (photo.file_state || photo.ai_edit_of || (hint && clip)) return 'px-1.5 pt-8';
    if (clip) return 'p-1.5 pr-10';
    if (hint) return 'p-1.5 pl-11';
    return 'p-1.5';
  });

  /**
   * Whether this card carries the "Best" badge.
   *
   * `burst_group_id` is an INTEGER counting from 0, so the library's first
   * burst group has the id `0` and a truthiness test silently drops it. Only
   * null/undefined means "in no burst", which is why this is a null check.
   */
  protected readonly showsBestBadge = computed(() =>
    this.badges().best_of_burst
    && this.burstFramesVisible()
    && !!this.photo().is_burst_lead
    && this.photo().burst_group_id != null);

  /**
   * The set kind to badge for this tile, or null when nothing is collapsed
   * behind it.
   *
   * `sequence_kind` (bracket/panorama/hdr_panorama) wins when present -- it is
   * the deliberate, detector-assigned kind. Burst and duplicate have no
   * `sequence_kind` counterpart, so they fall back to the same lead+group-id
   * check `showsBestBadge` uses; `burst_group_id`/`duplicate_group_id` count
   * from 0, so only a null group id means "not in this kind of set".
   */
  protected readonly collapsedSetKind = computed<string | null>(() => {
    const collapsed = this.collapsedSetKinds();
    const photo = this.photo();
    if (photo.sequence_kind && collapsed.includes(photo.sequence_kind)) {
      return photo.sequence_kind;
    }
    if (collapsed.includes('burst') && !!photo.is_burst_lead && photo.burst_group_id != null) {
      return 'burst';
    }
    if (collapsed.includes('duplicate') && !!photo.is_duplicate_lead && photo.duplicate_group_id != null) {
      return 'duplicate';
    }
    return null;
  });

  // Progressive loading
  readonly imageLoaded = signal(false);
  private previousPath = '';

  constructor() {
    effect(() => {
      const path = this.photo().path;
      if (path !== untracked(() => this.previousPath)) {
        untracked(() => {
          this.previousPath = path;
          this.imageLoaded.set(false);
        });
      }
    });
  }

  // Display state
  readonly isSelected = input(false);
  /** Outside Select mode a click opens the photo instead of selecting it. */
  readonly clickOpens = input(false);
  readonly showSelectionIndicators = input(false);
  /** Only one card of a grid sits in the tab order (arrow keys move between cards); the rest stay out of it. */
  readonly tabStop = input(true);
  /** Controls inside the card follow the card: natural order on the tab stop, skipped on every other card. */
  protected readonly innerTabIndex = computed(() => this.tabStop() ? null : -1);
  /** Whether this card is the one the grid's keyboard cursor is standing on.
   *
   *  Independent of `isSelected`: a card can be both, and the two say different
   *  things -- selection is a set the batch actions operate on, current is the
   *  single photo the next rating keystroke lands on. */
  readonly isActive = input(false);
  /** Enables keyboard-rating hints after the grid cursor first lands on a photo. */
  readonly gridHasActiveCard = input(false);
  /** False hides every control that replaces the list with a new filter: tag chips render as plain text and Find similar is not offered. */
  readonly filterLinks = input(true);
  readonly hideDetails = input(false);
  readonly naturalFit = input(false);
  readonly mosaicMode = input(false);
  readonly listMode = input(false);
  readonly inAlbum = input(false);
  private static nextListId = 0;
  protected readonly listSortLabel = computed(() => sortLabelKey(this.currentSort(), this.inAlbum()));
  private readonly listSortValue = computed(() => (this.photo() as unknown as Record<string, unknown>)[this.currentSort()]);
  protected readonly listSortNumber = computed(() => {
    const value = this.listSortValue();
    return typeof value === 'number' && Number.isFinite(value) ? value : null;
  });
  protected readonly listSortText = computed(() => {
    const value = this.listSortValue();
    return typeof value === 'string' ? value : null;
  });
  protected readonly listMetadataId = `photo-list-metadata-${PhotoCardComponent.nextListId++}`;
  protected readonly listCaptureDate = computed(() => this.photo().date_taken?.trim() ?? '');
  protected readonly listCaptureDay = computed(() => this.listCaptureDate().slice(0, 10));
  protected readonly listHasExposure = computed(() => !!(this.photo().f_stop || this.photo().shutter_speed || this.photo().iso || this.photo().focal_length));
  protected readonly listDecision = computed(() => this.photo().is_rejected ? this.I18N.review.rejected : this.photo().is_kept ? this.I18N.review.kept : this.I18N.gallery.metadata.undecided);
  protected readonly listGroupLabel = computed(() => this.collapsedSetKind() === 'burst' ? this.I18N.photoCard.burst_set : this.collapsedSetKind() === 'duplicate' ? this.I18N.photoCard.duplicate_set : this.I18N.photoCard.sequence_set);
  protected readonly listRatings = [0, 1, 2, 3, 4, 5];
  readonly currentSort = input('aggregate');
  /** Library distributions keyed by photo column; empty where none were loaded (a shared view). */
  readonly metricRanges = input<Record<string, MetricDistribution>>({});
  /** Capped at the stored edge: larger sizes make the server decode the original. */
  readonly thumbSize = input(240, { transform: (size: number) => Math.min(size, STORED_THUMBNAIL_EDGE) });

  /** Where the badge's score sits in the library, for the column the badge shows. */
  protected readonly badgeTopPercent = computed(() => {
    const photo = this.photo();
    const column = sortScoreColumn(photo, this.currentSort());
    const range = this.metricRanges()[column];
    return range ? topPercentOf(range, (photo as unknown as Record<string, number | null>)[column]) : null;
  });

  // Edition mode
  readonly isEditionMode = input(false);
  /** Set kinds currently collapsed behind a representative frame.
   *
   *  Passed in rather than read from the gallery's filter state, so this shared
   *  component keeps knowing nothing about a feature store. Empty means no hide
   *  toggle is on, and the badge would then be claiming a set is collapsed when
   *  every one of its frames is on screen. */
  readonly collapsedSetKinds = input<readonly string[]>([]);
  /** Whether a burst's non-lead frames are on screen.
   *
   *  The mirror image of `collapsedSetKinds`: with `hide_bursts` on --
   *  the default -- every burst photo in the grid IS its group's lead, so a
   *  "best" badge on each would be decoration. It only carries information
   *  once the siblings it was picked over are visible beside it. */
  readonly burstFramesVisible = input(false);
  readonly personFilterId = input('');
  /** 'hover' (default) | 'click' | 'off' | 'panel' — drives tooltip emission strategy.
   *
   *  'panel' feeds the gallery's docked rail. By default it responds to BOTH
   *  gestures: it was asked for as "changes with the photo selected (click) or
   *  hovered (hover)", and since the rail is parked rather than chasing the
   *  cursor there is no reason to make that an either/or by default. It also
   *  keeps the rail usable on a touch screen, where hover never fires.
   *  panelActivation narrows this per-install/per-user. */
  readonly tooltipMode = input<'hover' | 'click' | 'off' | 'panel'>('hover');
  /** Which gesture(s) retarget the docked panel when tooltipMode is 'panel'.
   *  Irrelevant for every other mode, which already has one fixed gesture.
   *  Default 'both' preserves the original panel behaviour exactly. */
  readonly panelActivation = input<'hover' | 'click' | 'both'>('both');

  /** Whether a mouse hover retargets the panel: always for 'hover', for
   *  'panel' only when panelActivation allows hover. */
  private hoverDriven(): boolean {
    const mode = this.tooltipMode();
    if (mode === 'hover') return true;
    if (mode === 'panel') return this.panelActivation() !== 'click';
    return false;
  }

  /** Whether a mouse click retargets the panel: always for 'click', for
   *  'panel' only when panelActivation allows click. */
  private clickDriven(): boolean {
    const mode = this.tooltipMode();
    if (mode === 'click') return true;
    if (mode === 'panel') return this.panelActivation() !== 'hover';
    return false;
  }

  /** Keyboard selection always retargets 'click' and 'panel', regardless of
   *  panelActivation -- a keyboard user has no hover to fall back on, so
   *  narrowing this the same way as clickDriven() would strand them. */
  private keyboardDriven(): boolean {
    const mode = this.tooltipMode();
    return mode === 'click' || mode === 'panel';
  }

  // Events
  readonly selectionChange = output<{ photo: Photo; event: MouseEvent }>();

  onSelect(event: MouseEvent): void {
    if (this.clickOpens()) {
      // First click of a sequence only (keyboard-synthesised clicks have detail 0), so a double-click opens once.
      if (event.detail <= 1) this.doubleClicked.emit(this.photo());
      return;
    }
    this.selectionChange.emit({ photo: this.photo(), event });
    if (this.clickDriven()) {
      this.tooltipShow.emit({ photo: this.photo(), event });
    }
  }

  onDblClick(event: MouseEvent): void {
    event.stopPropagation();
    if (!this.clickOpens()) this.doubleClicked.emit(this.photo());
  }

  /** Space is the keyboard's click, so it feeds the details panel the same way. */
  onKeySelect(event: Event): void {
    event.preventDefault();
    this.selectionChange.emit({ photo: this.photo(), event: event as MouseEvent });
    if (this.keyboardDriven()) {
      this.tooltipShow.emit({ photo: this.photo(), event: event as MouseEvent });
    }
  }

  onKeyOpen(event: Event): void {
    event.preventDefault();
    this.doubleClicked.emit(this.photo());
  }

  onMouseEnter(event: MouseEvent): void {
    if (this.hoverDriven()) {
      this.tooltipShow.emit({ photo: this.photo(), event });
    }
  }

  onMouseLeave(): void {
    if (this.hoverDriven()) {
      this.tooltipHide.emit();
    }
  }
  readonly tooltipShow = output<{ photo: Photo; event: MouseEvent }>();
  readonly tooltipHide = output<void>();
  readonly tagClicked = output<TagNavigation>();
  readonly tagCollectionAvailable = input(true);
  protected readonly navigationTags = computed(() => [...new Set([
    ...(this.photo().tags_list ?? []), ...(this.photo().manual_tags ?? []),
  ])]);
  readonly personFilterClicked = output<number>();
  readonly personRemoveClicked = output<{ photo: Photo; personId: number }>();
  readonly openSimilarClicked = output<{ photo: Photo; mode: 'visual' | 'color' | 'person' }>();
  readonly openCritiqueClicked = output<Photo>();
  readonly embedMetadataClicked = output<Photo>();
  readonly openAddPersonClicked = output<Photo>();
  readonly openStackClicked = output<Photo>();
  readonly openSetClicked = output<{ photo: Photo; kind: CardSetKind }>();
  readonly openDetailClicked = output<Photo>();
  readonly favoriteToggled = output<string>();
  readonly rejectedToggled = output<string>();
  readonly starClicked = output<{ photo: Photo; star: number }>();
  readonly doubleClicked = output<Photo>();

  /** The configured hover actions, laid over the per-photo/per-install gates.
   *
   *  The config decides membership and order; the gates decide availability —
   *  the config may list an action the feature flags or this photo's own state
   *  cannot back (a duplicate-set button on a photo with no duplicate group),
   *  and the gates drop it. A `null` config, which older callers and tests pass,
   *  means the historical default row. */
  readonly cardActions = input<CardActionsConfig | null>(null);

  protected readonly visibleActions = computed<CardActionId[]>(() => {
    const cfg = this.cardActions() ?? DEFAULT_CARD_ACTIONS;
    const photo = this.photo();
    const config = this.config();
    const available: Record<CardActionId, boolean> = {
      similar: this.filterLinks() && !!config?.features?.show_similar_button,
      critique: !!config?.features?.show_critique,
      embed: this.isEditionMode() && !!config?.features?.show_embed_metadata,
      assign_face: this.isEditionMode() && photo.unassigned_faces > 0,
      duplicate_set: photo.duplicate_group_id != null,
      burst_set: photo.burst_group_id != null,
      sequence_set: !!photo.sequence_kind && photo.sequence_group_id != null,
      stack_set: !!photo.stack_id,
      open_detail: true,
    };
    return cfg.order.filter(id => !cfg.hidden.includes(id) && available[id]);
  });

  protected readonly CARD_ACTION_META = CARD_ACTION_META;

  /** Emit the output behind a generic (non-menu) action button. */
  protected dispatchAction(id: CardActionId): void {
    const photo = this.photo();
    switch (id) {
      case 'critique': this.openCritiqueClicked.emit(photo); break;
      case 'embed': this.embedMetadataClicked.emit(photo); break;
      case 'assign_face': this.openAddPersonClicked.emit(photo); break;
      case 'duplicate_set': this.openSetClicked.emit({ photo, kind: 'duplicate' }); break;
      case 'burst_set': this.openSetClicked.emit({ photo, kind: 'burst' }); break;
      case 'sequence_set': this.openSetClicked.emit({ photo, kind: 'sequence' }); break;
      case 'stack_set': this.openStackClicked.emit(photo); break;
      case 'open_detail': this.openDetailClicked.emit(photo); break;
      case 'similar': break;
      default: {
        const unhandled: never = id;
        throw new Error(`Unhandled card action: ${String(unhandled)}`);
      }
    }
  }

  private readonly tooltips = viewChildren(MatTooltip);
  private readonly menus = viewChildren(MatMenuTrigger);

  /** Hide every tooltip this card owns, for a gallery parking behind a photo page. */
  hideTooltips(): void {
    closeOverlayDirectives(this.tooltips());
  }

  /** Close overlays before the gallery parks behind a photo. */
  closeOverlays(): void {
    closeOverlayDirectives(this.tooltips(), this.menus());
  }

  cycleStarRating(): void {
    const current = this.photo().star_rating ?? 0;
    this.starClicked.emit({ photo: this.photo(), star: current >= 5 ? 0 : current + 1 });
  }
}
