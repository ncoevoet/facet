import { ChangeDetectionStrategy, Component, ElementRef, Injector, afterNextRender, computed, inject, input, linkedSignal, output, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { i18nKeys } from '../../core/i18n/keys';
import { I18nService } from '../../core/services/i18n.service';
import { CaptureDatePipe } from '../../shared/pipes/capture-date.pipe';
import { CategoryNamePipe } from '../../shared/pipes/category-name.pipe';
import { FileSizePipe } from '../../shared/pipes/file-size.pipe';
import { FilenamePipe } from '../../shared/pipes/filename.pipe';
import { FixedPipe } from '../../shared/pipes/fixed.pipe';
import { PluralKeyPipe } from '../../shared/pipes/plural-key.pipe';
import { ThumbnailUrlPipe } from '../../shared/pipes/thumbnail-url.pipe';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';

/** Photos shown per page of the preview grid. */
const PAGE_SIZE = 24;

/** One photo of a cull preview, as `POST /api/cull/apply` lists it on a dry run. */
export interface CullItem {
  path: string;
  /** The photo's own file first, then any companion RAW / XMP. */
  files: string[];
  size_bytes: number;
  date_taken?: string | null;
  aggregate?: number | null;
  category?: string | null;
}

interface PreviewTile extends CullItem {
  score: number | null;
  companions: number;
  /** Every file the action touches for this photo, one per line, for the tooltip. */
  filesTitle: string;
  busy: boolean;
}

/** The photos a cull would act on, one tile each, with a way to take a reject back out. */
@Component({
  selector: 'app-cull-file-preview',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatButtonModule, MatIconModule, CaptureDatePipe, CategoryNamePipe, FileSizePipe, FilenamePipe,
            FixedPipe, PluralKeyPipe, ThumbnailUrlPipe, TranslatePipe],
  template: `
    <section class="mt-4" [attr.aria-label]="I18N.cull.file_preview.title | translate">
      <h3 class="text-sm font-medium mb-1">{{ I18N.cull.file_preview.title | translate }}</h3>
      <p class="text-xs text-[var(--mat-sys-on-surface-variant)] mb-3">{{ I18N.cull.file_preview.help | translate }}</p>
      @if (selected(); as item) {
        <button #previewBack mat-button type="button" (click)="closePreview()">
          <mat-icon aria-hidden="true">arrow_back</mat-icon>
          {{ I18N.cull.file_preview.back | translate }}
        </button>
        <figure class="mt-2 mb-3">
          @if (largeFailed()) {
            <p class="p-6 text-center text-sm" role="status">{{ I18N.cull.file_preview.unavailable | translate }}</p>
          } @else {
            <img [src]="item.path | thumbnailUrl:1920" [alt]="item.path | filename"
                 class="w-full max-h-[45vh] object-contain" (error)="largeFailed.set(true)" />
          }
          <figcaption class="mt-2 text-xs">
            <ul data-files class="list-none p-0 m-0 break-all">
              @for (file of item.files; track file) { <li>{{ file }}</li> }
            </ul>
          </figcaption>
        </figure>
      }
      <ul class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
        @for (item of pageItems(); track item.path) {
          <li data-tile class="min-w-0 flex flex-col rounded-lg border border-[var(--mat-sys-outline-variant)] overflow-hidden bg-[var(--mat-sys-surface-container-low)]"
              [class.opacity-50]="item.busy">
            <button type="button" class="block w-full enabled:cursor-zoom-in focus-visible:outline-2 focus-visible:outline-[var(--mat-sys-primary)]"
                    [disabled]="failed().has(item.path)"
                    [attr.aria-label]="I18N.cull.file_preview.enlarge | translate:{ name: (item.path | filename) }"
                    [attr.aria-pressed]="selected()?.path === item.path"
                    (click)="showPreview(item, $event)">
              @if (failed().has(item.path)) {
                <span class="aspect-[4/3] flex flex-col items-center justify-center gap-1 p-2 bg-[var(--mat-sys-surface-container)]">
                  <mat-icon aria-hidden="true">broken_image</mat-icon>
                  <span class="text-xs text-center">{{ I18N.cull.file_preview.unavailable | translate }}</span>
                </span>
              } @else {
                <img [src]="item.path | thumbnailUrl:320" [alt]="item.path | filename"
                     class="w-full aspect-[4/3] object-cover bg-[var(--mat-sys-surface-container)]"
                     loading="lazy" (error)="markFailed(item.path)" />
              }
            </button>
            <div class="flex flex-col gap-0.5 px-2 pt-2 text-xs min-w-0 grow">
              <span class="font-medium truncate" [title]="item.path">{{ item.path | filename }}</span>
              @if (item.date_taken) {
                <span class="text-[var(--mat-sys-on-surface-variant)] truncate">{{ item.date_taken | captureDate: locale() }}</span>
              }
              <span class="text-[var(--mat-sys-on-surface-variant)] truncate">
                @if (item.score !== null) { {{ I18N.photo_detail.assessment.score | translate }} {{ item.score | fixed:1 }} }
                @if (item.score !== null && item.category) { · }
                {{ item.category | categoryName }}
              </span>
              <span class="text-[var(--mat-sys-on-surface-variant)] truncate" [title]="item.filesTitle">
                {{ item.size_bytes | fileSize: locale() }}
                @if (item.companions) {
                  · {{ (item.companions | pluralKey: I18N.cull.file_preview.companions_one : I18N.cull.file_preview.companions) | translate:{ count: item.companions } }}
                }
              </span>
            </div>
            @if (canUndo()) {
              <button mat-button type="button" class="!mx-1 !mb-1 !mt-1 !justify-start"
                      [disabled]="item.busy"
                      [attr.aria-label]="I18N.cull.file_preview.undo_reject_label | translate:{ name: (item.path | filename) }"
                      (click)="undoReject.emit(item.path)">
                <mat-icon aria-hidden="true">undo</mat-icon>
                {{ I18N.cull.file_preview.undo_reject | translate }}
              </button>
            }
          </li>
        }
      </ul>
      @if (items().length > PAGE_SIZE) {
        <nav class="flex items-center justify-between gap-2 mt-3" [attr.aria-label]="I18N.cull.file_preview.pages | translate">
          <button mat-button type="button" [disabled]="page() === 0" (click)="changePage(-1)">{{ I18N.cull.file_preview.previous | translate }}</button>
          <span class="text-xs text-center" aria-live="polite">{{ I18N.cull.file_preview.range | translate:{ start: start() + 1, end: end(), total: items().length } }}</span>
          <button mat-button type="button" [disabled]="end() >= items().length" (click)="changePage(1)">{{ I18N.cull.file_preview.next | translate }}</button>
        </nav>
      }
    </section>
  `,
})
export class CullFilePreviewComponent {
  readonly items = input.required<CullItem[]>();
  /** Photos whose reject is being undone right now. */
  readonly pending = input<ReadonlySet<string>>(new Set());
  /** Offer "Undo reject": only an action on rejects has one to undo. */
  readonly canUndo = input(false);
  readonly undoReject = output<string>();

