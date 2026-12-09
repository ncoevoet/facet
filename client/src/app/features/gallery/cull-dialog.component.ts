import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, DestroyRef, computed, effect, inject, signal } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogRef, MatDialogModule } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarRef, TextOnlySnackBar } from '@angular/material/snack-bar';
import { firstValueFrom } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationStart, Router, RouterLink } from '@angular/router';
import { AuthService } from '../../core/services/auth.service';
import { ApiService } from '../../core/services/api.service';
import { I18nService } from '../../core/services/i18n.service';
import { extractErrorDetail } from '../../core/utils/http-error.util';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';
import { I18N, i18nKeys } from '../../core/i18n/keys';
import type { components } from '../../core/api/schema';
import { FileSizePipe } from '../../shared/pipes/file-size.pipe';
import { FilenamePipe } from '../../shared/pipes/filename.pipe';
import { PluralKeyPipe } from '../../shared/pipes/plural-key.pipe';
import { CullFilePreviewComponent, CullItem } from './cull-file-preview.component';

type CullAction = 'copy_keeps' | 'trash_rejects' | 'move_rejects';

interface CullRequest {
  /** Named photos. Omitted, not empty, when `filters` names the set instead —
   *  the server takes exactly one of the two. */
  paths?: string[];
  /** The whole current gallery view, from which the server derives the rows.
   *  Bounded at 10,000 server-side (412) — the same ceiling a path list carries;
   *  what it avoids is putting the paths on the wire, not the cap. */
  filters?: Record<string, string> | null;
  /** Photos unticked out of a filter-scoped selection. */
  exclude?: string[];
  action: CullAction;
  target_dir: string | null;
  include_companions: boolean;
  include_sequence_siblings: boolean;
  dry_run: boolean;
  preview_digest?: string;
}

interface CullResponse {
  preview_digest?: string;
  items?: CullItem[];
  would_copy?: string[];
  would_move?: string[];
  would_trash?: string[];
  skipped?: string[];
  excluded_by_state?: number;
  matched?: number;
  sequence_siblings?: number;
  copied?: number;
  moved?: number;
  trashed?: number;
  errors?: number | string[];
}

type MarkMissingResponse = components['schemas']['MarkMissingResponse'];

/** Every rejected photo, frames hidden by the gallery defaults included: what "Trash all rejects"
 *  acts on, and the gallery link that shows the same photos. */
export const ALL_REJECTS_SCOPE = {
  show_rejected: 'true', hide_rejected: 'false', type: '', hide_blinks: 'false', hide_bursts: 'false',
  hide_duplicates: 'false', hide_brackets: 'false', hide_panoramas: 'false',
  // Saved display filters outlive the URL; either would hide rejects the action still trashes.
  favorites_only: 'false', is_monochrome: 'false',
};

interface CullPreview {
  items: CullItem[];
  /** Every file the action touches, companions included. */
  files: number;
  bytes: number;
  skipped: string[];
  excluded: number;
  matched: number;
  siblings: number;
  digest?: string;
}

/** Wide enough for five photo tiles a row in the preview. */
export const CULL_DIALOG_SIZE = { width: '72rem', maxWidth: '95vw' };

/**
 * Edition-only "Cull to folder…" dialog. Defaults to the additive copy action
 * and always previews (dry-run) before any destructive apply. Move/trash need a
 * second, explicit click after the preview.
 */
