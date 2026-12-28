import { Injectable, computed, inject } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { AuthService } from '../services/auth.service';
import { I18nService } from '../services/i18n.service';
import { I18N } from '../i18n/keys';
import { AgentWebMcpService } from './agent-web-mcp.service';
import { AssistantAccessService } from './assistant-access.service';
import { ServerToolRegistry } from './server-tool-registry.service';

/**
 * `on`: assistants may use the account and at least one can (a token, or this browser's library tools).
 * `off`: none may. `idle`: they may, but nothing is set up yet.
 */
export type AssistantSwitchMode = 'on' | 'off' | 'idle';

/** The header's assistant button: one press offers Facet's tools to assistants, the next one stops them all. */
@Injectable({ providedIn: 'root' })
export class AssistantSwitchService {
  private readonly access = inject(AssistantAccessService);
  private readonly auth = inject(AuthService);
  private readonly web = inject(AgentWebMcpService);
  private readonly serverTools = inject(ServerToolRegistry);
  private readonly snackBar = inject(MatSnackBar);
  private readonly i18n = inject(I18nService);

  /** This page can offer the library tools: the server has them on, and the browser allows them at this address. */
  private readonly pageTools = computed(() =>
    this.auth.features()['mcp_inpage'] === true && this.web.state() !== 'insecure_context');

  /** Null while the state is unknown, or when this session may not switch it. */
  readonly mode = computed<AssistantSwitchMode | null>(() => {
    const state = this.access.state();
    if (!state?.can_turn_off) return null;
    if (!state.enabled) return 'off';
    return state.assistants > 0 || (this.pageTools() && this.serverTools.optedIn()) ? 'on' : 'idle';
  });
  /** Off, and only a session with more rights may turn it on again. */
  readonly locked = computed(() => this.mode() === 'off' && !this.access.state()?.can_turn_on);
  readonly disabled = computed(() => this.locked() || this.access.busy());
  /** Nothing is set up and this page cannot offer tools, so an assistant has to be connected first. */
  readonly needsConnect = computed(() => this.mode() === 'idle' && !this.pageTools());

  readonly tooltipKey = computed(() => {
    if (this.locked()) return I18N.assistant_access.locked;
    if (this.mode() === 'on') return I18N.assistant_access.on;
    return this.mode() === 'off' ? I18N.assistant_access.off : I18N.assistant_access.allow;
  });
  /** The same button as a line of the user menu, named after what it does. */
  readonly actionKey = computed(() => {
    if (this.locked()) return I18N.assistant_access.locked;
    return this.mode() === 'on' ? I18N.assistant_access.stop : I18N.assistant_access.allow;
  });

  async toggle(): Promise<void> {
    const mode = this.mode();
    if (!mode || this.disabled()) return;
    const on = mode !== 'on';
    if (!await this.access.setEnabled(on)) {
      this.snackBar.open(this.i18n.t(I18N.assistant_access.failed), '', { duration: 5000 });
      return;
    }
    if (on && this.pageTools()) this.serverTools.setOptIn(true);
    this.snackBar.open(this.i18n.t(on ? I18N.assistant_access.turned_on : I18N.assistant_access.turned_off), '', { duration: 3000 });
  }

  /** Whoever signs in next in this browser starts without the library tools. */
  forgetBrowser(): void {
    this.serverTools.setOptIn(false);
  }
}
