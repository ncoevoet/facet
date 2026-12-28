import { DestroyRef, Injectable, computed, effect, inject, signal, untracked } from '@angular/core';
import { HttpContext } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../services/api.service';
import { AuthService } from '../services/auth.service';
import { McpAccess } from '../api/types';
import { HANDLE_SERVER_ERROR_LOCALLY } from '../utils/http-error-context';

/**
 * Whether assistants may use the signed-in account (`/api/mcp/access`). The server decides on every call;
 * this copy drives the header button and takes the page's own tools away.
 */
@Injectable({ providedIn: 'root' })
export class AssistantAccessService {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);

  /** The last answer for this session; null until one arrives. */
  readonly state = signal<McpAccess | null>(null);
  /** The first read of this session has answered or failed, so an unknown state may count as on. */
  readonly settled = signal(false);
  readonly busy = signal(false);

  /** The session to ask for, or null without one or with the feature off. */
  private readonly session = computed(() => {
    const status = this.auth.status();
    return status?.authenticated && status.features['mcp'] === true ? this.auth.session() : null;
  });
  private request = 0;

  constructor() {
    effect(() => {
      this.session();
      untracked(() => {
        this.state.set(null);
        this.settled.set(false);
        void this.load();
      });
    });
    // Another browser of the account may have switched it.
    const onFocus = () => void this.refresh();
    window.addEventListener('focus', onFocus);
    inject(DestroyRef).onDestroy(() => window.removeEventListener('focus', onFocus));
  }

  /** Read the switch again. A read during a change could answer with the old state, so it waits for the next one. */
  async refresh(): Promise<void> {
    if (!this.busy()) await this.load();
  }

  /** Switch the account's access; false when the server did not confirm it for this session. */
  async setEnabled(enabled: boolean): Promise<boolean> {
    if (this.busy()) return false;
    this.busy.set(true);
    const request = ++this.request;
    try {
      const state = await firstValueFrom(this.api.setMcpAccess(enabled));
      if (request !== this.request) return false;
      this.state.set(state);
      this.settled.set(true);
      return true;
    } catch {
      // The change may still have landed, so ask rather than assume.
      if (request === this.request) void this.load();
      return false;
    } finally {
      this.busy.set(false);
    }
  }

  private async load(): Promise<void> {
    const request = ++this.request;
    if (!this.session()) return;
    try {
      const context = new HttpContext().set(HANDLE_SERVER_ERROR_LOCALLY, true);
      const state = await firstValueFrom(this.api.getMcpAccess(context));
      if (request === this.request) this.state.set(state);
    } catch {
      // The last known state stays.
    }
    if (request === this.request) this.settled.set(true);
  }
}
