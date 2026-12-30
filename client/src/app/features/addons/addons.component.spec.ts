import type { Mock } from 'vitest';
import { WritableSignal, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { HttpErrorResponse } from '@angular/common/http';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Observable, Subject, of, throwError } from 'rxjs';
import { AddonItem, McpTokenItem, RefusedAddon } from '../../core/api/types';
import { AddonsService, AddonsState } from '../../core/services/addons.service';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { PageHelpService } from '../../core/services/page-help.service';
import { ConfirmDialogComponent } from '../../shared/components/confirm-dialog/confirm-dialog.component';
import { EditionDialogComponent } from '../../shared/components/edition-dialog/edition-dialog.component';
import { AddonsComponent } from './addons.component';

const SECRET = 'fct_newSECRET';
const READER: AddonItem = { id: 'stars', name: 'Stars', version: '2.1', permissions: ['photos.read'], page: null, ignored_keys: [] };
const WRITER: AddonItem = {
  id: 'merge', name: 'Merge', version: '1.0', permissions: ['photos.read', 'made_from.write'], page: 'http://127.0.0.1:5072/', ignored_keys: [],
};
const token = (over: Partial<McpTokenItem>): McpTokenItem => ({
  id: 1, name: 'Merge', level: 'edition', token_prefix: 'fct_ab12', created_at: '2026-09-03T10:00:00', last_used_at: null, revoked: 0, user_id: 'u',
  addon_id: 'merge', addon_permissions: ['photos.read', 'made_from.write'], ...over,
});

