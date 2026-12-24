import { provideHttpClient, withXhr } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { provideRouter } from '@angular/router';
import { Subject } from 'rxjs';
import type { components } from '../../core/api/schema';
import { AuthService, AuthStatus } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { GalleryStore } from '../gallery/gallery.store';
import { thumbnailUrl } from '../../shared/pipes/thumbnail-url.pipe';
import { OrganizationHistoryDialogComponent } from './organization-history-dialog.component';

type Entry = components['schemas']['OrganizationEntry'];
const messages = {
  preview_action: 'Restore…', limits_title: 'What history can restore', limits: 'Up to 50 recent entries.', reload: 'Reload history', restore_preview: 'Restore {count} photo', restore_preview_plural: 'Restore {count} photos', superseded: 'Superseded by a later change',
  photo_changes: 'Changes per photo', open_photo: 'Open {name} in a new tab', various: 'several values', unchanged: 'No change', decision: 'Decision',
  title: 'Organization history', hint: 'History belongs to this account.', gps: 'Location', date: 'Capture date',
  review: 'Review', logical_review: 'Grouped photo review', revert: 'Restore', reverted: 'Restored', empty: 'No available history entries.',
  success: 'Photos restored: {count}', error: 'Could not load or restore history.',
  conflict: 'Photos changed since this action. Nothing was restored.',
  unavailable: 'This entry is no longer available. Nothing was restored.',
  too_large: 'This change is too large to restore.', too_old: 'The keyboard leaves this change alone.', unavailable_photos: 'Photos no longer available: {count}', stays_reviewed: 'Culling groups stay marked as reviewed',
  photo_count: 'Photos: {count}', part: 'Part {part} of {parts}: {count} photos.',
  manual_gps: 'Manual location', capture_date: 'Capture date',
  manual_date: 'Manual date', stars: 'Stars', favorite: 'Favorite', rejected: 'Rejected', kept: 'Kept',
  yes: 'Yes', no: 'No', unknown: 'Unknown', field: 'Field',
  entry_action: '{action} · {kind} · {date} · #{id}',
};
const translations = { organization_history: messages, capture_date: { before: 'Before', after: 'After' },
  dialog: { close: 'Close' }, ui: { labels: { loading: 'Loading...' }, buttons: { cancel: 'Cancel' } }, culling: { lightbox: { undecided: 'Undecided' } } };
const entry = (overrides: Partial<Entry> = {}): Entry => ({
  id: 901, kind: 'gps', created_at: '2026-10-24T10:11:00', part: 1, parts: 1, reverted: false, superseded: false, origin: 'action', photos: 1, unavailable: 0, stays_reviewed: false,
  restorable: !overrides.reverted && !overrides.superseded,
  changes: [{ path: '/history/a.jpg', before: [null, 2, 0], after: [3, 4, 1], revision: 5 }], ...overrides,
});