@Component({
  selector: 'app-cull-dialog',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatDialogModule, MatButtonModule, MatIconModule, MatCheckboxModule,
            MatProgressSpinnerModule, RouterLink, TranslatePipe, PluralKeyPipe, FileSizePipe, CullFilePreviewComponent],
  template: `
    <h2 mat-dialog-title class="!flex !items-center !gap-3 !text-base !font-semibold !m-0 !px-6 !pt-5 !pb-4 before:!content-none">
      <span class="w-9 h-9 rounded-lg bg-[var(--mat-sys-primary-container)] flex items-center justify-center shrink-0">
        <mat-icon aria-hidden="true" class="!text-xl !leading-none !w-5 !h-5 text-[var(--mat-sys-on-primary-container)]">delete_sweep</mat-icon>
      </span>
      {{ (data.allRejects ? I18N.cull.trash_all_rejects : data.action ? 'cull.' + data.action : I18N.cull.title) | translate }}
    </h2>
    <mat-dialog-content class="!pt-2 min-w-0 w-full">
      @if (data.allRejects) {
        <p class="text-sm mb-3">{{ I18N.cull.all_rejects_scope | translate }}</p>
      }
      @if (count) {
        <p class="text-sm text-[var(--mat-sys-on-surface-variant)] mb-3">{{ count }} {{ I18N.cull.selected | translate }}</p>
      }

      <div class="flex flex-col gap-1 mb-3">
        @for (a of actions; track a) {
          <label class="flex items-center gap-2 cursor-pointer">
            <input type="radio" name="cullAction" [value]="a"
                   [checked]="action() === a" (change)="setAction(a)" />
            <span class="text-sm">{{ 'cull.' + a | translate }}</span>
          </label>
        }
      </div>

      @if (!data.trashAvailable) {
        <p class="text-xs text-[var(--mat-sys-on-surface-variant)] mb-3">
          {{ (data.allowTrash ? I18N.cull.trash_missing_pkg : I18N.cull.trash_disabled) | translate }}
        </p>
      }

      @if (needsTarget()) {
        <label for="cullTargetDir" class="block text-xs text-[var(--mat-sys-on-surface-variant)] mb-1">{{ I18N.cull.target_dir | translate }}</label>
        <input id="cullTargetDir" type="text" [value]="targetDir()" (input)="onTargetInput($event)"
               class="w-full text-sm font-mono rounded border border-[var(--mat-sys-outline-variant)] bg-transparent px-2 py-1.5 mb-3"
               placeholder="/path/to/folder" />
      }

      <mat-checkbox [checked]="includeCompanions()" (change)="includeCompanions.set($event.checked); preview.set(null)"
                    class="text-sm block">
        {{ I18N.cull.include_companions | translate }}
      </mat-checkbox>
      <mat-checkbox [checked]="includeSequenceSiblings()"
                    (change)="includeSequenceSiblings.set($event.checked); preview.set(null)"
                    class="text-sm block">
        {{ I18N.cull.include_sequence_siblings | translate }}
      </mat-checkbox>

      @if (preview(); as p) {
        @if (p.matched === 0 && !p.items.length) {
          <p class="mt-3 p-3 rounded-lg bg-[var(--mat-sys-surface-container)] text-sm">{{ I18N.cull.nothing_matched | translate }}</p>
        } @else if (p.items.length) {
          <dl class="mt-3 grid grid-cols-3 gap-2" aria-live="polite">
            <div class="rounded-lg bg-[var(--mat-sys-surface-container)] px-3 py-2">
              <dt class="text-xs text-[var(--mat-sys-on-surface-variant)]">{{ I18N.cull.file_preview.stat_photos | translate }}</dt>
              <dd class="m-0 text-lg font-semibold">{{ p.items.length }}</dd>
            </div>
            <div class="rounded-lg bg-[var(--mat-sys-surface-container)] px-3 py-2">
              <dt class="text-xs text-[var(--mat-sys-on-surface-variant)]">{{ I18N.cull.file_preview.stat_files | translate }}</dt>
              <dd class="m-0 text-lg font-semibold">{{ p.files }}</dd>
            </div>
            <div class="rounded-lg bg-[var(--mat-sys-surface-container)] px-3 py-2">
              <dt class="text-xs text-[var(--mat-sys-on-surface-variant)]">{{ I18N.cull.file_preview.stat_size | translate }}</dt>
              <dd class="m-0 text-lg font-semibold">{{ p.bytes | fileSize: locale() }}</dd>
            </div>
          </dl>
        }
        @if (p.siblings || p.excluded) {
          <ul class="mt-2 text-xs text-[var(--mat-sys-on-surface-variant)] list-none p-0 m-0">
            @if (p.siblings) { <li>{{ p.siblings }} {{ I18N.cull.sequence_siblings | translate }}</li> }
            @if (p.excluded) { <li>{{ p.excluded }} {{ I18N.cull.excluded_by_state | translate }}</li> }
          </ul>
        }
        @if (p.skipped.length) {
          <div class="mt-3 flex flex-col gap-2 rounded-lg border border-[var(--mat-sys-outline-variant)] p-3" role="group"
               [attr.aria-label]="I18N.cull.gone.title | translate:{ count: p.skipped.length }">
            <div class="flex items-start gap-2">
              <mat-icon aria-hidden="true" class="shrink-0 text-[var(--mat-sys-on-surface-variant)]">cloud_off</mat-icon>
              <div class="min-w-0">
                <p class="text-sm font-medium m-0">{{ I18N.cull.gone.title | translate:{ count: p.skipped.length } }}</p>
                <p class="text-xs text-[var(--mat-sys-on-surface-variant)] m-0 mt-1">{{ I18N.cull.gone.help | translate }}</p>
              </div>
            </div>
            <div class="flex flex-wrap items-center gap-2">
              <button mat-stroked-button type="button" [disabled]="marking() || applying()" (click)="markGone()">
                @if (marking()) { <mat-spinner diameter="16" class="!inline-block !align-middle !mr-1" [attr.aria-label]="I18N.ui.labels.loading | translate" /> }
                {{ I18N.cull.gone.mark | translate }}
              </button>
            </div>
          </div>
        }
        @if (unconfirmed()) {
          <p class="mt-2 text-xs text-[var(--mat-sys-on-surface-variant)]" role="status">{{ unconfirmed() | pluralKey:I18N.cull.gone.unconfirmed_one:I18N.cull.gone.unconfirmed | translate:{ count: unconfirmed() } }}</p>
        }
        @if (p.items.length) {
          <app-cull-file-preview [items]="p.items" [pending]="pending()" [canUndo]="action() !== 'copy_keeps'"
                                 (undoReject)="undoReject($event)" />
        }
      }

      @if (partialFailure()) {
        <p class="mt-3 text-sm text-[var(--mat-sys-error)]" role="alert">{{ I18N.cull.partial_error | translate }}</p>
      }
      @if (errorDetail(); as detail) {
        <p class="mt-3 text-sm text-[var(--mat-sys-error)]">{{ errorTitleKey() | translate }}</p>
        <p class="mt-1 text-xs text-[var(--mat-sys-error)] opacity-80">{{ I18N.errors.server_detail | translate }} {{ detail }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end" class="!flex-wrap !gap-y-2">
      @if (data.allRejects) {
        <a mat-button routerLink="/" [queryParams]="ALL_REJECTS_SCOPE" class="!mr-auto">
          <mat-icon aria-hidden="true">photo_library</mat-icon>
          {{ I18N.cull.open_gallery | translate }}
        </a>
      }
      <button mat-button mat-dialog-close [disabled]="holdingOpen()">{{ I18N.cull.cancel | translate }}</button>
      <button mat-stroked-button [disabled]="busy() || (needsTarget() && !targetDir())"
              (click)="runPreview()">
        @if (busy() && !applying()) { <mat-spinner diameter="16" class="!inline-block !align-middle !mr-1" [attr.aria-label]="I18N.ui.labels.loading | translate" /> }
        {{ I18N.cull.preview | translate }}
      </button>
      <button mat-flat-button color="primary" [attr.aria-busy]="applying()"
              [disabled]="busy() || pending().size > 0 || marking() || !preview() || preview()?.files === 0 || (data.action && !preview()?.digest) || (needsTarget() && !targetDir())"
              (click)="apply()">
        @if (applying()) { <mat-spinner diameter="16" class="!inline-block !align-middle !mr-1" [attr.aria-label]="I18N.ui.labels.loading | translate" /> }
        {{ (action() === 'trash_rejects' && preview()
          ? (preview()?.files === 1 ? I18N.cull.file_preview.trash_one : I18N.cull.file_preview.trash) : I18N.cull.apply) | translate:{ count: preview()?.files ?? 0 } }}
      </button>
    </mat-dialog-actions>
  `,
})
export class CullDialogComponent {
  protected readonly I18N = i18nKeys();
  protected readonly ALL_REJECTS_SCOPE = ALL_REJECTS_SCOPE;
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  private readonly owner = this.auth.identity();
  private readonly originUrl = this.router.url;
  private closed = false;
  /** The "Reject again" snackbar of the last undo, dismissed with the dialog. */
  private undoSnackBar: MatSnackBarRef<TextOnlySnackBar> | null = null;
  private readonly navigatedDuringApply = signal(false);
  private readonly snackBar = inject(MatSnackBar);
  private readonly i18n = inject(I18nService);
  private readonly dialogRef = inject(MatDialogRef<CullDialogComponent>);
  private readonly filename = new FilenamePipe();
  protected readonly data = inject<{
    paths: string[];
    /** Set when the selection is the whole filtered view rather than a path list. */
    filters?: Record<string, string> | null;
    exclude?: string[];
    /** How many photos the selection stands for — larger than `paths.length`
     *  under a filter-scoped selection, where no list is sent at all. */
    count?: number;
    trashAvailable?: boolean;
    allowTrash?: boolean;
    /** Offer only this action and preview it as soon as the dialog opens. */
    action?: CullAction;
    allRejects?: boolean;
  }>(MAT_DIALOG_DATA);

