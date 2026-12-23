import { Component, inject, signal, computed, effect, untracked, OnDestroy, afterNextRender, viewChild, TemplateRef, ChangeDetectionStrategy } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { firstValueFrom, map, tap } from 'rxjs';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { PageHelpService } from '../../core/services/page-help.service';
import { HeaderSlotService } from '../../core/services/header-slot.service';
import { CapsuleFiltersService } from './capsule-filters.service';
import { localizeCapsule } from './capsule-title';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';
import { DateRangeFilterComponent } from '../../shared/components/date-range-filter/date-range-filter.component';
import { ThumbnailUrlPipe, ThumbnailSrcsetPipe } from '../../shared/pipes/thumbnail-url.pipe';
import { InfiniteScrollDirective } from '../../shared/directives/infinite-scroll.directive';
import { Photo, normalisePhotoFlagsAll } from '../../shared/models/photo.model';
import { SlideshowComponent } from '../gallery/slideshow.component';
import { ALBUM_NAME_MAX_LENGTH, CreateAlbumDialogComponent, CreateAlbumDialogData } from '../albums/create-album-dialog.component';
import { I18N, i18nKeys } from '../../core/i18n/keys';

interface Capsule {
  type: string;
  id: string;
  title: string;
  title_key: string;
  title_params: Record<string, string>;
  subtitle: string;
  cover_photo_path?: string | null;
  preview_revision?: string | null;
  photo_count: number;
  icon: string;
}

interface CapsulesResponse {
  capsules: Capsule[];
  total: number;
  page: number;
  per_page: number;
  has_more: boolean;
}

