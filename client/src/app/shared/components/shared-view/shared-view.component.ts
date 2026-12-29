import { sharedAssetPhoto, type SharedAsset } from '../../utils/shared-album-media';
import { Component, inject, signal, computed, OnInit, effect, viewChild, DestroyRef, ElementRef, afterNextRender, ChangeDetectionStrategy } from '@angular/core';
import { NgTemplateOutlet, NgClass } from '@angular/common';
import { ActivatedRoute, Router } from '@angular/router';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSelectModule } from '@angular/material/select';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatMenuModule } from '@angular/material/menu';
import { MatSliderModule } from '@angular/material/slider';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatInputModule } from '@angular/material/input';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDatepickerModule, MatDatepickerInputEvent } from '@angular/material/datepicker';
import { toIsoDateString } from '../../utils/date-format';
import { firstValueFrom } from 'rxjs';
import { Photo, normalisePhotoFlagsAll } from '../../models/photo.model';
import { ApiService } from '../../../core/services/api.service';
import { DownloadProgressService } from '../../../core/services/download-progress.service';
import { I18nService } from '../../../core/services/i18n.service';
import { TranslatePipe } from '../../pipes/translate.pipe';
import { SortGroupKeyPipe } from '../../pipes/sort-group-key.pipe';
import { FilterDisplayPipe } from '../../pipes/filter-display.pipe';
import { AdditionalFilterDef } from '../../models/filter-def.model';
import { computeRangeFilterUpdate } from '../../utils/range-filter';
import { useDesktopSignal } from '../../utils/media-query';
import { SharedAlbumMediaScope, sharedAlbumMediaUrl } from '../../utils/shared-album-media';
import { copyLines } from '../../utils/clipboard';
import { localSettings } from '../../utils/local-settings';
import {
  SECTION_ORDER, FILTERS_BY_SECTION,
  FilterGroup, SECTION_ICONS,
} from '../../../features/gallery/gallery-filter-sidebar.component';
import { PhotoCardComponent } from '../photo-card/photo-card.component';
import { LazySlideshowComponent } from '../../../features/gallery/lazy-slideshow.component';
import { InfiniteScrollDirective } from '../../directives/infinite-scroll.directive';
import { PluralKeyPipe } from '../../pipes/plural-key.pipe';
import { I18N, i18nKeys } from '../../../core/i18n/keys';
import type { ViewerConfig, SortOption } from '../../../features/gallery/gallery.store';
import { MarkTonePipe } from '../../pipes/mark-tone.pipe';
import { AppUpdateButtonComponent } from '../app-update-button/app-update-button.component';

interface FilterOption {
  value: string;
  count: number;
}

interface FilterOptions {
  cameras: FilterOption[];
  lenses: FilterOption[];
  tags: FilterOption[];
  patterns: FilterOption[];
  categories: FilterOption[];
}

interface SharedAlbumResponse {
  album: { id: number; name: string; description: string; is_smart?: boolean };
  photos: SharedAsset[];
  total: number;
  page: number;
  per_page: number;
  total_pages: number;
  has_more: boolean;
  effective_sort?: string;
  effective_sort_direction?: string;
  sort_options_grouped?: Record<string, SortOption[]>;
  filter_options?: FilterOptions;
  proofing_enabled?: boolean;
}

interface SharedPick {
  asset_id: string;
  picked: boolean;
  comment: string | null;
}

interface SharedFilters {
  camera: string;
  lens: string;
  tag: string;
  date_from: string;
  date_to: string;
  composition_pattern: string;
  category: string;
  hide_blinks: boolean;
  hide_bursts: boolean;
  hide_duplicates: boolean;
  is_monochrome: boolean;
  [key: string]: string | boolean;
}

/** The toggles whose default can be `true` (from viewer config) — unlike every
 *  other filter key, an unchecked box here must still send an explicit '0',
 *  never be omitted, or unchecking it would be a one-way trip: the server
 *  would treat "absent" as "use the default", which can itself be `true`. */
const HIDE_TOGGLE_KEYS = ['hide_blinks', 'hide_bursts', 'hide_duplicates'] as const;