describe('Organization history rendered controls and HTTP', () => {
  let fixture: ComponentFixture<OrganizationHistoryDialogComponent>;
  let http: HttpTestingController;
  let root: HTMLElement;
  let dialog: { close: ReturnType<typeof vi.fn>; beforeClosed: () => Subject<void> };
  let store: { refreshPaths: ReturnType<typeof vi.fn> };

  async function settle() { fixture.detectChanges(); await fixture.whenStable(); fixture.detectChanges(); }
  async function create(entries: Entry[] = [entry()], loadError = false, data: { tooOld: boolean } | null = null) {
    http?.verify();
    TestBed.resetTestingModule();
    const closed = new Subject<void>();
    dialog = { close: vi.fn(), beforeClosed: () => closed };
    store = { refreshPaths: vi.fn() };
    TestBed.configureTestingModule({ imports: [OrganizationHistoryDialogComponent], providers: [
      provideHttpClient(withXhr()), provideHttpClientTesting(), provideRouter([]),
      { provide: MatDialogRef, useValue: dialog }, { provide: GalleryStore, useValue: store }, { provide: MAT_DIALOG_DATA, useValue: data },
    ] });
    http = TestBed.inject(HttpTestingController);
    const status: AuthStatus = { authenticated: true, multi_user: true, edition_enabled: true,
      edition_authenticated: true, edition_password_required: true, login_password_required: true,
      user_id: 'alice', user_role: 'user', display_name: 'Alice', features: {}, download_profiles: [] };
    TestBed.inject(AuthService).status.set(status);
    const i18n = TestBed.inject(I18nService);
    i18n.locale.set('en');
    const loaded = i18n.load();
    http.expectOne('/api/i18n/en').flush(translations);
    await loaded;
    fixture = TestBed.createComponent(OrganizationHistoryDialogComponent);
    root = fixture.nativeElement;
    fixture.detectChanges();
    expect([...root.querySelectorAll('[role="status"]')].at(-1)?.textContent).toContain('Loading...');
    const request = http.expectOne('/api/organization_history');
    expect(request.request.method).toBe('GET');
    if (loadError) request.flush({}, { status: 503, statusText: 'Unavailable' });
    else request.flush({ entries });
    await settle();
  }
  function sections(): HTMLElement[] { return [...root.querySelectorAll<HTMLElement>('mat-dialog-content > section')]; }
  function revert(index = 0): HTMLButtonElement { return sections()[index].querySelector('button[aria-label]')!; }
  function changeLines(element: Element): string[] {
    return [...element.querySelectorAll('[data-history-change]')].map(change => change.textContent!.replace(/\s+/g, ' ').trim());
  }
  async function applyRestore() {
    revert().click(); await settle();
    (root.querySelector('[data-history-apply]') as HTMLButtonElement).click();
    await settle();
  }
  function assertNoRestore() {
    expect(store.refreshPaths).not.toHaveBeenCalled();
    expect(fixture.componentInstance.wasRestored()).toBe(false);
    expect(fixture.componentInstance.restored()).toBeNull();
  }
  afterEach(() => { try { http?.verify(); } finally { TestBed.resetTestingModule(); } });

  it('renders grouped review values and requires an explicit restore confirmation', async () => {
    await create([entry({ kind: 'logical_review', changes: [{ path: '/history/a.CR2', before: [5, 0, 0, 1], after: [3, 0, 1, 0], revision: 4 }] })]);
    expect(root.textContent).toContain('Grouped photo review');
    const details = sections()[0].querySelector('details')!;
    details.open = true; details.dispatchEvent(new Event('toggle')); await settle();
    expect(root.textContent).toContain('Stars');
    expect(root.querySelector('[data-history-photo-changes] [title="/history/a.CR2"]')?.textContent?.trim()).toBe('a.CR2');
    revert().click(); await settle();
    http.expectNone('/api/organization_history/901/revert');
    expect(root.querySelector('[data-history-preview]')).not.toBeNull();
  });

  it('previews and cancels a restore without writing, then explicitly applies the captured entry', async () => {
    await create();
    revert().click(); await settle();
    expect(root.querySelector('[data-history-preview]')?.textContent).toContain('Restore 1 photo');
    expect(revert().compareDocumentPosition(root.querySelector('[data-history-preview]')!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    http.expectNone(request => request.method === 'POST');
    const cancel = [...root.querySelectorAll('[data-history-preview] button')].find(button => button.textContent?.trim() === 'Cancel') as HTMLButtonElement;
    cancel.click(); await settle();
    expect(root.querySelector('[data-history-preview]')).toBeNull();
    http.expectNone(request => request.method === 'POST');
    await applyRestore();
    http.expectOne('/api/organization_history/901/revert').flush({}, { status: 409, statusText: 'Conflict' });
    await settle();
    expect(sections()[0].querySelector('[role=alert]')?.textContent).toContain(messages.conflict);
    assertNoRestore();
  });

  it('gives same-kind and same-minute entries distinct accessible action names', async () => {
    await create([entry(), entry({ id: 902 })]);
    const names = sections().map(section => section.querySelector('button')!.getAttribute('aria-label'));
    expect(names[0]).toBe('Restore… · Location · 24 Oct 2026 10:11 · #901');
    expect(names[1]).toBe('Restore… · Location · 24 Oct 2026 10:11 · #902');
    expect(new Set(names).size).toBe(2);
    expect(sections().map(section => section.querySelector('h3')?.textContent?.trim()))
      .toEqual(['Location · 24 Oct 2026 10:11', 'Location · 24 Oct 2026 10:11']);
    http.expectNone(request => request.method === 'POST');
  });

  for (const [kind, before, after, lines] of [
    ['gps', [null, 2, 0], [3, 4, 1], ['Location: Unknown → 3, 4', 'Manual location: No → Yes']],
    ['date', ['2024:01:01 00:00:00', 0], ['2024:01:01 00:01:00', 1], ['Capture date: 1 Jan 2024 00:00 → 1 Jan 2024 00:01', 'Manual date: No → Yes']],
    ['review', [4, 0, 0, 1], [0, 0, 1, 0], ['Stars: 4 → Unknown', 'Decision: Kept → Rejected']],
  ] as const) {
    it(`lists only the changed ${kind} fields of each photo after expansion`, async () => {
      await create([entry({ kind, changes: [{ path: '/history/a.jpg', before: [...before], after: [...after], revision: 5 }] })]);
      expect(root.querySelector('[data-history-photo-changes]')).toBeNull();
      const details = sections()[0].querySelector('details')!;
      expect(details.querySelector('summary')?.textContent?.trim()).toBe('Changes per photo');
      details.open = true;
      details.dispatchEvent(new Event('toggle'));
      await settle();
      const rows = [...root.querySelectorAll<HTMLElement>('[data-history-photo-changes]')];
      expect(rows).toHaveLength(1);
      expect(rows[0].querySelector('[title]')?.getAttribute('title')).toBe('/history/a.jpg');
      expect(changeLines(rows[0])).toEqual(lines);
      expect(rows[0].textContent).not.toContain('Favorite');
      details.open = false;
      details.dispatchEvent(new Event('toggle'));
      await settle();
      expect(root.querySelector('[data-history-photo-changes]')).toBeNull();
      http.expectNone(request => request.method === 'POST');
    });
  }

  it('says what changed before any expansion', async () => {
    await create([
      entry({ id: 920, kind: 'review', changes: [{ path: '/h/a.jpg', before: [0, 1, 0, 0], after: [0, 0, 0, 0], revision: 5 }] }),
      entry({ id: 921, kind: 'date', changes: [
        { path: '/h/b.jpg', before: ['2024:01:01 10:00:00', 1], after: ['2024:01:01 11:00:00', 1], revision: 5 },
        { path: '/h/c.jpg', before: ['2024:01:02 10:00:00', 1], after: ['2024:01:02 11:00:00', 1], revision: 5 },
      ] }),
    ]);
    expect(sections().map(section => changeLines(section.querySelector('[data-history-summary]')!)))
      .toEqual([['Favorite: Yes → No'], ['Capture date: several values']]);
    expect(root.querySelector('[data-history-photo-changes]')).toBeNull();
  });

  it('shows up to six thumbnails that open their photo in a new tab, named by file', async () => {
    const changes = Array.from({ length: 8 }, (_, index) => ({ path: `/h/p${index}.jpg`, before: [0, 1, 0, 0], after: [0, 0, 0, 0], revision: 5 }));
    await create([entry({ id: 930, kind: 'review', changes }), entry({ id: 931, kind: 'review', changes: changes.slice(0, 1) })]);
    const links = [...sections()[0].querySelectorAll<HTMLAnchorElement>('[data-history-photo]')];
    expect(links).toHaveLength(6);
    expect(links[0].getAttribute('href')).toBe('/photo?path=%2Fh%2Fp0.jpg');
    expect(links[0].target).toBe('_blank');
    expect(links[0].rel).toBe('noopener');
    expect(links[0].getAttribute('aria-label')).toBe('Open p0.jpg in a new tab');
    expect(links[0].title).toBe('/h/p0.jpg');
    expect(links[0].querySelector('img')?.getAttribute('src')).toBe(thumbnailUrl('/h/p0.jpg', 96));
    expect(sections()[0].querySelector('[data-history-photos]')?.textContent?.replace(/\s+/g, ' ')).toContain('+2 · Photos: 8');
    const single = sections()[1].querySelector('[data-history-photos]')!;
    expect(single.querySelectorAll('[data-history-photo]')).toHaveLength(1);
    expect(single.textContent?.trim()).toBe('p0.jpg');
  });

  it('renders a list failure without writing and loads again when reopened', async () => {
    await create([], true);
    expect(root.querySelector('[role="alert"]')?.textContent).toContain(messages.error);
    assertNoRestore();
    expect(sections()).toHaveLength(0);
    expect(root.textContent).not.toContain(messages.empty);
    (root.querySelector('[data-history-reload]') as HTMLButtonElement).click();
    http.expectOne('/api/organization_history').flush({ entries: [entry()] });
    await settle();
    expect(sections()).toHaveLength(1);
    expect(root.querySelector('[role=alert]')).toBeNull();
    const close = [...root.querySelectorAll('button')].find(button => button.textContent?.trim() === 'Close')!;
    close.click();
    expect(dialog.close).toHaveBeenCalled();
    await create([entry()]);
    expect(root.querySelector('[role="alert"]')).toBeNull();
    expect(sections()).toHaveLength(1);
    assertNoRestore();
  });

  it('disables only already-reverted entries and never posts their clicks', async () => {
    await create([entry({ reverted: true }), entry({ id: 902 })]);
    expect(revert().disabled).toBe(true);
    expect(revert().textContent).toContain('Restored');
    expect(revert(1).disabled).toBe(false);
    revert().click();
    http.expectNone(request => request.method === 'POST');
    assertNoRestore();
  });

  it('disables a superseded entry and says why, without posting', async () => {
    await create([entry({ superseded: true }), entry({ id: 902 })]);
    expect(revert().disabled).toBe(true);
    expect(sections()[0].textContent).toContain('Superseded by a later change');
    expect(sections()[1].textContent).not.toContain('Superseded by a later change');
    expect(revert(1).disabled).toBe(false);
    revert().click();
    http.expectNone(request => request.method === 'POST');
  });

  it('links the superseded note to the disabled Restore button, with a unique id per entry', async () => {
    await create([entry({ superseded: true }), entry({ id: 902, superseded: true }), entry({ id: 903 })]);
    const notes = [...root.querySelectorAll<HTMLElement>('[data-history-superseded]')].map(note => note.parentElement!);
    expect(notes).toHaveLength(2);
    expect(new Set(notes.map(note => note.id)).size).toBe(2);
    expect(revert(0).getAttribute('aria-describedby')).toBe(notes[0].id);
    expect(revert(1).getAttribute('aria-describedby')).toBe(notes[1].id);
    expect(revert(2).hasAttribute('aria-describedby')).toBe(false);
  });

  it('counts the photos that are gone, and restores the entry while one is left', async () => {
    await create([entry({ photos: 3, unavailable: 2 }), entry({ id: 902, photos: 2, unavailable: 2, changes: [], restorable: false })]);
    const gone = sections().map(section => section.querySelector('[data-history-unavailable]')!);
    expect(gone.map(note => note.textContent)).toEqual(['Photos no longer available: 2', 'Photos no longer available: 2']);
    expect(root.querySelector('[data-history-superseded]')).toBeNull();
    expect(revert(0).disabled).toBe(false);
    // Nothing is left to show or to restore, and the disabled button says why.
    expect(revert(1).disabled).toBe(true);
    expect(revert(1).getAttribute('aria-describedby')).toBe(gone[1].parentElement!.id);
    expect(sections()[1].querySelector('[data-history-photos], details')).toBeNull();
  });

  it('says before a restore that a culling group stays reviewed, and which note belongs to which button', async () => {
    await create([
      entry({ kind: 'review', stays_reviewed: true }), entry({ id: 902 }), entry({ id: 903, unavailable: 1 }),
      entry({ id: 904, stays_reviewed: true, superseded: true }), entry({ id: 905, stays_reviewed: true, reverted: true }),
    ]);
    const notes = sections().map(section => section.querySelector('[data-history-stays-reviewed]')?.textContent);
    expect(notes).toEqual([messages.stays_reviewed, undefined, undefined, undefined, undefined]);
    const described = [0, 1, 2, 3, 4].map(index => root.querySelector(`[id="${revert(index).getAttribute('aria-describedby')}"]`)?.textContent?.trim());
    expect(described).toEqual([messages.stays_reviewed, undefined, 'Photos no longer available: 1', messages.superseded, undefined]);
  });

  it.each([
    [{ unavailable: 0, stays_reviewed: false }, 'Photos restored: 2'],
    [{ unavailable: 1, stays_reviewed: false }, 'Photos restored: 2 · Photos no longer available: 1'],
    [{ unavailable: 1, stays_reviewed: true }, 'Photos restored: 2 · Photos no longer available: 1 · Culling groups stay marked as reviewed'],
  ])('says after a restore what it left as it was: %o', async (left, message) => {
    await create();
    await applyRestore();
    http.expectOne('/api/organization_history/901/revert').flush({ changed: 2, paths: ['/a.jpg', '/b.jpg'], ...left });
    await settle();
    http.expectOne('/api/organization_history').flush({ entries: [] });
    await settle();
    expect(root.querySelector('[data-history-restored]')?.textContent?.trim()).toBe(message);
  });

  it.each([[{ tooOld: true }, true], [{ tooOld: false }, false], [null, false]])('says why the keyboard opened it with %o', async (data, says) => {
    await create([entry()], false, data);
    expect(root.querySelector('[data-history-too-old]')?.textContent?.trim()).toBe(says ? messages.too_old : undefined);
  });

  it('tells a change too large to restore from a conflict', async () => {
    await create();
    await applyRestore();
    http.expectOne('/api/organization_history/901/revert').flush({ detail: 'too_large' }, { status: 409, statusText: 'Conflict' });
    await settle();
    expect(root.querySelector('[role="alert"]')?.textContent).toContain(messages.too_large);
  });

  it('picks the singular or plural restore preview by the number of photos', async () => {
    const two = [{ path: '/a.jpg', before: [null, 2, 0], after: [3, 4, 1], revision: 5 }, { path: '/b.jpg', before: [null, 2, 0], after: [3, 4, 1], revision: 5 }];
    await create([entry({ id: 902, changes: two }), entry()]);
    revert(0).click(); await settle();
    expect(root.querySelector('[data-history-preview]')?.textContent).toContain('Restore 2 photos');
    revert(1).click(); await settle();
    expect(root.querySelector('[data-history-preview]')?.textContent).toContain('Restore 1 photo');
    expect(root.querySelector('[data-history-preview]')?.textContent).not.toContain('Restore 1 photos');
  });

  it('lists per photo only what changed, the decision included only when it changed', async () => {
    const same = { path: '/same.jpg', before: [0, 0, 0, 0], after: [4, 1, 0, 0], revision: 5 };
    const flipped = { path: '/flip.jpg', before: [0, 0, 0, 0], after: [0, 0, 1, 0], revision: 5 };
    await create([entry({ id: 910, kind: 'review', changes: [same, flipped] })]);
    const details = sections()[0].querySelector('details')!;
    details.open = true; details.dispatchEvent(new Event('toggle')); await settle();
    const rows = [...root.querySelectorAll<HTMLElement>('[data-history-photo-changes]')];
    expect(rows.map(changeLines)).toEqual([['Stars: Unknown → 4', 'Favorite: No → Yes'], ['Decision: Undecided → Rejected']]);
  });

  for (const [status, message] of [[404, messages.unavailable], [409, messages.conflict], [500, messages.error]] as const) {
    it(`renders the ${status} refusal without announcing a restore or refreshing the gallery`, async () => {
      await create();
      await applyRestore();
      expect(revert().disabled).toBe(true);
      const request = http.expectOne('/api/organization_history/901/revert');
      expect(request.request.method).toBe('POST');
      expect(request.request.body).toEqual({});
      request.flush({}, { status, statusText: 'Refused' });
      await settle();
      expect(root.querySelector('[role="alert"]')?.textContent).toContain(message);
      expect(revert().disabled).toBe(false);
      assertNoRestore();
      http.expectNone('/api/organization_history');
    });
  }

  it('retries a failed restore, refreshes once, and reloads the inverse and reverted entries', async () => {
    await create();
    await applyRestore();
    http.expectOne('/api/organization_history/901/revert').flush({}, { status: 500, statusText: 'Refused' });
    await settle();
    assertNoRestore();
    await applyRestore();
    http.expectOne('/api/organization_history/901/revert').flush({ changed: 1, unavailable: 0, stays_reviewed: false, paths: ['/history/a.jpg'] });
    await settle();
    expect(store.refreshPaths.mock.calls).toEqual([[null]]);
    expect(sections()).toHaveLength(0);
    expect(root.textContent).toContain('Loading...');
    http.expectOne('/api/organization_history').flush({ entries: [entry({ id: 903 }), entry({ reverted: true })] });
    await settle();
    expect(root.querySelector('[role="alert"]')).toBeNull();
    expect(root.querySelector('[role="status"]')?.textContent).toContain('Photos restored: 1');
    expect(fixture.componentInstance.wasRestored()).toBe(true);
    expect(revert().disabled).toBe(false);
    expect(revert(1).disabled).toBe(true);
    expect(revert(1).textContent).toContain('Restored');
    expect(dialog.close).not.toHaveBeenCalled();
  });
});
