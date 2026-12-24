import { SORT_ICONS } from '../../pipes/sort-option-icon.pipe';
import { I18N } from '../../../core/i18n/keys';
import { MatIconModule } from '@angular/material/icon';
import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { copyText } from '../../utils/clipboard';
import { Photo, hasFileFields } from '../../models/photo.model';
import { ExifCodePipe } from '../../pipes/exif-code.pipe';
import { ExposureCompensationPipe } from '../../pipes/exposure-compensation.pipe';
import { FileSizePipe } from '../../pipes/file-size.pipe';
import { FolderPathPipe } from '../../pipes/folder-path.pipe';
import { MegapixelsPipe } from '../../pipes/megapixels.pipe';
import { I18nService } from '../../../core/services/i18n.service';
import { FixedPipe } from '../../pipes/fixed.pipe';
import { IsLensNamePipe } from '../../pipes/is-lens-name.pipe';
import { ShutterSpeedPipe } from '../../pipes/shutter-speed.pipe';
import { ThumbnailUrlPipe } from '../../pipes/thumbnail-url.pipe';
import { TranslatePipe } from '../../pipes/translate.pipe';
import type { HistogramSurface } from '../../../core/services/histogram-preferences.service';
import type { MetricsTab } from '../../../core/services/metrics-tab-state.service';
import type { HistogramMode } from '../../utils/histogram';
import { ExtendedQualityComponent } from '../extended-quality/extended-quality.component';
import { HistogramComponent } from '../histogram/histogram.component';
import { MetricScoreRowComponent } from '../metric-score-row/metric-score-row.component';

