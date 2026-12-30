import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { AddonItem } from '../api/types';
import { errorInterceptor } from '../interceptors/error.interceptor';
import { AddonsService } from './addons.service';
import { AuthService, AuthStatus } from './auth.service';
import { I18nService } from './i18n.service';

const URL = '/api/addons';
const addon = (id: string, page: string | null = null): AddonItem => ({ id, name: id, version: '1.0', permissions: ['photos.read'], page, ignored_keys: [] });

describe('AddonsService', () => {
  const status = signal<Pick<AuthStatus, 'authenticated' | 'features'> | null>(null);
  const session = signal<string | null>(null);
  const revalidate = vi.fn();
  const open = vi.fn();
  let http: HttpTestingController;
  let service: AddonsService;

  const settle = async (): Promise<void> => {
    await new Promise(resolve => setTimeout(resolve, 0));
    TestBed.tick();
  };
  const signIn = (name: string, features: Record<string, boolean> = { addons: true }): void => {
    status.set({ authenticated: true, features });
    session.set(name);
    TestBed.tick();
  };
  const answer = (addons: AddonItem[]): void => http.expectOne(URL).flush({ addons, refused: [{ folder: 'broken', reason: 'no addon.json' }] });

  beforeEach(() => {
    status.set(null);
    session.set(null);
    revalidate.mockReset();
    open.mockReset();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([errorInterceptor])),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { status, session, revalidate, isEdition: signal(false) } },
        { provide: MatSnackBar, useValue: { open } },
        { provide: I18nService, useValue: { t: (key: string) => key } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(AddonsService);
    TestBed.tick();
  });

  afterEach(() => {
    // The interceptor reports a 500 to the server's log.
    http.match('/api/client-errors');
    http.verify();
  });

  it('is loading, not off, while the session is not known', () => {
    expect(service.state()).toBe('loading');
  });

  it('asks nothing with add-ons switched off', async () => {
    signIn('a', { addons: false });
    await service.refresh();
    http.expectNone(URL);
    expect(service.state()).toBe('off');
  });

  it('lists the add-ons, and offers only those with a page to a photo', async () => {
    signIn('a');
    expect(service.state()).toBe('loading');
    answer([addon('stars'), addon('merge', 'http://127.0.0.1:5072/')]);
    await settle();
    expect(service.state()).toBe('ready');
    expect(service.addons().map(item => item.id)).toEqual(['stars', 'merge']);
    expect(service.pages().map(item => item.id)).toEqual(['merge']);
    expect(service.refusedFolders()).toEqual([{ folder: 'broken', reason: 'no addon.json' }]);
  });

  it('shares one request between callers, and reads again when asked later', async () => {
    signIn('a');
    void service.refresh();
    void service.refresh();
    answer([]);
    await settle();
    void service.refresh();
    expect(service.state()).toBe('ready');
    answer([addon('stars')]);
    await settle();
    expect(service.addons()).toHaveLength(1);
  });

  it('reads again for another session and drops the answer to the one before', async () => {
    signIn('a');
    const stale = http.expectOne(URL);
    signIn('b');
    answer([addon('merge', 'http://127.0.0.1:5072/')]);
    stale.flush({ addons: [], refused: [] });
    await settle();
    expect(service.pages()).toHaveLength(1);
  });

  it('keeps the list while a password is checked, and only as long as the session', async () => {
    signIn('a');
    answer([addon('merge', 'http://127.0.0.1:5072/')]);
    await settle();
    status.set(null);
    TestBed.tick();
    expect(service.state()).toBe('ready');
    expect(service.pages()).toHaveLength(1);
    signIn('a');
    http.expectNone(URL);
    status.set(null);
    session.set(null);
    TestBed.tick();
    expect(service.state()).toBe('loading');
    expect(service.addons()).toEqual([]);
  });

  it('keeps nothing after a sign-out', async () => {
    signIn('a');
    answer([addon('merge', 'http://127.0.0.1:5072/')]);
    await settle();
    status.set({ authenticated: false, features: {} });
    session.set(null);
    TestBed.tick();
    expect(service.state()).toBe('off');
    expect(service.addons()).toEqual([]);
    expect(service.refusedFolders()).toEqual([]);
    expect(service.pages()).toEqual([]);
  });

  it.each([[403, 'refused'], [404, 'off'], [500, 'failed']] as const)('says for itself what a %i means', async (code, state) => {
    // The answer is a new status of the same session: it must not have the list read again.
    revalidate.mockImplementation(() => {
      status.update(known => known && { ...known });
      return Promise.resolve(status());
    });
    signIn('a');
    http.expectOne(URL).flush({}, { status: code, statusText: 'no' });
    await settle();
    expect(service.state()).toBe(state);
    expect(open).not.toHaveBeenCalled();
    expect(revalidate).toHaveBeenCalledTimes(code === 403 ? 1 : 0);
    http.expectNone(URL);
  });

  it('can try again after a failure', async () => {
    signIn('a');
    http.expectOne(URL).flush({}, { status: 500, statusText: 'no' });
    await settle();
    void service.refresh();
    expect(service.state()).toBe('loading');
    answer([]);
    await settle();
    expect(service.state()).toBe('ready');
  });
});
