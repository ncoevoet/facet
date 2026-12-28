import { Injectable, computed, inject, signal } from '@angular/core';
import { OpenFolderService } from '../../core/services/open-folder.service';

export interface StatsOverviewData {
  total_photos: number;
  total_persons: number;
  avg_score: number;
  avg_aesthetic: number;
  avg_composition: number;
  total_faces: number;
  total_tags: number;
  date_range_start: string;
  date_range_end: string;
}

@Injectable({ providedIn: 'root' })
export class StatsFiltersService {
  private readonly openFolder = inject(OpenFolderService);
  readonly filterCategory = signal('');
  readonly dateFrom = signal('');
  readonly dateTo = signal('');
  readonly overview = signal<StatsOverviewData | null>(null);
  /** The filters and the open folder as request parameters; an unset one is left out. */
  readonly params = computed((): Record<string, string> => {
    const params: Record<string, string> = { ...this.openFolder.params() };
    if (this.dateFrom()) params['date_from'] = this.dateFrom();
    if (this.dateTo()) params['date_to'] = this.dateTo();
    if (this.filterCategory()) params['category'] = this.filterCategory();
    return params;
  });
}
