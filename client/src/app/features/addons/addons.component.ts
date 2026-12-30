import { NgTemplateOutlet } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy, Component, DestroyRef, ElementRef, Injector, OnInit, afterNextRender, computed, effect, inject, signal, untracked,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom } from 'rxjs';
import { AddonItem, McpTokenItem } from '../../core/api/types';
import { i18nKeys } from '../../core/i18n/keys';
import { AddonsService, handledLocally } from '../../core/services/addons.service';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { PageHelpService } from '../../core/services/page-help.service';
import { ConfirmDialogComponent } from '../../shared/components/confirm-dialog/confirm-dialog.component';
import { openEditionDialog } from '../../shared/components/edition-dialog/edition-dialog.component';
import { AddonUrlPipe } from '../../shared/pipes/addon-url.pipe';
import { TimestampPipe } from '../../shared/pipes/timestamp.pipe';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';
import { copyText } from '../../shared/utils/clipboard';
import { LatestRequest } from '../../shared/utils/latest-request';
import { AddonPermissionLabelPipe } from './addon-permission-label.pipe';

/** An active token, under the name its add-on is shown with. */
interface TokenRow {
  item: McpTokenItem;
  owner: string;
  /** The add-on's manifest asks for a permission this token was not given. */
  outdated: boolean;
}

interface AddonRow {
  addon: AddonItem;
  /** It asks to change the library, so its token needs the editing level. */
  writes: boolean;
  tokens: TokenRow[];
}

/** A token just created. Held only here, and dropped with the page or the session. */
interface NewToken {
  id: number;
  addonId: string;
  token: string;
  /** The server gave the reading level although editing was asked for. */
  capped: boolean;
}