  protected readonly actions: CullAction[] = this.data.action ? [this.data.action]
    : this.data.trashAvailable
      ? ['copy_keeps', 'move_rejects', 'trash_rejects']
      : ['copy_keeps', 'move_rejects'];
  protected readonly action = signal<CullAction>(this.data.action ?? 'copy_keeps');
  protected readonly targetDir = signal('');
  protected readonly includeCompanions = signal(false);
  protected readonly includeSequenceSiblings = signal(false);
  protected readonly preview = signal<CullPreview | null>(null);
  protected readonly locale = this.i18n.locale;
  /** Photos whose reject is being undone. Apply waits for them and the refreshed preview. */
  protected readonly pending = signal<ReadonlySet<string>>(new Set());
  protected readonly marking = signal(false);
  /** How many of the last "Mark as gone" could not be confirmed missing. */
  protected readonly unconfirmed = signal(0);
  /** A decision or file state changed here, so the page behind must reload even on Cancel. */
  readonly decisionsChanged = signal(false);
  /** A refresh asked for while a preview was in flight; runs once that one lands. */
  private refreshOwed = false;
  protected readonly busy = signal(false);
  protected readonly applying = signal(false);
  protected readonly errorDetail = signal<string | null>(null);
  /** A failed dry run is titled for what it was: nothing has been moved yet. */
  protected readonly errorTitleKey = signal<string>(I18N.cull.error);
  protected readonly partialFailure = signal(false);

