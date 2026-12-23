import { DestroyRef, inject, Injectable, InjectionToken } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar, MatSnackBarRef, TextOnlySnackBar } from '@angular/material/snack-bar';
import { NavigationStart, Router } from '@angular/router';
import { SwUpdate, VersionReadyEvent } from '@angular/service-worker';
import { filter } from 'rxjs';
import { GalleryStore } from '../../features/gallery/gallery.store';
import { pathOf } from '../../shared/utils/url-path';
import { I18N } from '../i18n/keys';
import { I18nService } from './i18n.service';

/** Reloads the page. Injectable so specs can observe it instead of reloading the test runner. */
export const PAGE_RELOAD = new InjectionToken<() => void>('PAGE_RELOAD', {
  providedIn: 'root',
  factory: () => () => location.reload(),
});

/** How often an open tab asks the server whether a newer build exists. */
export const UPDATE_CHECK_INTERVAL_MS = 10 * 60 * 1000;
/** How often a waiting reload looks again whether the page has become idle. */
export const IDLE_RECHECK_INTERVAL_MS = 5 * 1000;
/** A reload for a broken worker cache is not repeated inside this window. */
export const UNRECOVERABLE_RELOAD_WINDOW_MS = 60 * 1000;

/** How long the snackbar says that a reload waits. It then makes room for others, such as a download's progress. */
const WAITING_NOTICE_MS = 15 * 1000;
const GUARD_KEY = 'facet_sw_reload';
const UNRECOVERABLE_MARKER = 'unrecoverable';
/** Pages whose choices live in the page until they are confirmed or saved. */
const WORK_PAGES = ['/culling', '/compare', '/stacks/edit', '/junk', '/merge-suggestions', '/persons'];
const NON_TEXT_INPUTS = ['button', 'checkbox', 'radio', 'range', 'submit', 'reset', 'image', 'file', 'color'];

/** Text, search, number, ... inputs, textareas and contenteditable hosts; not buttons, checkboxes and the like. */
function isTextField(el: HTMLElement): boolean {
  return el.isContentEditable || el.tagName === 'TEXTAREA'
    || (el.tagName === 'INPUT' && !NON_TEXT_INPUTS.includes((el as HTMLInputElement).type));
}

/**
 * Applies a new app build as soon as the service worker has it.
 *
 * The worker serves the cached app, so after a server upgrade an open tab keeps running the old
 * bundle against the new server until someone clicks the "new version" snackbar. This service
 * looks for the update early (at startup, when the tab is shown again and on a timer) and reloads
 * onto it by itself, but only when that loses no work: see `isBusy`. While it waits, a snackbar
 * says so once and offers the reload at once. A `sessionStorage` marker stops it from reloading twice
 * for the same build.
 *
 * The build is activated only just before the reload: activating it under the running page would
 * serve that page's lazy chunks from the new build, whose file names it does not know.
 */
@Injectable({ providedIn: 'root' })
export class AppUpdateService {
  private readonly swUpdate = inject(SwUpdate, { optional: true });
  private readonly snackBar = inject(MatSnackBar);
  private readonly dialog = inject(MatDialog);
  private readonly i18n = inject(I18nService);
  private readonly reloadPage = inject(PAGE_RELOAD);
  private readonly router = inject(Router);
  private readonly gallery = inject(GalleryStore);
  private readonly destroyRef = inject(DestroyRef);

  /** Text fields typed into since the last submit or navigation. */
  private readonly edited = new Set<HTMLElement>();
  private started = false;
  /** Hash of the build waiting for the page to go idle, if any. */
  private pendingHash: string | null = null;
  private idleTimer: ReturnType<typeof setInterval> | null = null;
  private banner: MatSnackBarRef<TextOnlySnackBar> | null = null;
  /** The build whose wait was announced. */
  private announcedHash: string | null = null;

  /** Begin watching for updates. Safe to call more than once; does nothing without a service worker. */
  start(): void {
    const sw = this.swUpdate;
    if (this.started || !sw?.isEnabled) return;
    this.started = true;

    const onVisibility = () => {
      if (document.visibilityState === 'visible') this.checkNow();
      else this.applyPending();
    };
    // Typed text is work even after the field loses focus. A submit or a route change means it
    // was used or left behind.
    const onInput = (e: Event) => {
      if (e.target instanceof HTMLElement && isTextField(e.target)) this.edited.add(e.target);
    };
    const clearEdited = () => this.edited.clear();
    document.addEventListener('visibilitychange', onVisibility);
    document.addEventListener('input', onInput, true);
    document.addEventListener('submit', clearEdited, true);
    const checkTimer = setInterval(() => this.checkNow(), UPDATE_CHECK_INTERVAL_MS);
    const subscriptions = [
      sw.versionUpdates.pipe(filter((e): e is VersionReadyEvent => e.type === 'VERSION_READY'))
        .subscribe(e => this.onVersionReady(e.latestVersion.hash)),
      sw.unrecoverable.subscribe(() => this.onUnrecoverable()),
      this.router.events.pipe(filter(e => e instanceof NavigationStart)).subscribe(clearEdited),
    ];
    this.destroyRef.onDestroy(() => {
      subscriptions.forEach(s => s.unsubscribe());
      document.removeEventListener('visibilitychange', onVisibility);
      document.removeEventListener('input', onInput, true);
      document.removeEventListener('submit', clearEdited, true);
      clearInterval(checkTimer);
      this.stopWaiting();
    });

    this.checkNow();
  }