/** The installed add-ons: what each may do, and its tokens. */
@Component({
  selector: 'app-addons',
  imports: [
    NgTemplateOutlet, MatButtonModule, MatIconModule, MatProgressSpinnerModule, AddonPermissionLabelPipe, AddonUrlPipe, TimestampPipe, TranslatePipe,
  ],
  host: { class: 'block h-full overflow-y-auto' },
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="mx-auto flex w-full max-w-4xl flex-col gap-4 px-4 py-6 pointer-coarse:[&_.mdc-button]:!min-h-11">
      <header class="flex flex-wrap items-center justify-between gap-2">
        <h1 id="addons-heading" tabindex="-1" class="m-0 text-xl font-medium focus:outline-none">{{ I18N.addons.title | translate }}</h1>
        <a mat-button href="https://github.com/ncoevoet/facet/blob/master/docs/ADDONS.md" target="_blank" rel="noopener noreferrer">
          <mat-icon>menu_book</mat-icon>
          {{ I18N.addons.guide | translate }}
        </a>
      </header>

      @switch (addons.state()) {
        @case ('off') {
          <p data-testid="addons-off">{{ I18N.addons.off | translate }}</p>
        }
        @case ('loading') {
          <div class="flex justify-center py-16"><mat-spinner diameter="48" [attr.aria-label]="I18N.ui.labels.loading | translate" /></div>
        }
        @case ('refused') {
          <p role="alert" data-testid="addons-refused">{{ (canUnlock() ? I18N.addons.refused_unlock : I18N.addons.refused_local) | translate }}</p>
          @if (canUnlock()) {
            <ng-container [ngTemplateOutlet]="unlockButton" />
          }
        }
        @case ('failed') {
          <p role="alert">{{ I18N.addons.load_failed | translate }}</p>
          <button mat-stroked-button type="button" class="self-start" data-testid="addons-retry" (click)="addons.refresh()">{{ I18N.gallery.load_error.retry | translate }}</button>
        }
        @case ('ready') {
          @if (tokensFailed()) {
            <div class="flex flex-wrap items-center gap-2" role="alert" data-testid="tokens-failed">
              <span>{{ I18N.dialog.connect_assistant.load_failed | translate }}</span>
              <button mat-stroked-button type="button" (click)="loadTokens()">{{ I18N.gallery.load_error.retry | translate }}</button>
            </div>
          }
          @for (row of rows(); track row.addon.id) {
            <section class="flex flex-col gap-3 rounded-lg border border-[var(--mat-sys-outline-variant)] p-4" [attr.data-addon]="row.addon.id" [attr.aria-labelledby]="'addon-' + row.addon.id">
              <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
                <h2 [id]="'addon-' + row.addon.id" tabindex="-1" class="m-0 text-base font-medium break-words focus:outline-none">{{ row.addon.name }}</h2>
                <span class="text-sm text-[var(--mat-sys-on-surface-variant)]">@if (row.addon.id !== row.addon.name) {{{ row.addon.id }} · }{{ I18N.addons.version | translate: { version: row.addon.version } }}</span>
                @if (row.addon.page; as page) {
                  <a mat-stroked-button class="ml-auto" [href]="page | addonUrl: locale()" target="_blank" rel="noopener noreferrer" [attr.aria-describedby]="'addon-' + row.addon.id">
                    <mat-icon>open_in_new</mat-icon>
                    {{ I18N.addons.open | translate }}
                  </a>
                }
              </div>
              <div class="text-sm">
                <p class="m-0 text-[var(--mat-sys-on-surface-variant)]">{{ I18N.addons.may | translate }}</p>
                <ul class="m-0 list-disc pl-5">
                  @for (permission of row.addon.permissions; track permission) {
                    <li>{{ permission | addonPermissionLabel | translate }}</li>
                  }
                </ul>
              </div>
              <h3 class="m-0 text-sm font-medium">{{ I18N.addons.tokens | translate }}</h3>
              @for (token of row.tokens; track token.item.id) {
                <ng-container [ngTemplateOutlet]="tokenRow" [ngTemplateOutletContext]="{ $implicit: token }" />
              }
              @if (row.writes && !auth.isEdition()) {
                <p class="m-0 text-sm" data-testid="needs-editing">{{ lockedKey() | translate }}</p>
                @if (canUnlock()) {
                  <ng-container [ngTemplateOutlet]="unlockButton" />
                }
              } @else if (tokens()) {
                @if (row.tokens.length === 0) {
                  <p class="m-0 text-sm text-[var(--mat-sys-on-surface-variant)]" data-testid="no-token">{{ I18N.addons.no_token | translate }}</p>
                }
                <button [matButton]="row.tokens.length ? 'outlined' : 'filled'" type="button" class="self-start" data-testid="create-token" [disabled]="busy()" (click)="createToken(row)">{{ I18N.dialog.connect_assistant.mint | translate }}</button>
              }
              @if (created(); as fresh) {
                @if (fresh.addonId === row.addon.id) {
                  <div class="flex flex-col gap-2 rounded-lg border border-amber-500/60 p-3" data-testid="new-token">
                    <h4 data-new-token-heading tabindex="-1" class="m-0 text-sm font-medium focus:outline-none">{{ I18N.addons.token_for | translate: { name: row.addon.name } }}</h4>
                    <p class="m-0 text-xs text-amber-800 dark:text-amber-300">{{ I18N.addons.token_once | translate }}</p>
                    @if (fresh.capped) {
                      <p class="m-0 text-sm" data-testid="capped">{{ I18N.addons.capped | translate }}</p>
                    }
                    <code class="rounded bg-black/10 p-2 text-xs break-all select-all dark:bg-white/10">{{ fresh.token }}</code>
                    <div class="flex items-center gap-2">
                      <button mat-stroked-button type="button" (click)="copy(fresh.token)">{{ I18N.ui.buttons.copy | translate }}</button>
                      <button mat-button type="button" (click)="closeNewToken()">{{ I18N.dialog.connect_assistant.done | translate }}</button>
                    </div>
                  </div>
                }
              }
              @if (problem(); as failed) {
                @if (failed.addonId === row.addon.id) {
                  <p role="alert" class="m-0 text-sm text-red-700 dark:text-red-400">{{ failed.key | translate }}</p>
                }
              }
            </section>
          } @empty {
            <p data-testid="addons-empty">{{ I18N.addons.empty | translate }}</p>
          }

          @if (orphans().length) {
            <section class="flex flex-col gap-3" data-testid="gone" aria-labelledby="addons-gone">
              <h2 id="addons-gone" class="m-0 text-base font-medium">{{ I18N.addons.gone | translate }}</h2>
              <p class="m-0 text-sm text-[var(--mat-sys-on-surface-variant)]">{{ I18N.addons.gone_hint | translate }}</p>
              @for (token of orphans(); track token.item.id) {
                <ng-container [ngTemplateOutlet]="tokenRow" [ngTemplateOutletContext]="{ $implicit: token }" />
                @if (problem(); as failed) {
                  @if (failed.tokenId === token.item.id) {
                    <p role="alert" class="m-0 text-sm text-red-700 dark:text-red-400">{{ failed.key | translate }}</p>
                  }
                }
              }
            </section>
          }
          @if (canUnlock()) {
            <p class="m-0 text-sm text-[var(--mat-sys-on-surface-variant)]" data-testid="gone-locked">{{ I18N.addons.gone_locked | translate }}</p>
            <ng-container [ngTemplateOutlet]="unlockButton" />
          }

          @if (addons.refusedFolders().length) {
            <section class="flex flex-col gap-2" data-testid="refused-folders" aria-labelledby="addons-refused-folders">
              <h2 id="addons-refused-folders" class="m-0 text-base font-medium">{{ I18N.addons.refused_folders | translate }}</h2>
              <ul class="m-0 list-disc pl-5 text-sm">
                @for (refused of addons.refusedFolders(); track refused.folder) {
                  <li><span class="font-medium break-all">{{ refused.folder }}</span>: <span lang="en">{{ refused.reason }}</span></li>
                }
              </ul>
            </section>
          }
        }
      }
    </div>

    <ng-template #unlockButton>
      <button mat-stroked-button type="button" class="self-start" data-testid="unlock" (click)="unlock()">{{ I18N.edition.unlock_button | translate }}</button>
    </ng-template>

    <ng-template #tokenRow let-token>
      <div class="flex flex-col gap-1 rounded border border-[var(--mat-sys-outline-variant)] py-1 pl-3 pr-1 text-sm" data-testid="token-row">
        <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span class="font-mono text-xs">{{ token.item.token_prefix }}…</span>
          @if (token.owner !== token.item.name) {
            <span class="font-medium break-words">{{ token.item.name }}</span>
          }
          @if (token.item.level === 'edition') {
            <span class="rounded bg-amber-500/20 px-1.5 text-xs text-amber-800 dark:text-amber-300">{{ I18N.dialog.connect_assistant.level_edition_badge | translate }}</span>
          }
          <span class="text-xs text-[var(--mat-sys-on-surface-variant)]">{{ I18N.dialog.connect_assistant.col_created | translate }} {{ token.item.created_at | timestamp: locale(): 'date' }}</span>
          <span class="text-xs text-[var(--mat-sys-on-surface-variant)]">
            {{ I18N.dialog.connect_assistant.col_last_used | translate }}
            {{ token.item.last_used_at ? (token.item.last_used_at | timestamp: locale(): 'date') : (I18N.dialog.connect_assistant.never_used | translate) }}
          </span>
          <button mat-button type="button" class="ml-auto" data-testid="revoke" [disabled]="busy()" [attr.aria-label]="I18N.dialog.connect_assistant.revoke_aria | translate: { name: token.item.token_prefix }" (click)="revoke(token)">{{ I18N.dialog.connect_assistant.revoke | translate }}</button>
        </div>
        @if (token.outdated) {
          <p class="m-0 pb-1 text-xs text-amber-800 dark:text-amber-300" data-testid="outdated">{{ I18N.addons.outdated | translate }}</p>
        }
      </div>
    </ng-template>
  `,
})
export class AddonsComponent implements OnInit {
  protected readonly I18N = i18nKeys();
  protected readonly addons = inject(AddonsService);
  protected readonly auth = inject(AuthService);
  private readonly api = inject(ApiService);
  private readonly i18n = inject(I18nService);
  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);
  private readonly pageHelp = inject(PageHelpService);
  private readonly injector = inject(Injector);
  private readonly destroyRef = inject(DestroyRef);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly tokenRead = new LatestRequest(this.destroyRef);

  protected readonly locale = this.i18n.locale;
  protected readonly canUnlock = this.auth.canUnlockEdition;
  /** Null until they are read. A session that may not edit is not told of editing tokens. */
  protected readonly tokens = signal<readonly McpTokenItem[] | null>(null);
  protected readonly tokensFailed = signal(false);
  protected readonly created = signal<NewToken | null>(null);
  protected readonly busy = signal(false);
  /** What went wrong, at the add-on or, for one that is gone, at the token. */
  protected readonly problem = signal<{ key: string; addonId: string | null; tokenId?: number } | null>(null);

  /** Why the token of an add-on that changes the library cannot be made here. */
  protected readonly lockedKey = computed(() => {
    if (this.canUnlock()) return this.I18N.addons.locked;
    return this.auth.isReadOnlyInstall() ? this.I18N.edition.read_only_hint : this.I18N.addons.needs_editor;
  });

  protected readonly rows = computed<AddonRow[]>(() => this.addons.addons().map(addon => ({
    addon,
    writes: addon.permissions.some(permission => permission.endsWith('.write')),
    tokens: (this.tokens() ?? []).filter(item => item.addon_id === addon.id).map(item => ({
      item,
      owner: addon.name,
      outdated: addon.permissions.some(permission => !item.addon_permissions?.includes(permission)),
    })),
  })));

  protected readonly orphans = computed<TokenRow[]>(() => {
    const installed = new Set(this.addons.addons().map(addon => addon.id));
    return (this.tokens() ?? []).flatMap(item => item.addon_id && !installed.has(item.addon_id)
      ? [{ item, owner: item.addon_id, outdated: false }]
      : []);
  });

  constructor() {
    effect(() => {
      this.auth.session();
      const ready = this.addons.state() === 'ready';
      untracked(() => {
        this.created.set(null);
        this.problem.set(null);
        this.tokens.set(null);
        this.tokensFailed.set(false);
        if (ready) void this.loadTokens();
      });
    });
  }

  ngOnInit(): void {
    this.pageHelp.setDescription(this.I18N.addons.help);
    this.destroyRef.onDestroy(() => this.pageHelp.setDescription(null));
    void this.addons.refresh();
  }

  protected async loadTokens(): Promise<void> {
    const request = this.tokenRead.begin();
    try {
      const { tokens } = await firstValueFrom(request.bind(this.api.listMcpTokens(handledLocally())));
      if (!request.isCurrent()) return;
      this.tokens.set(tokens.filter(token => !token.revoked));
      this.tokensFailed.set(false);
    } catch {
      if (request.isCurrent()) this.tokensFailed.set(true);
    }
  }

  protected async createToken(row: AddonRow): Promise<void> {
    if (this.busy()) return;
    this.busy.set(true);
    this.problem.set(null);
    this.created.set(null);
    const session = this.auth.session();
    const level = row.writes ? 'edition' : 'readonly';
    try {
      const token = await firstValueFrom(this.api.createMcpToken({ name: row.addon.name, level, addon_id: row.addon.id }));
      if (this.destroyRef.destroyed || this.auth.session() !== session) return;
      this.created.set({ id: token.id, addonId: row.addon.id, token: token.token, capped: token.level !== level });
      this.focus('[data-new-token-heading]');
      await this.loadTokens();
    } catch (error) {
      const limit = error instanceof HttpErrorResponse && error.status === 412;
      const keys = this.I18N.dialog.connect_assistant;
      this.problem.set({ key: limit ? keys.mint_limit : keys.mint_failed, addonId: row.addon.id });
    } finally {
      this.busy.set(false);
    }
  }

  protected async revoke(row: TokenRow): Promise<void> {
    const confirmed = await firstValueFrom(this.dialog.open(ConfirmDialogComponent, {
      data: {
        title: this.i18n.t(this.I18N.addons.revoke_title),
        message: this.i18n.t(this.I18N.addons.revoke_message, { name: row.owner }),
        confirmLabel: this.i18n.t(this.I18N.dialog.connect_assistant.revoke),
      },
    }).afterClosed());
    if (confirmed !== true || this.busy() || this.destroyRef.destroyed) return;
    this.busy.set(true);
    this.problem.set(null);
    try {
      await firstValueFrom(this.api.revokeMcpToken(row.item.id));
      this.tokens.update(tokens => tokens?.filter(token => token.id !== row.item.id) ?? null);
      if (this.created()?.id === row.item.id) this.created.set(null);
      // Also ends a read that started before, which would bring the row back.
      void this.loadTokens();
      this.snackBar.open(this.i18n.t(this.I18N.dialog.connect_assistant.revoked, { name: row.item.token_prefix }), '', { duration: 2000 });
      // The row and its button are gone.
      this.focusAddon(row.item.addon_id);
    } catch {
      this.problem.set({ key: this.I18N.dialog.connect_assistant.revoke_failed, addonId: row.item.addon_id ?? null, tokenId: row.item.id });
    } finally {
      this.busy.set(false);
    }
  }

  protected async unlock(): Promise<void> {
    const unlocked = await firstValueFrom(openEditionDialog(this.dialog).afterClosed());
    // The button that opened the window is gone.
    if (unlocked && !this.destroyRef.destroyed) this.focus('#addons-heading');
  }

  protected async copy(token: string): Promise<void> {
    const copied = await copyText(token);
    this.snackBar.open(this.i18n.t(copied ? this.I18N.dialog.connect_assistant.copied : this.I18N.ui.copy_failed), '', { duration: 3000 });
  }

  protected closeNewToken(): void {
    const addonId = this.created()?.addonId;
    this.created.set(null);
    this.focusAddon(addonId);
  }

  private focusAddon(addonId: string | null | undefined): void {
    this.focus(this.addons.addons().some(addon => addon.id === addonId) ? `[data-addon="${addonId}"] h2` : '#addons-heading');
  }

  private focus(selector: string): void {
    afterNextRender(() => this.host.nativeElement.querySelector<HTMLElement>(selector)?.focus(), { injector: this.injector });
  }
}
