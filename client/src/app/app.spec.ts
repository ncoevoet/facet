import { TestBed } from '@angular/core/testing';
import type { Mock } from 'vitest';
import { DefaultUrlSerializer, Router, TitleStrategy, provideRouter } from '@angular/router';
import { Component, Provider, TemplateRef, signal, viewChild } from '@angular/core';
import { NEVER, Subject, firstValueFrom, of, throwError } from 'rxjs';
import { App } from './app';
import { I18nTitleStrategy } from './core/i18n-title.strategy';
import { HeaderSlotService } from './core/services/header-slot.service';
import { GalleryStore, GalleryFilters, DEFAULT_FILTERS, ViewerConfig } from './features/gallery/gallery.store';
import { AuthService, AuthStatus } from './core/services/auth.service';
import { ApiService } from './core/services/api.service';
import { HistoryUndoService } from './core/services/history-undo.service';
import { I18nService } from './core/services/i18n.service';
import { ThemeService } from './core/services/theme.service';
import { CompareFiltersService } from './features/comparison/compare-filters.service';
import { StatsFiltersService } from './features/stats/stats-filters.service';
import { PersonsFiltersService } from './features/persons/persons-filters.service';
import { AlbumsFiltersService } from './features/albums/albums-filters.service';
import { MatDialog, MatDialogRef } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { I18N } from './core/i18n/keys';
import { AssistantSwitchMode, AssistantSwitchService } from './core/agent/assistant-switch.service';
import { ScanService } from './core/services/scan.service';
import { By } from '@angular/platform-browser';
import { MatTooltip } from '@angular/material/tooltip';

import { KeyboardMappingService, KEYMAP_STORAGE_KEY } from './core/services/keyboard-mapping.service';
import { PHOTO_READOUT_KEY, PhotoReadoutPreferences } from './core/services/photo-readout-preferences.service';
import { PageCommand, PageCommandsService } from './core/services/page-commands.service';
import { FEATURE_MARK } from './shared/pipes/mark-tone.pipe';
import { openHoldingKeys } from './shared/utils/held-keys';
import { underDialog } from '../testing/layer.fixture';
import { closesWith, expectKeysKept, fadingDialog } from '../testing/page-keys';

@Component({ selector: 'app-navigation-fixture-page', template: '' })
class NavigationFixturePage {}

@Component({ selector: 'app-header-slot-host', template: '<ng-template #slot><span>slot</span></ng-template>' })
class HeaderSlotHost {
  readonly slot = viewChild.required<TemplateRef<unknown>>('slot');
}

/** The header's assistant button; hidden (`mode` null) unless a test sets it. */
function assistantSwitch() {
  return {
    mode: signal<AssistantSwitchMode | null>(null), disabled: signal(false), needsConnect: signal(false),
    tooltipKey: signal<string>(I18N.assistant_access.allow), actionKey: signal<string>(I18N.assistant_access.allow),
    toggle: vi.fn(() => Promise.resolve()), forgetBrowser: vi.fn(),
  };
}

function createApp(routerUrl = '/', extraProviders: Provider[] = []) {
  const filtersSignal = signal<GalleryFilters>({ ...DEFAULT_FILTERS });
  const personsSignal = signal<{ id: number; name: string | null }[]>([]);
  const compareCategorySig = signal('');
  const selectionCountSignal = signal(0);
  const viewFilterParamsSignal = signal({
    hide_blinks: '0', hide_bursts: '0', hide_duplicates: '0', hide_brackets: '0', hide_panoramas: '0',
  });
  const mockStore = {
    filters: filtersSignal,
    persons: personsSignal,
    selectionCount: selectionCountSignal,
    updateFilter: vi.fn(),
    setUserSort: vi.fn(() => Promise.resolve()),
    resetFilters: vi.fn(() => Promise.resolve()),
    config: signal(null),
    types: signal<{ id: string; count: number }[]>([]),
    loadTypeCounts: vi.fn(() => Promise.resolve()),
    loadConfig: vi.fn(),
    refreshConfig: vi.fn(() => Promise.resolve()),
    viewFilterParams: viewFilterParamsSignal,
    pinnedPaths: signal<string[] | null>(null),
    galleryMode: signal('grid'),
    showAllHidden: vi.fn(),
    slideshowActive: signal(false),
  };

  const mockRouter = { url: routerUrl, events: NEVER, navigate: vi.fn(), navigateByUrl: vi.fn(), parseUrl: (url: string) => new DefaultUrlSerializer().parse(url) };

  TestBed.configureTestingModule({
    providers: [
      App,
      { provide: Router, useValue: mockRouter },
      { provide: GalleryStore, useValue: mockStore },
      { provide: AuthService, useValue: { identity: () => '0|', session: () => '0|', isAuthenticated: vi.fn(() => true), loadStatus: vi.fn(() => Promise.resolve()) } },
      { provide: I18nService, useValue: { load: vi.fn(() => Promise.resolve()), loadLanguages: vi.fn(() => Promise.resolve()), languages: signal([]), t: vi.fn((k: string) => k), translations: signal({}) } },
      { provide: StatsFiltersService, useValue: { filterCategory: signal(''), dateFrom: signal(''), dateTo: signal('') } },
      { provide: CompareFiltersService, useValue: { selectedCategory: compareCategorySig } },
      { provide: MatDialog, useValue: { open: vi.fn() } },
      { provide: ApiService, useValue: { get: vi.fn(() => NEVER), post: vi.fn(() => NEVER) } },
      { provide: ThemeService, useValue: { theme: signal(''), darkMode: signal(true), THEMES: [], setTheme: vi.fn(), toggleDarkMode: vi.fn(), accentColor: signal('#ff6600'), complementaryColor: signal('#0099ff') } },
      { provide: AssistantSwitchService, useValue: assistantSwitch() },
      ...extraProviders,
    ],
  });

  return {
    app: TestBed.inject(App),
    filtersSignal,
    personsSignal,
    mockStore,
    mockRouter,
    compareCategorySig,
    selectionCountSignal,
    viewFilterParamsSignal,
    personsFilters: TestBed.inject(PersonsFiltersService),
  };
}

