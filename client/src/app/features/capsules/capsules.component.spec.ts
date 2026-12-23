import type { Mock } from 'vitest';
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { firstValueFrom, Observable, of, Subject, throwError } from 'rxjs';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { HeaderSlotService } from '../../core/services/header-slot.service';
import { CapsulesComponent } from './capsules.component';
import { CapsuleFiltersService } from './capsule-filters.service';
import { I18N } from '../../core/i18n/keys';
import enBundle from '../../../../../i18n/translations/en.json';
import deBundle from '../../../../../i18n/translations/de.json';
import esBundle from '../../../../../i18n/translations/es.json';
import frBundle from '../../../../../i18n/translations/fr.json';
import itBundle from '../../../../../i18n/translations/it.json';
import ptBundle from '../../../../../i18n/translations/pt.json';
import zhBundle from '../../../../../i18n/translations/zh.json';

describe('CapsulesComponent', () => {
  let component: CapsulesComponent;
  let mockApi: { get: Mock; post: Mock };
  let mockAuth: { isEdition: Mock; isAuthenticated: Mock };
  let mockI18n: { t: Mock };
  let mockSnackBar: { open: Mock };
  let mockDialog: { open: Mock };

  const mockCapsulesResponse = {
    capsules: [
      {
        type: 'golden', id: 'c1', title: 'Golden', title_key: 'capsules.golden',
        title_params: {}, subtitle: '', cover_photo_path: '/a.jpg', photo_count: 10, icon: 'star',
      },
    ],
    total: 3,
    page: 1,
    per_page: 24,
    has_more: true,
  };

  beforeEach(() => {
    mockApi = { get: vi.fn(() => of(mockCapsulesResponse)), post: vi.fn(() => of({ album_id: 1, name: 'Golden' })) };
    mockAuth = { isEdition: vi.fn(() => true), isAuthenticated: vi.fn(() => true) };
    mockI18n = { t: vi.fn((key: string) => key) };
    mockSnackBar = { open: vi.fn() };
    mockDialog = { open: vi.fn() };

    TestBed.configureTestingModule({
      providers: [
        CapsulesComponent,
        { provide: ApiService, useValue: mockApi },
        { provide: AuthService, useValue: mockAuth },
        { provide: I18nService, useValue: mockI18n },
        { provide: MatSnackBar, useValue: mockSnackBar },
        { provide: MatDialog, useValue: mockDialog },
      ],
    });
    component = TestBed.inject(CapsulesComponent);
  });

  const internals = () => component as any;

  it('creates', () => {
    expect(component).toBeTruthy();
  });

  it('loads capsules from the API and sets pagination state', async () => {
    await internals().loadCapsules();
    expect(mockApi.get).toHaveBeenCalledWith(
      '/capsules',
      expect.objectContaining({ page: 1, per_page: 24 }),
    );
    expect(internals().capsules().length).toBe(1);
    expect(internals().total()).toBe(3);
    expect(internals().hasMore()).toBe(true);
  });

  it('rechecks the scroll sentinel after a page, which may come back empty', async () => {
    const recheck = vi.fn();
    internals().scrollSentinel = () => ({ recheck });
    mockApi.get.mockReturnValueOnce(of({ ...mockCapsulesResponse, capsules: [] }));
    await internals().loadCapsules();
    await vi.waitFor(() => expect(recheck).toHaveBeenCalled());
  });

  it('loadMore advances the page and reloads when more are available', () => {
    internals().hasMore.set(true);
    internals().loading.set(false);
    internals().currentPage = 1;

    internals().loadMore();

    expect(internals().currentPage).toBe(2);
    expect(mockApi.get).toHaveBeenCalled();
  });

  describe('load failures', () => {
    const lastPage = () => (mockApi.get.mock.calls.at(-1)![1] as { page: number }).page;
    const settle = () => vi.waitFor(() => expect(internals().loading()).toBe(false));

    it('re-requests the same page after a failed load-more, not the next one', async () => {
      // Let the regenerate effect's initial run happen before capsules exist.
      TestBed.tick();
      await internals().loadCapsules();
      TestBed.tick();
      mockApi.get.mockReturnValueOnce(throwError(() => new Error('boom')));
      internals().loadMore();
      await settle();
      expect(lastPage()).toBe(2);

      internals().loadMore();
      await settle();
      expect(lastPage()).toBe(2);
    });

    it('flags a failed page-1 load as an error', async () => {
      mockApi.get.mockReturnValueOnce(throwError(() => new Error('boom')));
      await internals().loadCapsules();
      expect(internals().loadError()).toBe(true);
      expect(internals().capsules()).toEqual([]);
      // Page-1 failures use the loadError banner — a toast would double the
      // notification.
      expect(mockSnackBar.open).not.toHaveBeenCalled();
    });

    it('clears stale pagination when a page-1 reload fails', async () => {
      await internals().loadCapsules();
      expect(internals().hasMore()).toBe(true);
      mockApi.get.mockReturnValueOnce(throwError(() => new Error('boom')));
      internals().currentPage = 1;
      await internals().loadCapsules(true);
      // A hasMore left over from the earlier load would keep the scroll
      // sentinel alive and append page 2 onto the now-empty grid.
      expect(internals().hasMore()).toBe(false);
      expect(internals().total()).toBe(0);
      expect(internals().loadError()).toBe(true);
    });

    it('keeps the grid and sets no error when a later page fails', async () => {
      await internals().loadCapsules();
      mockApi.get.mockReturnValueOnce(throwError(() => new Error('boom')));
      internals().loadMore();
      await settle();
      expect(internals().capsules().length).toBe(1);
      expect(internals().loadError()).toBe(false);
    });

    it('toasts the failure when a later page fails', async () => {
      await internals().loadCapsules();
      mockApi.get.mockReturnValueOnce(throwError(() => new Error('boom')));
      internals().loadMore();
      await settle();
      // The grid holds earlier pages, so the loadError banner does not apply —
      // the failure must still be visible, as a toast.
      expect(mockSnackBar.open).toHaveBeenCalledWith(
        I18N.capsules.load_error, '', { duration: 3000 });
    });
  });

  describe('grid and playback refresh', () => {
    const mount = async (from: string) => {
      TestBed.resetTestingModule();
      TestBed.configureTestingModule({
        providers: [
          { provide: ApiService, useValue: mockApi },
          { provide: AuthService, useValue: mockAuth },
          { provide: I18nService, useValue: { ...mockI18n, translations: signal({}), locale: signal('en') } },
          { provide: MatSnackBar, useValue: mockSnackBar },
          { provide: MatDialog, useValue: mockDialog },
        ],
      });
      TestBed.inject(CapsuleFiltersService).dateFrom.set(from);
      const fixture = TestBed.createComponent(CapsulesComponent);
      component = fixture.componentInstance;
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();
      return fixture;
    };

    const regenerate = async (fixture: Awaited<ReturnType<typeof mount>>) => {
      TestBed.inject(CapsuleFiltersService).regenerate.update(value => value + 1);
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();
    };

    it('regenerates an empty grid', async () => {
      mockApi.get.mockReturnValueOnce(of({ ...mockCapsulesResponse, capsules: [], total: 0, has_more: false }));
      const fixture = await mount('');
      expect(fixture.nativeElement.textContent).toContain(I18N.capsules.empty);

      await regenerate(fixture);

      expect(mockApi.get).toHaveBeenLastCalledWith('/capsules', expect.objectContaining({ refresh: true }));
      expect(internals().capsules().length).toBe(1);
    });

    it('sends no second request while the first load is in flight', async () => {
      mockApi.get.mockReturnValueOnce(new Subject());
      const fixture = await mount('');

      await regenerate(fixture);

      expect(mockApi.get).toHaveBeenCalledTimes(1);
    });

    it('keeps the empty message back while more pages may come, and regenerates when they fail', async () => {
      vi.stubGlobal('IntersectionObserver', class { observe = vi.fn(); unobserve = vi.fn(); disconnect = vi.fn(); });
      onTestFinished(() => { vi.unstubAllGlobals(); });
      mockApi.get.mockReturnValueOnce(of({ ...mockCapsulesResponse, capsules: [] }));
      const fixture = await mount('');
      expect(fixture.nativeElement.textContent).not.toContain(I18N.capsules.empty);

      mockApi.get.mockReturnValueOnce(throwError(() => new Error('boom')));
      internals().loadMore();
      await fixture.whenStable();
      mockApi.get.mockClear();
      await regenerate(fixture);

      expect(mockApi.get).toHaveBeenCalledWith('/capsules', expect.objectContaining({ page: 1, refresh: true }));
    });

    it.each(['', '2026-01-01'])('loads an initial date range once: %s', async from => {
      await mount(from);
      expect(mockApi.get).toHaveBeenCalledTimes(1);
    });

    it('ignores a partial typed year and requests once for a full one', async () => {
      const fixture = await mount('');
      mockApi.get.mockClear();
      TestBed.inject(CapsuleFiltersService).dateFrom.set('0202-01-01');
      fixture.detectChanges();
      await fixture.whenStable();
      expect(mockApi.get).not.toHaveBeenCalled();
      TestBed.inject(CapsuleFiltersService).dateFrom.set('2025-01-01');
      fixture.detectChanges();
      await fixture.whenStable();
      expect(mockApi.get).toHaveBeenCalledTimes(1);
    });

    it('regenerating a capsule with the same ID fetches its new photos and resets resume', async () => {
      const fixture = await mount('');
      const capsule = mockCapsulesResponse.capsules[0];
      mockApi.get.mockReturnValueOnce(of({ photos: [{ path: '/old.jpg' }] }));
      await internals().playCapsule(capsule);
      internals().onSlideIndexChanged(4);
      internals().closeSlideshow();

      TestBed.inject(CapsuleFiltersService).regenerate.update(value => value + 1);
      fixture.detectChanges();
      await fixture.whenStable();

      expect(mockApi.get).toHaveBeenLastCalledWith('/capsules', expect.objectContaining({
        page: 1, refresh: true,
      }));
      mockApi.get.mockReturnValueOnce(of({ photos: [{ path: '/new.jpg' }] }));
      await internals().playCapsule(capsule);
      expect(mockApi.get).toHaveBeenLastCalledWith('/capsules/c1/photos', expect.anything());
      expect(internals().slideshowPhotos()[0].path).toBe('/new.jpg');
      expect(internals().slideshowStartIndex()).toBe(0);
    });

    it.each(['success', 'failure'])('old photo %s cannot affect regenerated capsules', async outcome => {
      const fixture = await mount('');
      const capsule = mockCapsulesResponse.capsules[0];
      const pending = new Subject<{ photos: { path: string }[] }>();
      mockApi.get.mockReturnValueOnce(pending);
      const playing = internals().playCapsule(capsule);
      TestBed.inject(CapsuleFiltersService).regenerate.update(value => value + 1);
      fixture.detectChanges();
      await fixture.whenStable();

      if (outcome === 'success') pending.next({ photos: [{ path: '/old.jpg' }] });
      else pending.error(new Error('stale read failed'));
      await playing;
      expect(internals().slideshowActive()).toBe(false);
      expect(internals().slideshowPhotos()).toEqual([]);
      expect(internals().capsuleShuffledPhotos.size).toBe(0);
      expect(mockSnackBar.open).not.toHaveBeenCalled();
    });

    it.each(['Enter', ' '])('save album key %j does not start capsule playback', async key => {
      const fixture = await mount('');
      const root: HTMLElement = fixture.nativeElement;
      const save = root.querySelector<HTMLButtonElement>('div[role="button"] button')!;
      expect(save).not.toBeNull();
      save.focus();
      const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true });
      save.dispatchEvent(event);
      expect(event.defaultPrevented).toBe(false);

      // jsdom does not synthesize the native button click from a keyboard event.
      save.click();
      await fixture.whenStable();
      expect(mockDialog.open).toHaveBeenCalledOnce();
      expect(mockApi.post).not.toHaveBeenCalled();
      expect(mockApi.get).toHaveBeenCalledTimes(1);
      expect(internals().slideshowActive()).toBe(false);
    });

    it.each(['Enter', ' '])('capsule card key %j still starts playback', async key => {
      const fixture = await mount('');
      const root: HTMLElement = fixture.nativeElement;
      const card = root.querySelector<HTMLElement>('div[role="button"]')!;
      expect(card).not.toBeNull();
      mockApi.get.mockReturnValueOnce(of({ photos: [{ path: '/new.jpg' }] }));
      card.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
      await fixture.whenStable();
      expect(mockApi.get).toHaveBeenLastCalledWith('/capsules/c1/photos', expect.anything());
      expect(internals().slideshowPhotos()[0].path).toBe('/new.jpg');
      expect(mockApi.post).not.toHaveBeenCalled();
    });

    it('clearing the last date reloads page one and clears shuffle/resume caches', async () => {
      const fixture = await mount('2026-01-01');
      internals().currentPage = 3;
      internals().capsuleShuffledPhotos.set('c1', [{ path: '/old.jpg' }]);
      internals().capsuleResumeIndex.set('c1', 4);
      mockApi.get.mockClear();
      TestBed.inject(CapsuleFiltersService).dateFrom.set('');
      fixture.detectChanges();
      await fixture.whenStable();
      expect(mockApi.get).toHaveBeenCalledWith('/capsules', expect.objectContaining({
        page: 1, date_from: '', date_to: '',
      }));
      expect(internals().capsuleShuffledPhotos.size).toBe(0);
      expect(internals().capsuleResumeIndex.size).toBe(0);
    });

    it.each([1, 2])('a cleared range supersedes an in-flight page %s', async page => {
      const fixture = await mount('2026-01-01');
      const pending = new Subject<typeof mockCapsulesResponse>();
      mockApi.get.mockReturnValueOnce(pending);
      if (page === 2) internals().loadMore();
      else {
        TestBed.inject(CapsuleFiltersService).dateFrom.set('2026-02-01');
        fixture.detectChanges();
      }
      mockApi.get.mockReturnValue(of({ ...mockCapsulesResponse,
        capsules: [{ ...mockCapsulesResponse.capsules[0], id: 'all-dates' }],
        has_more: false, total: 1,
      }));
      TestBed.inject(CapsuleFiltersService).dateFrom.set('');
      fixture.detectChanges();
      await fixture.whenStable();
      pending.next({ ...mockCapsulesResponse,
        capsules: [{ ...mockCapsulesResponse.capsules[0], id: 'old-range' }],
      });
      await Promise.resolve();
      expect(internals().capsules().map((c: { id: string }) => c.id)).toEqual(['all-dates']);
      expect(internals().currentPage).toBe(1);
      expect(internals().total()).toBe(1);
      expect(internals().hasMore()).toBe(false);
    });

    it.each([1, 2])('an old page-%s failure cannot roll back the new range or show a stale error', async page => {
      const fixture = await mount('2026-01-01');
      const pending = new Subject<typeof mockCapsulesResponse>();
      mockApi.get.mockReturnValueOnce(pending);
      if (page === 2) internals().loadMore();
      else {
        TestBed.inject(CapsuleFiltersService).dateFrom.set('2026-02-01');
        fixture.detectChanges();
      }
      TestBed.inject(CapsuleFiltersService).dateFrom.set('');
      fixture.detectChanges();
      await fixture.whenStable();
      pending.error(new Error('old page failed'));
      await Promise.resolve();
      expect(internals().currentPage).toBe(1);
      expect(internals().loadError()).toBe(false);
      expect(mockSnackBar.open).not.toHaveBeenCalled();
    });

    it('an old append cannot clear the replacement request loading state', async () => {
      const fixture = await mount('2026-01-01');
      const oldPage = new Subject<typeof mockCapsulesResponse>();
      const newRange = new Subject<typeof mockCapsulesResponse>();
      mockApi.get.mockReturnValueOnce(oldPage).mockReturnValueOnce(newRange);
      internals().loadMore();
      TestBed.inject(CapsuleFiltersService).dateFrom.set('');
      fixture.detectChanges();
      oldPage.next(mockCapsulesResponse);
      await Promise.resolve();
      expect(internals().loading()).toBe(true);
      expect(internals().capsules()).toHaveLength(1);
      newRange.next(mockCapsulesResponse);
      await Promise.resolve();
      expect(internals().loading()).toBe(false);
    });

    it.each(['success', 'failure'])('old photo %s cannot affect a cleared date range', async outcome => {
      const fixture = await mount('2026-01-01');
      const pending = new Subject<{ photos: { path: string }[] }>();
      mockApi.get.mockReturnValueOnce(pending);
      const playing = internals().loadAndStartCapsule(mockCapsulesResponse.capsules[0]);
      internals().closeSlideshow();
      TestBed.inject(CapsuleFiltersService).dateFrom.set('');
      fixture.detectChanges();
      await fixture.whenStable();
      if (outcome === 'success') pending.next({ photos: [{ path: '/old.jpg' }] });
      else pending.error(new Error('old photo read failed'));
      await playing;
      expect(internals().capsuleShuffledPhotos.size).toBe(0);
      expect(internals().slideshowPhotos()).toEqual([]);
      expect(mockSnackBar.open).not.toHaveBeenCalled();
      mockApi.get.mockReturnValueOnce(of({ photos: [{ path: '/new.jpg' }] }));
      await internals().loadAndStartCapsule(mockCapsulesResponse.capsules[0]);
      expect(internals().slideshowPhotos()[0].path).toBe('/new.jpg');
    });
  });

  describe('page-actions template', () => {
    it('adds no margin of its own: the shell wrapper and the bar already inset the first control to 16px', async () => {
      TestBed.resetTestingModule();
      TestBed.configureTestingModule({
        providers: [
          { provide: ApiService, useValue: mockApi },
          { provide: AuthService, useValue: mockAuth },
          { provide: I18nService, useValue: { t: (key: string) => key, translations: () => ({}) } },
          { provide: MatSnackBar, useValue: mockSnackBar },
        ],
      });
      const fixture = TestBed.createComponent(CapsulesComponent);
      fixture.detectChanges();
      await fixture.whenStable();
      const template = TestBed.inject(HeaderSlotService).template()!;
      const view = template.createEmbeddedView({});
      view.detectChanges();
      const fields = view.rootNodes.flatMap((n: Node) => n instanceof Element ? Array.from(n.querySelectorAll('mat-form-field')).concat(n.matches('mat-form-field') ? [n] : []) : []);
      expect(fields.length).toBeGreaterThan(0);
      expect(fields.every(f => !f.classList.contains('ml-2'))).toBe(true);
      view.destroy();
    });
  });

  describe('save as album', () => {
    const click = new Event('click');
    const data = () => mockDialog.open.mock.calls[0][1].data as {
      name: string; create: (name: string, description: string) => Observable<unknown>;
    };

    beforeEach(() => {
      mockI18n.t.mockImplementation((key: string, vars?: Record<string, string>) =>
        key === 'capsules.cross_title' ? `${vars!['a']} — ${vars!['b']}` : key);
    });

    it('asks for a name, filled with the title on screen', async () => {
      const capsule = {
        ...mockCapsulesResponse.capsules[0], title: 'Golden_Hour — 2022-04',
        title_key: 'capsules.cross_title', title_params: { a: 'Heure dorée', b: 'avril 2022' },
      };

      await internals().saveAsAlbumFromCard(click, capsule);

      expect(data().name).toBe('Heure dorée — avril 2022');
      expect(mockApi.post).not.toHaveBeenCalled();
      expect(mockSnackBar.open).not.toHaveBeenCalled();
    });

    it('cuts a title that is longer than an album name may be', async () => {
      const capsule = {
        ...mockCapsulesResponse.capsules[0],
        title_key: 'capsules.cross_title', title_params: { a: 'x'.repeat(300), b: 'y' },
      };

      await internals().saveAsAlbumFromCard(click, capsule);

      expect(data().name).toBe('x'.repeat(200));
    });

    it('posts the confirmed name with the date range of the click', async () => {
      TestBed.inject(CapsuleFiltersService).dateFrom.set('2022-04-01');

      await internals().saveAsAlbumFromCard(click, mockCapsulesResponse.capsules[0]);
      TestBed.inject(CapsuleFiltersService).dateFrom.set('');
      const album = await firstValueFrom(data().create('Lake', 'Spring'));

      expect(mockApi.post).toHaveBeenCalledWith(
        '/capsules/c1/save-album?date_from=2022-04-01', { name: 'Lake', description: 'Spring' });
      expect(album).toEqual({ id: 1, name: 'Golden' });
    });

    it('says the album was saved once it exists, though the dialog is already gone', async () => {
      const pending = new Subject<{ album_id: number; name: string }>();
      mockApi.post.mockReturnValue(pending);
      internals().saveAsAlbumFromCard(click, mockCapsulesResponse.capsules[0]);
      const saving = firstValueFrom(data().create('Lake', ''));
      // Nothing is asked of the dialog from here on: Cancel cannot take the message away.
      expect(mockSnackBar.open).not.toHaveBeenCalled();

      pending.next({ album_id: 1, name: 'Lake' });
      pending.complete();
      await saving;

      expect(mockSnackBar.open).toHaveBeenCalledOnce();
      expect(mockSnackBar.open.mock.calls[0][0]).toBe(I18N.capsules.saved_as_album);
    });

    it('says nothing when the album could not be saved', async () => {
      mockApi.post.mockReturnValue(throwError(() => new Error('offline')));
      internals().saveAsAlbumFromCard(click, mockCapsulesResponse.capsules[0]);

      await expect(firstValueFrom(data().create('Lake', ''))).rejects.toThrow('offline');

      expect(mockSnackBar.open).not.toHaveBeenCalled();
    });
  });

  describe('weekday and time-of-day titles', () => {
    const bundles: Record<string, unknown> = {
      en: enBundle, de: deBundle, es: esBundle, fr: frBundle, it: itBundle, pt: ptBundle, zh: zhBundle,
    };
    const locale = signal('en');
    const translate = (key: string, vars: Record<string, string> = {}): string => {
      const found = key.split('.').reduce<unknown>(
        (node, part) => (node as Record<string, unknown> | undefined)?.[part], bundles[locale()]);
      return Object.entries(vars).reduce(
        (text, [name, value]) => text.replaceAll(`{${name}}`, value), String(found ?? key));
    };
    const capsule = (type: 'day_of_week' | 'time_of_day', params: Record<string, string>) => ({
      ...mockCapsulesResponse.capsules[0], type, id: type,
      title_key: `capsules.${type}_title`, title_params: params,
    });
    const titles = async (...capsules: object[]) => {
      mockApi.get.mockReturnValue(of({ ...mockCapsulesResponse, capsules }));
      await internals().loadCapsules();
      return shown();
    };
    const shown = () => internals().capsules().map(
      (c: { title_key: string; title_params: Record<string, string> }) => translate(c.title_key, c.title_params));

    beforeEach(() => {
      locale.set('en');
      mockI18n.t.mockImplementation(translate);
      (mockI18n as { locale?: unknown }).locale = locale;
    });

    it.each([
      ['en', 'Best shots: Tuesday', 'Best shots: Golden Morning'],
      ['fr', 'Meilleures photos\u00a0: mardi', 'Meilleures photos\u00a0: heure dorée du matin'],
      ['de', 'Die besten Aufnahmen: Dienstag', 'Die besten Aufnahmen: Goldene Stunde am Morgen'],
      ['es', 'Mejores fotos: martes', 'Mejores fotos: hora dorada de la mañana'],
      ['it', 'Le foto migliori: martedì', 'Le foto migliori: ora d’oro del mattino'],
      ['pt', 'Melhores fotos: terça-feira', 'Melhores fotos: hora dourada da manhã'],
      ['zh', '精选照片：星期二', '精选照片：清晨黄金时刻'],
    ])('are written in %s', async (lang, day, time) => {
      locale.set(lang);
      expect(await titles(
        capsule('day_of_week', { day: 'Tuesday' }),
        capsule('time_of_day', { time: 'Golden Morning' }),
      )).toEqual([day, time]);
    });

    it('names every time of day and weekday the API sends', async () => {
      locale.set('fr');
      const times = ['Golden Morning', 'Morning Light', 'Midday', 'Afternoon', 'Golden Evening', 'Night'];
      const days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
      const result: string[] = await titles(
        ...times.map(time => capsule('time_of_day', { time })),
        ...days.map(day => capsule('day_of_week', { day })),
      );
      expect(result.map(title => title.split(': ')[1])).toEqual([
        'heure dorée du matin', 'lumière du matin', 'midi', 'après-midi', 'heure dorée du soir', 'nuit',
        'dimanche', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi',
      ]);
    });

    it('keeps the text the API sent for a value it does not know', async () => {
      locale.set('de');
      expect(await titles(
        capsule('day_of_week', { day: 'Caturday' }),
        capsule('time_of_day', { time: 'Blue Hour' }),
      )).toEqual(['Die besten Aufnahmen: Caturday', 'Die besten Aufnahmen: Blue Hour']);
    });

    it('renders the card text and its screen-reader text in the interface language', async () => {
      locale.set('fr');
      TestBed.resetTestingModule();
      TestBed.configureTestingModule({
        providers: [
          { provide: ApiService, useValue: mockApi },
          { provide: AuthService, useValue: mockAuth },
          { provide: I18nService, useValue: { t: translate, locale, translations: () => ({}) } },
          { provide: MatSnackBar, useValue: mockSnackBar },
        ],
      });
      const journey = {
        ...mockCapsulesResponse.capsules[0], type: 'journey', id: 'journey', title_key: 'capsules.journey_title',
        title_params: { date: 'March 2024', date_start: 'garbage', date_end: '2024-03-06' },
      };
      mockApi.get.mockReturnValue(of({
        ...mockCapsulesResponse, has_more: false,
        capsules: [journey, capsule('day_of_week', { day: 'Tuesday' })],
      }));
      const fixture = TestBed.createComponent(CapsulesComponent);
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();

      const expected = [
        translate('capsules.journey_title', { date: 'March 2024' }),
        'Meilleures photos\u00a0: mardi',
      ];
      const cards = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('[role="button"][tabindex="0"]'));
      expect(cards.map(card => card.getAttribute('aria-label'))).toEqual(expected);
      expect(cards.map(card => card.querySelector('img')?.getAttribute('alt'))).toEqual(expected);
      expect(cards.map(card => card.querySelector('span.truncate')?.textContent?.trim())).toEqual(expected);
      fixture.destroy();
    });

    it('follows a language switch without reloading', async () => {
      await titles(capsule('day_of_week', { day: 'Tuesday' }), capsule('time_of_day', { time: 'Night' }));
      locale.set('es');
      expect(shown()).toEqual(['Mejores fotos: martes', 'Mejores fotos: noche']);
      expect(mockApi.get).toHaveBeenCalledTimes(1);
    });
  });
});
