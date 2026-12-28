import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { AuthService, AuthStatus } from '../services/auth.service';
import { McpAccess } from '../api/types';
import { AssistantAccessService } from './assistant-access.service';

const URL = '/api/mcp/access';
const access = (over: Partial<McpAccess> = {}): McpAccess => ({ enabled: true, assistants: 0, can_turn_off: true, can_turn_on: true, ...over });

describe('AssistantAccessService', () => {
  const status = signal<Pick<AuthStatus, 'authenticated' | 'features'> | null>(null);
  const session = signal<string | null>(null);
  let http: HttpTestingController;
  let service: AssistantAccessService;

  const settle = async (): Promise<void> => {
    await new Promise(resolve => setTimeout(resolve, 0));
    TestBed.tick();
  };
  const signIn = (name: string, features: Record<string, boolean> = { mcp: true }): void => {
    status.set({ authenticated: true, features });
    session.set(name);
    TestBed.tick();
  };

  beforeEach(() => {
    status.set(null);
    session.set(null);
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting(), { provide: AuthService, useValue: { status, session } }],
    });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(AssistantAccessService);
    TestBed.tick();
  });

  afterEach(() => http.verify());

  it('asks nothing before a sign-in, nor with the feature off', async () => {
    http.expectNone(URL);
    signIn('a', { mcp: false });
    window.dispatchEvent(new Event('focus'));
    http.expectNone(URL);
    expect(service.state()).toBeNull();
  });

  it('reads the switch at sign-in and again for another session', async () => {
    signIn('a');
    http.expectOne(URL).flush(access({ enabled: false }));
    await settle();
    expect(service.state()?.enabled).toBe(false);
    signIn('b');
    expect(service.state()).toBeNull();
    http.expectOne(URL).flush(access());
    await settle();
    expect(service.state()?.enabled).toBe(true);
  });

  it('drops the answer to the session before', async () => {
    signIn('a');
    const stale = http.expectOne(URL);
    signIn('b');
    http.expectOne(URL).flush(access({ enabled: false }));
    stale.flush(access());
    await settle();
    expect(service.state()?.enabled).toBe(false);
  });

  it.each([['a server error', 500], ['no connection', 0]])('has no state after %s, and keeps a known state after a later one', async (_name, code) => {
    const fail = (): void => {
      const request = http.expectOne(URL);
      if (code) request.flush('no', { status: code, statusText: 'x' });
      else request.error(new ProgressEvent('error'));
    };
    signIn('a');
    fail();
    await settle();
    expect(service.state()).toBeNull();
    window.dispatchEvent(new Event('focus'));
    http.expectOne(URL).flush(access({ enabled: false }));
    await settle();
    window.dispatchEvent(new Event('focus'));
    fail();
    await settle();
    expect(service.state()?.enabled).toBe(false);
  });

  it('switches, ignoring a focus meanwhile', async () => {
    signIn('a');
    http.expectOne(URL).flush(access());
    await settle();
    const done = service.setEnabled(false);
    expect(service.busy()).toBe(true);
    window.dispatchEvent(new Event('focus'));
    const put = http.expectOne(URL);
    expect(put.request.method).toBe('PUT');
    expect(put.request.body).toEqual({ enabled: false });
    put.flush(access({ enabled: false }));
    expect(await done).toBe(true);
    expect(service.state()?.enabled).toBe(false);
    expect(service.busy()).toBe(false);
  });

  it('asks again when the session was confirmed anew during a change, as that read may hold the old state', async () => {
    signIn('a');
    http.expectOne(URL).flush(access());
    await settle();
    const done = service.setEnabled(false);
    const put = http.expectOne(URL);
    status.set(null);
    TestBed.tick();
    signIn('a');
    http.expectOne(URL).flush(access());
    await settle();
    expect(service.state()?.enabled).toBe(true);
    put.flush(access({ enabled: false }));
    expect(await done).toBe(false);
    http.expectOne(URL).flush(access({ enabled: false }));
    await settle();
    expect(service.state()?.enabled).toBe(false);
  });

  it('asks again after a change that failed', async () => {
    signIn('a');
    http.expectOne(URL).flush(access());
    await settle();
    const done = service.setEnabled(false);
    http.expectOne(URL).flush('no', { status: 500, statusText: 'x' });
    expect(await done).toBe(false);
    expect(service.state()?.enabled).toBe(true);
    const read = http.expectOne(URL);
    expect(read.request.method).toBe('GET');
    read.flush(access({ enabled: false }));
    await settle();
    expect(service.state()?.enabled).toBe(false);
  });
});