  protected readonly I18N = i18nKeys();
  protected readonly PAGE_SIZE = PAGE_SIZE;
  protected readonly locale = inject(I18nService).locale;
  private trigger: HTMLElement | null = null;
  private readonly injector = inject(Injector);
  private readonly previewBack = viewChild('previewBack', { read: ElementRef<HTMLButtonElement> });
  private readonly lastPage = computed(() => Math.max(0, Math.ceil(this.items().length / PAGE_SIZE) - 1));
  // A refreshed preview (after an undo) keeps the page the user was on; one that
  // shrank below it lands on its new last page.
  protected readonly page = linkedSignal<number, number>({
    source: this.lastPage, computation: (last, previous) => Math.min(previous?.value ?? 0, last) });
  protected readonly selected = linkedSignal<CullItem[], CullItem | null>({
    source: this.items, computation: (items, previous) => {
      const path = previous?.value?.path;
      return path ? items.find(item => item.path === path) ?? null : null;
    } });
  protected readonly failed = linkedSignal<CullItem[], Set<string>>({
    source: this.items, computation: (_, previous) => previous?.value ?? new Set<string>() });
  protected readonly largeFailed = linkedSignal({ source: this.selected, computation: () => false });
  protected readonly start = computed(() => this.page() * PAGE_SIZE);
  protected readonly end = computed(() => Math.min(this.start() + PAGE_SIZE, this.items().length));
  protected readonly pageItems = computed((): PreviewTile[] => {
    const pending = this.pending();
    return this.items().slice(this.start(), this.end())
      .map(item => ({ ...item, score: item.aggregate ?? null, companions: item.files.length - 1, filesTitle: item.files.join('\n'),
        busy: pending.has(item.path) }));
  });

  protected showPreview(item: CullItem, event: Event): void {
    this.trigger = event.currentTarget as HTMLElement;
    this.selected.set(item);
    afterNextRender(() => {
      if (this.selected() === item) this.previewBack()?.nativeElement.focus();
    }, { injector: this.injector });
  }

  protected closePreview(): void {
    this.selected.set(null);
    this.trigger?.focus();
  }

  protected markFailed(path: string): void {
    this.failed.update(paths => new Set([...paths, path]));
  }

  protected changePage(delta: number): void {
    this.page.update(page => Math.max(0, Math.min(this.lastPage(), page + delta)));
    this.selected.set(null);
  }
}