describe('AddonsComponent', () => {
  let fixture: ComponentFixture<AddonsComponent>;
  let addons: { state: WritableSignal<AddonsState>; addons: WritableSignal<AddonItem[]>; refusedFolders: WritableSignal<RefusedAddon[]>; refresh: Mock };
  let edition: WritableSignal<boolean>;
  let canUnlock: WritableSignal<boolean>;
  let readOnlyInstall: WritableSignal<boolean>;
  let session: WritableSignal<string | null>;
  let listMcpTokens: Mock<() => Observable<{ tokens: McpTokenItem[] }>>;
  let createMcpToken: Mock;
  let revokeMcpToken: Mock;
  let closed: Subject<boolean | undefined>;
  let open: Mock;
  let snack: Mock;

  const root = (): HTMLElement => fixture.nativeElement as HTMLElement;
  const query = <T extends HTMLElement>(selector: string): T | null => root().querySelector<T>(selector);
  const card = (id: string): HTMLElement => query(`[data-addon="${id}"]`)!;
  const inCard = (id: string, testId: string): HTMLButtonElement | null => card(id).querySelector(`[data-testid="${testId}"]`);
  const flush = async (): Promise<void> => {
    await fixture.whenStable();
    fixture.detectChanges();
    await fixture.whenStable();
  };
  const create = async (): Promise<void> => {
    fixture = TestBed.createComponent(AddonsComponent);
    document.body.append(fixture.nativeElement);
    fixture.detectChanges();
    await flush();
  };

  beforeEach(() => {
    addons = {
      state: signal<AddonsState>('ready'), addons: signal([READER, WRITER]), refusedFolders: signal<RefusedAddon[]>([]),
      refresh: vi.fn(() => Promise.resolve()),
    };
    edition = signal(true);
    canUnlock = signal(false);
    readOnlyInstall = signal(false);
    session = signal<string | null>('a');
    closed = new Subject();
    open = vi.fn(() => ({ afterClosed: () => closed }));
    snack = vi.fn();
    listMcpTokens = vi.fn(() => of({ tokens: [token({})] }));
    createMcpToken = vi.fn((body: { name: string; level: McpTokenItem['level']; addon_id: string }) =>
      of({ ...token({ id: 9, token_prefix: 'fct_new', name: body.name, level: body.level, addon_id: body.addon_id }), token: SECRET }));
    revokeMcpToken = vi.fn(() => of({ id: 1, ok: true }));
    TestBed.configureTestingModule({
      providers: [
        { provide: AddonsService, useValue: addons },
        { provide: ApiService, useValue: { listMcpTokens, createMcpToken, revokeMcpToken } },
        { provide: AuthService, useValue: { isEdition: edition, canUnlockEdition: canUnlock, isReadOnlyInstall: readOnlyInstall, session } },
        { provide: I18nService, useValue: { locale: signal('en'), t: (key: string, vars?: Record<string, string>) => (vars ? `${key} ${Object.values(vars).join(' ')}` : key), translations: signal({}) } },
        { provide: MatDialog, useValue: { open } },
        { provide: MatSnackBar, useValue: { open: snack } },
      ],
    });
  });

  afterEach(() => fixture.nativeElement.remove());

  it('reads the list again on opening, and shows what each add-on may do', async () => {
    await create();
    expect(addons.refresh).toHaveBeenCalledTimes(1);
    expect(card('stars').textContent).toContain('Stars');
    expect(card('stars').textContent).toContain('addons.version 2.1');
    expect([...card('merge').querySelectorAll('li')].map(item => item.textContent)).toEqual(['addons.permission.photos_read', 'addons.permission.made_from_write']);
    expect(TestBed.inject(PageHelpService).descriptionKey()).toBe('addons.help');
    fixture.destroy();
    expect(TestBed.inject(PageHelpService).descriptionKey()).toBeNull();
  });

  it('opens the page of an add-on that has one, in the language of Facet', async () => {
    await create();
    expect(card('merge').querySelector('a')?.getAttribute('href')).toBe('http://127.0.0.1:5072/?lang=en');
    expect(card('merge').querySelector('a')?.getAttribute('rel')).toBe('noopener noreferrer');
    expect(card('stars').querySelector('a')).toBeNull();
  });

  it('lists the active tokens under their add-on', async () => {
    listMcpTokens.mockReturnValue(of({ tokens: [token({}), token({ id: 2, revoked: 1 }), token({ id: 3, addon_id: null, name: 'Laptop' })] }));
    await create();
    expect(root().querySelectorAll('[data-testid="token-row"]')).toHaveLength(1);
    expect(inCard('merge', 'token-row')?.textContent).toContain('fct_ab12…');
    expect(inCard('merge', 'no-token')).toBeNull();
    expect(inCard('stars', 'no-token')).not.toBeNull();
    expect(inCard('merge', 'outdated')).toBeNull();
    expect(root().textContent).not.toContain('Laptop');
  });

  it('says when a token lacks a permission the add-on now asks for', async () => {
    listMcpTokens.mockReturnValue(of({ tokens: [token({ addon_permissions: ['photos.read'] })] }));
    await create();
    expect(inCard('merge', 'outdated')).not.toBeNull();
  });

  it.each([['merge', 'edition'], ['stars', 'readonly']])('makes a token for %s at level %s, shown once', async (id, level) => {
    await create();
    inCard(id, 'create-token')!.click();
    await flush();
    expect(createMcpToken).toHaveBeenCalledWith({ name: id === 'merge' ? 'Merge' : 'Stars', level, addon_id: id });
    expect(inCard(id, 'new-token')?.textContent).toContain(SECRET);
    expect(inCard(id, 'capped')).toBeNull();
    expect(document.activeElement).toBe(query('[data-new-token-heading]'));
    expect(listMcpTokens).toHaveBeenCalledTimes(2);
    [...inCard(id, 'new-token')!.querySelectorAll('button')].at(-1)!.click();
    await flush();
    expect(root().textContent).not.toContain(SECRET);
    expect(document.activeElement).toBe(card(id).querySelector('h2'));
  });

  it('says when the server gave a token that may only read', async () => {
    createMcpToken.mockReturnValue(of({ ...token({ id: 9, level: 'readonly' }), token: SECRET }));
    await create();
    inCard('merge', 'create-token')!.click();
    await flush();
    expect(inCard('merge', 'capped')).not.toBeNull();
  });

  it('forgets the new token with the session', async () => {
    await create();
    inCard('merge', 'create-token')!.click();
    await flush();
    session.set('b');
    await flush();
    expect(root().textContent).not.toContain(SECRET);
  });

  it('does not show a token made for the session before', async () => {
    const answer = new Subject<unknown>();
    createMcpToken.mockReturnValue(answer);
    await create();
    inCard('merge', 'create-token')!.click();
    session.set('b');
    await flush();
    answer.next({ ...token({ id: 9 }), token: SECRET });
    answer.complete();
    await flush();
    expect(root().textContent).not.toContain(SECRET);
  });

  it.each([[412, 'mint_limit'], [500, 'mint_failed']])('explains a refused token (%i) at its add-on', async (status, key) => {
    createMcpToken.mockReturnValue(throwError(() => new HttpErrorResponse({ status })));
    await create();
    inCard('merge', 'create-token')!.click();
    await flush();
    expect(card('merge').querySelector('[role="alert"]')?.textContent).toBe(`dialog.connect_assistant.${key}`);
    expect(card('stars').querySelector('[role="alert"]')).toBeNull();
    expect(inCard('merge', 'create-token')!.disabled).toBe(false);
  });

  it('revokes a token only after a yes, and drops the text shown for it', async () => {
    await create();
    inCard('merge', 'create-token')!.click();
    listMcpTokens.mockReturnValue(of({ tokens: [token({ id: 9 })] }));
    await flush();
    inCard('merge', 'revoke')!.click();
    expect(open).toHaveBeenCalledWith(ConfirmDialogComponent, { data: expect.objectContaining({ message: 'addons.revoke_message Merge' }) });
    closed.next(undefined);
    closed.complete();
    await flush();
    expect(revokeMcpToken).not.toHaveBeenCalled();

    closed = new Subject();
    inCard('merge', 'revoke')!.click();
    listMcpTokens.mockReturnValue(of({ tokens: [] }));
    closed.next(true);
    closed.complete();
    await flush();
    expect(revokeMcpToken).toHaveBeenCalledTimes(1);
    expect(root().textContent).not.toContain(SECRET);
    expect(inCard('merge', 'no-token')).not.toBeNull();
    expect(document.activeElement).toBe(card('merge').querySelector('h2'));
  });

  it('does not bring a revoked token back from a list that was read before', async () => {
    await create();
    const early = new Subject<{ tokens: McpTokenItem[] }>();
    listMcpTokens.mockReturnValueOnce(early);
    const loaded = fixture.componentInstance['loadTokens']();
    listMcpTokens.mockReturnValue(of({ tokens: [] }));
    inCard('merge', 'revoke')!.click();
    closed.next(true);
    closed.complete();
    await flush();
    early.next({ tokens: [token({})] });
    early.complete();
    await loaded;
    await flush();
    expect(inCard('merge', 'token-row')).toBeNull();
    expect(inCard('merge', 'no-token')).not.toBeNull();
  });

  it('keeps a token whose revocation failed, and says so', async () => {
    revokeMcpToken.mockReturnValue(throwError(() => new HttpErrorResponse({ status: 500 })));
    await create();
    inCard('merge', 'revoke')!.click();
    closed.next(true);
    closed.complete();
    await flush();
    expect(inCard('merge', 'token-row')).not.toBeNull();
    expect(card('merge').querySelector('[role="alert"]')?.textContent).toBe('dialog.connect_assistant.revoke_failed');
  });

  it('keeps the tokens of a removed add-on in reach', async () => {
    listMcpTokens.mockReturnValue(of({ tokens: [token({ addon_id: 'old', name: 'Old one' })] }));
    await create();
    const gone = query('[data-testid="gone"]')!;
    expect(gone.textContent).toContain('Old one');
    revokeMcpToken.mockReturnValueOnce(throwError(() => new HttpErrorResponse({ status: 500 })));
    gone.querySelector<HTMLButtonElement>('[data-testid="revoke"]')!.click();
    closed.next(true);
    closed.complete();
    await flush();
    expect(gone.querySelector('[role="alert"]')).not.toBeNull();
    closed = new Subject();
    gone.querySelector<HTMLButtonElement>('[data-testid="revoke"]')!.click();
    listMcpTokens.mockReturnValue(of({ tokens: [] }));
    closed.next(true);
    closed.complete();
    await flush();
    expect(query('[data-testid="gone"]')).toBeNull();
    expect(document.activeElement).toBe(query('#addons-heading'));
  });

  it('says that tokens of removed add-ons may be hidden until editing is unlocked', async () => {
    addons.addons.set([]);
    await create();
    expect(query('[data-testid="gone-locked"]')).toBeNull();
    edition.set(false);
    canUnlock.set(true);
    await flush();
    expect(query('[data-testid="gone-locked"]')?.textContent).toBe('addons.gone_locked');
    query('[data-testid="unlock"]')!.click();
    expect(open.mock.calls[0][0]).toBe(EditionDialogComponent);
  });

  it('asks to unlock before a token that writes, and never says there is none', async () => {
    edition.set(false);
    canUnlock.set(true);
    listMcpTokens.mockReturnValue(of({ tokens: [] }));
    await create();
    expect(inCard('merge', 'needs-editing')?.textContent).toBe('addons.locked');
    expect(inCard('merge', 'no-token')).toBeNull();
    expect(inCard('merge', 'create-token')).toBeNull();
    expect(inCard('stars', 'create-token')).not.toBeNull();
    inCard('merge', 'unlock')!.click();
    expect(open.mock.calls[0][0]).toBe(EditionDialogComponent);
  });

  it.each([[true, 'edition.read_only_hint'], [false, 'addons.needs_editor']])('says why nothing can be unlocked (no password set: %s)', async (readOnly, key) => {
    edition.set(false);
    readOnlyInstall.set(readOnly);
    await create();
    expect(inCard('merge', 'needs-editing')?.textContent).toBe(key);
    expect(query('[data-testid="unlock"]')).toBeNull();
  });

  it('offers a retry when the tokens cannot be read, and no "no token" meanwhile', async () => {
    listMcpTokens.mockReturnValueOnce(throwError(() => new HttpErrorResponse({ status: 500 })));
    await create();
    expect(query('[data-testid="no-token"]')).toBeNull();
    query('[data-testid="tokens-failed"] button')!.click();
    await flush();
    expect(query('[data-testid="tokens-failed"]')).toBeNull();
    expect(inCard('merge', 'token-row')).not.toBeNull();
  });

  it('says why the list cannot be shown', async () => {
    addons.state.set('refused');
    canUnlock.set(true);
    await create();
    expect(query('[data-testid="addons-refused"]')?.textContent).toBe('addons.refused_unlock');
    expect(query('[data-testid="unlock"]')).not.toBeNull();
    expect(listMcpTokens).not.toHaveBeenCalled();
    canUnlock.set(false);
    await flush();
    expect(query('[data-testid="addons-refused"]')?.textContent).toBe('addons.refused_local');
    addons.state.set('off');
    await flush();
    expect(query('[data-testid="addons-off"]')).not.toBeNull();
    addons.state.set('failed');
    await flush();
    query('[data-testid="addons-retry"]')!.click();
    expect(addons.refresh).toHaveBeenCalledTimes(2);
    addons.state.set('ready');
    addons.addons.set([]);
    addons.refusedFolders.set([{ folder: 'broken', reason: 'no addon.json' }]);
    await flush();
    expect(query('[data-testid="addons-empty"]')).not.toBeNull();
    expect(query('[data-testid="refused-folders"]')?.textContent).toContain('no addon.json');
  });
});
