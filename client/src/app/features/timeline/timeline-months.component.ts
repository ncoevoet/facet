import { Component, inject, signal, input, effect, output, ChangeDetectionStrategy } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TimelineCollectionReader } from './timeline-collection-reader';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';
import { ThumbnailUrlPipe, ThumbnailSrcsetPipe } from '../../shared/pipes/thumbnail-url.pipe';
import { TimelineDatePipe } from './timeline-date.pipe';
import { TimelineFiltersService } from './timeline-filters.service';
import { GalleryStore, type ViewFilterParams } from '../gallery/gallery.store';
import { OpenFolderService } from '../../core/services/open-folder.service';
import { i18nKeys } from '../../core/i18n/keys';
import { TimelineLoadFailureComponent } from './timeline-load-failure.component';

interface MonthSummary {
  month: string;
  count: number;
  hero_photo_path: string | null;
  preview_revision?: string | null;
}

@Component({
  selector: 'app-timeline-months',
  standalone: true,
  imports: [TimelineLoadFailureComponent, DecimalPipe, MatIconModule, MatProgressSpinnerModule, TranslatePipe, ThumbnailUrlPipe, ThumbnailSrcsetPipe, TimelineDatePipe],
  changeDetection: ChangeDetectionStrategy.Eager,
  template: `
    @if (loading() && months().length === 0) {
      <div class="flex justify-center py-16">
        <mat-spinner diameter="48" [attr.aria-label]="I18N.ui.labels.loading | translate" />
      </div>
    }

    @if (failed()) {
      <app-timeline-load-failure [loading]="loading()" (retry)="retryRead()" />
    }
    @if (!loading() && !failed() && months().length === 0) {
      <div class="text-center py-16 text-[var(--mat-sys-on-surface-variant)]">
        <mat-icon class="!text-5xl !w-12 !h-12 mb-4">calendar_today</mat-icon>
        <p data-timeline-empty tabindex="-1">{{ I18N.timeline.empty | translate }}</p>
      </div>
    }

    <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
      @for (m of months(); track m.month) {
        <button data-timeline-result
          class="group flex flex-col rounded-xl overflow-hidden bg-[var(--mat-sys-surface-container)] hover:shadow-lg transition-shadow cursor-pointer text-left"
          (click)="monthSelected.emit(m.month)">
          @if (m.hero_photo_path) {
            <div class="relative w-full aspect-[4/3] overflow-hidden">
              <img [src]="m.hero_photo_path | thumbnailUrl:320:m.preview_revision" [srcset]="m.hero_photo_path | thumbnailSrcset:m.preview_revision" sizes="(min-width: 1280px) 17vw, (min-width: 1024px) 20vw, (min-width: 768px) 25vw, (min-width: 640px) 34vw, 50vw"
                   [alt]="m.month"
                   class="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300" />
              <div class="absolute inset-x-0 top-0 z-[5] flex items-start gap-1 bg-gradient-to-b from-black/70 to-transparent px-2 pt-1.5 pb-4 pointer-events-none">
                <span class="text-white text-xs font-medium truncate">{{ m.month | timelineDate }}</span>
              </div>
            </div>
          } @else {
            <div class="relative w-full aspect-[4/3] overflow-hidden flex items-center justify-center bg-[var(--mat-sys-surface-container-high)]">
              <mat-icon class="!text-4xl !w-10 !h-10 opacity-30">calendar_today</mat-icon>
              <div class="absolute inset-x-0 top-0 z-[5] flex items-start gap-1 bg-gradient-to-b from-black/70 to-transparent px-2 pt-1.5 pb-4 pointer-events-none">
                <span class="text-white text-xs font-medium truncate">{{ m.month | timelineDate }}</span>
              </div>
            </div>
          }
          <div class="p-3">
            <div class="text-sm text-[var(--mat-sys-on-surface-variant)]">{{ m.count | number }} {{ I18N.timeline.photos_count | translate }}</div>
          </div>
        </button>
      }
    </div>
  `,
})
export class TimelineMonthsComponent extends TimelineCollectionReader {
  protected readonly I18N = i18nKeys();
  private readonly filters = inject(TimelineFiltersService);
  private readonly store = inject(GalleryStore);
  private readonly openFolder = inject(OpenFolderService);

  readonly year = input.required<string>();
  readonly monthSelected = output<string>();

  protected readonly months = signal<MonthSummary[]>([]);

  constructor() {
    super();
    effect(() => {
      const scope = this.readScope(); this.retry();
      const y = this.year();
      const dateFrom = this.filters.dateFrom();
      const dateTo = this.filters.dateTo();
      const viewParams = this.store.viewFilterParams();
      this.months.set([]);
      if (y && scope) this.load(y, dateFrom, dateTo, viewParams);
    });
  }

  private load(
    year: string, dateFrom: string, dateTo: string, viewParams: ViewFilterParams,
  ): void {
    const params: Record<string, string | number> = { year: +year, ...viewParams, ...this.openFolder.params() };
    if (dateFrom) params['date_from'] = dateFrom;
    if (dateTo) params['date_to'] = dateTo;
    this.loadData<{ months: MonthSummary[] }>('/timeline/months', params, res => this.months.set(res.months));
  }

}