/** Shared measurement bodies, independent of tabs or collapsible section chrome. */
@Component({
 selector:'app-photo-metric-section',
 imports:[MatIconModule, ExifCodePipe, ExposureCompensationPipe, FileSizePipe, FolderPathPipe, MegapixelsPipe, FixedPipe, IsLensNamePipe, ShutterSpeedPipe, ThumbnailUrlPipe, TranslatePipe, ExtendedQualityComponent, HistogramComponent, MetricScoreRowComponent],
 changeDetection:ChangeDetectionStrategy.OnPush,
 host:{class:'block min-w-0'},
 template:`@let p = photo(); @switch(kind()) {@case('exif') {
        <div class="pt-3">
          <div class="flex flex-col gap-0.5">
            @if (p.camera_model) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">photo_camera</mat-icon>{{ 'tooltip.camera' | translate }}</span><span class="val truncate">{{ p.camera_model }}</span></div>
            }
            @if (p.lens_model && (p.lens_model | isLensName)) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">camera</mat-icon>{{ 'tooltip.lens' | translate }}</span><span class="val truncate">{{ p.lens_model }}</span></div>
            }
            @if (p.focal_length) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">straighten</mat-icon>{{ 'tooltip.focal' | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">{{ p.focal_length }}mm</span></div>
            }
            @if (p.f_stop) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">camera</mat-icon>{{ 'tooltip.aperture' | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">f/{{ p.f_stop }}</span></div>
            }
            @if (p.shutter_speed) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">shutter_speed</mat-icon>{{ 'tooltip.shutter' | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">{{ p.shutter_speed | shutterSpeed }}</span></div>
            }
            @if (p.iso) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">iso</mat-icon>{{ 'tooltip.iso' | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">{{ p.iso }}</span></div>
            }
            @if (has().focal35) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">straighten</mat-icon>{{ I18N.tooltip.focal_35mm | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">{{ p.focal_length_35mm }}mm</span></div>
            }
            @if (has().exposureComp) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">exposure</mat-icon>{{ I18N.tooltip.exposure_compensation | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">{{ p.exposure_compensation | exposureCompensation:locale() }}</span></div>
            }
            @if (has().flash) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">flash_on</mat-icon>{{ I18N.tooltip.flash | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">{{ (p.flash | exifCode:'flash') | translate }}</span></div>
            }
            @if (has().whiteBalance) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">wb_auto</mat-icon>{{ I18N.tooltip.white_balance | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">{{ (p.white_balance | exifCode:'whiteBalance') | translate }}</span></div>
            }
            @if (has().metering) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">filter_center_focus</mat-icon>{{ I18N.tooltip.metering | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">{{ (p.metering_mode | exifCode:'metering') | translate }}</span></div>
            }
            @if (has().dimensions) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">aspect_ratio</mat-icon>{{ I18N.tooltip.dimensions | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">{{ p.image_width }} × {{ p.image_height }} · {{ p.image_width | megapixels:p.image_height:locale() }}</span></div>
            }
            @if (has().fileSize) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">sd_storage</mat-icon>{{ I18N.tooltip.file_size | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">{{ p.file_size | fileSize:locale() }}</span></div>
            }
            @if (p.path | folderPath; as folder) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex shrink-0 items-center gap-2 whitespace-nowrap text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">folder</mat-icon>{{ I18N.tooltip.folder | translate }}</span><button type="button" data-copy-folder class="min-h-8 min-w-0 cursor-pointer truncate rounded border-0 bg-transparent p-0 text-right font-[inherit] text-[length:inherit] text-[var(--mat-sys-primary)] font-medium hover:underline focus-visible:outline-2 [@media(pointer:coarse)]:min-h-11" [title]="folder" [attr.aria-label]="I18N.photo_detail.labelled_value | translate:{ label: (I18N.tooltip.copy_folder | translate), value: folder }" (click)="copyFolder(folder)">{{ folder }}</button></div>
            }
            @if (has().artist) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex shrink-0 items-center gap-2 whitespace-nowrap text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">person</mat-icon>{{ I18N.tooltip.artist | translate }}</span><span class="min-w-0 truncate text-[var(--mat-sys-primary)] font-medium" [title]="p.artist">{{ p.artist }}</span></div>
            }
            @if (has().copyright) {
              <div class="flex justify-between items-center gap-2 py-1.5"><span class="inline-flex shrink-0 items-center gap-2 whitespace-nowrap text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">copyright</mat-icon>{{ I18N.tooltip.copyright | translate }}</span><span class="min-w-0 truncate text-[var(--mat-sys-primary)] font-medium" [title]="p.copyright">{{ p.copyright }}</span></div>
            }
            @if (p.raw_companion) {
              <div class="flex justify-between items-center gap-2 py-1.5" data-test="raw-companion"><span class="inline-flex items-center gap-2 text-[var(--mat-sys-on-surface-variant)]"><mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base">raw_on</mat-icon>{{ 'tooltip.raw_companion' | translate }}</span><span class="val truncate">{{ p.raw_companion === 'yes' ? (I18N.gallery.raw_companions.yes | translate) : p.raw_companion }}</span></div>
            }
          </div>
        </div>
        }
@case('quality') {
      <div class="pt-3">
        <div class="flex flex-col gap-0.5">
          <app-metric-score-row [icon]="metricIcons['aesthetic']" [label]="'tooltip.aesthetic' | translate" column="aesthetic" [category]="p.category" [value]="p.aesthetic">{{ p.aesthetic | fixed:1 }}</app-metric-score-row>
          @if (p.quality_score !== null) {
            <app-metric-score-row [icon]="metricIcons['quality_score']" [label]="'tooltip.quality_score' | translate" column="quality_score" [category]="p.category" [value]="p.quality_score">{{ p.quality_score | fixed:1 }}</app-metric-score-row>
          }
          @if (p.topiq_score !== null) {
            <app-metric-score-row [icon]="metricIcons['topiq_score']" [label]="'tooltip.topiq_score' | translate" column="topiq_score" [category]="p.category" [value]="p.topiq_score">{{ p.topiq_score | fixed:1 }}</app-metric-score-row>
          }
          @if (p.tech_sharpness !== null) {
            <app-metric-score-row [icon]="metricIcons['tech_sharpness']" [label]="'tooltip.tech_sharpness' | translate" column="tech_sharpness" [category]="p.category" [value]="p.tech_sharpness">{{ p.tech_sharpness | fixed:1 }}</app-metric-score-row>
          }
          @if (p.face_count > 0 && p.face_quality !== null) {
            <app-metric-score-row [icon]="metricIcons['face_quality']" [label]="'tooltip.face_quality' | translate" column="face_quality" [category]="p.category" [value]="p.face_quality">{{ p.face_quality | fixed:1 }}</app-metric-score-row>
            <app-metric-score-row [icon]="metricIcons['face_count']" [label]="'tooltip.faces' | translate" column="face_count" [category]="p.category" [value]="p.face_count">{{ p.face_count }}</app-metric-score-row>
            @if (p.face_ratio) {
              <app-metric-score-row [icon]="metricIcons['face_ratio']" [label]="'tooltip.face_ratio' | translate" column="face_ratio" [category]="p.category" [value]="p.face_ratio" [percent]="true">{{ p.face_ratio * 100 | fixed:0 }}%</app-metric-score-row>
            }
            @if (p.face_sharpness !== null) {
              <app-metric-score-row [icon]="metricIcons['face_sharpness']" [label]="'tooltip.face_sharpness' | translate" column="face_sharpness" [category]="p.category" [value]="p.face_sharpness">{{ p.face_sharpness | fixed:1 }}</app-metric-score-row>
            }
            @if (p.eye_sharpness !== null) {
              <app-metric-score-row [icon]="metricIcons['eye_sharpness']" [label]="'tooltip.eye_sharpness' | translate" column="eye_sharpness" [category]="p.category" [value]="p.eye_sharpness">{{ p.eye_sharpness | fixed:1 }}</app-metric-score-row>
            }
            @if (p.face_confidence !== null && p.face_confidence !== undefined) {
              <app-metric-score-row [icon]="metricIcons['face_confidence']" [label]="'tooltip.face_confidence' | translate" column="face_confidence" [category]="p.category" [value]="p.face_confidence" [percent]="true">{{ p.face_confidence * 100 | fixed:0 }}%</app-metric-score-row>
            }
          }
          @if (p.aesthetic_iaa !== null) {
            <app-metric-score-row [icon]="metricIcons['aesthetic_iaa']" [label]="'tooltip.aesthetic_iaa' | translate" column="aesthetic_iaa" [category]="p.category" [value]="p.aesthetic_iaa">{{ p.aesthetic_iaa | fixed:1 }}</app-metric-score-row>
          }
          @if (p.face_quality_iqa !== null && p.face_quality_iqa !== undefined) {
            <app-metric-score-row [icon]="metricIcons['face_quality_iqa']" [label]="'tooltip.face_quality_iqa' | translate" column="face_quality_iqa" [category]="p.category" [value]="p.face_quality_iqa">{{ p.face_quality_iqa | fixed:1 }}</app-metric-score-row>
          } @else if (p.assessment_states?.face_quality_iqa === 'not_applicable') {
            <details data-face-iqa-decline>
              <summary class="flex min-h-9 cursor-pointer items-center justify-between gap-3 rounded py-1 text-xs focus-visible:outline-2">
                <span class="text-[var(--mat-sys-on-surface-variant)]">{{ I18N.tooltip.face_quality_iqa | translate }}</span>
                <span class="font-medium">{{ I18N.photo_detail.assessment.not_applicable | translate }}</span>
              </summary>
              <p class="m-0 pb-2 text-xs text-[var(--mat-sys-on-surface-variant)]">{{ I18N.photo_detail.assessment.face_iqa_declined_help | translate }}</p>
            </details>
          }
          @if (p.liqe_score !== null) {
            <app-metric-score-row [icon]="metricIcons['liqe_score']" [label]="'tooltip.liqe_score' | translate" column="liqe_score" [category]="p.category" [value]="p.liqe_score">{{ p.liqe_score | fixed:1 }}</app-metric-score-row>
          }
          <app-extended-quality [distributions]="true" [category]="p.category" [photo]="p" [populated]="populated()" />
        </div>
      </div>
      }
@case('composition') {
      <div class="pt-3">
        <div class="flex flex-col gap-0.5">
          @if (p.composition_pattern) {
            <div class="flex justify-between items-baseline gap-2 py-1.5"><span class="text-[var(--mat-sys-on-surface-variant)]">{{ 'tooltip.pattern' | translate }}</span><span class="text-[var(--mat-sys-primary)] font-medium">{{ ('composition_patterns.' + p.composition_pattern) | translate }}</span></div>
          }
          @if (p.comp_score !== null) {
            <app-metric-score-row [icon]="metricIcons['comp_score']" [label]="'tooltip.composition' | translate" column="comp_score" [category]="p.category" [value]="p.comp_score">{{ p.comp_score | fixed:1 }}</app-metric-score-row>
          }
          @if (p.power_point_score !== null) {
            <app-metric-score-row [icon]="metricIcons['power_point_score']" [label]="'tooltip.power_points' | translate" column="power_point_score" [category]="p.category" [value]="p.power_point_score">{{ p.power_point_score | fixed:1 }}</app-metric-score-row>
          }
          @if (p.leading_lines_score !== null) {
            <app-metric-score-row [icon]="metricIcons['leading_lines_score']" [label]="'tooltip.leading_lines' | translate" column="leading_lines_score" [category]="p.category" [value]="p.leading_lines_score">{{ p.leading_lines_score | fixed:1 }}</app-metric-score-row>
          }
          @if (p.isolation_bonus !== null) {
            <app-metric-score-row [icon]="metricIcons['isolation_bonus']" [label]="'tooltip.isolation' | translate" column="isolation_bonus" [category]="p.category" [value]="p.isolation_bonus">{{ p.isolation_bonus | fixed:1 }}</app-metric-score-row>
          }
        </div>
      </div>

      <!-- Subject Saliency section -->
      @if (p.subject_sharpness !== null || p.subject_prominence !== null || p.subject_placement !== null || p.bg_separation !== null) {
        <div class="border-t border-[var(--mat-sys-outline-variant)] pt-3">
          <div class="text-[0.625rem] uppercase tracking-wider text-[var(--mat-sys-on-surface-variant)] mb-2">{{ 'photo_detail.saliency' | translate }}</div>
          <div class="flex flex-col gap-0.5">
            @if (p.subject_sharpness !== null) {
              <app-metric-score-row [icon]="metricIcons['subject_sharpness']" [label]="'tooltip.subject_sharpness' | translate" column="subject_sharpness" [category]="p.category" [value]="p.subject_sharpness">{{ p.subject_sharpness | fixed:1 }}</app-metric-score-row>
            }
            @if (p.subject_prominence !== null) {
              <app-metric-score-row [icon]="metricIcons['subject_prominence']" [label]="'tooltip.subject_prominence' | translate" column="subject_prominence" [category]="p.category" [value]="p.subject_prominence">{{ p.subject_prominence | fixed:1 }}</app-metric-score-row>
            }
            @if (p.subject_placement !== null) {
              <app-metric-score-row [icon]="metricIcons['subject_placement']" [label]="'tooltip.subject_placement' | translate" column="subject_placement" [category]="p.category" [value]="p.subject_placement">{{ p.subject_placement | fixed:1 }}</app-metric-score-row>
            }
            @if (p.bg_separation !== null) {
              <app-metric-score-row [icon]="metricIcons['bg_separation']" [label]="'tooltip.bg_separation' | translate" column="bg_separation" [category]="p.category" [value]="p.bg_separation">{{ p.bg_separation | fixed:1 }}</app-metric-score-row>
            }
          </div>
        </div>
      }
      @if (p.form_symmetry !== null || p.form_balance !== null || p.form_edge_entropy !== null || p.form_fractal !== null || p.color_harmony !== null) {
        <div class="border-t border-[var(--mat-sys-outline-variant)] pt-3">
          <div class="text-[0.625rem] uppercase tracking-wider text-[var(--mat-sys-on-surface-variant)] mb-2">{{ 'tooltip.form_section' | translate }}</div>
          <div class="flex flex-col gap-0.5">
            @if (p.form_symmetry !== null) {
              <app-metric-score-row [icon]="metricIcons['form_symmetry']" [label]="'tooltip.form_symmetry' | translate" column="form_symmetry" [category]="p.category" [value]="p.form_symmetry">{{ p.form_symmetry | fixed:1 }}</app-metric-score-row>
            }
            @if (p.form_balance !== null) {
              <app-metric-score-row [icon]="metricIcons['form_balance']" [label]="'tooltip.form_balance' | translate" column="form_balance" [category]="p.category" [value]="p.form_balance">{{ p.form_balance | fixed:1 }}</app-metric-score-row>
            }
            @if (p.form_edge_entropy !== null) {
              <app-metric-score-row [icon]="metricIcons['form_edge_entropy']" [label]="'tooltip.form_edge_entropy' | translate" column="form_edge_entropy" [category]="p.category" [value]="p.form_edge_entropy">{{ p.form_edge_entropy | fixed:1 }}</app-metric-score-row>
            }
            @if (p.form_fractal !== null) {
              <app-metric-score-row [icon]="metricIcons['form_fractal']" [label]="'tooltip.form_fractal' | translate" column="form_fractal" [category]="p.category" [value]="p.form_fractal">{{ p.form_fractal | fixed:1 }}</app-metric-score-row>
            }
            @if (p.color_harmony !== null) {
              <app-metric-score-row [icon]="metricIcons['color_harmony']" [label]="'tooltip.color_harmony' | translate" column="color_harmony" [category]="p.category" [value]="p.color_harmony">{{ p.color_harmony | fixed:1 }}</app-metric-score-row>
            }
          </div>
        </div>
      }
      }
@case('technical') {
      <div class="pt-3">
        <div class="flex flex-col gap-0.5">
          @if (p.exposure_score !== null) {
            <app-metric-score-row icon="exposure" [label]="'tooltip.exposure' | translate" column="exposure_score" [category]="p.category" [value]="p.exposure_score">{{ p.exposure_score | fixed:1 }}</app-metric-score-row>
          }
          @if (p.color_score !== null) {
            <app-metric-score-row icon="palette" [label]="'tooltip.color' | translate" column="color_score" [category]="p.category" [value]="p.color_score">{{ p.color_score | fixed:1 }}</app-metric-score-row>
          }
          @if (p.contrast_score !== null) {
            <app-metric-score-row icon="contrast" [label]="'tooltip.contrast' | translate" column="contrast_score" [category]="p.category" [value]="p.contrast_score">{{ p.contrast_score | fixed:1 }}</app-metric-score-row>
          }
          @if (p.dynamic_range_stops !== null) {
            <app-metric-score-row icon="hdr_strong" [label]="'tooltip.dynamic_range' | translate" column="dynamic_range_stops" [category]="p.category" [value]="p.dynamic_range_stops">{{ p.dynamic_range_stops | fixed:1 }}</app-metric-score-row>
          }
          @if (p.mean_saturation !== null && p.mean_saturation !== undefined) {
            <app-metric-score-row icon="invert_colors" [label]="'tooltip.saturation' | translate" column="mean_saturation" [category]="p.category" [value]="p.mean_saturation" [percent]="true">{{ (p.mean_saturation * 100) | fixed:0 }}%</app-metric-score-row>
          }
          @if (p.noise_sigma !== null) {
            <app-metric-score-row icon="grain" [label]="'tooltip.noise' | translate" column="noise_sigma" [category]="p.category" [value]="p.noise_sigma">{{ p.noise_sigma | fixed:1 }}</app-metric-score-row>
          }
          @if (p.mean_luminance !== null && p.mean_luminance !== undefined) {
            <app-metric-score-row icon="brightness_6" [label]="'tooltip.luminance' | translate" column="mean_luminance" [category]="p.category" [value]="p.mean_luminance" [percent]="true">{{ p.mean_luminance * 100 | fixed:0 }}%</app-metric-score-row>
          }
          @if (p.histogram_spread !== null) {
            <app-metric-score-row icon="equalizer" [label]="'tooltip.histogram_spread' | translate" column="histogram_spread" [category]="p.category" [value]="p.histogram_spread">{{ p.histogram_spread | fixed:1 }}</app-metric-score-row>
          }
        </div>
      </div>

      }
@case('histogram') {
        <div class="pt-3">
          <app-histogram [path]="p.path" [src]="p.path | thumbnailUrl:histogramSrcSize():p.preview_revision" [monochrome]="!!p.is_monochrome"
                         [height]="histogramHeight()" [showModeToggle]="true"
                         [surface]="histogramSurface()"
                         [defaultMode]="histogramDefaultMode()"
                         [indicatorPercent]="indicatorPercent()" />
        </div>
      } }`,
})
export class PhotoMetricSectionComponent {
 protected readonly I18N = I18N;
 private readonly i18n = inject(I18nService);
 private readonly snackBar = inject(MatSnackBar);
 /** Read lazily in the template: only the file-size row needs it. */
 protected readonly locale = this.i18n.locale;
 protected readonly metricIcons = SORT_ICONS;
 readonly kind = input.required<MetricsTab>();
 readonly photo = input.required<Photo>();
 readonly populated = input<readonly string[] | undefined>(undefined);
 readonly histogramSrcSize = input(640);
 readonly histogramHeight = input.required<number>();
 readonly histogramSurface = input<HistogramSurface>('detail');
 readonly histogramDefaultMode = input<HistogramMode>('luma');
 readonly indicatorPercent = input(1);

 /** Which optional EXIF rows have a value; a meaningful 0 (flash off, 0 EV) counts, only null and undefined do not. File size 0 stands for "not known yet". */
 protected readonly has = computed(() => {
  const p = this.photo();
  const set = (value: unknown): boolean => value !== null && value !== undefined;
  return {
   focal35: (p.focal_length_35mm ?? 0) > 0 && p.focal_length_35mm !== p.focal_length,
   exposureComp: set(p.exposure_compensation),
   flash: set(p.flash),
   whiteBalance: set(p.white_balance),
   metering: set(p.metering_mode),
   dimensions: set(p.image_width) && set(p.image_height),
   fileSize: hasFileFields(p),
   artist: set(p.artist),
   copyright: set(p.copyright),
  };
 });

 /** Copies the photo's folder path; a toast confirms either way, since nothing else on screen changes. */
 protected async copyFolder(folder: string): Promise<void> {
  const copied = await copyText(folder);
  this.snackBar.open(this.i18n.t(copied ? I18N.notifications.folder_copied : I18N.notifications.folder_copy_failed), '', { duration: 2000 });
 }
}