@Component({
  selector: 'app-capsules',
  standalone: true,
  host: { class: 'block px-4 pt-4 pb-4' },
  imports: [
    MatButtonModule,
    MatIconModule,
    MatProgressSpinnerModule,
    MatTooltipModule,
    MatSnackBarModule,
    TranslatePipe,
    ThumbnailUrlPipe,
    ThumbnailSrcsetPipe,
    InfiniteScrollDirective,
    SlideshowComponent,
    DateRangeFilterComponent,
  ],
  changeDetection: ChangeDetectionStrategy.Eager,
  template: `
    <h1 class="sr-only">{{ I18N.capsules.title | translate }}</h1>
    <ng-template #capsulesToolbar>
      <app-date-range-filter
        [from]="capsuleFilters.dateFrom()" [to]="capsuleFilters.dateTo()"
        fromLabel="capsules.date_from" toLabel="capsules.date_to"
        fromClass="!hidden lg:!inline-flex w-44" toClass="!hidden lg:!inline-flex w-44"
        (fromChange)="capsuleFilters.dateFrom.set($event)" (toChange)="capsuleFilters.dateTo.set($event)" />
      <button class="!hidden lg:!inline-flex" mat-icon-button [disabled]="capsuleFilters.refreshing()" [matTooltip]="I18N.capsules.regenerate | translate" [attr.aria-label]="I18N.capsules.regenerate | translate" (click)="capsuleFilters.regenerate.set(capsuleFilters.regenerate() + 1)">
        <mat-icon>refresh</mat-icon>
      </button>
    </ng-template>

    @if (loading() && capsules().length === 0) {
      <div class="flex flex-col items-center justify-center py-16 gap-3">
        <mat-spinner diameter="48" [attr.aria-label]="I18N.ui.labels.loading | translate" />
        <p class="text-sm text-[var(--mat-sys-on-surface-variant)]">{{ I18N.capsules.loading | translate }}</p>
      </div>
    }

    @if (capsules().length === 0 && !hasMore() && !loading() && !loadError()) {
      <div class="text-center py-16 text-[var(--mat-sys-on-surface-variant)]">
        <mat-icon class="!text-5xl !w-12 !h-12 mb-4">auto_stories</mat-icon>
        <p>{{ I18N.capsules.empty | translate }}</p>
      </div>
    }

    @if (loadError() && !loading()) {
      <div role="alert" class="flex items-center justify-center gap-3 py-10 text-sm">
        <span>{{ 'errors.server_error' | translate }}</span>
        <button mat-stroked-button (click)="loadCapsules(true)">{{ 'gallery.load_error.retry' | translate }}</button>
      </div>
    }

    <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
      @for (capsule of capsules(); track capsule.id) {
        @let cardTitle = capsule.title_key | translate:capsule.title_params;
        <div
          class="group flex flex-col rounded-xl overflow-hidden bg-[var(--mat-sys-surface-container)] hover:shadow-lg transition-shadow cursor-pointer text-left w-full"
          role="button"
          tabindex="0"
          [attr.aria-label]="cardTitle"
          (click)="playCapsule(capsule)"
          (keydown.enter)="onCardKeydown($event, capsule)"
          (keydown.space)="onCardKeydown($event, capsule, true)"
        >
          @if (capsule.cover_photo_path) {
            <div class="relative w-full aspect-[4/3] overflow-hidden">
              <img [src]="capsule.cover_photo_path | thumbnailUrl:320:capsule.preview_revision" [srcset]="capsule.cover_photo_path | thumbnailSrcset:capsule.preview_revision" sizes="(min-width: 1280px) 17vw, (min-width: 1024px) 20vw, (min-width: 768px) 25vw, (min-width: 640px) 34vw, 50vw"
                   [alt]="cardTitle" loading="lazy" decoding="async"
                   class="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300" />
              <div class="absolute inset-x-0 top-0 z-[5] flex items-start gap-1 bg-gradient-to-b from-black/70 to-transparent px-2 pt-1.5 pb-4 pointer-events-none">
                <span class="text-white text-xs font-medium truncate">{{ cardTitle }}</span>
              </div>
              <div class="absolute inset-0 bg-gradient-to-t from-black/60 via-transparent to-transparent"></div>
              <div class="absolute bottom-2 right-2">
                <mat-icon class="!text-white opacity-0 group-hover:opacity-80 transition-opacity">play_circle</mat-icon>
              </div>
            </div>
          } @else {
            <div class="relative w-full aspect-[4/3] flex items-center justify-center overflow-hidden bg-[var(--mat-sys-surface-container-high)]">
              <mat-icon class="!text-4xl !w-10 !h-10 opacity-30">{{ capsule.icon }}</mat-icon>
              <div class="absolute inset-x-0 top-0 z-[5] flex items-start gap-1 bg-gradient-to-b from-black/70 to-transparent px-2 pt-1.5 pb-4 pointer-events-none">
                <span class="text-white text-xs font-medium truncate">{{ cardTitle }}</span>
              </div>
            </div>
          }
          <div class="p-3 flex items-center gap-1">
            <div class="flex-1 min-w-0">
              <div class="flex items-center gap-1.5 text-sm text-[var(--mat-sys-on-surface-variant)]">
                <mat-icon class="!text-xl !w-6 !h-6 !leading-6 inline-flex"
                          [matTooltip]="'capsules.type_' + capsule.type | translate">{{ capsule.icon }}</mat-icon>
                <span class="font-medium">{{ capsule.photo_count }}</span>
              </div>
            </div>
            @if (auth.isEdition()) {
              <button
                mat-icon-button
                class="shrink-0"
                [matTooltip]="I18N.capsules.save_as_album | translate"
                [attr.aria-label]="I18N.capsules.save_as_album | translate"
                (click)="saveAsAlbumFromCard($event, capsule)"
              >
                <mat-icon class="opacity-60">playlist_add</mat-icon>
              </button>
            }
          </div>
        </div>
      }
    </div>

    <!-- Infinite scroll sentinel -->
    @if (hasMore()) {
      <div appInfiniteScroll (scrollReached)="loadMore()" class="flex justify-center py-8">
        @if (loading()) {
          <mat-spinner diameter="32" [attr.aria-label]="I18N.ui.labels.loading | translate" />
        }
      </div>
    }

    <!-- Slideshow overlay -->
    @if (slideshowActive()) {
      <app-slideshow
        [photos]="slideshowPhotos()"
        [hasMore]="false"
        [loading]="slideshowLoading()"
        [initialSlideIndex]="slideshowStartIndex()"
        [transitionType]="currentTransition()"
        (closed)="closeSlideshow()"
        (wrapped)="onSlideshowWrapped()"
        (slideIndexChanged)="onSlideIndexChanged($event)"
      />
    }

    <!-- Transition card between capsules -->
    @if (transitionVisible()) {
      <div class="fixed inset-0 z-[10000] bg-black flex items-center justify-center">
        <div class="text-center text-white animate-pulse">
          @if (nextCapsulePreview(); as next) {
            <mat-icon class="!text-5xl !w-12 !h-12 mb-4 opacity-60">{{ next.icon }}</mat-icon>
            <h2 class="text-2xl font-light mb-2">{{ next.title_key | translate:next.title_params }}</h2>
            <p class="text-sm text-[var(--mat-sys-on-surface-variant)]">{{ I18N.capsules.photos_count | translate:{ count: next.photo_count } }}</p>
          }
        </div>
      </div>
    }
  `,
})
export class CapsulesComponent implements OnDestroy {
  protected readonly I18N = i18nKeys();
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  private readonly i18n = inject(I18nService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly dialog = inject(MatDialog);
  protected readonly capsuleFilters = inject(CapsuleFiltersService);
  private readonly pageHelp = inject(PageHelpService);
  private readonly headerSlot = inject(HeaderSlotService);
  private readonly capsulesToolbar = viewChild<TemplateRef<unknown>>('capsulesToolbar');
  private readonly scrollSentinel = viewChild(InfiniteScrollDirective);

  private readonly loadedCapsules = signal<Capsule[]>([]);
  private readonly titleContext = {
    locale: () => this.i18n.locale(),
    t: (key: string) => this.i18n.t(key),
  };
  /** Titles are rewritten when the interface language changes. */
  protected readonly capsules = computed(() => this.loadedCapsules().map(c => localizeCapsule(c, this.titleContext)));
  protected readonly loading = signal(false);
  protected readonly hasMore = signal(false);
  protected readonly total = signal(0);
  /** A failed load: the empty state must not read as "you have no capsules". */
  protected readonly loadError = signal(false);

  // Slideshow state
  protected readonly slideshowActive = signal(false);
  protected readonly slideshowPhotos = signal<Photo[]>([]);
  protected readonly slideshowLoading = signal(false);
  protected readonly transitionVisible = signal(false);
  protected readonly nextCapsulePreview = signal<Capsule | null>(null);
  protected readonly slideshowStartIndex = signal(0);
  protected readonly currentTransition = signal<string>('crossfade');

  private readonly typeTransitions: Record<string, string> = {
    journey: 'slide',
    location: 'slide',
    faces_of: 'zoom',
    golden: 'kenburns',
    seasonal: 'kenburns',
    color_story: 'blur',
    color_palette: 'blur',
    this_week: 'fade_black',
    progress: 'kenburns',
    star_rating: 'kenburns',
    favorites: 'kenburns',
    person_pair: 'zoom',
    rare_pair: 'flip',
  };

  // Per-capsule shuffle + resume state
  private capsuleShuffledPhotos = new Map<string, Photo[]>();
  private capsuleResumeIndex = new Map<string, number>();
  private currentPlayingCapsuleId = '';

  private shuffledOrder: Capsule[] = [];
  private currentCapsuleIndex = 0;
  private currentPage = 1;
  private readonly perPage = 24;
  private transitionTimer: ReturnType<typeof setTimeout> | null = null;
  private destroyed = false;
  private capsuleRequest = 0;
  private photoRequest = 0;

  constructor() {
    this.pageHelp.setDescription(I18N.capsules.intro);
    afterNextRender(() => {
      this.loadCapsules();
    });
    effect(() => {
      const t = this.capsulesToolbar();
      if (t) this.headerSlot.set(t);
    });
    // Watch for regenerate trigger from header button
    let previousRegenerate = this.capsuleFilters.regenerate();
    effect(() => {
      const regenerate = this.capsuleFilters.regenerate();
      // afterNextRender owns the first load.
      if (regenerate === previousRegenerate) return;
      previousRegenerate = regenerate;
      untracked(() => {
        // With nothing on the grid yet, a load in flight is already building the list.
        if (!this.loading() || this.capsules().length > 0) {
          this.currentPage = 1;
          this.loadCapsules(true, true);
        }
      });
    });
    // A date-range change re-fetches the grid (the regenerate button already
    // did) and drops the per-capsule shuffle/resume caches, whose photos were
    // captured under the old dates — replaying them would show the old range.
    let previousFrom = this.capsuleFilters.dateFrom();
    let previousTo = this.capsuleFilters.dateTo();
    effect(() => {
      const from = this.capsuleFilters.dateFrom();
      const to = this.capsuleFilters.dateTo();
      // afterNextRender owns the first load, including a preset date range.
      if (from === previousFrom && to === previousTo) return;
      // A date input commits on every typed year digit (0002, 0020, 0202,
      // 2025): skip the partial years rather than generate capsules for each.
      if ((from && from < '1000') || (to && to < '1000')) return;
      previousFrom = from;
      previousTo = to;
      untracked(() => {
        this.currentPage = 1;
        this.invalidatePlayback();
        this.loadCapsules(false, true);
      });
    });
  }

  ngOnDestroy(): void {
    this.pageHelp.setDescription(null);
    const t = this.capsulesToolbar();
    if (t) this.headerSlot.clear(t);
    this.destroyed = true;
    this.slideshowActive.set(false);
    this.clearTransitionTimer();
  }

  private async loadCapsules(refresh = false, replace = false): Promise<void> {
    if (this.destroyed || (this.loading() && !replace)) return;
    const request = ++this.capsuleRequest;
    const page = this.currentPage;
    this.loading.set(true);
    this.capsuleFilters.refreshing.set(refresh);
    try {
      const res = await firstValueFrom(
        this.api.get<CapsulesResponse>('/capsules', {
          page,
          per_page: this.perPage,
          date_from: this.capsuleFilters.dateFrom(),
          date_to: this.capsuleFilters.dateTo(),
          ...(refresh ? { refresh: true } : {}),
        }),
      );
      if (this.destroyed || request !== this.capsuleRequest) return;
      // Compare the page this response is FOR, not the current field: a slow
      // page-2 answer landing after a regenerate must not replace the grid.
      if (page === 1) {
        // Regeneration may change the photos behind the same capsule ID.
        if (refresh) this.invalidatePlayback();
        this.loadedCapsules.set(res.capsules);
        this.loadError.set(false);
      } else {
        this.loadedCapsules.update(prev => [...prev, ...res.capsules]);
      }
      this.hasMore.set(res.has_more);
      this.total.set(res.total);
      // The server leaves out capsules whose photos are gone, so a page can come back short or
      // empty with the sentinel still in view, and the observer only reports changes.
      setTimeout(() => this.scrollSentinel()?.recheck());
    } catch {
      if (this.destroyed || request !== this.capsuleRequest) return;
      if (page > 1) {
        // Roll the page back: loadMore already incremented it, and a failed
        // append must be refetched, not skipped. The grid still holds earlier
        // pages, so the loadError banner does not apply — a toast says the
        // append failed instead of silently losing the failed page.
        this.currentPage = page - 1;
        this.snackBar.open(this.i18n.t(I18N.capsules.load_error), '', { duration: 3000 });
      } else {
        this.loadedCapsules.set([]);
        this.total.set(0);
        this.hasMore.set(false);
        this.loadError.set(true);
      }
    } finally {
      if (!this.destroyed && request === this.capsuleRequest) {
        this.loading.set(false);
        this.capsuleFilters.refreshing.set(false);
      }
    }
  }

  protected loadMore(): void {
    if (this.loading() || !this.hasMore()) return;
    this.currentPage++;
    this.loadCapsules();
  }

  protected onCardKeydown(event: Event, capsule: Capsule, preventScroll = false): void {
    // A nested Save as album button handles keyboard activation natively.
    if (event.target !== event.currentTarget) return;
    if (preventScroll) event.preventDefault();
    void this.playCapsule(capsule);
  }

  protected async playCapsule(capsule: Capsule): Promise<void> {
    // Shuffle capsule order for auto-chaining, starting with the selected one
    const all = [...this.capsules()];
    const idx = all.findIndex(c => c.id === capsule.id);
    const rest = [...all.slice(0, idx), ...all.slice(idx + 1)];
    this.shuffleArray(rest);
    this.shuffledOrder = [capsule, ...rest];
    this.currentCapsuleIndex = 0;

    await this.loadAndStartCapsule(capsule);
  }

  private async loadAndStartCapsule(capsule: Capsule): Promise<void> {
    const request = ++this.photoRequest;
    this.currentPlayingCapsuleId = capsule.id;
    this.currentTransition.set(this.typeTransitions[capsule.type] || 'crossfade');
    this.slideshowLoading.set(true);
    this.slideshowActive.set(true);

    // Resume from cached shuffled photos if available
    const existing = this.capsuleShuffledPhotos.get(capsule.id);
    if (existing) {
      this.slideshowStartIndex.set(this.capsuleResumeIndex.get(capsule.id) ?? 0);
      this.slideshowPhotos.set(existing);
      this.slideshowLoading.set(false);
      return;
    }

    try {
      const res = await firstValueFrom(
        this.api.get<{ photos: Photo[]; capsule: Capsule }>(`/capsules/${capsule.id}/photos`, {
          date_from: this.capsuleFilters.dateFrom(),
          date_to: this.capsuleFilters.dateTo(),
        }),
      );
      if (this.destroyed || request !== this.photoRequest) return;

      // Shuffle photos for playback variety
      const shuffled = normalisePhotoFlagsAll(res.photos);
      this.shuffleArray(shuffled);
      this.capsuleShuffledPhotos.set(capsule.id, shuffled);
      this.slideshowStartIndex.set(0);
      this.slideshowPhotos.set(shuffled);
    } catch {
      if (this.destroyed || request !== this.photoRequest) return;
      this.slideshowActive.set(false);
      this.snackBar.open(this.i18n.t(I18N.capsules.load_error), '', { duration: 3000 });
    } finally {
      if (!this.destroyed && request === this.photoRequest) this.slideshowLoading.set(false);
    }
  }

  protected saveAsAlbumFromCard(event: Event, capsule: Capsule): void {
    event.stopPropagation();
    const params = new URLSearchParams();
    if (this.capsuleFilters.dateFrom()) params.set('date_from', this.capsuleFilters.dateFrom());
    if (this.capsuleFilters.dateTo()) params.set('date_to', this.capsuleFilters.dateTo());
    const qs = params.toString();
    const url = `/capsules/${capsule.id}/save-album${qs ? '?' + qs : ''}`;
    const data: CreateAlbumDialogData = {
      // The title on the card, within the length an album name may have.
      name: this.i18n.t(capsule.title_key, capsule.title_params).slice(0, ALBUM_NAME_MAX_LENGTH),
      create: (name, description) => this.api
        .post<{ album_id: number; name: string }>(url, { name, description })
        .pipe(
          // Here, not on close: the album is stored even if the dialog was cancelled meanwhile.
          tap(() => this.snackBar.open(
            this.i18n.t(I18N.capsules.saved_as_album),
            '', { duration: 3000, horizontalPosition: 'right', verticalPosition: 'bottom' },
          )),
          map(res => ({ id: res.album_id, name: res.name })),
        ),
    };
    this.dialog.open(CreateAlbumDialogComponent, { width: '400px', data });
  }

  protected onSlideIndexChanged(index: number): void {
    if (this.currentPlayingCapsuleId) {
      this.capsuleResumeIndex.set(this.currentPlayingCapsuleId, index);
    }
  }

  private invalidatePlayback(): void {
    this.closeSlideshow();
    this.currentPlayingCapsuleId = '';
    this.capsuleShuffledPhotos.clear();
    this.capsuleResumeIndex.clear();
  }

  protected closeSlideshow(): void {
    this.photoRequest++;
    this.slideshowActive.set(false);
    this.slideshowLoading.set(false);
    this.slideshowPhotos.set([]);
    this.transitionVisible.set(false);
    this.clearTransitionTimer();
  }

  protected onSlideshowWrapped(): void {
    if (this.transitionVisible()) return;
    this.chainNextCapsule();
  }

  private async chainNextCapsule(): Promise<void> {
    const request = this.photoRequest;
    this.currentCapsuleIndex++;
    if (this.currentCapsuleIndex >= this.shuffledOrder.length) {
      // All capsules played — stop instead of looping
      this.closeSlideshow();
      return;
    }

    const next = this.shuffledOrder[this.currentCapsuleIndex];

    // Show transition card
    this.slideshowActive.set(false);
    this.nextCapsulePreview.set(next);
    this.transitionVisible.set(true);

    await new Promise<void>(resolve => {
      this.transitionTimer = setTimeout(resolve, 2000);
    });

    if (this.destroyed || request !== this.photoRequest) return;

    this.transitionVisible.set(false);
    this.nextCapsulePreview.set(null);

    // Load next capsule
    await this.loadAndStartCapsule(next);
  }

  private clearTransitionTimer(): void {
    if (this.transitionTimer !== null) {
      clearTimeout(this.transitionTimer);
      this.transitionTimer = null;
    }
  }

  private shuffleArray<T>(arr: T[]): void {
    for (let i = arr.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [arr[i], arr[j]] = [arr[j], arr[i]];
    }
  }
}