  /** Ask the service worker to look for a newer build; a failure (offline) is retried at the next check. */
  private checkNow(): void {
    this.swUpdate?.checkForUpdate().catch(() => undefined);
  }

  /**
   * Whether a reload now could lose something: an open dialog, menu or select, a slideshow or
   * fullscreen, another snackbar (an Undo offer, a running download), a page that holds unconfirmed
   * choices, a photo selection or an assistant's list in the gallery, or a text field that has focus
   * or still holds typed text. Scans and exports run on the server, so a reload does not stop them.
   */
  private isBusy(): boolean {
    if (this.dialog.openDialogs.length || document.querySelector('.cdk-overlay-backdrop')) return true;
    if (document.fullscreenElement || document.querySelector('app-lazy-slideshow, app-slideshow')) return true;
    if (this.otherSnackBarOpen()) return true;
    if (WORK_PAGES.includes(pathOf(this.router.url))) return true;
    if (this.gallery.selectionCount() > 0 || this.gallery.pinnedPaths() !== null) return true;
    const focused = document.activeElement;
    return this.hasUnsavedText()
      || (focused instanceof HTMLElement && (focused.tagName === 'SELECT' || isTextField(focused)));
  }

  /** The app shows one snackbar at a time, so ours would replace this one. */
  private otherSnackBarOpen(): boolean {
    const open = this.snackBar._openedSnackBarRef;
    return !!open && open !== this.banner;
  }

  /** A field the user typed into still holds text. */
  private hasUnsavedText(): boolean {
    for (const el of this.edited) {
      if (!el.isConnected) this.edited.delete(el);
      else if (el.isContentEditable ? el.textContent : (el as HTMLInputElement | HTMLTextAreaElement).value) return true;
    }
    return false;
  }

  private onVersionReady(hash: string): void {
    if (this.alreadyReloadedFor(hash)) {
      // Reloading did not get this tab onto the build: do not loop, leave it to the user.
      this.showBanner(hash, I18N.pwa.update_available);
      return;
    }
    this.pendingHash = hash;
    this.idleTimer ??= setInterval(() => this.applyPending(), IDLE_RECHECK_INTERVAL_MS);
    this.applyPending();
  }

  /** The worker's cache is broken and the page may not work any more: waiting gains nothing. */
  private onUnrecoverable(): void {
    if (this.alreadyReloadedFor(UNRECOVERABLE_MARKER) || !this.markReloaded(UNRECOVERABLE_MARKER)) {
      this.showBanner(UNRECOVERABLE_MARKER, I18N.pwa.update_available);
      return;
    }
    this.reloadPage();
  }

  /** Reload onto the waiting build, or say that it waits. */
  private applyPending(): void {
    const hash = this.pendingHash;
    if (hash === null) return;
    if (!this.isBusy()) void this.applyAndReload(hash);
    else if (this.announcedHash !== hash && !this.otherSnackBarOpen()) {
      this.announcedHash = hash;
      this.showBanner(hash, I18N.pwa.update_when_idle, WAITING_NOTICE_MS);
    }
  }

  private stopWaiting(): void {
    if (this.idleTimer !== null) clearInterval(this.idleTimer);
    this.idleTimer = null;
    this.pendingHash = null;
  }

  private async applyAndReload(hash: string, asked = false): Promise<void> {
    this.stopWaiting();
    // Without a working marker an automatic reload could loop: leave it to the user.
    if (!this.markReloaded(hash) && !asked) {
      this.showBanner(hash, I18N.pwa.update_available);
      return;
    }
    // A failed activation still leaves the reload as the best move.
    await this.swUpdate?.activateUpdate().catch(() => undefined);
    this.reloadPage();
  }

  private showBanner(hash: string, messageKey: string, duration = 0): void {
    const banner = this.snackBar.open(this.i18n.t(messageKey), this.i18n.t(I18N.pwa.reload), { duration });
    this.banner = banner;
    banner.onAction().subscribe(() => void this.applyAndReload(hash, true));
  }

  private alreadyReloadedFor(marker: string): boolean {
    try {
      const { marker: last, at } = JSON.parse(sessionStorage.getItem(GUARD_KEY) ?? '{}') as { marker?: string; at?: number };
      return last === marker && (marker !== UNRECOVERABLE_MARKER || Date.now() - (at ?? 0) < UNRECOVERABLE_RELOAD_WINDOW_MS);
    } catch {
      return false;
    }
  }

  /** Remember the reload; false when storage is unavailable. */
  private markReloaded(marker: string): boolean {
    try {
      sessionStorage.setItem(GUARD_KEY, JSON.stringify({ marker, at: Date.now() }));
      return true;
    } catch {
      return false;
    }
  }
}
