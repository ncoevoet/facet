import { HttpContext, HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, effect, inject, linkedSignal, signal, untracked } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { AddonItem, RefusedAddon } from '../api/types';
import { HANDLE_REFUSAL_LOCALLY, HANDLE_SERVER_ERROR_LOCALLY } from '../utils/http-error-context';
import { ApiService } from './api.service';
import { AuthService, AuthStatus } from './auth.service';

/** `refused`: the server lists add-ons only on its own computer or to an editor. */
export type AddonsState = 'off' | 'loading' | 'refused' | 'failed' | 'ready';

/** An add-on that has a page of its own. */
export type AddonWithPage = AddonItem & { page: string };

/** The context of a read whose reader shows the refusal or the failure itself. */
export function handledLocally(): HttpContext {
  return new HttpContext().set(HANDLE_SERVER_ERROR_LOCALLY, true).set(HANDLE_REFUSAL_LOCALLY, true);
}

/**
 * The installed add-ons (`GET /api/addons`). Read once per session, when something first needs the list,
 * and again each time the add-ons page opens.
 */
@Injectable({ providedIn: 'root' })
export class AddonsService {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);

  readonly state = signal<AddonsState>('loading');
  readonly addons = signal<readonly AddonItem[]>([]);
  readonly refusedFolders = signal<readonly RefusedAddon[]>([]);
  /** The add-ons a photo can be opened in. */
  readonly pages = computed<AddonWithPage[]>(() => this.state() === 'ready'
    ? this.addons().filter((addon): addon is AddonWithPage => !!addon.page)
    : []);

  /**
   * The session to ask for; null without one or with add-ons switched off, undefined while it is not known.
   * `status` is null during every password check: the list then stays, as long as the session does.
   */
  private readonly session = linkedSignal<AuthStatus | null, string | null | undefined>({
    source: this.auth.status,
    computation: (status, previous) => {
      if (!status) return previous && previous.value === this.auth.session() ? previous.value : undefined;
      return status.authenticated && status.features['addons'] === true ? this.auth.session() : null;
    },
  });
  /** The session the lists belong to. */
  private listed: string | null | undefined;
  private reading: Promise<void> | null = null;

  constructor() {
    effect(() => {
      this.session();
      untracked(() => void this.refresh());
    });
  }

  /** Read the list. Calls made while it is being read share that request. */
  refresh(): Promise<void> {
    const session = this.session();
    if (session !== this.listed) {
      this.listed = session;
      this.reading = null;
      this.addons.set([]);
      this.refusedFolders.set([]);
      this.state.set(session === null ? 'off' : 'loading');
    }
    if (typeof session !== 'string') return Promise.resolve();
    if (this.reading) return this.reading;
    if (this.state() !== 'ready') this.state.set('loading');
    const reading = this.load(session).finally(() => {
      if (this.reading === reading) this.reading = null;
    });
    this.reading = reading;
    return reading;
  }

  private async load(session: string): Promise<void> {
    try {
      const list = await firstValueFrom(this.api.listAddons(handledLocally()));
      if (session !== this.listed) return;
      this.addons.set(list.addons);
      this.refusedFolders.set(list.refused);
      this.state.set('ready');
    } catch (error) {
      if (session !== this.listed) return;
      const status = error instanceof HttpErrorResponse ? error.status : 0;
      this.state.set(status === 403 ? 'refused' : status === 404 ? 'off' : 'failed');
    }
  }
}