describe('App', () => {
  it('connects Ctrl/Cmd+Z to the organization history', () => {
    createApp('/', [{ provide: AuthService, useValue: { identity: () => '0|', session: () => '0|', isAuthenticated: () => true, isEdition: () => true, loadStatus: () => Promise.resolve() } }]);
    const event = new KeyboardEvent('keydown', { key: 'z', ctrlKey: true, bubbles: true, cancelable: true });
    document.body.dispatchEvent(event);
    // No Undo is on offer, so only the history takes the key.
    expect(event.defaultPrevented).toBe(true);
  });

  describe('help dialog shortcuts', () => {
    afterEach(() => {
      TestBed.inject(KeyboardMappingService).resetAll();
      localStorage.removeItem(KEYMAP_STORAGE_KEY);
    });

    it('shows only stack review decisions in Suggested stacks help', () => {
      const { app } = createApp('/culling?mode=stacks&filters=%7B%7D');
      (app as any).openHelpDialog();
      const open = TestBed.inject(MatDialog).open as unknown as ReturnType<typeof vi.fn>;
      const sections = open.mock.calls[0][1].data.shortcutSections as { rows: { keys: string[]; labelKey: string }[] }[];
      const rows = sections.flatMap(section => section.rows);
      expect(rows.some(row => row.keys.includes('S') && row.labelKey === 'stacks.stack_cover')).toBe(true);
      expect(rows.some(row => row.keys.includes('X'))).toBe(true);
      expect(rows.some(row => row.keys.includes('R') && row.labelKey === 'stacks.reject_focused')).toBe(true);
      expect(rows.map(row => row.labelKey)).not.toContain('culling.shortcuts.keep');
      expect(rows.map(row => row.labelKey)).not.toContain('culling.shortcuts.reject');
      expect(rows.map(row => row.labelKey)).not.toContain('culling.shortcuts.toggle');
    });

    it('shows manual editor navigation and explicit Reject without culling decisions', () => {
      const { app } = createApp('/stacks/edit');
      (app as any).openHelpDialog();
      const open = TestBed.inject(MatDialog).open as unknown as ReturnType<typeof vi.fn>;
      const sections = open.mock.calls[0][1].data.shortcutSections;
      expect(sections).toEqual([{ titleKey: 'stacks.create', rows: [{ keys: ['Esc'], labelKey: 'stacks.back_gallery' }, { keys: ['R'], labelKey: 'stacks.reject_focused' }, { keys: ['←', '→'], labelKey: 'culling.shortcuts.navigate' }] }]);
    });

    it('lists the remapped reject key on a gallery route, not the default', () => {
      const { app } = createApp('/');
      TestBed.inject(KeyboardMappingService).setKey('reject', 'r');
      (app as any).openHelpDialog();
      const open = TestBed.inject(MatDialog).open as unknown as ReturnType<typeof vi.fn>;
      const sections = open.mock.calls[0][1].data.shortcutSections as { rows: { keys: string[]; labelKey: string }[] }[];
      const reject = sections[0].rows.find(r => r.labelKey === I18N.shortcuts.reject)!;
      expect(reject.keys).toContain('R');
      expect(reject.keys).not.toContain('X');
    });
  });

  describe('the keys of every page', () => {
    const press = (init: KeyboardEventInit) => {
      const event = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init });
      document.body.dispatchEvent(event);
      return event;
    };
    let edition: ReturnType<typeof signal<boolean>>;
    let dialog: { open: ReturnType<typeof vi.fn>; openDialogs: unknown[] };
    let page: Mock<(event: KeyboardEvent) => void>;
    let stop: () => void;

    /** The shell with its document listener, as Angular binds it once rendered. */
    function shell(url = '/', features = { show_albums: true, show_map: false }, signedIn = true) {
      edition = signal(true);
      dialog = { open: vi.fn(() => closesWith()), openDialogs: [] };
      const created = createApp(url, [
        { provide: AuthService, useValue: { identity: () => '0|', session: () => '0|', isAuthenticated: () => signedIn, isEdition: edition, isInstallAdmin: () => false, isMultiUser: () => false,
          hasFeature: () => false, editionPasswordRequired: () => true, status: signal(null), loadStatus: () => Promise.resolve() } },
        { provide: MatDialog, useValue: dialog },
      ]);
      (created.mockStore.config as unknown as { set(value: unknown): void }).set({ features });
      const onKey = (event: KeyboardEvent) => (created.app as unknown as { onGlobalKeydown(event: KeyboardEvent): void }).onGlobalKeydown(event);
      page = vi.fn<(event: KeyboardEvent) => void>();
      document.addEventListener('keydown', page);
      document.addEventListener('keydown', onKey);
      stop = () => { document.removeEventListener('keydown', onKey); document.removeEventListener('keydown', page); };
      return created;
    }

    afterEach(() => {
      stop();
      vi.useRealTimers();
      document.body.replaceChildren();
      TestBed.inject(KeyboardMappingService).resetAll();
      localStorage.removeItem(KEYMAP_STORAGE_KEY);
    });

    it.each([['g', '/'], ['p', '/persons'], ['a', '/albums'], ['c', '/culling'], ['s', '/stats']])('G then %s goes to %s, and the page never sees the letter', (letter, path) => {
      const { mockRouter } = shell();
      expect(press({ key: 'g' }).defaultPrevented).toBe(true);
      page.mockClear();
      expect(press({ key: letter }).defaultPrevented).toBe(true);
      expect(mockRouter.navigateByUrl).toHaveBeenCalledExactlyOnceWith(path);
      expect(page).not.toHaveBeenCalled();
      press({ key: letter });
      expect(page).toHaveBeenCalledOnce();
    });

    it('swallows a letter without a page, or whose page the user may not open', () => {
      const { mockRouter } = shell();
      edition.set(false);
      for (const letter of ['x', 'm', 'c']) {
        press({ key: 'g' });
        page.mockClear();
        press({ key: letter });
        expect(page).not.toHaveBeenCalled();
      }
      expect(mockRouter.navigateByUrl).not.toHaveBeenCalled();
    });

    it('has no pages and no command palette before the sign-in', () => {
      const { mockRouter } = shell('/login', undefined, false);
      expect(press({ key: 'k', ctrlKey: true }).defaultPrevented).toBe(false);
      press({ key: 'g' });
      press({ key: 'p' });
      expect(dialog.open).not.toHaveBeenCalled();
      expect(mockRouter.navigateByUrl).not.toHaveBeenCalled();
    });

    it('forgets G after a second and a half', () => {
      vi.useFakeTimers();
      const { mockRouter } = shell();
      press({ key: 'g' });
      vi.advanceTimersByTime(1499);
      press({ key: 'p' });
      expect(mockRouter.navigateByUrl).toHaveBeenCalledOnce();
      press({ key: 'g' });
      vi.advanceTimersByTime(1500);
      page.mockClear();
      press({ key: 'p' });
      expect(mockRouter.navigateByUrl).toHaveBeenCalledOnce();
      expect(page).toHaveBeenCalledOnce();
    });

    it('leaves the second key to a text field or a chord, and waits through Shift and a held G', () => {
      const { mockRouter } = shell();
      press({ key: 'g' });
      const field = document.createElement('input');
      document.body.append(field);
      const typed = new KeyboardEvent('keydown', { key: 'p', bubbles: true, cancelable: true });
      field.dispatchEvent(typed);
      expect(typed.defaultPrevented).toBe(false);
      press({ key: 'g' });
      expect(press({ key: 'p', ctrlKey: true }).defaultPrevented).toBe(false);
      expect(mockRouter.navigateByUrl).not.toHaveBeenCalled();
      press({ key: 'g' });
      press({ key: 'g', repeat: true });
      press({ key: 'Shift' });
      press({ key: 'P', shiftKey: true });
      expect(mockRouter.navigateByUrl).toHaveBeenCalledExactlyOnceWith('/persons');
    });

    it.each([
      ['in the darkroom', () => { document.body.innerHTML = '<div role="dialog" aria-modal="true" data-undo-surface></div>'; }],
      ['in a dialog', () => { document.body.innerHTML = '<mat-dialog-container></mat-dialog-container>'; }],
      ['during the slideshow', (created: ReturnType<typeof createApp>) => created.mockStore.slideshowActive.set(true)],
    ])('G and Ctrl+K do nothing %s', (_name, arrange) => {
      const created = shell();
      arrange(created);
      expect(press({ key: 'g' }).defaultPrevented).toBe(false);
      press({ key: 'p' });
      expect(press({ key: 'k', ctrlKey: true }).defaultPrevented).toBe(false);
      expect(created.mockRouter.navigateByUrl).not.toHaveBeenCalled();
      expect(dialog.open).not.toHaveBeenCalled();
    });

    it('stays out of a shared album, which has no menu', () => {
      const { mockRouter } = shell('/shared/album/3?token=t');
      press({ key: 'g' });
      press({ key: 'p' });
      expect(press({ key: 'k', ctrlKey: true }).defaultPrevented).toBe(false);
      expect(mockRouter.navigateByUrl).not.toHaveBeenCalled();
    });

    const palette = async (init: KeyboardEventInit = { key: 'k', ctrlKey: true }) => {
      expect(press(init).defaultPrevented).toBe(true);
      await vi.waitFor(() => expect(dialog.open).toHaveBeenCalled());
      return dialog.open.mock.calls[0][1].data as PageCommand[];
    };

    it.each([{ ctrlKey: true }, { metaKey: true }])('Ctrl/Cmd+K lists the page\'s actions, the menu\'s pages with their keys, then the rest (%o)', async modifier => {
      shell();
      const run = vi.fn();
      TestBed.inject(PageCommandsService).provide(() => [{ labelKey: 'page.action', keys: ['B'], run }]);
      TestBed.inject(KeyboardMappingService).setKey('goTo', 'q');
      const listed = await palette({ key: 'k', ...modifier });
      expect(listed.map(command => [command.labelKey, command.keys.join(' ')])).toEqual([
        ['page.action', 'B'],
        [I18N.nav.gallery, 'Q G'], [I18N.nav.albums, 'Q A'], [I18N.nav.persons, 'Q P'], [I18N.nav.culling, 'Q C'], [I18N.nav.stats, 'Q S'], [I18N.nav.compare, ''],
        [I18N.shortcuts.undo, '⌘/Ctrl Z'], [I18N.shortcuts.redo, '⌘/Ctrl Shift Z'], [I18N.shortcuts.show_help, '?'],
      ]);
    });

    it('lists neither a write nor an editing page in read-only mode', async () => {
      shell();
      edition.set(false);
      const listed = await palette();
      expect(listed.map(command => command.labelKey)).toEqual([I18N.nav.gallery, I18N.nav.albums, I18N.nav.persons, I18N.nav.stats, I18N.shortcuts.show_help]);
    });

    it('? opens the reference, unless something is open over the page or a field has the focus', async () => {
      shell();
      const input = document.body.appendChild(document.createElement('input'));
      const refused: KeyboardEvent[] = [];
      underDialog(() => refused.push(press({ key: '?', shiftKey: true })));
      const slideshow = document.body.appendChild(document.createElement('div'));
      slideshow.setAttribute('role', 'dialog');
      slideshow.setAttribute('aria-modal', 'true');
      refused.push(press({ key: '?', shiftKey: true }));
      slideshow.remove();
      const typed = new KeyboardEvent('keydown', { key: '?', bubbles: true, cancelable: true });
      input.dispatchEvent(typed);
      expect([...refused, typed].map(event => event.defaultPrevented)).toEqual([false, false, false]);
      await new Promise(resolve => { setTimeout(resolve); });
      expect(dialog.open).not.toHaveBeenCalled();
      expect(press({ key: '?', shiftKey: true }).defaultPrevented).toBe(true);
      await vi.waitFor(() => expect(dialog.open).toHaveBeenCalledOnce());
    });

    it.each([['/shared/album/3?token=t', true], ['/', false]])('at %s the reference knows whether it is a shared album (%s)', async (url, shared) => {
      shell(url);
      press({ key: '?', shiftKey: true });
      await vi.waitFor(() => expect(dialog.open).toHaveBeenCalledOnce());
      expect(dialog.open.mock.calls[0][1].data).toEqual({ shared });
    });

    it('keeps the letters typed before the palette is there from the page', async () => {
      shell();
      press({ key: 'k', ctrlKey: true });
      page.mockClear();
      press({ key: 'x' });
      expect(page).not.toHaveBeenCalled();
      await vi.waitFor(() => expect(dialog.open).toHaveBeenCalled());
    });

    describe('Ctrl/Cmd+K while a text field has the focus', () => {
      const inField = (modifier: KeyboardEventInit, parent: HTMLElement = document.body) => {
        const field = parent.appendChild(document.createElement('input'));
        const event = new KeyboardEvent('keydown', { key: 'k', bubbles: true, cancelable: true, ...modifier });
        field.dispatchEvent(event);
        return event.defaultPrevented;
      };
      const on = (userAgent: string) => vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(userAgent);
      afterEach(() => vi.restoreAllMocks());

      it.each([
        ['Windows NT 10.0; Win64; x64', { ctrlKey: true }],
        ['Macintosh; Intel Mac OS X 10_15_7', { metaKey: true }],
      ])('opens the palette (%s, %o)', async (userAgent, modifier) => {
        on(userAgent);
        shell();
        expect(inField(modifier)).toBe(true);
        await vi.waitFor(() => expect(dialog.open).toHaveBeenCalledOnce());
      });

      it('leaves Ctrl+K to a field on a Mac, where it deletes to the end of the line', async () => {
        on('Macintosh; Intel Mac OS X 10_15_7');
        shell();
        expect(inField({ ctrlKey: true })).toBe(false);
        await new Promise(resolve => { setTimeout(resolve); });
        expect(dialog.open).not.toHaveBeenCalled();
        expect(press({ key: 'k', ctrlKey: true }).defaultPrevented).toBe(true);
        await vi.waitFor(() => expect(dialog.open).toHaveBeenCalledOnce());
      });

      it('opens the palette over the suggestions of the field, not over another open list', async () => {
        shell();
        const overlays = document.body.appendChild(document.createElement('div'));
        overlays.className = 'cdk-overlay-container';
        const list = (id: string) => {
          const listbox = overlays.appendChild(document.createElement('div'));
          listbox.id = id;
          listbox.setAttribute('role', 'listbox');
          return listbox;
        };
        const field = document.body.appendChild(document.createElement('input'));
        field.setAttribute('aria-controls', 'suggestions');
        const chord = () => {
          const event = new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true, cancelable: true });
          field.dispatchEvent(event);
          return event.defaultPrevented;
        };
        list('suggestions');
        const other = list('other');
        expect(chord()).toBe(false);
        other.remove();
        expect(chord()).toBe(true);
        await vi.waitFor(() => expect(dialog.open).toHaveBeenCalledOnce());
      });

      it('does nothing in a field of an open dialog', () => {
        shell();
        expect(inField({ ctrlKey: true }, document.body.appendChild(document.createElement('mat-dialog-container')))).toBe(false);
      });
    });

    describe('what is typed right after a line is chosen', () => {
      /** Chooses a line that runs `run`, and types a letter while the palette closes. */
      const choose = async (run: () => void) => {
        shell();
        TestBed.inject(PageCommandsService).provide(() => [{ labelKey: 'page.action', keys: [], run }]);
        const { ref, closing, faded } = fadingDialog<PageCommand>();
        dialog.open.mockReturnValue(ref);
        const [line] = await palette();
        const container = document.body.appendChild(document.createElement('mat-dialog-container'));
        container.appendChild(document.createElement('input')).focus();
        page.mockClear();
        closing.next(line);
        container.remove();
        press({ key: 'x' });
        expect(page).not.toHaveBeenCalled();
        faded.next(line);
      };

      it('is for the dialog that the line opens', async () => {
        const next = { afterClosed: () => new Subject<void>(), getState: () => 0 } as unknown as MatDialogRef<unknown>;
        await choose(() => void openHoldingKeys(() => () => next));
        await new Promise(resolve => { setTimeout(resolve); });
        const container = document.body.appendChild(document.createElement('mat-dialog-container'));
        const field = container.appendChild(document.createElement('input'));
        press({ key: 'y' });
        field.focus();
        expect(field.value).toBe('xy');
      });

      it('is dropped when it opens none', async () => {
        const run = vi.fn();
        await choose(run);
        await vi.waitFor(() => expect(run).toHaveBeenCalledOnce());
        await new Promise(resolve => { setTimeout(resolve); });
        press({ key: 'y' });
        expect(page.mock.calls.map(([event]) => event.key)).toEqual(['y']);
      });
    });

    it('runs the chosen line only once the dialog is closed', async () => {
      const { mockRouter } = shell();
      const closed = new Subject<PageCommand>();
      dialog.open.mockReturnValue({ beforeClosed: () => closed, afterClosed: () => closed });
      const listed = await palette();
      expect(mockRouter.navigateByUrl).not.toHaveBeenCalled();
      closed.next(listed.find(command => command.labelKey === I18N.nav.persons)!);
      closed.complete();
      await vi.waitFor(() => expect(mockRouter.navigateByUrl).toHaveBeenCalledExactlyOnceWith('/persons'));
    });
  });

  describe('route detection', () => {
    it('isGalleryRoute returns true for /', () => {
      const { app } = createApp('/');
      expect((app as any).isGalleryRoute()).toBe(true);
    });

    it('isGalleryRoute returns false for /compare', () => {
      const { app } = createApp('/compare');
      expect((app as any).isGalleryRoute()).toBe(false);
    });

    it('isCompareRoute returns true for /compare', () => {
      const { app } = createApp('/compare');
      expect((app as any).isCompareRoute()).toBe(true);
    });

    it('isCompareRoute returns false for /', () => {
      const { app } = createApp('/');
      expect((app as any).isCompareRoute()).toBe(false);
    });

    it('isGalleryRoute ignores query string', () => {
      const { app } = createApp('/?sort=aggregate&type=portrait');
      expect((app as any).isGalleryRoute()).toBe(true);
    });

    it('isCompareRoute ignores query string', () => {
      const { app } = createApp('/compare?category=portrait');
      expect((app as any).isCompareRoute()).toBe(true);
    });
  });

  describe('mobile bottom bar vs selection (issue #73)', () => {
    it('shows the persons bottom bar when nothing is selected', () => {
      const { app } = createApp('/persons');
      expect((app as any).mobilePersonsBarVisible()).toBe(true);
    });

    it('hides the persons bottom bar while persons are selected', () => {
      const { app, personsFilters } = createApp('/persons');
      personsFilters.selectedIds.set(new Set([1, 2]));
      expect((app as any).mobilePersonsBarVisible()).toBe(false);
    });

    it('leaves the persons bar alone when the gallery has a selection', () => {
      const { app, selectionCountSignal } = createApp('/persons');
      selectionCountSignal.set(5);
      expect((app as any).mobilePersonsBarVisible()).toBe(true);
    });
  });

  describe('onCompareCategoryChange', () => {
    it('sets selectedCategory on compareFilters service', () => {
      const { app, compareCategorySig } = createApp('/');
      (app as any).onCompareCategoryChange('portrait');
      expect(compareCategorySig()).toBe('portrait');
    });
  });
  describe('resetAllFilters', () => {
    it('navigates to / and calls store.resetFilters', () => {
      const { app, mockStore, mockRouter } = createApp('/');
      (app as any).resetAllFilters();
      expect(mockRouter.navigate).toHaveBeenCalledWith(['/']);
      expect(mockStore.resetFilters).toHaveBeenCalled();
    });

    it('navigates to / even when on a different route', () => {
      const { app, mockStore, mockRouter } = createApp('/stats');
      (app as any).resetAllFilters();
      expect(mockRouter.navigate).toHaveBeenCalledWith(['/']);
      expect(mockStore.resetFilters).toHaveBeenCalled();
    });
  });

  describe('new release notice', () => {
    const RELEASE_NOTICE_KEY = 'facet_release_notice_shown';

    function withRelease(payload: unknown, { edition = true } = {}) {
      const actionSubject = new Subject<void>();
      const onAction = vi.fn(() => actionSubject);
      const open = vi.fn(() => ({ onAction }));
      const get = vi.fn(() => of(payload));
      const t = vi.fn((key: string, vars?: Record<string, string>) => (vars ? `${key}:${vars['version']}` : key));
      const { app } = createApp('/', [
        {
          provide: AuthService,
          useValue: {
            identity: () => '0|', session: () => '0|',
            isAuthenticated: vi.fn(() => true),
            loadStatus: vi.fn(() => Promise.resolve()),
            isEdition: vi.fn(() => edition),
          },
        },
        { provide: ApiService, useValue: { get, post: vi.fn(() => NEVER) } },
        { provide: MatSnackBar, useValue: { open } },
        {
          provide: I18nService,
          useValue: {
            load: vi.fn(() => Promise.resolve()),
            loadLanguages: vi.fn(() => Promise.resolve()),
            languages: signal([]),
            t,
            translations: signal({}),
          },
        },
      ]);
      return { app, get, open, actionSubject };
    }

    const AVAILABLE = { update_available: true, latest: 'v9.9.9', release_url: 'https://example/r' };

    beforeEach(() => localStorage.clear());

    it('requests the endpoint path ApiService expects, not a doubled /api prefix', async () => {
      const { app, get } = withRelease(AVAILABLE);
      await (app as any).maybeAnnounceNewRelease();
      // ApiService prepends /api itself. Passing '/api/updates/check' here asked
      // for /api/api/updates/check, which 404s, and the catch below swallowed it
      // -- so the notice could never fire and no test noticed.
      expect(get).toHaveBeenCalledWith('/updates/check');
    });

    it('opens the notice with the interpolated version and a View action', async () => {
      const { app, open } = withRelease(AVAILABLE);
      await (app as any).maybeAnnounceNewRelease();
      expect(open).toHaveBeenCalledWith(
        `${I18N.updates.available}:${AVAILABLE.latest}`,
        I18N.updates.view,
        { duration: 15000 },
      );
    });

    it('drives window.open with the release URL when the View action fires', async () => {
      const { app, actionSubject } = withRelease(AVAILABLE);
      const openSpy = vi.spyOn(window, 'open').mockImplementation(() => null);
      await (app as any).maybeAnnounceNewRelease();
      actionSubject.next();
      expect(openSpy).toHaveBeenCalledWith(AVAILABLE.release_url, '_blank', 'noopener');
      openSpy.mockRestore();
    });

    it('stamps the notice as shown once it fires, so a reload cannot re-show it', async () => {
      const { app } = withRelease(AVAILABLE);
      expect(localStorage.getItem(RELEASE_NOTICE_KEY)).toBeNull();
      await (app as any).maybeAnnounceNewRelease();
      expect(localStorage.getItem(RELEASE_NOTICE_KEY)).not.toBeNull();
    });

    it('stays quiet when the server reports no update', async () => {
      const { app, open } = withRelease({ update_available: false, latest: null, release_url: null });
      await (app as any).maybeAnnounceNewRelease();
      expect(open).not.toHaveBeenCalled();
    });

    it('does not stamp the notice when there is no update to report', async () => {
      const { app } = withRelease({ update_available: false, latest: null, release_url: null });
      await (app as any).maybeAnnounceNewRelease();
      expect(localStorage.getItem(RELEASE_NOTICE_KEY)).toBeNull();
    });

    it('never reaches the endpoint outside edition mode', async () => {
      const { app, get } = withRelease(AVAILABLE, { edition: false });
      await (app as any).maybeAnnounceNewRelease();
      expect(get).not.toHaveBeenCalled();
    });

    describe('on startup', () => {
      function withStartup(payload: unknown, { edition = true } = {}) {
        const onAction = vi.fn(() => new Subject<void>());
        const open = vi.fn(() => ({ onAction }));
        const get = vi.fn((path: string) => of(path === '/updates/check' ? payload : {}));
        const { app, mockStore } = createApp('/', [
          {
            provide: AuthService,
            useValue: {
            identity: () => '0|', session: () => '0|',
              isAuthenticated: vi.fn(() => true),
              loadStatus: vi.fn(() => Promise.resolve()),
              isEdition: vi.fn(() => edition),
            },
          },
          { provide: ApiService, useValue: { get, post: vi.fn(() => NEVER) } },
          { provide: MatSnackBar, useValue: { open } },
        ]);
        return { app, mockStore, get, open };
      }

      it('checks for a release when the app loads already in edition mode', async () => {
        const { app, get, open } = withStartup(AVAILABLE);
        await app.ngOnInit();
        expect(get).toHaveBeenCalledWith('/updates/check');
        expect(open).toHaveBeenCalled();
      });

      it('reads the shared config and leaves the type counts to the pages that show them', async () => {
        const { app, mockStore } = withStartup(AVAILABLE);
        mockStore.loadConfig.mockClear();
        mockStore.loadTypeCounts.mockClear();
        await app.ngOnInit();
        expect(mockStore.loadConfig).toHaveBeenCalledWith(expect.any(Function), { startup: true });
        expect(mockStore.loadTypeCounts).not.toHaveBeenCalled();
      });

      it('never reaches the endpoint when the app loads outside edition mode', async () => {
        const { app, get } = withStartup(AVAILABLE, { edition: false });
        await app.ngOnInit();
        expect(get).not.toHaveBeenCalledWith('/updates/check');
      });

      it('stays quiet when this week already had a notice', async () => {
        localStorage.setItem(RELEASE_NOTICE_KEY, String(Date.now()));
        const { app, get, open } = withStartup(AVAILABLE);
        await app.ngOnInit();
        expect(get).not.toHaveBeenCalledWith('/updates/check');
        expect(open).not.toHaveBeenCalled();
      });
    });
  });
  describe('read-only banner', () => {
    function render(isReadOnlyInstall: boolean) {
      const mockRouter = { url: '/', events: NEVER, navigate: vi.fn(), config: [] };
      TestBed.configureTestingModule({
        providers: [
          { provide: Router, useValue: mockRouter },
          { provide: GalleryStore, useValue: { filters: signal({ ...DEFAULT_FILTERS }), persons: signal([]), selectionCount: signal(0), config: signal(null), types: signal([]), loadTypeCounts: vi.fn(), loadConfig: vi.fn(), viewFilterParams: signal({}), pinnedPaths: signal<string[] | null>(null) } },
          { provide: AuthService, useValue: { identity: () => '0|', session: () => '0|', isAuthenticated: signal(false), hasFeature: () => false, isReadOnlyInstall: signal(isReadOnlyInstall), isEdition: signal(false), status: signal(null), editionPasswordRequired: signal(false), isMultiUser: signal(false), isInstallAdmin: signal(false), loginPasswordRequired: signal(false), loadStatus: vi.fn(() => Promise.resolve()) } },
          { provide: I18nService, useValue: { load: vi.fn(() => Promise.resolve()), loadLanguages: vi.fn(() => Promise.resolve()), languages: signal([]), t: vi.fn((k: string) => k), translations: signal({}) } },
          { provide: StatsFiltersService, useValue: { filterCategory: signal(''), dateFrom: signal(''), dateTo: signal('') } },
          { provide: CompareFiltersService, useValue: { selectedCategory: signal('') } },
          { provide: MatDialog, useValue: { open: vi.fn() } },
          { provide: ApiService, useValue: { get: vi.fn(() => NEVER), post: vi.fn(() => NEVER) } },
          { provide: ThemeService, useValue: { theme: signal(''), darkMode: signal(true), THEMES: [], setTheme: vi.fn(), toggleDarkMode: vi.fn(), accentColor: signal('#ff6600'), complementaryColor: signal('#0099ff') } },
          { provide: AssistantSwitchService, useValue: assistantSwitch() },
        ],
      });
      const fixture = TestBed.createComponent(App);
      fixture.detectChanges();
      return fixture.nativeElement as HTMLElement;
    }

    const BANNER = `a[href*="VIEWER.md#single-user-mode-default"]`;

    it('renders the hint on a read-only install', () => {
      expect(render(true).querySelector(BANNER)?.textContent).toContain(I18N.edition.read_only_hint);
    });

    it('does not render it otherwise', () => {
      expect(render(false).querySelector(BANNER)).toBeNull();
    });
  });

  describe('scan button and My Taste badge in the header', () => {
    const TONAL = ['!bg-[var(--mat-sys-primary-container)]', '!text-[var(--mat-sys-on-primary-container)]'];

    function render(canLaunch: boolean, launched = true, saved: number | null = 6) {
      const canLaunchSig = signal(canLaunch);
      const openLauncher = vi.fn(() => Promise.resolve(launched));
      const reloadPhotos = vi.fn(() => Promise.resolve());
      const store = {
        filters: signal({ ...DEFAULT_FILTERS }), galleryMode: signal('grid'), persons: signal([]), selectionCount: signal(0), config: signal(null),
        types: signal([]), total: signal(0), photoTotal: signal(0), loadTypeCounts: vi.fn(() => Promise.resolve()), reloadPhotos, loadConfig: vi.fn(),
        viewFilterParams: signal({}), activeFilterCount: signal(0), filterDrawerOpen: signal(false), hiddenFiltersStash: signal(null),
        reviewProgressVisible: signal(true), setReviewProgressVisible: vi.fn(),
        collapseStacks: signal(true), toggleStackCollapse: vi.fn(),
        slideshowActive: signal(false), pinnedPaths: signal<string[] | null>(null), setFilterDrawerOpen: vi.fn(), updateFilter: vi.fn(), resetFilters: vi.fn(), restoreHidden: vi.fn(), showAllHidden: vi.fn(),
      };
      TestBed.configureTestingModule({
        providers: [
          provideRouter([]),
          { provide: GalleryStore, useValue: store },
          { provide: ScanService, useValue: { canLaunch: canLaunchSig, openLauncher, status: signal({ progress: { phase: 'done', saved: saved ?? undefined } }) } },
          { provide: AuthService, useValue: { identity: () => '0|', session: () => '0|', isAuthenticated: signal(true), isReadOnlyInstall: signal(false), features: signal({}), user: signal(null), logout: vi.fn(), isEdition: signal(false), status: signal(null), editionPasswordRequired: signal(false), isMultiUser: signal(false), isInstallAdmin: signal(false), loginPasswordRequired: signal(false), loadStatus: vi.fn(() => Promise.resolve()) } },
          { provide: I18nService, useValue: { load: vi.fn(() => Promise.resolve()), loadLanguages: vi.fn(() => Promise.resolve()), languages: signal([]), t: vi.fn((k: string) => k), translations: signal({}) } },
          { provide: StatsFiltersService, useValue: { filterCategory: signal(''), dateFrom: signal(''), dateTo: signal('') } },
          { provide: CompareFiltersService, useValue: { selectedCategory: signal('') } },
          { provide: MatDialog, useValue: { open: vi.fn() } },
          { provide: ApiService, useValue: { get: vi.fn(() => NEVER), post: vi.fn(() => NEVER) } },
          { provide: ThemeService, useValue: { theme: signal(''), darkMode: signal(true), THEMES: [], setTheme: vi.fn(), toggleDarkMode: vi.fn(), accentColor: signal('#ff6600'), complementaryColor: signal('#0099ff') } },
          { provide: AssistantSwitchService, useValue: assistantSwitch() },
        ],
      });
      const fixture = TestBed.createComponent(App);
      fixture.detectChanges();
      const root = fixture.nativeElement as HTMLElement;
      const buttons = Array.from(root.querySelectorAll<HTMLButtonElement>(`button[aria-label="${I18N.gallery.scan_action}"]`));
      return { fixture, root, buttons, store, openLauncher };
    }
    it('renders one scan button in the application bar immediately before the account menu', () => {
      const { buttons } = render(true);
      const desktop = buttons;
      expect(desktop).toHaveLength(1);
      expect(desktop[0].nextElementSibling?.getAttribute('aria-label')).toBe(I18N.auth.user_menu);
      expect(desktop[0].closest('[data-workspace-navigation]')).not.toBeNull();
      for (const cls of TONAL) expect(desktop[0].classList.contains(cls)).toBe(true);
    });
    it.each([
      [57.4, I18N.gallery.my_taste_badge_tooltip],
      [null, I18N.gallery.my_taste_badge_unmeasured],
    ])('labels the My Taste badge for an accuracy of %s with %s', (cv_accuracy, key) => {
      const { fixture, root, store } = render(false);
      store.filters.update(f => ({ ...f, sort: 'learned_score' }));
      (fixture.componentInstance as any).rankerStatus.set({ trained: true, comparison_count: 40, coverage: 1, cv_accuracy, baseline_accuracy: cv_accuracy });
      fixture.detectChanges();
      expect(root.querySelectorAll(`button[aria-label="${key}"]`)).toHaveLength(1);
    });
    it('labels the button with the scan action (tooltip message and aria-label)', () => {
      const { fixture, buttons } = render(true);
      expect(buttons.length).toBe(1);
      const tooltips = fixture.debugElement.queryAll(By.directive(MatTooltip))
        .filter((d) => buttons.includes(d.nativeElement as HTMLButtonElement));
      expect(tooltips).toHaveLength(1);
      for (const d of tooltips) expect(d.injector.get(MatTooltip).message).toBe(I18N.gallery.scan_action);
      for (const b of buttons) {
        expect(b.getAttribute('aria-label')).toBe(I18N.gallery.scan_action);
        expect(b.textContent).toContain('add_photo_alternate');
      }
    });
    it('reloads the type counts and the photos when the launcher reports a completed scan', async () => {
      const { buttons, store, openLauncher } = render(true, true);
      buttons[0].click();
      await vi.waitFor(() => expect(store.reloadPhotos).toHaveBeenCalledTimes(1));
      expect(openLauncher).toHaveBeenCalledTimes(1);
      expect(store.loadTypeCounts).toHaveBeenCalled();
    });

    it.each([[6, I18N.scan.added_plural], [1, I18N.scan.added], [0, I18N.scan.none_new]])('says what a finished scan added (%s saved)', async (saved, key) => {
      const { fixture, buttons, store } = render(true, true, saved);
      const open = vi.spyOn(fixture.debugElement.injector.get(MatSnackBar), 'open');
      const translate = vi.spyOn(fixture.debugElement.injector.get(I18nService), 't');
      buttons[0].click();
      await vi.waitFor(() => expect(store.reloadPhotos).toHaveBeenCalledTimes(1));
      expect(open).toHaveBeenCalledWith(key, '', { duration: 5000 });
      if (saved > 0) expect(translate).toHaveBeenCalledWith(key, { count: saved });
      else expect(translate).toHaveBeenCalledWith(key);
    });

    it('stays quiet when the finished job reported no count', async () => {
      const { fixture, buttons, store } = render(true, true, null);
      const open = vi.spyOn(fixture.debugElement.injector.get(MatSnackBar), 'open');
      buttons[0].click();
      await vi.waitFor(() => expect(store.reloadPhotos).toHaveBeenCalledTimes(1));
      expect(open).not.toHaveBeenCalled();
    });

    it('reloads nothing when the launcher is dismissed', async () => {
      const { fixture, buttons, store, openLauncher } = render(true, false);
      await fixture.whenStable();
      store.loadTypeCounts.mockClear();
      buttons[0].click();
      await vi.waitFor(() => expect(openLauncher).toHaveBeenCalledTimes(1));
      await fixture.whenStable();
      expect(store.loadTypeCounts).not.toHaveBeenCalled();
      expect(store.reloadPhotos).not.toHaveBeenCalled();
    });

    it('renders no scan button anywhere when the user may not launch a scan', () => {
      expect(render(false).buttons).toHaveLength(0);
    });
  });

  describe('account configuration', () => {
    it('waits for the confirmed session before loading configuration on direct navigation', async () => {
      const status = new Subject<void>();
      const loadStatus = vi.fn(() => firstValueFrom(status));
      const { app, mockStore } = createApp('/culling', [
        { provide: AuthService, useValue: {
          loadStatus, status: signal(null), identity: () => '0|', session: () => '0|',
          hasFeature: () => false, isMultiUser: () => false, isEdition: () => false,
          editionPasswordRequired: () => false, loginPasswordRequired: () => false,
        } },
      ]);

      void app.ngOnInit();
      await vi.waitFor(() => expect(loadStatus).toHaveBeenCalledTimes(1));
      expect(mockStore.loadConfig).not.toHaveBeenCalled();

      status.next();
      await vi.waitFor(() => expect(mockStore.loadConfig).toHaveBeenCalledTimes(1));
    });

    it('refreshes when another account with the same role loads through a pending status', () => {
      const alice: AuthStatus = {
        authenticated: true, multi_user: true, edition_enabled: true,
        edition_authenticated: false, edition_password_required: false,
        login_password_required: true, user_id: 'alice', user_role: 'user',
        display_name: 'Alice', features: {}, download_profiles: [],
      };
      const status = signal<AuthStatus | null>(alice);
      const { mockStore } = createApp('/', [
        { provide: AuthService, useValue: {
          identity: () => '1|alice', session: () => '1|alice', status, hasFeature: () => false, isMultiUser: () => true, isSuperadmin: () => false,
          editionPasswordRequired: () => false, loginPasswordRequired: () => true, isEdition: () => false,
        } },
      ]);
      TestBed.tick();
      expect(mockStore.refreshConfig).not.toHaveBeenCalled();

      status.set(null);
      TestBed.tick();
      expect(mockStore.refreshConfig).not.toHaveBeenCalled();
      status.set({ ...alice, user_id: 'bob', display_name: 'Bob' });
      TestBed.tick();
      expect(mockStore.refreshConfig).toHaveBeenCalledTimes(1);
    });
  });

  describe('lockEdition', () => {
    it('leaves a page the route table flags data.edition, and only those', async () => {
      const config = [{ path: 'compare', data: { edition: true } }, { path: 'stats' }];
      const lock = async (url: string) => {
        TestBed.resetTestingModule();
        const { app, mockRouter } = createApp(url, [
          { provide: Router, useValue: { url, events: NEVER, navigate: vi.fn(), config } },
          { provide: AuthService, useValue: { identity: () => '0|', session: () => '0|', isAuthenticated: vi.fn(() => true), loadStatus: vi.fn(), dropEdition: vi.fn(() => Promise.resolve(true)) } },
        ]);
        await (app as any).lockEdition();
        return { app, router: TestBed.inject(Router) as unknown as { navigate: ReturnType<typeof vi.fn> }, mockRouter };
      };
      expect((await lock('/compare?x=1')).router.navigate).toHaveBeenCalledWith(['/']);
      expect((await lock('/stats')).router.navigate).not.toHaveBeenCalled();
    });

    it('reports a failed lock without navigating away as though it succeeded', async () => {
      const router = { url: '/compare', events: NEVER, navigate: vi.fn(), config: [{ path: 'compare', data: { edition: true } }] };
      const snackBar = { open: vi.fn() };
      const { app } = createApp('/compare', [
        { provide: Router, useValue: router },
        { provide: MatSnackBar, useValue: snackBar },
        { provide: AuthService, useValue: { identity: () => '0|', session: () => '0|', isAuthenticated: vi.fn(() => true), loadStatus: vi.fn(), dropEdition: vi.fn(() => Promise.resolve(false)) } },
      ]);
      await (app as unknown as { lockEdition: () => Promise<void> }).lockEdition();
      expect(router.navigate).not.toHaveBeenCalled();
      expect(snackBar.open).toHaveBeenCalledWith(I18N.edition.lock_failed, '', { duration: 5000 });
    });
  });

  describe('header edition underline and user menu', () => {
    const historyRef = (restored: boolean) => ({
      componentInstance: { whenSettled: () => Promise.resolve(), wasRestored: () => restored, restoredPaths: ['/a.jpg'] }, afterClosed: () => of(undefined),
    });
    function render(edition: boolean, multiUser = false, superadmin = false) {
      TestBed.configureTestingModule({
        providers: [
          provideRouter([]),
          { provide: TitleStrategy, useExisting: I18nTitleStrategy },
          { provide: GalleryStore, useValue: { filters: signal({ ...DEFAULT_FILTERS }), galleryMode: signal('grid'), persons: signal([]), selectionCount: signal(0), config: signal(null), types: signal([]), total: signal(0), photoTotal: signal(0), loadTypeCounts: vi.fn(() => Promise.resolve()), loadConfig: vi.fn(), viewFilterParams: signal({}), activeFilterCount: signal(0), filterDrawerOpen: signal(false), hiddenFiltersStash: signal(null), collapseStacks: signal(true), toggleStackCollapse: vi.fn(), slideshowActive: signal(false), pinnedPaths: signal<string[] | null>(null), setFilterDrawerOpen: vi.fn(), updateFilter: vi.fn(), resetFilters: vi.fn(), restoreHidden: vi.fn(), showAllHidden: vi.fn(), reviewProgressVisible: signal(true), setReviewProgressVisible: vi.fn(), notifyOrganizationRestored: vi.fn() } },
          { provide: ScanService, useValue: { canLaunch: signal(false), openLauncher: vi.fn() } },
          { provide: AuthService, useValue: { identity: () => '0|', session: () => '0|', isAuthenticated: signal(true), isReadOnlyInstall: signal(false), features: signal({}), user: signal(null), logout: vi.fn(), isEdition: signal(edition), status: signal(null), editionPasswordRequired: signal(false), isMultiUser: signal(multiUser), isSuperadmin: signal(superadmin), isInstallAdmin: signal(multiUser ? superadmin : edition), loginPasswordRequired: signal(false), loadStatus: vi.fn(() => Promise.resolve()) } },
          { provide: I18nService, useValue: { isLoaded: () => true, load: vi.fn(() => Promise.resolve()), loadLanguages: vi.fn(() => Promise.resolve()), languages: signal([]), t: vi.fn((k: string) => k), translations: signal({}) } },
          { provide: StatsFiltersService, useValue: { filterCategory: signal(''), dateFrom: signal(''), dateTo: signal('') } },
          { provide: CompareFiltersService, useValue: { selectedCategory: signal('') } },
          { provide: MatDialog, useValue: { open: vi.fn(() => historyRef(false)) } },
          { provide: ApiService, useValue: { get: vi.fn(() => NEVER), post: vi.fn(() => NEVER) } },
          { provide: ThemeService, useValue: { theme: signal(''), darkMode: signal(true), THEMES: [], setTheme: vi.fn(), toggleDarkMode: vi.fn(), accentColor: signal('#ff6600'), complementaryColor: signal('#0099ff') } },
          { provide: AssistantSwitchService, useValue: assistantSwitch() },
        ],
      });
      const fixture = TestBed.createComponent(App);
      fixture.detectChanges();
      return { fixture, root: fixture.nativeElement as HTMLElement };
    }

    const openUserMenu = (fixture: ReturnType<typeof render>['fixture'], root: HTMLElement) => {
      root.querySelector<HTMLButtonElement>(`button[aria-label="${I18N.auth.user_menu}"]`)!.click();
      fixture.detectChanges();
      return Array.from(document.querySelectorAll<HTMLButtonElement>('.mat-mdc-menu-panel button[mat-menu-item]'));
    };

    afterEach(() => document.querySelectorAll('.cdk-overlay-container').forEach(el => el.replaceChildren()));

    it.each([[true], [false]])('offers Organization history in the nav exactly while edition is %s', (edition) => {
      const { root } = render(edition);
      const buttons = root.querySelectorAll(`header button[aria-label="${I18N.organization_history.title}"]`);
      expect(buttons.length).toBe(edition ? 1 : 0);
    });

    it.each([[true], [false]])('offers labeled mobile navigation with editing destinations gated by edition %s', (edition) => {
      const { fixture, root } = render(edition);
      const trigger = root.querySelector<HTMLButtonElement>('[data-mobile-navigation]');
      expect(trigger).not.toBeNull();
      trigger!.click();
      fixture.detectChanges();
      const menu = document.querySelector('.mat-mdc-menu-panel')!;
      expect(menu.textContent).toContain(I18N.nav.persons);
      expect(menu.querySelector('a[href="/culling"]') !== null).toBe(edition);
      expect(menu.querySelector('a[href="/compare"]') !== null).toBe(edition);
      expect(menu.querySelector('a[href="/stats"]')).not.toBeNull();
    });

    it('marks the gallery tab current across real query navigation, but not on an album page', async () => {
      const { fixture, root } = render(false);
      const router = TestBed.inject(Router);
      router.resetConfig([{ path: '', component: NavigationFixturePage }, { path: 'album/:albumId', component: NavigationFixturePage }, { path: 'other', component: NavigationFixturePage }]);
      await router.navigateByUrl('/?search=single'); fixture.detectChanges();
      const link = root.querySelector<HTMLAnchorElement>('[data-destination-tabs] a[href="/"]')!;
      expect(link.getAttribute('aria-current')).toBe('page');
      await router.navigateByUrl('/album/17?tag=trip'); fixture.detectChanges();
      expect(link.getAttribute('aria-current')).toBeNull();
      await router.navigateByUrl('/other'); fixture.detectChanges();
      expect(link.getAttribute('aria-current')).toBeNull();
    });

    it('fits all destinations, overflows only the tail, and remeasures changed label widths', async () => {
      let available = 600;
      let labelWidth = 100;
      const callbacks: (() => void)[] = [];
      const disconnect = vi.fn();
      const originalRect = HTMLElement.prototype.getBoundingClientRect;
      const rect = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
        const width = this.matches('[data-navigation-space]') ? available
          : this.matches('[data-navigation-measure]') ? labelWidth
          : this.matches('[data-more-measure]') ? 60 : null;
        return width === null ? originalRect.call(this) : new DOMRect(0, 0, width, 48);
      });
      vi.stubGlobal('ResizeObserver', class {
        constructor(callback: () => void) { callbacks.push(callback); }
        observe() {} disconnect = disconnect;
      });
      const { fixture, root } = render(true);
      try {
        await fixture.whenStable(); fixture.detectChanges();
        const tabs = () => root.querySelector('[data-destination-tabs]')!;
        expect(tabs().querySelectorAll('a').length).toBe(5);
        expect(root.querySelector('[data-more-destinations]')).toBeNull();
        available = 350; callbacks.forEach(callback => callback()); fixture.detectChanges();
        expect(tabs().querySelectorAll('a').length).toBe(2);
        expect(tabs().querySelector('a[href="/culling"]')).toBeNull();
        root.querySelector<HTMLButtonElement>('[data-more-destinations]')!.click();
        fixture.detectChanges(); await fixture.whenStable();
        const menu = document.querySelector('.mat-mdc-menu-panel')!;
        expect(menu.querySelector('a[href="/culling"]')).not.toBeNull();
        expect(menu.querySelector('a[href="/"]')).toBeNull();
        available = 600; callbacks.forEach(callback => callback()); fixture.detectChanges();
        expect(tabs().querySelectorAll('a').length).toBe(5);
        expect(root.querySelector('[data-more-destinations]')).toBeNull();
        labelWidth = 150; callbacks.forEach(callback => callback()); fixture.detectChanges();
        expect(tabs().querySelectorAll('a').length).toBe(3);
        expect(root.querySelector('[data-more-destinations]')).not.toBeNull();
      } finally {
        fixture.destroy(); rect.mockRestore(); vi.unstubAllGlobals();
      }
      expect(disconnect).toHaveBeenCalled();
    });

    it('opens mobile album search and Escape closes it with focus returned to the trigger', async () => {
      const { fixture, root } = render(true);
      document.body.appendChild(root);
      const router = TestBed.inject(Router);
      router.resetConfig([{ path: 'albums', component: NavigationFixturePage }]);
      await router.navigateByUrl('/albums'); fixture.detectChanges(); await fixture.whenStable(); fixture.detectChanges();
      const trigger = root.querySelector<HTMLButtonElement>(`button[aria-label="${I18N.ui.filters.search}"]`)!;
      trigger.focus(); trigger.click(); fixture.detectChanges(); await fixture.whenStable(); fixture.detectChanges();
      const input = root.querySelector<HTMLInputElement>(`input[placeholder="${I18N.albums.search}"]`)!;
      expect(input).not.toBeNull();
      expect(document.activeElement).toBe(input);
      input.value = 'Family'; input.dispatchEvent(new Event('input', { bubbles: true })); fixture.detectChanges();
      input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
      fixture.detectChanges(); await fixture.whenStable(); fixture.detectChanges();
      expect(root.querySelector(`input[placeholder="${I18N.albums.search}"]`)).toBeNull();
      expect(document.activeElement).toBe(trigger);
      expect(TestBed.inject(AlbumsFiltersService).search()).toBe('Family');
      trigger.click(); fixture.detectChanges(); await fixture.whenStable(); fixture.detectChanges();
      root.querySelector<HTMLButtonElement>(`button[aria-label="${I18N.albums.clear_search}"]`)!.click();
      fixture.detectChanges();
      expect(TestBed.inject(AlbumsFiltersService).search()).toBe('');
      fixture.destroy(); root.remove();
    });

    it('shows the album type icons in the mobile album type menu', async () => {
      const { fixture, root } = render(true);
      document.body.appendChild(root);
      const router = TestBed.inject(Router);
      router.resetConfig([{ path: 'albums', component: NavigationFixturePage }]);
      await router.navigateByUrl('/albums'); fixture.detectChanges(); await fixture.whenStable(); fixture.detectChanges();
      root.querySelector<HTMLButtonElement>(`button[aria-label="${I18N.albums.filter_type}"]`)!.click();
      fixture.detectChanges();
      const items = Array.from(document.querySelectorAll<HTMLButtonElement>('.mat-mdc-menu-panel button[mat-menu-item]'));
      expect(items.map(item => item.querySelector('mat-icon')?.textContent?.trim())).toEqual(['photo_library', 'photo_album', FEATURE_MARK]);
      fixture.destroy(); root.remove();
    });

    it('updates primary destination tabs when configured features change', () => {
      const { fixture, root } = render(false);
      const store = TestBed.inject(GalleryStore) as unknown as { config: ReturnType<typeof signal<unknown>> };
      expect(root.querySelector('[data-destination-tabs] a[href="/albums"]')).toBeNull();
      store.config.set({ features: { show_albums: true, show_timeline: true } });
      fixture.detectChanges();
      expect(root.querySelector('[data-destination-tabs] a[href="/albums"]')).not.toBeNull();
      expect(root.querySelector('[data-destination-tabs] a[href="/timeline"]')).not.toBeNull();
      expect(root.querySelector('[data-destination-tabs] a[href="/folders"]')).toBeNull();
    });

    it('removes editing destinations immediately when edition access is lost', async () => {
      const { fixture, root } = render(true);
      const auth = TestBed.inject(AuthService) as unknown as { isEdition: ReturnType<typeof signal<boolean>> };
      root.querySelector<HTMLButtonElement>('[data-mobile-navigation]')!.click();
      fixture.detectChanges(); await fixture.whenStable();
      expect(document.querySelector('.mat-mdc-menu-panel a[href="/culling"]')).not.toBeNull();
      auth.isEdition.set(false);
      fixture.detectChanges();
      expect(document.querySelector('.mat-mdc-menu-panel a[href="/culling"]')).toBeNull();
      expect(root.querySelector('[data-mobile-navigation]')).not.toBeNull();
    });

    it('names the current page in the phone header behind a constant menu icon, with no Facet mark', async () => {
      const { fixture, root } = render(true);
      const router = TestBed.inject(Router);
      router.resetConfig([
        { path: '', component: NavigationFixturePage, title: I18N.nav.gallery },
        { path: 'stats', component: NavigationFixturePage, title: I18N.stats.title },
        { path: 'album/:id', component: NavigationFixturePage },
        { path: 'merge-suggestions', component: NavigationFixturePage, title: I18N.merge_suggestions.title },
        { path: 'scenes', component: NavigationFixturePage, title: I18N.scenes.title },
        { path: '**', component: NavigationFixturePage },
      ]);
      const config = TestBed.inject(GalleryStore).config as unknown as ReturnType<typeof signal>;
      config.set({ features: { show_albums: true } });
      const header = async (url: string) => {
        await router.navigateByUrl(url); fixture.detectChanges(); await fixture.whenStable(); fixture.detectChanges();
        return {
          icon: root.querySelector('[data-mobile-navigation] mat-icon')?.textContent?.trim(),
          brand: !!root.querySelector('[data-mobile-brand]'),
          title: root.querySelector('[data-mobile-page-title]')?.textContent?.trim() ?? null,
        };
      };
      expect(await header('/')).toEqual({ icon: 'menu', brand: false, title: I18N.nav.gallery });
      expect(await header('/stats')).toEqual({ icon: 'menu', brand: false, title: I18N.nav.stats });
      expect(await header('/album/17')).toEqual({ icon: 'menu', brand: false, title: I18N.nav.albums });
      expect(await header('/merge-suggestions')).toEqual({ icon: 'menu', brand: false, title: I18N.merge_suggestions.title });
      expect(await header('/scenes')).toEqual({ icon: 'menu', brand: false, title: I18N.scenes.title });
      config.set({ features: { show_albums: true, show_scenes: true } });
      expect(await header('/scenes')).toEqual({ icon: 'menu', brand: false, title: I18N.nav.scenes });
      expect(await header('/nowhere')).toEqual({ icon: 'menu', brand: false, title: 'Facet' });
      expect(root.querySelector('[data-mobile-navigation]')!.getAttribute('aria-label')).toBe(I18N.nav.navigation);
    });

    it('keeps the filter reset on a double-click of the phone gallery title', () => {
      const { root } = render(true);
      root.querySelector('[data-mobile-page-title]')!.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
      expect(TestBed.inject(GalleryStore).resetFilters).toHaveBeenCalled();
    });

    it('leaves the filters alone on a double-click of the phone title outside the gallery', async () => {
      const { fixture, root } = render(true);
      const router = TestBed.inject(Router);
      router.resetConfig([
        { path: '', component: NavigationFixturePage },
        { path: 'stats', component: NavigationFixturePage, title: I18N.stats.title },
      ]);
      await router.navigateByUrl('/stats'); fixture.detectChanges(); await fixture.whenStable(); fixture.detectChanges();
      root.querySelector('[data-mobile-page-title]')!.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
      expect(TestBed.inject(GalleryStore).resetFilters).not.toHaveBeenCalled();
    });

    it('lists Scenes right after Culling, as a tool, only while show_scenes is on', () => {
      const { fixture, root } = render(true);
      const store = TestBed.inject(GalleryStore).config as unknown as ReturnType<typeof signal>;
      const hrefs = () => Array.from(root.querySelectorAll<HTMLAnchorElement>('[data-destination-tabs] a')).map(a => a.getAttribute('href'));
      store.set({ features: { show_junk_sweep: true } });
      fixture.detectChanges();
      expect(hrefs()).not.toContain('/scenes');
      store.set({ features: { show_junk_sweep: true, show_scenes: true } });
      fixture.detectChanges();
      expect(hrefs().indexOf('/scenes')).toBe(hrefs().indexOf('/culling') + 1);
      const link = root.querySelector<HTMLAnchorElement>('[data-destination-tabs] a[href="/scenes"]')!;
      expect(link.classList.contains('!font-normal')).toBe(true);
      expect(link.querySelector('mat-icon')!.textContent!.trim()).toBe('movie_filter');
      expect(link.textContent).toContain(I18N.nav.scenes);
      expect(fixture.debugElement.query(By.css('[data-destination-tabs] a[href="/scenes"]')).injector.get(MatTooltip).message).toBe(I18N.nav.tooltips.scenes);
    });

    it('insets the page-actions bar and its first control 16px, with no extra margin on the control', async () => {
      const { fixture, root } = render(true);
      const router = TestBed.inject(Router);
      router.resetConfig([{ path: 'compare', component: NavigationFixturePage }]);
      await router.navigateByUrl('/compare'); fixture.detectChanges(); await fixture.whenStable(); fixture.detectChanges();
      const bar = root.querySelector<HTMLElement>('[data-page-actions]')!;
      expect(bar.classList.contains('!px-4')).toBe(true);
      expect(bar.classList.contains('!px-2')).toBe(false);
      expect(bar.querySelector('mat-form-field')!.classList.contains('ml-2')).toBe(false);
      const host = TestBed.createComponent(HeaderSlotHost);
      host.detectChanges();
      TestBed.inject(HeaderSlotService).set(host.componentInstance.slot());
      fixture.detectChanges();
      const wrapper = bar.querySelector<HTMLElement>('.overflow-x-clip')!;
      expect(wrapper.classList.contains('ml-2')).toBe(false);
    });

    describe('mobile bottom bars', () => {
      const open = async (url: string, edition = true) => {
        const view = render(edition);
        const router = TestBed.inject(Router);
        router.resetConfig([{ path: '**', component: NavigationFixturePage }]);
        await router.navigateByUrl(url); view.fixture.detectChanges(); await view.fixture.whenStable(); view.fixture.detectChanges();
        return view;
      };
      const button = (root: HTMLElement, key: string) => root.querySelector<HTMLElement>(`[aria-label="${key}"]`)!;
      const label = (root: HTMLElement, key: string) => button(root, key).querySelector('span.max-md\\:hidden')?.textContent?.trim() ?? null;

      it.each([['/albums', I18N.albums.filter_type], ['/persons', I18N.gallery.sort], ['/capsules', I18N.capsules.regenerate]])(
        'puts the %s bar on the shared 56px row', async (url, key) => {
          const { root } = await open(url);
          const row = button(root, key).parentElement!;
          for (const cls of ['flex', 'min-h-14', 'items-center', 'gap-1', 'px-2', 'py-1']) expect(row.classList.contains(cls)).toBe(true);
          expect(row.classList.contains('gap-0')).toBe(false);
          expect(root.querySelector('main')!.classList.contains('pb-15')).toBe(true);
          expect(root.querySelector('main')!.classList.contains('pb-14')).toBe(false);
        });

      it('labels the albums bar buttons from md and tells the filter and sort icons apart', async () => {
        const { root } = await open('/albums');
        expect(label(root, I18N.albums.filter_type)).toBe(I18N.albums.filter_type);
        expect(label(root, I18N.albums.sort_by)).toBe(I18N.albums.sort_by);
        expect(label(root, I18N.ui.filters.search)).toBe(I18N.ui.filters.search);
        expect(label(root, I18N.albums.create)).toBe(I18N.albums.create);
        const icon = (key: string) => button(root, key).querySelector('mat-icon')!.textContent!.trim();
        expect(icon(I18N.albums.filter_type)).not.toBe(icon(I18N.albums.sort_by));
      });

      it('labels the persons bar buttons from md, but not the two whose text is longer than 14 characters', async () => {
        const { root } = await open('/persons');
        expect(label(root, I18N.gallery.sort)).toBe(I18N.gallery.sort);
        expect(label(root, I18N.ui.filters.search)).toBe(I18N.ui.filters.search);
        expect(label(root, I18N.persons.show_hidden)).toBe(I18N.persons.show_hidden);
        expect(label(root, I18N.manage_persons.new_person)).toBe(I18N.manage_persons.new_person);
        expect(label(root, I18N.persons.merge_suggestions)).toBeNull();
      });

      it('lets a read-only user switch hidden people off again with a button that keeps the focus', async () => {
        const { fixture, root } = await open('/persons', false);
        expect(button(root, I18N.persons.show_hidden)).toBeNull();
        const filters = TestBed.inject(PersonsFiltersService);
        filters.showHidden.set(true); fixture.detectChanges();
        expect(button(root, I18N.manage_persons.new_person)).toBeNull();
        const toggle = button(root, I18N.persons.show_hidden);
        toggle.click(); fixture.detectChanges();
        expect(filters.showHidden()).toBe(false);
        expect(button(root, I18N.persons.show_hidden)).toBe(toggle);
      });

      it('keeps the capsules refresh button icon-only', async () => {
        const { root } = await open('/capsules');
        expect(label(root, I18N.capsules.regenerate)).toBeNull();
      });
    });

    it('removes authenticated navigation after logout', () => {
      const { fixture, root } = render(false);
      const auth = TestBed.inject(AuthService) as unknown as { isAuthenticated: ReturnType<typeof signal<boolean>> };
      expect(root.querySelector('[data-workspace-navigation]')).not.toBeNull();
      auth.isAuthenticated.set(false);
      fixture.detectChanges();
      expect(root.querySelector('[data-workspace-navigation]')).toBeNull();
    });

    it.each([['kept', 1], ['lost', 0]])('opens the history dialog after the lazy load only while edition is %s', async (state, opens) => {
      const { fixture } = render(true);
      const app = fixture.componentInstance as unknown as { openOrganizationHistory: () => Promise<void> };
      const dialog = TestBed.inject(MatDialog);
      const auth = TestBed.inject(AuthService) as unknown as { isEdition: ReturnType<typeof signal<boolean>> };
      const opening = app.openOrganizationHistory();
      if (state === 'lost') auth.isEdition.set(false);
      await opening;
      expect(dialog.open).toHaveBeenCalledTimes(opens);
    });

    it('opens the history dialog with its reason when Ctrl+Z leaves an old change alone', async () => {
      render(true);
      const dialog = TestBed.inject(MatDialog) as unknown as { open: ReturnType<typeof vi.fn> };
      const api = TestBed.inject(ApiService) as unknown as { post: ReturnType<typeof vi.fn> };
      api.post.mockReturnValue(throwError(() => ({ status: 412 })));
      document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true, bubbles: true, cancelable: true }));
      await vi.waitFor(() => expect(dialog.open).toHaveBeenCalledTimes(1));
      expect(api.post).toHaveBeenCalledWith('/organization_history/undo', {});
      expect(dialog.open.mock.calls[0][1]).toMatchObject({ data: { tooOld: true } });
    });

    it.each([[true, 1], [false, 0]])('tells open views to refetch after the history dialog closes when restored is %s', async (restored, notifies) => {
      const { root } = render(true);
      const dialog = TestBed.inject(MatDialog) as unknown as { open: ReturnType<typeof vi.fn> };
      dialog.open.mockReturnValue(historyRef(restored));
      const announced: string[][] = [];
      TestBed.inject(HistoryUndoService).reverted$.subscribe(paths => announced.push(paths));
      root.querySelector<HTMLButtonElement>(`header button[aria-label="${I18N.organization_history.title}"]`)!.click();
      await vi.waitFor(() => expect(dialog.open).toHaveBeenCalledTimes(1));
      await new Promise<void>(resolve => setTimeout(resolve, 0));
      expect(TestBed.inject(GalleryStore).notifyOrganizationRestored).toHaveBeenCalledTimes(notifies);
      expect(announced).toEqual(restored ? [['/a.jpg']] : []);
    });

    it.each([[true], [false]])('draws no edition accent underline on either header while edition is %s', (edition) => {
      const { root } = render(edition);
      const navigation = root.querySelector<HTMLElement>('[data-workspace-navigation]');
      expect(navigation).not.toBeNull();
      // The page-actions bar renders only on pages that project one; the navigation always does.
      for (const bar of [navigation!, root.querySelector<HTMLElement>('[data-page-actions]')].filter(found => found !== null)) {
        expect(bar.style.borderBottomColor).toBe('');
        expect(bar.classList.contains('!border-b-2')).toBe(false);
      }
    });

    it('makes the page scroller the containing block, so an absolutely placed sr-only label cannot stretch the document', () => {
      const { root } = render(true);
      expect(root.querySelector('main')!.classList.contains('relative')).toBe(true);
    });

    const menuLabels = (items: HTMLElement[]) => items.map(i => i.textContent!.replace(/\s+/g, ' ').trim());
    const openSubmenu = (fixture: ReturnType<typeof render>['fixture'], items: HTMLElement[], label: string) => {
      items.find(i => i.textContent!.includes(label))!.click();
      fixture.detectChanges();
      return Array.from(document.querySelectorAll<HTMLButtonElement>('.mat-mdc-menu-panel button[mat-menu-item]'));
    };

    it('orders the user menu Shortcuts, Help, Display, Jobs & diagnostics, Logout and calls the handlers', () => {
      const { fixture, root } = render(true, true, true);
      const app = fixture.componentInstance as unknown as { openKeymapDialog: () => void; openHelpDialog: () => void };
      const openKeymap = vi.spyOn(app, 'openKeymapDialog').mockImplementation(() => undefined);
      const openHelp = vi.spyOn(app, 'openHelpDialog').mockImplementation(() => undefined);
      const items = openUserMenu(fixture, root);
      const labels = menuLabels(items);
      expect(labels).toHaveLength(5);
      expect(labels[0]).toContain(I18N.shortcuts.keymap_title);
      expect(labels[1]).toContain(I18N.nav.help);
      expect(labels[2]).toContain(I18N.ui.display_menu);
      expect(labels[3]).toContain(I18N.ui.jobs_diagnostics);
      expect(labels[4]).toContain(I18N.auth.logout);
      expect(labels.some(l => l.includes(I18N.gallery.card_actions.title))).toBe(false);
      expect(labels.some(l => l.includes(I18N.gallery.review_progress.show_toggle))).toBe(false);
      items[0].click();
      expect(openKeymap).toHaveBeenCalledOnce();
      items[1].click();
      expect(openHelp).toHaveBeenCalledOnce();
    });

    it('nests language, dark mode and theme under Display', () => {
      const { fixture, root } = render(false);
      const items = openUserMenu(fixture, root);
      const sub = menuLabels(openSubmenu(fixture, items, I18N.ui.display_menu));
      expect(sub.some(l => l.includes(I18N.ui.switch_language))).toBe(true);
      expect(sub.some(l => l.includes(I18N.ui.light_mode))).toBe(true);
      expect(sub.some(l => l.includes(I18N.ui.theme))).toBe(true);
    });

    it('toggles the photo source information from Display', () => {
      try {
        const { fixture, root } = render(false);
        const preferences = TestBed.inject(PhotoReadoutPreferences);
        const item = () => openSubmenu(fixture, openUserMenu(fixture, root), I18N.ui.display_menu)
          .find(i => i.textContent!.includes(I18N.photo_detail.rendition.show_info))!;
        const toggle = item();
        expect(toggle.getAttribute('role')).toBe('menuitemcheckbox');
        expect(toggle.getAttribute('aria-checked')).toBe('true');
        toggle.click(); fixture.detectChanges();
        expect(preferences.visible()).toBe(false);
        expect(localStorage.getItem(PHOTO_READOUT_KEY)).toBe('false');
        expect(item().getAttribute('aria-checked')).toBe('false');
      } finally {
        localStorage.removeItem(PHOTO_READOUT_KEY);
      }
    });

    it.each([[true, false, false, true], [false, false, false, false],
      [true, true, false, false], [true, true, true, true]])(
      'limits diagnostics menu to installation administrators (%s/%s/%s)', (edition, multi, admin, visible) => {
        const { fixture, root } = render(edition, multi, admin);
        const items = openUserMenu(fixture, root);
        const hasJobs = items.some(i => i.textContent?.includes(I18N.ui.jobs_diagnostics));
        expect(hasJobs).toBe(edition || (multi && admin));
        if (!hasJobs) { expect(visible).toBe(false); return; }
        const sub = openSubmenu(fixture, items, I18N.ui.jobs_diagnostics);
        expect(sub.some(i => i.textContent?.includes(I18N.immich_diagnostics.title))).toBe(visible);
      },
    );

    it('omits Jobs & diagnostics when the user has no rights for any child', () => {
      const { fixture, root } = render(false);
      const items = openUserMenu(fixture, root);
      expect(menuLabels(items).some(l => l.includes(I18N.ui.jobs_diagnostics))).toBe(false);
    });

    it('carries a descriptive tooltip on a destination tab and the reset hint on Gallery', () => {
      const { fixture } = render(false);
      const message = (href: string) => fixture.debugElement
        .query(By.css(`[data-destination-tabs] a[href="${href}"]`)).injector.get(MatTooltip).message;
      expect(message('/persons')).toBe(I18N.nav.tooltips.persons);
      expect(message('/')).toBe(I18N.nav.gallery_tooltip);
    });

    it('marks Albums, not Gallery, current on /album/:id', async () => {
      const { fixture, root } = render(false);
      (TestBed.inject(GalleryStore).config as unknown as ReturnType<typeof signal>).set({ features: { show_albums: true } });
      const router = TestBed.inject(Router);
      router.resetConfig([{ path: '', component: NavigationFixturePage }, { path: 'album/:albumId', component: NavigationFixturePage }]);
      await router.navigateByUrl('/album/1'); fixture.detectChanges();
      expect(root.querySelector('[data-destination-tabs] a[href="/albums"]')!.getAttribute('aria-current')).toBe('page');
      expect(root.querySelector('[data-destination-tabs] a[href="/"]')!.getAttribute('aria-current')).toBeNull();
    });

    it('does not open a late diagnostics chunk after edition access is lost', async () => {
      const { fixture } = render(true);
      const app = fixture.componentInstance as unknown as { openImmichDiagnostics(): Promise<void> };
      const opening = app.openImmichDiagnostics();
      (TestBed.inject(AuthService).isEdition as ReturnType<typeof signal<boolean>>).set(false);
      await opening;
      expect(TestBed.inject(MatDialog).open).not.toHaveBeenCalled();
    });

    it.each(['openImmichDiagnostics', 'openOrganizationHistory', 'openProcessing', 'openShortcutsDialog', 'openCommandPalette', 'showConnectAssistantDialog'] as const)(
      'keeps the letters typed before the dialog of %s is there from the page', async action => {
        const { fixture } = render(true);
        const app = fixture.componentInstance as unknown as Record<typeof action, () => unknown>;
        const dialog = Object.assign(TestBed.inject(MatDialog), { openDialogs: [] }) as unknown as { open: Mock };
        dialog.open.mockReturnValue(closesWith());
        await expectKeysKept(() => app[action](), dialog.open);
      });

    const assistants = () => TestBed.inject(AssistantSwitchService) as unknown as ReturnType<typeof assistantSwitch>;
    const switchButton = (root: HTMLElement) => root.querySelector<HTMLButtonElement>('header [data-testid="assistant-switch"]');
    const switchItem = () => document.querySelector<HTMLButtonElement>('.mat-mdc-menu-panel [data-testid="assistant-switch-item"]');

    it('shows the assistant button, pressed while assistants may work, only to a session that may switch it', () => {
      const { fixture, root } = render(false);
      expect(switchButton(root)).toBeNull();
      assistants().mode.set('idle');
      fixture.detectChanges();
      expect(switchButton(root)!.getAttribute('aria-pressed')).toBe('false');
      expect(switchButton(root)!.getAttribute('aria-label')).toBe(I18N.assistant_access.label);
      assistants().mode.set('on');
      fixture.detectChanges();
      expect(switchButton(root)!.getAttribute('aria-pressed')).toBe('true');
      expect(switchButton(root)!.querySelectorAll('[aria-hidden="true"].rounded-full')).toHaveLength(1);
      assistants().mode.set('off');
      fixture.detectChanges();
      expect(switchButton(root)!.getAttribute('aria-pressed')).toBe('false');
    });

    it('has the same switch in the user menu, named after what it does', () => {
      const { fixture, root } = render(false);
      openUserMenu(fixture, root);
      expect(switchItem()).toBeNull();
      assistants().mode.set('on');
      assistants().actionKey.set(I18N.assistant_access.stop);
      fixture.detectChanges();
      expect(switchItem()!.textContent).toContain(I18N.assistant_access.stop);
      switchItem()!.click();
      expect(assistants().toggle).toHaveBeenCalledOnce();
    });

    it('switches with one press, and opens the Connect window only where this page cannot offer its tools', async () => {
      const { fixture, root } = render(false);
      const { mode, needsConnect, toggle } = assistants();
      const open = TestBed.inject(MatDialog).open as Mock;
      mode.set('idle');
      fixture.detectChanges();
      switchButton(root)!.click();
      expect(toggle).toHaveBeenCalledOnce();
      expect(open).not.toHaveBeenCalled();
      needsConnect.set(true);
      switchButton(root)!.click();
      await vi.waitFor(() => expect(open).toHaveBeenCalledOnce());
      expect(toggle).toHaveBeenCalledOnce();
    });

    it('stays focusable with its reason while the switch is locked', () => {
      const { fixture, root } = render(false);
      const { mode, disabled, tooltipKey } = assistants();
      mode.set('off');
      disabled.set(true);
      tooltipKey.set(I18N.assistant_access.locked);
      fixture.detectChanges();
      expect(switchButton(root)!.getAttribute('aria-disabled')).toBe('true');
      expect(switchButton(root)!.disabled).toBe(false);
      const tooltip = fixture.debugElement.query(By.css('header [data-testid="assistant-switch"]')).injector.get(MatTooltip);
      expect(tooltip.message).toBe(I18N.assistant_access.locked);
    });

    it("forgets this browser's choice when the user signs out", () => {
      const { fixture, root } = render(false, true);
      openUserMenu(fixture, root).at(-1)!.click();
      expect(assistants().forgetBrowser).toHaveBeenCalledOnce();
      expect(TestBed.inject(AuthService).logout).toHaveBeenCalledOnce();
    });

    it('puts Logout last in the menu', () => {
      const { fixture, root } = render(false, true);
      const items = openUserMenu(fixture, root);
      expect(items.at(-1)!.textContent).toContain(I18N.auth.logout);
    });

  });
  describe('copy version (user menu)', () => {
    afterEach(() => {
      Reflect.deleteProperty(navigator, 'clipboard');
      Reflect.deleteProperty(document, 'execCommand');
    });

    async function copy(config: Partial<ViewerConfig> | null, writeText = vi.fn(() => Promise.resolve())) {
      const open = vi.fn();
      const { app, mockStore } = createApp('/', [{ provide: MatSnackBar, useValue: { open } }]);
      // Interpolate like the real bundle ("Facet {version}"), so the copied text proves the version is in it.
      vi.mocked(TestBed.inject(I18nService).t).mockImplementation(
        (key: string, params?: Record<string, string | number>) => (params?.['version'] ? `Facet ${params['version']}` : key));
      (mockStore.config as unknown as { set(v: unknown): void }).set(config);
      Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
      await (app as unknown as { copyVersion(): Promise<void> }).copyVersion();
      return { write: writeText, open };
    }

    it('copies the version with the build and confirms', async () => {
      const { write, open } = await copy({ version: '1.28.0', build: 'local/win-test@cf81f0b8' });
      expect(write).toHaveBeenCalledWith('Facet 1.28.0 (local/win-test@cf81f0b8)');
      expect(open).toHaveBeenCalledWith(I18N.notifications.copied, '', { duration: 2000 });
    });

    it('copies the version alone when the server sends no build', async () => {
      const { write } = await copy({ version: '1.28.0' });
      expect(write).toHaveBeenCalledWith('Facet 1.28.0');
    });

    it('reports the failure when neither the clipboard nor the fallback copy works', async () => {
      Object.defineProperty(document, 'execCommand', { value: vi.fn(() => false), configurable: true });
      const { open } = await copy({ version: '1.28.0' }, vi.fn(() => Promise.reject(new Error('denied'))));
      expect(document.execCommand).toHaveBeenCalledWith('copy');
      expect(open).toHaveBeenCalledWith(I18N.ui.copy_failed, '', { duration: 3000 });
    });

    it('does nothing before the config has loaded', async () => {
      const { write, open } = await copy(null);
      expect(write).not.toHaveBeenCalled();
      expect(open).not.toHaveBeenCalled();
    });
  });
});