  protected readonly needsTarget = computed(() => this.action() !== 'trash_rejects');
  /** A request that changes decisions or files is in flight. The hosts read `decisionsChanged`
   *  once, when the dialog closes, so Cancel, Escape and the backdrop wait for it. */
  protected readonly holdingOpen = computed(() => this.applying() || this.pending().size > 0 || this.marking());
  private readonly baseDisableClose = this.dialogRef.disableClose;
  protected readonly count = this.data.count ?? this.data.paths.length;

  constructor() {
    effect(() => {
      if (!this.current()) this.dialogRef.close();
    });
    this.dialogRef.beforeClosed().pipe(takeUntilDestroyed()).subscribe(() => {
      this.closed = true;
      this.undoSnackBar?.dismiss();
    });
    this.router.events.pipe(takeUntilDestroyed()).subscribe(event => {
      if (event instanceof NavigationStart) {
        // The request can already have moved files. Keep its result visible;
        // account/access changes still close the dialog through current().
        if (this.applying()) this.navigatedDuringApply.set(true);
        else this.dialogRef.close();
      }
    });
    if (this.data.action) void this.runPreview();
  }

  protected setAction(a: CullAction): void {
    this.action.set(a);
    this.preview.set(null);
    this.errorDetail.set(null);
  }

  protected onTargetInput(event: Event): void {
    this.targetDir.set((event.target as HTMLInputElement).value);
    this.preview.set(null);
    this.errorDetail.set(null);
  }

