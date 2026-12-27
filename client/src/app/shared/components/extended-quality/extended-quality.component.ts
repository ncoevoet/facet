import { MetricScoreRowComponent } from '../metric-score-row/metric-score-row.component';
import { Component, computed, input } from '@angular/core';
import { I18N } from '../../../core/i18n/keys';
import { Photo } from '../../models/photo.model';
import { FixedPipe } from '../../pipes/fixed.pipe';
import { SORT_ICONS } from '../../pipes/sort-option-icon.pipe';
import { TranslatePipe } from '../../pipes/translate.pipe';

type ExtendedQuality = Pick<Photo, 'aesthetic_v25' | 'qrealign_score' | 'deqa_score'>;

const METRIC_LABELS = {
  aesthetic_v25: I18N.tooltip.aesthetic_v25,
  qrealign_score: I18N.tooltip.qrealign_score,
  deqa_score: I18N.tooltip.deqa_score,
} as const;

interface Metric {
  key: keyof typeof METRIC_LABELS;
  label: string;
  value: number | null;
}

const METRIC_KEYS = Object.keys(METRIC_LABELS) as (keyof typeof METRIC_LABELS)[];

/**
 * Omitted API fields stay hidden. A finite score always shows; a present null
 * reads "Not computed" only when the metric is populated somewhere in the library
 * (`populated`), otherwise the row is hidden. Non-finite values hide the row.
 * With `distributions`, each score is drawn like the other scores of the photo
 * details; without, as the plain label and value of the shared photo page.
 */
@Component({
  selector: 'app-extended-quality',
  imports: [FixedPipe, TranslatePipe, MetricScoreRowComponent],
  host: { '[class]': "distributions() ? 'flex flex-col gap-0.5' : 'block'" },
  template: `
    @for (metric of metrics(); track metric.key) {
      @if (distributions()) {
        <app-metric-score-row [icon]="icons[metric.key]" [label]="metric.label | translate" [column]="metric.key" [category]="category()" [value]="metric.value"
          [missingLabel]="I18N.tooltip.not_computed" [valueTestId]="metric.key + '-score'" [attr.data-testid]="metric.key + '-row'">{{ metric.value | fixed:1 }}</app-metric-score-row>
      } @else {
      <div class="flex justify-between items-baseline gap-2" [attr.data-testid]="metric.key + '-row'">
        <span [style.color]="tooltip() ? 'var(--facet-tooltip-text-secondary)' : 'var(--mat-sys-on-surface-variant)'">{{ metric.label | translate }}</span>
        <span class="text-[var(--mat-sys-primary)] font-medium" [attr.data-testid]="metric.key + '-score'">@if (metric.value !== null) {
          {{ metric.value | fixed:1 }}
        } @else {
          {{ I18N.tooltip.not_computed | translate }}
        }</span>
      </div>
      }
    }
  `,
})
export class ExtendedQualityComponent {
  protected readonly I18N = I18N;
  protected readonly icons = SORT_ICONS;
  photo = input.required<ExtendedQuality>();
  tooltip = input(false);
  readonly distributions = input(false);
  readonly category = input<string | null>(null);
  /** Score columns whose model has run on this library (`/api/config` `populated_scores`). */
  populated = input<readonly string[] | undefined>(undefined);
  metrics = computed(() => {
    const photo = this.photo();
    const populated = this.populated() ?? [];
    return METRIC_KEYS.flatMap((key): Metric[] => {
      const value: unknown = photo[key];
      if (!Object.hasOwn(photo, key) || value === undefined) return []; // Older schemas may omit the field.
      if (value === null) return populated.includes(key) ? [{ key, label: METRIC_LABELS[key], value: null }] : [];
      return typeof value === 'number' && Number.isFinite(value) ? [{ key, label: METRIC_LABELS[key], value }] : [];
    });
  });
}