@Component({
  selector: 'app-shared-view',
  standalone: true,
  host: { class: 'block h-full' },
  imports: [
    AppUpdateButtonComponent, MarkTonePipe,
    NgTemplateOutlet, NgClass,
    MatIconModule, MatButtonModule, MatProgressSpinnerModule, MatMenuModule,
    MatSelectModule, MatFormFieldModule, MatSnackBarModule, MatTooltipModule,
    MatSliderModule, MatSidenavModule, MatExpansionModule, MatInputModule, MatCheckboxModule, MatDatepickerModule,
    TranslatePipe, FilterDisplayPipe, SortGroupKeyPipe, PluralKeyPipe,
    PhotoCardComponent, LazySlideshowComponent, InfiniteScrollDirective,
  ],
  changeDetection: ChangeDetectionStrategy.Eager,
  template: `
    @if (loading()) {
      <div class="flex items-center justify-center h-64">
        <mat-spinner diameter="40" [attr.aria-label]="I18N.ui.labels.loading | translate" />
      </div>
    } @else if (error()) {
      <div class="flex flex-col items-center justify-center h-64 text-[var(--mat-sys-on-surface-variant)]">
        <mat-icon class="!text-5xl !w-12 !h-12 mb-4" aria-hidden="true">lock</mat-icon>
        <h1 role="alert" class="m-0 text-base font-normal">{{ error() | translate }}</h1>
        @if (error() === I18N.albums.load_error) {
          <!-- Only a load failure is retryable: an invalid or revoked link fails the same way every time. -->
          <button mat-stroked-button class="mt-4" (click)="retryAlbumLoad()">{{ I18N.gallery.load_error.retry | translate }}</button>
        }
      </div>
    } @else {
      <div class="bg-[var(--mat-sys-surface)] border-b border-[var(--mat-sys-outline-variant)] px-2 md:px-4 py-1 md:py-3">
        <div class="flex items-center gap-2">
          <div class="hidden md:block min-w-0 shrink">
            <h1 class="text-xl font-semibold truncate">{{ entityName() }}</h1>
            @if (description()) {
              <p class="text-sm text-[var(--mat-sys-on-surface-variant)] mt-1">{{ description() }}</p>
            }
            <p class="text-xs text-[var(--mat-sys-on-surface-variant)] mt-1">{{ I18N.albums.photos_count | translate:{ count: total() } }}</p>
          </div>
          <div class="flex items-center gap-1 md:gap-2 flex-1 min-w-0">
            <mat-form-field class="flex-1 min-w-0 md:max-w-xs" subscriptSizing="dynamic">
              <mat-label>{{ I18N.gallery.sort | translate }}</mat-label>
              <mat-select panelWidth="auto" panelClass="nowrap-panel" [value]="sortBy()" (selectionChange)="onSortChange($event.value)">
                @if (sortGroups(); as groups) {
                  @for (group of groups; track group[0]) {
                    <mat-optgroup [label]="('sort_groups.' + (group[0] | sortGroupKey)) | translate">
                      @for (opt of group[1]; track opt.column) {
                        <mat-option [value]="opt.column">{{ 'sort_options.' + opt.column | translate }}</mat-option>
                      }
                    </mat-optgroup>
                  }
                } @else {
                  <mat-option value="aggregate">{{ I18N.gallery.sort_aggregate | translate }}</mat-option>
                  <mat-option value="aesthetic">{{ I18N.gallery.sort_aesthetic | translate }}</mat-option>
                  <mat-option value="date_taken">{{ I18N.gallery.sort_date | translate }}</mat-option>
                }
              </mat-select>
            </mat-form-field>
            <button mat-icon-button (click)="toggleSortDirection()" [matTooltip]="sortDirection() === 'desc' ? (I18N.gallery.sort_desc | translate) : (I18N.gallery.sort_asc | translate)" [attr.aria-label]="sortDirection() === 'desc' ? (I18N.gallery.sort_desc | translate) : (I18N.gallery.sort_asc | translate)">
              <mat-icon>{{ sortDirection() === 'desc' ? 'arrow_downward' : 'arrow_upward' }}</mat-icon>
            </button>
            @if (isManualAlbum()) {
              <button mat-icon-button (click)="filterDrawer.toggle()" [matTooltip]="I18N.gallery.filters | translate" [attr.aria-label]="I18N.gallery.filters | translate">
                <mat-icon [style.color]="filterDrawer.opened || activeFilterCount() ? 'var(--mat-sys-primary)' : ''">tune</mat-icon>
              </button>
            }
            <button mat-icon-button class="shrink-0 ml-auto" (click)="slideshowActive.set(true)" [matTooltip]="I18N.slideshow.start | translate" [attr.aria-label]="I18N.slideshow.start | translate">
              <mat-icon>slideshow</mat-icon>
            </button>
            <app-update-button />
          </div>
        </div>
      </div>

      <mat-sidenav-container class="overflow-hidden" [style.height]="'calc(100% - ' + (selectionCount() > 0 ? '113' : '65') + 'px)'" [class.pb-10]="!isDesktop() && !selectionCount()">
        <mat-sidenav #filterDrawer [mode]="isDesktop() ? 'side' : 'over'" position="end" class="w-[min(320px,100vw)] p-0">
          <div class="overflow-y-auto px-2 pt-4 pb-4 h-full">
            <!-- Equipment -->
            @if (filterOptions()?.cameras?.length || filterOptions()?.lenses?.length) {
              <mat-expansion-panel class="!mb-1">
                <mat-expansion-panel-header>
                  <mat-panel-title class="flex items-center gap-2">
                    <mat-icon class="!text-base !w-5 !h-5 !leading-5 opacity-60">photo_camera</mat-icon>
                    {{ I18N.gallery.sidebar.equipment | translate }}
                    @if (filters().camera || filters().lens) {
                      <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ (filters().camera ? 1 : 0) + (filters().lens ? 1 : 0) }}</span>
                    }
                  </mat-panel-title>
                </mat-expansion-panel-header>
                <div class="flex flex-col gap-2 pb-2">
                  @if (filterOptions()?.cameras?.length) {
                    <mat-form-field subscriptSizing="dynamic" class="w-full">
                      <mat-label>{{ I18N.gallery.camera | translate }}</mat-label>
                      <mat-select [value]="filters().camera" (selectionChange)="updateFilter('camera', $event.value)">
                        <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                        @for (c of filterOptions()!.cameras; track c.value) {
                          <mat-option [value]="c.value">{{ c.value }} ({{ c.count }})</mat-option>
                        }
                      </mat-select>
                    </mat-form-field>
                  }
                  @if (filterOptions()?.lenses?.length) {
                    <mat-form-field subscriptSizing="dynamic" class="w-full">
                      <mat-label>{{ I18N.gallery.lens | translate }}</mat-label>
                      <mat-select [value]="filters().lens" (selectionChange)="updateFilter('lens', $event.value)">
                        <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                        @for (l of filterOptions()!.lenses; track l.value) {
                          <mat-option [value]="l.value">{{ l.value }} ({{ l.count }})</mat-option>
                        }
                      </mat-select>
                    </mat-form-field>
                  }
                </div>
              </mat-expansion-panel>
            }

            <!-- Content -->
            @if (filterOptions()?.tags?.length || filterOptions()?.patterns?.length || filterOptions()?.categories?.length) {
              <mat-expansion-panel class="!mb-1">
                <mat-expansion-panel-header>
                  <mat-panel-title class="flex items-center gap-2">
                    <mat-icon class="!text-base !w-5 !h-5 !leading-5 opacity-60">label</mat-icon>
                    {{ I18N.gallery.sidebar.content | translate }}
                    @if (contentFilterCount()) {
                      <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ contentFilterCount() }}</span>
                    }
                  </mat-panel-title>
                </mat-expansion-panel-header>
                <div class="flex flex-col gap-2 pb-2">
                  @if (filterOptions()?.tags?.length) {
                    <mat-form-field subscriptSizing="dynamic" class="w-full">
                      <mat-label>{{ I18N.gallery.tag | translate }}</mat-label>
                      <mat-select [value]="filters().tag" (selectionChange)="updateFilter('tag', $event.value)">
                        <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                        @for (t of filterOptions()!.tags; track t.value) {
                          <mat-option [value]="t.value">{{ t.value }} ({{ t.count }})</mat-option>
                        }
                      </mat-select>
                    </mat-form-field>
                  }
                  @if (filterOptions()?.patterns?.length) {
                    <mat-form-field subscriptSizing="dynamic" class="w-full">
                      <mat-label>{{ I18N.gallery.composition_pattern | translate }}</mat-label>
                      <mat-select [value]="filters().composition_pattern" (selectionChange)="updateFilter('composition_pattern', $event.value)">
                        <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                        @for (p of filterOptions()!.patterns; track p.value) {
                          <mat-option [value]="p.value">{{ ('composition_patterns.' + p.value) | translate }} ({{ p.count }})</mat-option>
                        }
                      </mat-select>
                    </mat-form-field>
                  }
                  @if (filterOptions()?.categories?.length) {
                    <mat-form-field subscriptSizing="dynamic" class="w-full">
                      <mat-label>{{ I18N.ui.filters.type | translate }}</mat-label>
                      <mat-select [value]="filters().category" (selectionChange)="updateFilter('category', $event.value)">
                        <mat-option value="">{{ I18N.gallery.all | translate }}</mat-option>
                        @for (cat of filterOptions()!.categories; track cat.value) {
                          <mat-option [value]="cat.value">{{ 'category_names.' + cat.value | translate }} ({{ cat.count }})</mat-option>
                        }
                      </mat-select>
                    </mat-form-field>
                  }
                </div>
              </mat-expansion-panel>
            }

            <!-- Date Range -->
            <mat-expansion-panel class="!mb-1">
              <mat-expansion-panel-header>
                <mat-panel-title class="flex items-center gap-2">
                  <mat-icon class="!text-base !w-5 !h-5 !leading-5 opacity-60">calendar_today</mat-icon>
                  {{ I18N.gallery.sidebar.date | translate }}
                  @if (filters().date_from || filters().date_to) {
                    <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ (filters().date_from ? 1 : 0) + (filters().date_to ? 1 : 0) }}</span>
                  }
                </mat-panel-title>
              </mat-expansion-panel-header>
              <div class="flex flex-col gap-2 pb-2">
                <mat-form-field subscriptSizing="dynamic" class="w-full">
                  <mat-label>{{ I18N.gallery.date_from | translate }}</mat-label>
                  <input matInput [matDatepicker]="fromDp" [value]="filters().date_from" (dateChange)="onDateChange('date_from', $event)" />
                  <mat-datepicker-toggle matIconSuffix [for]="fromDp" />
                  <mat-datepicker #fromDp />
                </mat-form-field>
                <mat-form-field subscriptSizing="dynamic" class="w-full">
                  <mat-label>{{ I18N.gallery.date_to | translate }}</mat-label>
                  <input matInput [matDatepicker]="toDp" [value]="filters().date_to" (dateChange)="onDateChange('date_to', $event)" />
                  <mat-datepicker-toggle matIconSuffix [for]="toDp" />
                  <mat-datepicker #toDp />
                </mat-form-field>
              </div>
            </mat-expansion-panel>

            <!-- Display Options -->
            <mat-expansion-panel class="!mb-1">
              <mat-expansion-panel-header>
                <mat-panel-title class="flex items-center gap-2">
                  <mat-icon class="!text-base !w-5 !h-5 !leading-5 opacity-60">display_settings</mat-icon>
                  {{ I18N.gallery.sidebar.display | translate }}
                  @if (displayFilterCount()) {
                    <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ displayFilterCount() }}</span>
                  }
                </mat-panel-title>
              </mat-expansion-panel-header>
              <div class="flex flex-col gap-2 pb-2">
                <mat-checkbox
                  [checked]="filters().hide_blinks"
                  (change)="updateFilter('hide_blinks', $event.checked)"
                >{{ I18N.gallery.hide_blinks | translate }}</mat-checkbox>
                <mat-checkbox
                  [checked]="filters().hide_bursts"
                  (change)="updateFilter('hide_bursts', $event.checked)"
                >{{ I18N.gallery.hide_bursts | translate }}</mat-checkbox>
                <mat-checkbox
                  [checked]="filters().hide_duplicates"
                  (change)="updateFilter('hide_duplicates', $event.checked)"
                >{{ I18N.gallery.hide_duplicates | translate }}</mat-checkbox>
                <mat-checkbox
                  [checked]="filters().is_monochrome"
                  (change)="updateFilter('is_monochrome', $event.checked)"
                >{{ I18N.gallery.monochrome_only | translate }}</mat-checkbox>
              </div>
            </mat-expansion-panel>

            <!-- Metric filter sections (collapsed by default) -->
            @for (group of filterGroups; track group.sectionKey) {
              <mat-expansion-panel class="!mb-1">
                <mat-expansion-panel-header>
                  <mat-panel-title class="flex items-center gap-2">
                    <mat-icon class="!text-base !w-5 !h-5 !leading-5 opacity-60" [class]="group.sectionKey | markTone">{{ sectionIcons[group.sectionKey] || 'tune' }}</mat-icon>
                    {{ group.sectionKey | translate }}
                    @if (rangeSectionActiveCounts()[group.sectionKey]) {
                      <span class="text-xs rounded-full min-w-[1.25rem] h-5 px-1.5 flex items-center justify-center bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] leading-none">{{ rangeSectionActiveCounts()[group.sectionKey] }}</span>
                    }
                  </mat-panel-title>
                </mat-expansion-panel-header>
                <div class="flex flex-col gap-1 pb-1">
                  @for (def of group.filters; track def.id) {
                    <div class="flex flex-col gap-0">
                      <span class="text-xs text-[var(--mat-sys-on-surface-variant)] px-1">{{ def.labelKey | translate }}</span>
                      <div class="flex items-center gap-1">
                        <mat-slider [min]="def.sliderMin" [max]="def.sliderMax" [step]="def.step" class="flex-1">
                          <input matSliderStartThumb
                            [value]="$any(filters())[def.minKey] ? +$any(filters())[def.minKey] : def.sliderMin"
                            (valueChange)="onDynamicRangeChange(def, 'min', $event)"
                            [attr.aria-label]="(def.labelKey | translate) + ' min'" />
                          <input matSliderEndThumb
                            [value]="$any(filters())[def.maxKey] ? +$any(filters())[def.maxKey] : def.sliderMax"
                            (valueChange)="onDynamicRangeChange(def, 'max', $event)"
                            [attr.aria-label]="(def.labelKey | translate) + ' max'" />
                        </mat-slider>
                        <span class="text-xs text-[var(--mat-sys-on-surface-variant)] text-right" [class]="def.spanWidth">{{ filters() | filterDisplay:def }}</span>
                      </div>
                    </div>
                  }
                </div>
              </mat-expansion-panel>
            }

            <!-- Reset filters -->
            @if (activeFilterCount()) {
              <div class="py-3 px-1">
                <button mat-stroked-button class="w-full" (click)="resetFilters()">
                  <mat-icon>close</mat-icon>
                  {{ I18N.gallery.reset_filters | translate }}
                </button>
              </div>
            }
          </div>
        </mat-sidenav>

        <mat-sidenav-content #contentArea>
          <div class="p-2">
            @if (isDesktop()) {
              @for (row of mosaicRows(); track row.photos[0]?.path ?? $index) {
                <div class="flex gap-2 mb-2">
                  @for (photo of row.photos; track photo.path; let i = $index) {
                    <div class="relative" [style.width.px]="row.widths[i]" [style.height.px]="row.height">
                      <app-photo-card
                        [photo]="photo"
                        [sharedAlbum]="mediaScope()"
                        [config]="cardConfig()"
                        [hideDetails]="true"
                        [mosaicMode]="true"
                        [isEditionMode]="false"
                        [isSelected]="selectedPaths().has(photo.path)"
                        [thumbSize]="row.widths[i]"
                        [style.width.px]="row.widths[i]"
                        [style.height.px]="row.height"
                        (selectionChange)="toggleSelection($event.photo, $event.event)"
                        (doubleClicked)="openPhotoDetail($event)"
                      />
                      @if (proofingActive()) {
                        <ng-container [ngTemplateOutlet]="proofingButtons"
                                      [ngTemplateOutletContext]="{ $implicit: photo, btnSize: 'w-8 h-8', iconSize: '!text-lg !w-5 !h-5 !leading-5', commentPos: 'right-10' }" />
                      }
                    </div>
                  }
                </div>
              }
            } @else {
              <div class="grid grid-cols-1 gap-2">
                @for (photo of photos(); track photo.path) {
                  <div class="relative">
                    <app-photo-card
                      [photo]="photo"
                      [sharedAlbum]="mediaScope()"
                      [config]="cardConfig()"
                      [hideDetails]="true"
                      [isEditionMode]="false"
                      [isSelected]="selectedPaths().has(photo.path)"
                      (selectionChange)="toggleSelection($event.photo, $event.event)"
                      (doubleClicked)="openPhotoDetail($event)"
                    />
                    @if (proofingActive()) {
                      <ng-container [ngTemplateOutlet]="proofingButtons"
                                    [ngTemplateOutletContext]="{ $implicit: photo, btnSize: 'w-9 h-9', iconSize: '!text-xl !w-6 !h-6 !leading-6', commentPos: 'right-12' }" />
                    }
                  </div>
                }
              </div>
            }
            <div appInfiniteScroll scrollRoot="mat-sidenav-content" (scrollReached)="onScrollReached()"></div>
          </div>
        </mat-sidenav-content>
      </mat-sidenav-container>

      <!-- Selection action bar -->
      @if (selectionCount()) {
        <div class="fixed bottom-0 left-0 right-0 z-50 flex items-center gap-1 lg:gap-3 px-2 lg:px-6 py-1 lg:py-3 bg-[var(--mat-sys-surface-container)] border-t border-[var(--mat-sys-outline-variant)] shadow-lg">
          <span class="text-sm font-medium shrink-0">{{ I18N.gallery.selection.count | translate:{ count: selectionCount() } }}</span>
          <div class="flex items-center gap-0 lg:gap-2 ml-auto">
            <button mat-icon-button class="lg:!hidden" (click)="clearSelection()" [matTooltip]="I18N.gallery.selection.clear | translate" [attr.aria-label]="I18N.gallery.selection.clear | translate"><mat-icon>close</mat-icon></button>
            <button mat-button class="!hidden lg:!inline-flex" (click)="clearSelection()"><mat-icon>close</mat-icon> {{ I18N.gallery.selection.clear | translate }}</button>
            <button mat-icon-button class="lg:!hidden" (click)="copyPaths()" [matTooltip]="I18N.gallery.selection.copy_filenames | translate" [attr.aria-label]="I18N.gallery.selection.copy_filenames | translate"><mat-icon>content_copy</mat-icon></button>
            <button mat-button class="!hidden lg:!inline-flex" (click)="copyPaths()"><mat-icon>content_copy</mat-icon> {{ I18N.gallery.selection.copy_filenames | translate }}</button>
            <button mat-icon-button class="lg:!hidden" (click)="downloadSelected()" [disabled]="downloading()" [matTooltip]="I18N.gallery.selection.download | translate" [attr.aria-label]="I18N.gallery.selection.download | translate">@if (downloading()) { <mat-spinner diameter="24" class="!inline-block !align-baseline" [attr.aria-label]="I18N.ui.labels.loading | translate" ></mat-spinner> } @else { <mat-icon>download</mat-icon> }</button>
              <button mat-flat-button class="!hidden lg:!inline-flex" (click)="downloadSelected()" [disabled]="downloading()">@if (downloading()) { <mat-spinner diameter="18" class="!inline-block !align-baseline" [attr.aria-label]="I18N.ui.labels.loading | translate" ></mat-spinner> } @else { <mat-icon>download</mat-icon> } {{ downloading() ? (I18N.photo_detail.downloading | translate) : (I18N.gallery.selection.download | translate) }}</button>
          </div>
        </div>
      }

      <!-- Mobile bottom bar -->
      @if (!selectionCount()) {
        <div class="md:hidden fixed bottom-0 left-0 right-0 z-50 h-11 flex items-center gap-2 px-4 bg-[var(--mat-sys-surface-container)] border-t border-[var(--mat-sys-outline-variant)] safe-area-pb">
          <span class="text-sm font-medium truncate">{{ entityName() }}</span>
          <span class="text-xs text-[var(--mat-sys-on-surface-variant)] ml-auto shrink-0">{{ total() }}</span>
        </div>
      }

      <!-- Client proofing: sticky picks counter -->
      @if (proofingActive()) {
        <div class="fixed bottom-14 md:bottom-4 right-4 z-40 flex items-center gap-1.5 rounded-full px-3 py-1.5 bg-[var(--mat-sys-primary)] text-[var(--mat-sys-on-primary)] shadow-lg text-sm font-medium pointer-events-none">
          <mat-icon class="!text-base !w-4 !h-4 !leading-4">favorite</mat-icon>
          {{ picksCount() | pluralKey:I18N.proofing.picks_count:I18N.proofing.picks_count_plural | translate:{ count: picksCount() } }}
        </div>
      }

      <!-- Client proofing: PIN / name setup -->
      @if (pinRequired() || askName()) {
        <div class="fixed bottom-0 left-0 right-0 z-[55] flex flex-wrap items-center gap-2 px-3 md:px-6 py-3 bg-[var(--mat-sys-surface-container)] border-t border-[var(--mat-sys-outline-variant)] shadow-lg">
          <mat-icon class="text-[var(--mat-sys-primary)] shrink-0">favorite</mat-icon>
          <span class="text-sm">{{ (pinRequired() ? I18N.proofing.pin_prompt : I18N.proofing.name_prompt) | translate }}</span>
          @if (pinRequired()) {
            <input #pinInputEl type="password" inputmode="numeric" autocomplete="off"
                   class="w-24 px-2 py-1.5 rounded border bg-transparent text-sm"
                   [class]="pinError() ? 'border-red-500' : 'border-[var(--mat-sys-outline-variant)]'"
                   [placeholder]="I18N.proofing.pin_label | translate"
                   [attr.aria-label]="I18N.proofing.pin_label | translate"
                   [attr.aria-invalid]="pinError()"
                   [attr.aria-describedby]="pinError() ? 'proofing-pin-error' : null"
                   [value]="pinInput()" (input)="pinInput.set($any($event.target).value)"
                   (keydown.enter)="submitProofingSetup()" />
          }
          <input #nameInputEl type="text" maxlength="100"
                 class="w-40 px-2 py-1.5 rounded border border-[var(--mat-sys-outline-variant)] bg-transparent text-sm"
                 [placeholder]="I18N.proofing.name_label | translate"
                 [attr.aria-label]="I18N.proofing.name_label | translate"
                 [value]="nameInput()" (input)="nameInput.set($any($event.target).value)"
                 (keydown.enter)="submitProofingSetup()" />
          <button mat-flat-button (click)="submitProofingSetup()">{{ I18N.proofing.start | translate }}</button>
          @if (!pinRequired()) {
            <button mat-button (click)="askName.set(false)">{{ I18N.proofing.skip | translate }}</button>
          }
          @if (pinError()) {
            <span id="proofing-pin-error" role="alert" class="text-sm text-red-500">{{ I18N.proofing.pin_invalid | translate }}</span>
          }
        </div>
      }

      <!-- Client proofing: inline comment editor -->
      @if (commentFor()) {
        <div class="fixed bottom-0 left-0 right-0 z-[60] flex items-center gap-2 px-3 md:px-6 py-3 bg-[var(--mat-sys-surface-container)] border-t border-[var(--mat-sys-outline-variant)] shadow-lg">
          <mat-icon class="opacity-60 shrink-0">chat_bubble_outline</mat-icon>
          <input #commentInputEl type="text" maxlength="2000"
                 class="flex-1 min-w-0 px-2 py-1.5 rounded border border-[var(--mat-sys-outline-variant)] bg-transparent text-sm"
                 [placeholder]="I18N.proofing.comment_placeholder | translate"
                 [attr.aria-label]="I18N.proofing.comment_placeholder | translate"
                 [value]="commentDraft()" (input)="commentDraft.set($any($event.target).value)"
                 (keydown.enter)="saveComment()" />
          <button mat-button (click)="commentFor.set(null)">{{ I18N.ui.buttons.cancel | translate }}</button>
          <button mat-flat-button (click)="saveComment()">{{ I18N.ui.buttons.save | translate }}</button>
        </div>
      }

      <!-- Slideshow overlay -->
      @if (slideshowActive()) {
        <app-lazy-slideshow
          [photos]="photos()"
          [hasMore]="hasMore()"
          [loading]="loadingMore()"
          [sharedAlbum]="mediaScope()"
          (loadMore)="onScrollReached()"
          (closed)="slideshowActive.set(false)"
        />
      }

      <!-- Client proofing: pick + comment overlay buttons (shared by mosaic & grid) -->
      <ng-template #proofingButtons let-photo let-btnSize="btnSize" let-iconSize="iconSize" let-commentPos="commentPos">
        <button class="absolute top-1 right-1 z-10 flex items-center justify-center rounded-full bg-black/40 text-white hover:bg-black/60 cursor-pointer"
                [ngClass]="btnSize"
                [matTooltip]="(pickedPaths().has(photo.path) ? I18N.proofing.unpick : I18N.proofing.pick) | translate"
                [attr.aria-label]="(pickedPaths().has(photo.path) ? I18N.proofing.unpick : I18N.proofing.pick) | translate"
                [attr.aria-pressed]="pickedPaths().has(photo.path)"
                (click)="togglePick(photo, $event)">
          <mat-icon [ngClass]="iconSize" [class.!text-red-400]="pickedPaths().has(photo.path)">{{ pickedPaths().has(photo.path) ? 'favorite' : 'favorite_border' }}</mat-icon>
        </button>
        <button class="absolute top-1 z-10 flex items-center justify-center rounded-full bg-black/40 text-white hover:bg-black/60 cursor-pointer"
                [ngClass]="[btnSize, commentPos]"
                [matTooltip]="I18N.proofing.comment | translate"
                [attr.aria-label]="I18N.proofing.comment | translate"
                (click)="openComment(photo, $event)">
          <mat-icon [ngClass]="iconSize" [class.!text-amber-300]="pickComments().has(photo.path)">{{ pickComments().has(photo.path) ? 'chat' : 'chat_bubble_outline' }}</mat-icon>
        </button>
      </ng-template>
    }
  `,
})
export class SharedViewComponent implements OnInit {
  protected readonly I18N = i18nKeys();
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly api = inject(ApiService);
  private readonly downloadProgress = inject(DownloadProgressService);
  private readonly i18n = inject(I18nService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly destroyRef = inject(DestroyRef);
  private readonly contentArea = viewChild<ElementRef<HTMLElement>>('contentArea');
  private readonly scrollDirective = viewChild(InfiniteScrollDirective);
  // Proofing editor inputs — focused when their bar opens (a11y keyboard flow).
  private readonly commentInputEl = viewChild<ElementRef<HTMLInputElement>>('commentInputEl');
  private readonly pinInputEl = viewChild<ElementRef<HTMLInputElement>>('pinInputEl');
  private readonly nameInputEl = viewChild<ElementRef<HTMLInputElement>>('nameInputEl');

  // Loading state
  protected readonly loading = signal(true);
  protected readonly loadingMore = signal(false);
  protected readonly downloading = signal(false);
  /** An i18n key, translated in the template: this is set before the translations have loaded. */
  protected readonly error = signal('');

  // Entity data
  protected readonly entityName = signal('');
  protected readonly description = signal('');
  protected readonly photos = signal<Photo[]>([]);
  protected readonly total = signal(0);
  protected readonly hasMore = signal(false);
  protected readonly isManualAlbum = signal(false);

  // Config (for sort options and card config)
  // Partial: the shared view synthesises a config from the album response when
  // /api/config has not been read, so it legitimately holds a subset of the keys.
  protected readonly config = signal<Partial<ViewerConfig> | null>(null);

  protected readonly cardConfig = computed(() => {
    const c = this.config();
    if (!c) return null;
    return { quality_thresholds: c.quality_thresholds, features: {} };
  });

  // Sort
  protected readonly sortBy = signal('aggregate');
  protected readonly sortDirection = signal<'asc' | 'desc'>('desc');

  protected readonly sortGroups = computed(() => {
    const grouped = this.config()?.sort_options_grouped;
    if (!grouped) return null;
    return Object.entries(grouped);
  });

  // Filters (for manual albums)
  protected readonly filters = signal<SharedFilters>({
    camera: '', lens: '', tag: '', date_from: '', date_to: '',
    composition_pattern: '', category: '',
    hide_blinks: false, hide_bursts: false, hide_duplicates: false, is_monochrome: false,
  });
  protected readonly filterOptions = signal<FilterOptions | null>(null);
  protected readonly filterGroups: FilterGroup[] = SECTION_ORDER.map(sectionKey => ({
    sectionKey,
    filters: FILTERS_BY_SECTION[sectionKey],
  }));
  protected readonly sectionIcons = SECTION_ICONS;

  /** The three hide toggles' viewer-config defaults, false until /config has
   *  loaded (or failed to). Active-filter counts compare against this rather
   *  than against a hardcoded false, since the owner's default can be true. */
  protected readonly hideDefaults = computed((): Pick<SharedFilters, 'hide_blinks' | 'hide_bursts' | 'hide_duplicates'> => {
    const d = this.config()?.defaults;
    return {
      hide_blinks: d?.hide_blinks ?? false,
      hide_bursts: d?.hide_bursts ?? false,
      hide_duplicates: d?.hide_duplicates ?? false,
    };
  });

  protected readonly rangeSectionActiveCounts = computed((): Record<string, number> => {
    const f = this.filters();
    const counts: Record<string, number> = {};
    for (const sectionKey of SECTION_ORDER) {
      counts[sectionKey] = FILTERS_BY_SECTION[sectionKey].filter(
        def => f[def.minKey] || f[def.maxKey]
      ).length;
    }
    return counts;
  });
  protected readonly activeFilterCount = computed(() => {
    const f = this.filters();
    let count = [f.camera, f.lens, f.tag, f.date_from, f.date_to, f.composition_pattern, f.category].filter(v => !!v).length
      + this.displayFilterCount();
    const sectionCounts = this.rangeSectionActiveCounts();
    for (const key of SECTION_ORDER) {
      count += sectionCounts[key] ?? 0;
    }
    return count;
  });
  protected readonly contentFilterCount = computed(() => {
    const f = this.filters();
    return (f.tag ? 1 : 0) + (f.composition_pattern ? 1 : 0) + (f.category ? 1 : 0);
  });
  protected readonly displayFilterCount = computed(() => {
    const f = this.filters();
    const d = this.hideDefaults();
    return (f.hide_blinks !== d.hide_blinks ? 1 : 0)
      + (f.hide_bursts !== d.hide_bursts ? 1 : 0)
      + (f.hide_duplicates !== d.hide_duplicates ? 1 : 0)
      + (f.is_monochrome ? 1 : 0);
  });

  // Responsive: force single-column grid on small screens
  private readonly desktop = useDesktopSignal();
  protected readonly isDesktop = this.desktop.isDesktop;

  // Mosaic
  protected readonly containerWidth = signal(0);
  protected readonly mosaicRows = computed(() => {
    const photos = this.photos();
    const width = this.containerWidth();
    const targetHeight = 168;
    const gap = 8;

    if (!photos.length || width <= 0) return [];

    const rows: { photos: Photo[]; widths: number[]; height: number }[] = [];
    let rowPhotos: Photo[] = [];
    let rowAspects: number[] = [];

    for (const photo of photos) {
      const aspect = (photo.image_width && photo.image_height)
        ? photo.image_width / photo.image_height
        : 4 / 3;
      rowPhotos.push(photo);
      rowAspects.push(aspect);

      const totalAspect = rowAspects.reduce((a, b) => a + b, 0);
      const availableWidth = width - (rowPhotos.length - 1) * gap;
      const rowHeight = availableWidth / totalAspect;

      if (rowHeight <= targetHeight) {
        const widths = rowAspects.map(a => Math.floor(a * rowHeight));
        const usedWidth = widths.reduce((a, b) => a + b, 0) + (widths.length - 1) * gap;
        widths[widths.length - 1] += width - usedWidth;
        rows.push({ photos: [...rowPhotos], widths, height: Math.floor(rowHeight) });
        rowPhotos = [];
        rowAspects = [];
      }
    }

    if (rowPhotos.length) {
      const widths = rowAspects.map(a => Math.floor(a * targetHeight));
      rows.push({ photos: [...rowPhotos], widths, height: targetHeight });
    }

    return rows;
  });

  // Slideshow
  protected readonly slideshowActive = signal(false);

  // Multi-select
  private readonly selectedFiles = signal<Map<string, string>>(new Map());
  protected readonly selectedPaths = computed(() => new Set(this.selectedFiles().keys()));
  protected readonly selectionCount = computed(() => this.selectedPaths().size);
  private lastSelectedPath: string | null = null;

  // Client proofing (session JWT scoped to this album, carried explicitly —
  // the shared page has no logged-in user)
  private static readonly PROOFING_NAME_KEY = 'facet_proofing_name';
  private readonly http = inject(HttpClient);
  protected readonly proofingToken = signal<string | null>(null);
  protected readonly proofingActive = computed(() => this.proofingToken() !== null);
  protected readonly pinRequired = signal(false);
  protected readonly pinError = signal(false);
  protected readonly askName = signal(false);
  protected readonly pinInput = signal('');
  protected readonly nameInput = signal('');
  protected readonly pickedPaths = signal<Set<string>>(new Set());
  protected readonly pickComments = signal<Map<string, string>>(new Map());
  protected readonly picksCount = computed(() => this.pickedPaths().size);
  protected readonly commentFor = signal<Photo | null>(null);
  protected readonly commentDraft = signal('');
  private proofingInitDone = false;

  private entityId = 0;
  private token = '';
  protected readonly mediaScope = signal<SharedAlbumMediaScope | null>(null);
  private requestEpoch = 0;

  private mediaCurrent(scope: SharedAlbumMediaScope): boolean {
    return !this.destroyRef.destroyed && this.mediaScope() === scope
      && this.route.snapshot.queryParamMap.get('token') === scope.token
      && Number(this.route.snapshot.paramMap.get('albumId')) === scope.albumId;
  }
  private currentPage = 1;
  private sortApplied = false;
  private resizeObserver: ResizeObserver | null = null;

  constructor() {
    afterNextRender(() => {
      this.desktop.setup();
    });

    // Set up ResizeObserver once loading completes and mat-sidenav-content is in the DOM
    effect(() => {
      if (!this.loading() && !this.resizeObserver) {
        // Defer to next microtask so Angular renders the sidenav container first
        queueMicrotask(() => this.setupResizeObserver());
      }
    });
    // Move keyboard focus into the proofing editors when they open (the viewChild
    // signal updates once the @if renders its input, re-running the effect).
    effect(() => {
      if (this.commentFor()) this.commentInputEl()?.nativeElement.focus();
    });
    effect(() => {
      if (this.pinRequired() || this.askName()) {
        (this.pinRequired() ? this.pinInputEl() : this.nameInputEl())?.nativeElement.focus();
      }
    });
    this.destroyRef.onDestroy(() => {
      this.desktop.cleanup();
      if (this.rangeDebounce) clearTimeout(this.rangeDebounce);
      this.resizeObserver?.disconnect();
      this.resizeObserver = null;
    });
  }

  async ngOnInit(): Promise<void> {
    this.entityId = Number(this.route.snapshot.paramMap.get('albumId'));
    this.token = this.route.snapshot.queryParamMap.get('token') ?? '';

    if (!Number.isSafeInteger(this.entityId) || this.entityId <= 0 || !this.token) {
      this.error.set(I18N.albums.invalid_share_link);
      this.loading.set(false);
      return;
    }
    const scope = { albumId: this.entityId, token: this.token };
    this.mediaScope.set(scope);

    // Fetch config for quality thresholds (used by photo cards)
    try {
      const cfg = await firstValueFrom(this.api.get<Partial<ViewerConfig>>('/config'));
      if (!this.mediaCurrent(scope)) return;
      this.config.set(cfg);
      // Manual albums start with the owner's own hide toggles, not all-off —
      // otherwise a shared link shows every burst frame while the owner sees one.
      this.filters.update(f => ({ ...f, ...this.hideDefaults() }));
    } catch {
      // Non-critical — continue without config
    }

    if (this.mediaCurrent(scope)) await this.loadPage(1);
  }

  protected onSortChange(value: string): void {
    this.sortApplied = true;
    this.sortBy.set(value);
    this.reloadFromFirstPage();
  }

  protected toggleSortDirection(): void {
    this.sortApplied = true;
    this.sortDirection.update(d => d === 'desc' ? 'asc' : 'desc');
    this.reloadFromFirstPage();
  }

  protected updateFilter(key: keyof SharedFilters, value: string | boolean): void {
    this.filters.update(f => ({ ...f, [key]: value }));
    this.refreshFiltered();
  }

  protected onDateChange(key: keyof SharedFilters, event: MatDatepickerInputEvent<Date>): void {
    this.updateFilter(key, toIsoDateString(event.value));
  }

  private rangeDebounce: ReturnType<typeof setTimeout> | null = null;

  protected onDynamicRangeChange(def: AdditionalFilterDef, side: 'min' | 'max', value: number): void {
    const { key, value: filterValue } = computeRangeFilterUpdate(
      def, side, value, this.filters()[def.minKey],
    );
    this.filters.update(f => ({ ...f, [key]: filterValue }));
    if (this.rangeDebounce) clearTimeout(this.rangeDebounce);
    this.rangeDebounce = setTimeout(() => this.refreshFiltered(), 300);
  }

  protected resetFilters(): void {
    this.filters.set({
      camera: '', lens: '', tag: '', date_from: '', date_to: '',
      composition_pattern: '', category: '',
      ...this.hideDefaults(), is_monochrome: false,
    });
    this.refreshFiltered();
  }

  /** Reload photos without destroying the DOM (no loading spinner). */
  private async refreshFiltered(): Promise<void> {
    this.loadingMore.set(true);
    this.currentPage = 1;
    const request = this.loadPage(1);
    const epoch = this.requestEpoch;
    try { await request; }
    finally { if (epoch === this.requestEpoch && !this.destroyRef.destroyed) this.loadingMore.set(false); }
  }

  protected onScrollReached(): void {
    if (this.hasMore() && !this.loadingMore() && !this.loading()) {
      this.loadingMore.set(true);
      const request = this.loadPage(this.currentPage + 1, true);
      const epoch = this.requestEpoch;
      request.then(loaded => {
        // A failed page leaves the sentinel on screen: re-arming it would refire
        // the failing request at once. Scrolling away and back retries it.
        if (loaded && epoch === this.requestEpoch && !this.destroyRef.destroyed) this.scrollDirective()?.recheck();
      }).finally(() => {
        if (epoch === this.requestEpoch && !this.destroyRef.destroyed) this.loadingMore.set(false);
      });
    }
  }

  // --- Multi-select ---

  protected toggleSelection(photo: Photo, event?: MouseEvent): void {
    const photos = this.photos();
    const clickedIndex = photos.findIndex(p => p.path === photo.path);
    const next = new Map(this.selectedFiles());

    const anchorIndex = photos.findIndex(p => p.path === this.lastSelectedPath);
    if (event?.shiftKey && anchorIndex >= 0 && clickedIndex >= 0) {
      const start = Math.min(anchorIndex, clickedIndex);
      const end = Math.max(anchorIndex, clickedIndex);
      for (let i = start; i <= end; i++) {
        next.set(photos[i].path, photos[i].filename);
      }
    } else if (next.has(photo.path)) {
      next.delete(photo.path);
    } else {
      next.set(photo.path, photo.filename);
    }

    if (clickedIndex >= 0) this.lastSelectedPath = photo.path;
    this.selectedFiles.set(next);
  }

  protected clearSelection(): void {
    this.selectedFiles.set(new Map());
    this.lastSelectedPath = null;
  }

  protected copyPaths(): void {
    const filenames = [...this.selectedFiles().values()];
    copyLines(filenames).then(
      () => this.snackBar.open(this.i18n.t(I18N.gallery.selection.copied), '', { duration: 2000 }),
      () => this.snackBar.open(this.i18n.t(I18N.ui.copy_failed), '', { duration: 3000 }),
    );
  }

  protected async downloadSelected(type = 'original', profile?: string): Promise<void> {
    const scope = this.mediaScope();
    if (!scope || type !== 'original' || profile || this.downloading()) return;
    const current = () => this.mediaCurrent(scope);
    if (!current()) return;
    const files = [...this.selectedFiles()];
    this.downloading.set(true);
    try {
      await this.downloadProgress.run(
        files.map(([path, filename]) => ({ url: sharedAlbumMediaUrl(scope, 'download', path), filename })),
        current,
      );
    } finally {
      this.downloading.set(false);
    }
  }

  // --- Client proofing ---

  private initProofing(): void {
    if (this.proofingInitDone) return;
    this.proofingInitDone = true;
    const storedName = localSettings.getItem(SharedViewComponent.PROOFING_NAME_KEY) ?? '';
    this.nameInput.set(storedName);
    void this.mintProofingSession(storedName, '');
  }

  private async mintProofingSession(clientName: string, pin: string): Promise<boolean> {
    try {
      const res = await firstValueFrom(this.http.post<{ session_token: string }>(
        `/api/shared/album/${this.entityId}/session`,
        { token: this.token, pin, client_name: clientName },
      ));
      this.proofingToken.set(res.session_token);
      this.pinRequired.set(false);
      this.pinError.set(false);
      if (!localSettings.getItem(SharedViewComponent.PROOFING_NAME_KEY)) {
        this.askName.set(true);
      }
      await this.loadPicks();
      return true;
    } catch (e: unknown) {
      if (e instanceof HttpErrorResponse && e.status === 403) {
        const detail = (e.error as { detail?: string } | null)?.detail;
        if (detail === 'pin_required') {
          this.pinRequired.set(true);
        } else if (detail === 'pin_invalid') {
          this.pinRequired.set(true);
          this.pinError.set(true);
        }
      }
      return false;
    }
  }

  protected async submitProofingSetup(): Promise<void> {
    const name = this.nameInput().trim();
    const ok = await this.mintProofingSession(name, this.pinInput().trim());
    if (ok) {
      if (name) localSettings.setItem(SharedViewComponent.PROOFING_NAME_KEY, name);
      this.askName.set(false);
    }
  }

  private proofingHeaders(): Record<string, string> {
    return { Authorization: `Bearer ${this.proofingToken()}` };
  }

  private async loadPicks(): Promise<void> {
    try {
      const res = await firstValueFrom(this.http.get<{ picks: SharedPick[] }>(
        `/api/shared/album/${this.entityId}/picks`,
        { headers: this.proofingHeaders() },
      ));
      const picked = new Set<string>();
      const comments = new Map<string, string>();
      for (const pick of res.picks) {
        if (pick.picked) picked.add(pick.asset_id);
        if (pick.comment) comments.set(pick.asset_id, pick.comment);
      }
      this.pickedPaths.set(picked);
      this.pickComments.set(comments);
    } catch {
      // Non-critical — picks simply start empty
    }
  }

  private async putPick(path: string, picked: boolean, comment?: string): Promise<boolean> {
    if (!this.proofingToken()) return false;
    try {
      await firstValueFrom(this.http.put(
        `/api/shared/album/${this.entityId}/picks`,
        comment === undefined ? { asset_id: path, picked } : { asset_id: path, picked, comment },
        { headers: this.proofingHeaders() },
      ));
      return true;
    } catch {
      this.snackBar.open(this.i18n.t(I18N.proofing.save_error), '', { duration: 3000 });
      return false;
    }
  }

  protected async togglePick(photo: Photo, event: Event): Promise<void> {
    event.preventDefault();
    event.stopPropagation();
    const picked = !this.pickedPaths().has(photo.path);
    this.pickedPaths.update(prev => {
      const next = new Set(prev);
      if (picked) next.add(photo.path); else next.delete(photo.path);
      return next;
    });
    const ok = await this.putPick(photo.path, picked);
    if (!ok) {
      this.pickedPaths.update(prev => {
        const next = new Set(prev);
        if (picked) next.delete(photo.path); else next.add(photo.path);
        return next;
      });
    }
  }

  protected openComment(photo: Photo, event: Event): void {
    event.preventDefault();
    event.stopPropagation();
    this.commentDraft.set(this.pickComments().get(photo.path) ?? '');
    this.commentFor.set(photo);
  }

  protected async saveComment(): Promise<void> {
    const photo = this.commentFor();
    if (!photo) return;
    const comment = this.commentDraft().trim();
    const ok = await this.putPick(photo.path, this.pickedPaths().has(photo.path), comment);
    if (ok) {
      this.pickComments.update(prev => {
        const next = new Map(prev);
        if (comment) next.set(photo.path, comment); else next.delete(photo.path);
        return next;
      });
      this.commentFor.set(null);
    }
  }

  // --- Photo detail navigation ---

  protected openPhotoDetail(photo: Photo): void {
    this.router.navigate(
      [`/shared/album/${this.entityId}/photo`],
      {
        queryParams: { asset_id: photo.path, token: this.token },
      },
    );
  }

  // --- Data loading ---

  private async reloadFromFirstPage(): Promise<void> {
    this.resizeObserver?.disconnect();
    this.resizeObserver = null;
    this.loading.set(true);
    this.loadingMore.set(false);
    this.photos.set([]);
    this.currentPage = 1;
    await this.loadPage(1);
  }

  protected retryAlbumLoad(): void {
    this.error.set('');
    this.loading.set(true);
    void this.loadPage(1);
  }

  /** Resolves false when the request failed. */
  private async loadPage(page: number, append = false): Promise<boolean> {
    const scope = this.mediaScope();
    if (!scope || !this.mediaCurrent(scope)) return false;
    const epoch = ++this.requestEpoch;
    try {
      await this.loadAlbumPage(page, append, scope, epoch);
      return true;
    } catch (e: unknown) {
      if (epoch !== this.requestEpoch || !this.mediaCurrent(scope)) return false;
      const failure = e instanceof HttpErrorResponse && (e.status === 403 || e.status === 401)
        ? I18N.albums.share_link_revoked
        : I18N.albums.load_error;
      // The first page reaching an empty grid is the one case the error page
      // fits: there is nothing on screen to preserve. An append or an in-place
      // refresh keeps the grid -- one failed request must not throw away what
      // the guest is already looking at; scrolling or re-picking a filter
      // retries it.
      if (page === 1 && !append && this.photos().length === 0) {
        this.error.set(failure);
        return false;
      }
      // A kept grid after a failed refresh still holds the previous filter's
      // photos: paging it would append the new filter's next page onto them.
      if (!append) this.hasMore.set(false);
      this.snackBar.open(this.i18n.t(failure), '', { duration: 3000 });
      return false;
    } finally {
      if (epoch === this.requestEpoch && this.mediaCurrent(scope)) this.loading.set(false);
    }
  }

  private async loadAlbumPage(page: number, append: boolean, scope: SharedAlbumMediaScope, epoch: number): Promise<void> {
    const params: Record<string, string | number> = {
      token: scope.token,
      page,
    };

    // Only send sort params if user has explicitly changed sort (let backend use saved default otherwise)
    if (this.sortApplied) {
      params['sort'] = this.sortBy();
      params['sort_direction'] = this.sortDirection() === 'desc' ? 'DESC' : 'ASC';
    }

    // Add active filters to API call
    for (const [key, value] of Object.entries(this.filters())) {
      if ((HIDE_TOGGLE_KEYS as readonly string[]).includes(key)) {
        params[key] = value ? '1' : '0';
      } else if (value) {
        params[key] = typeof value === 'boolean' ? '1' : value;
      }
    }

    const res = await firstValueFrom(
      this.api.get<SharedAlbumResponse>(`/shared/album/${scope.albumId}`, params),
    );
    if (epoch !== this.requestEpoch || !this.mediaCurrent(scope)) return;
    this.entityName.set(res.album.name);
    this.description.set(res.album.description);
    this.isManualAlbum.set(!res.album.is_smart);
    if (res.proofing_enabled) {
      this.initProofing();
    }
    this.total.set(res.total);
    this.hasMore.set(res.has_more);
    this.currentPage = res.page;

    // Sync sort signals from API response (for saved smart album defaults)
    if (res.effective_sort) {
      this.sortBy.set(res.effective_sort);
      this.sortDirection.set(res.effective_sort_direction === 'ASC' ? 'asc' : 'desc');
    }

    // Apply sort_options_grouped from API response if available and config doesn't have them
    const grouped = res.sort_options_grouped;
    if (grouped && !this.config()?.sort_options_grouped) {
      this.config.update(c => c ? { ...c, sort_options_grouped: grouped } : { sort_options_grouped: grouped });
    }

    // Store filter options (returned on page 1 for manual albums)
    if (res.filter_options) {
      this.filterOptions.set(res.filter_options);
    }

    this.applyPhotos(res.photos.map(sharedAssetPhoto), append);
  }

  private applyPhotos(wirePhotos: Photo[], append: boolean): void {
    const photos = normalisePhotoFlagsAll(wirePhotos);
    // Ensure tags_list exists on all photos
    for (const p of photos) {
      if (!p.tags_list) {
        p.tags_list = p.tags ? p.tags.split(',').map(t => t.trim()) : [];
      }
      if (!p.persons) {
        p.persons = [];
      }
    }
    if (append) {
      this.photos.update(prev => [...prev, ...photos]);
    } else {
      this.photos.set(photos);
    }
  }

  // --- ResizeObserver ---

  private setupResizeObserver(): void {
    this.resizeObserver = new ResizeObserver(entries => {
      for (const entry of entries) {
        this.containerWidth.set(Math.floor(entry.contentRect.width));
      }
    });

    const content = document.querySelector('mat-sidenav-content') ?? this.contentArea()?.nativeElement;
    if (content) {
      this.resizeObserver.observe(content);
    }
  }
}