  private body(dryRun: boolean): CullRequest {
    const filters = this.data.filters ?? null;
    return {
      // Exactly one target form reaches the server: a filter-scoped selection
      // sends no path list; the same 10,000-photo server cap still applies.
      paths: filters ? undefined : this.data.paths,
      filters: filters ?? undefined,
      exclude: filters ? (this.data.exclude ?? []) : undefined,
      action: this.action(),
      target_dir: this.needsTarget() ? this.targetDir() : null,
      include_companions: this.includeCompanions(),
      include_sequence_siblings: this.includeSequenceSiblings(),
      dry_run: dryRun,
      preview_digest: dryRun ? undefined : this.preview()?.digest,
    };
  }

  private matchesCurrentForm(requested: CullRequest): boolean {
    const current = this.body(true);
    return requested.action === current.action
      && requested.target_dir === current.target_dir
      && requested.include_companions === current.include_companions
      && requested.include_sequence_siblings === current.include_sequence_siblings;
  }

  private current(): boolean {
    return !this.closed && !this.destroyRef.destroyed && this.owner === this.auth.identity()
      && this.auth.isEdition() && (this.navigatedDuringApply() || this.originUrl === this.router.url);
  }

  /** `refresh` keeps the current preview on screen while the new one loads. */
  async runPreview(refresh = false): Promise<void> {
    if (!this.current()) return;
    if (this.busy()) {
      this.refreshOwed ||= refresh;
      return;
    }
    if (!refresh) {
      this.preview.set(null);
      this.unconfirmed.set(0);
    }
    this.partialFailure.set(false);
    this.busy.set(true);
    this.errorDetail.set(null);
    this.errorTitleKey.set(I18N.cull.preview_error);
    const requested = this.body(true);
    try {
      const res = await firstValueFrom(this.api.post<CullResponse>('/cull/apply', requested));
      if (!this.current() || !this.matchesCurrentForm(requested)) {
        return;
      }
      const files = res.would_copy ?? res.would_move ?? res.would_trash ?? [];
      const items = res.items ?? [];
      this.preview.set({
        digest: res.preview_digest, items, files: files.length,
        bytes: items.reduce((sum, item) => sum + item.size_bytes, 0),
        skipped: res.skipped ?? [], excluded: res.excluded_by_state ?? 0,
        matched: res.matched ?? items.length, siblings: res.sequence_siblings ?? 0,
      });
    } catch (error) {
      if (!this.current() || !this.matchesCurrentForm(requested)) return;
      this.preview.set(null);
      this.errorDetail.set(this.data.allRejects && error instanceof HttpErrorResponse && error.status === 412
        ? this.i18n.t(I18N.cull.all_rejects_limit)
        : extractErrorDetail(error) ?? null);
      // The inline error already says it; the toast is for a failure with no detail to show.
      if (!this.errorDetail()) this.snackBar.open(this.i18n.t(I18N.cull.preview_error), '', { duration: 3000 });
    } finally {
      this.busy.set(false);
      if (this.refreshOwed) {
        this.refreshOwed = false;
        void this.runPreview(true);
      }
    }
  }

