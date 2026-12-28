import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { AuthService } from '../services/auth.service';
import { I18nService } from '../services/i18n.service';
import { I18N } from '../i18n/keys';
import { McpAccess } from '../api/types';
import { AgentWebMcpService, WebMcpState } from './agent-web-mcp.service';
import { AssistantAccessService } from './assistant-access.service';
import { AssistantSwitchService } from './assistant-switch.service';
import { ServerToolRegistry } from './server-tool-registry.service';

describe('AssistantSwitchService', () => {
  const state = signal<McpAccess | null>(null);
  const busy = signal(false);
  const features = signal<Record<string, boolean>>({});
  const web = signal<WebMcpState>('active');
  const optedIn = signal(false);
  const setEnabled = vi.fn();
  const setOptIn = vi.fn((on: boolean) => optedIn.set(on));
  const open = vi.fn();
  let service: AssistantSwitchService;

  const access = (over: Partial<McpAccess> = {}): void =>
    state.set({ enabled: true, assistants: 0, can_turn_off: true, can_turn_on: true, ...over });

  beforeEach(() => {
    access();
    busy.set(false);
    features.set({ mcp: true, mcp_inpage: true });
    web.set('active');
    optedIn.set(false);
    setOptIn.mockClear();
    open.mockClear();
    setEnabled.mockReset().mockImplementation(async (enabled: boolean) => {
      state.update(current => current && { ...current, enabled });
      return true;
    });
    TestBed.configureTestingModule({
      providers: [
        { provide: AssistantAccessService, useValue: { state, busy, setEnabled } },
        { provide: AuthService, useValue: { features } },
        { provide: AgentWebMcpService, useValue: { state: web } },
        { provide: ServerToolRegistry, useValue: { optedIn, setOptIn } },
        { provide: MatSnackBar, useValue: { open } },
        { provide: I18nService, useValue: { t: (key: string) => key } },
      ],
    });
    service = TestBed.inject(AssistantSwitchService);
  });

  it('is hidden while the state is unknown, and where this session may not switch it', () => {
    state.set(null);
    expect(service.mode()).toBeNull();
    access({ can_turn_off: false, can_turn_on: false });
    expect(service.mode()).toBeNull();
  });

  it('offers the library tools in this browser with one press from idle, and stops everything with the next', async () => {
    expect(service.mode()).toBe('idle');
    expect(service.tooltipKey()).toBe(I18N.assistant_access.allow);
    expect(service.needsConnect()).toBe(false);
    await service.toggle();
    expect(setEnabled).toHaveBeenLastCalledWith(true);
    expect(setOptIn).toHaveBeenCalledWith(true);
    expect(service.mode()).toBe('on');
    expect(service.tooltipKey()).toBe(I18N.assistant_access.on);
    expect(service.actionKey()).toBe(I18N.assistant_access.stop);
    await service.toggle();
    expect(setEnabled).toHaveBeenLastCalledWith(false);
    expect(service.mode()).toBe('off');
    expect(service.tooltipKey()).toBe(I18N.assistant_access.off);
    expect(open.mock.calls.map(call => call[0])).toEqual([I18N.assistant_access.turned_on, I18N.assistant_access.turned_off]);
  });

  it('stops assistants set up with a token without widening what this page offers', async () => {
    access({ assistants: 2 });
    expect(service.mode()).toBe('on');
    await service.toggle();
    expect(setEnabled).toHaveBeenCalledWith(false);
    expect(setOptIn).not.toHaveBeenCalled();
  });

  it.each([
    ['the server has the page tools off', () => features.set({ mcp: true })],
    ['the address is not secure', () => web.set('insecure_context')],
  ])('leaves the page alone when %s, and asks for a connection from idle', async (_name, arrange) => {
    arrange();
    optedIn.set(true);
    expect(service.mode()).toBe('idle');
    expect(service.needsConnect()).toBe(true);
    access({ enabled: false });
    expect(service.needsConnect()).toBe(false);
    await service.toggle();
    expect(setEnabled).toHaveBeenCalledWith(true);
    expect(setOptIn).not.toHaveBeenCalled();
  });

  it('cannot be turned on by a session below an assistant it would let back in', async () => {
    access({ enabled: false, assistants: 1, can_turn_on: false });
    expect(service.disabled()).toBe(true);
    expect(service.tooltipKey()).toBe(I18N.assistant_access.locked);
    expect(service.actionKey()).toBe(I18N.assistant_access.locked);
    await service.toggle();
    expect(setEnabled).not.toHaveBeenCalled();
  });

  it('says so and offers nothing when the change failed', async () => {
    setEnabled.mockReset().mockResolvedValue(false);
    await service.toggle();
    expect(setOptIn).not.toHaveBeenCalled();
    expect(open.mock.calls[0][0]).toBe(I18N.assistant_access.failed);
  });

  it('ignores a press during a change', async () => {
    busy.set(true);
    await service.toggle();
    expect(setEnabled).not.toHaveBeenCalled();
  });
});