  /** Move a reject back to Undecided; the snackbar can reject it again. */
  protected async undoReject(path: string): Promise<void> {
    if (!await this.review(path, 'undecided')) return;
    if (!this.current()) return;
    this.undoSnackBar = this.snackBar.open(this.i18n.t(I18N.cull.file_preview.undone, { name: this.filename.transform(path) }),
      this.i18n.t(I18N.cull.file_preview.reject_again), { duration: 6000 });
    this.undoSnackBar.onAction().subscribe(() => void this.review(path, 'rejected'));
  }

  /** Record one photo's decision and refresh the preview; false when it did not happen. */
  private async review(path: string, decision: 'undecided' | 'rejected'): Promise<boolean> {
    if (!this.current() || this.pending().has(path) || this.applying()) return false;
    this.pending.update(paths => new Set([...paths, path]));
    this.syncDisableClose();
    try {
      await firstValueFrom(this.api.post('/photos/batch_review', { photo_paths: [path], decision }));
      this.decisionsChanged.set(true);
      if (!this.current()) return false;
      await this.runPreview(true);
      return true;
    } catch {
      if (this.current()) this.snackBar.open(this.i18n.t(I18N.cull.file_preview.undo_failed), '', { duration: 3000 });
      return false;
    } finally {
      this.pending.update(paths => new Set([...paths].filter(p => p !== path)));
      this.syncDisableClose();
    }
  }

  /** Record the photos whose file is already gone, so they leave the gallery and this list. */
  protected async markGone(): Promise<void> {
    const paths = this.preview()?.skipped ?? [];
    if (!this.current() || !paths.length || this.marking() || this.applying()) return;
    this.marking.set(true);
    this.syncDisableClose();
    try {
      const res = await firstValueFrom(this.api.post<MarkMissingResponse>('/photos/mark_missing', { paths }));
      if (res.marked.length) this.decisionsChanged.set(true);
      if (!this.current()) return;
      this.unconfirmed.set(res.unconfirmed);
      this.snackBar.open(this.i18n.t(res.marked.length === 1 ? I18N.cull.gone.marked_one : I18N.cull.gone.marked, { count: res.marked.length }), '', { duration: 2500 });
      await this.runPreview(true);
    } catch (error) {
      if (this.current()) this.snackBar.open(extractErrorDetail(error) ?? this.i18n.t(I18N.cull.gone.failed), '', { duration: 3000 });
    } finally {
      this.marking.set(false);
      this.syncDisableClose();
    }
  }

  private syncDisableClose(): void {
    this.dialogRef.disableClose = this.holdingOpen() || this.baseDisableClose;
  }

  async apply(): Promise<void> {
    if (!this.current() || this.busy() || this.pending().size || this.marking() || !this.preview()
      || (this.data.action && !this.preview()?.digest)) return;
    this.partialFailure.set(false);
    this.errorTitleKey.set(I18N.cull.error);
    this.busy.set(true);
    this.applying.set(true);
    this.syncDisableClose();
    this.errorDetail.set(null);
    try {
      const result = await firstValueFrom(this.api.post<CullResponse>('/cull/apply', this.body(false)));
      if (Array.isArray(result.errors) ? result.errors.length : result.errors) {
        // The files that did succeed were moved, copied or recorded gone server-side.
        this.decisionsChanged.set(true);
        if (!this.current()) return;
        this.preview.set(null);
        this.partialFailure.set(true);
        this.snackBar.open(this.i18n.t(I18N.cull.partial_error), '', { duration: 4000 });
        return;
      }
      if (!this.current()) return;
      this.snackBar.open(this.i18n.t(I18N.cull.done), '', { duration: 2500 });
      this.dialogRef.close(true);
    } catch (error) {
      if (!this.current()) return;
      this.preview.set(null);
      this.errorDetail.set(extractErrorDetail(error) ?? null);
      this.snackBar.open(this.i18n.t(I18N.cull.error), '', { duration: 3000 });
    } finally {
      this.applying.set(false);
      this.syncDisableClose();
      this.busy.set(false);
    }
  }
}
