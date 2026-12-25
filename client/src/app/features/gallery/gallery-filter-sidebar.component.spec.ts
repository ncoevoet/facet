import { GalleryViewControlsComponent } from './gallery-view-controls.component';
import { ADDITIONAL_FILTERS } from './gallery-metric-filters';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { signal, WritableSignal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { of } from 'rxjs';
import { MatSelect } from '@angular/material/select';
import { MatDialog } from '@angular/material/dialog';
import { MATERIAL_ANIMATIONS, provideNativeDateAdapter } from '@angular/material/core';
import { MatTooltip } from '@angular/material/tooltip';
import { By } from '@angular/platform-browser';
import { OverlayContainer } from '@angular/cdk/overlay';
import { GalleryStore } from './gallery.store';
import {
  GalleryFilterSidebarComponent, SECTION_ORDER, SidebarTabId, TAB_ICONS, TAB_IDS,
  SEGMENT_PATCHES, TAB_SECTIONS, UNIT_PANEL, loadActiveTab,
} from './gallery-filter-sidebar.component';
import { DEFAULT_FILTERS, GalleryFilters, activeFilterUnits, countActiveFilters } from './gallery-filters.util';
import { SCORE_PRESENCE_KEYS } from './score-presence.util';
import { I18N } from '../../core/i18n/keys';
import { I18nService } from '../../core/services/i18n.service';
import { AuthService } from '../../core/services/auth.service';
import { AlbumService } from '../../core/services/album.service';
import { showLibraryLists } from '../../../testing/library-lists';
import { expectKeysKept } from '../../../testing/page-keys';

describe('GalleryFilterSidebarComponent', () => {
  let component: GalleryFilterSidebarComponent;
  let mockStore: Record<string, unknown>;

  beforeEach(() => {
    localStorage.removeItem('facet_sidebar_tab');
    mockStore = {
      filters: signal({
        hide_details: true, hide_blinks: true, hide_bursts: true, hide_duplicates: true,
        hide_rejected: true, favorites_only: false, is_monochrome: false,
        hide_brackets: true, hide_panoramas: true, blinks_only: false, duplicates_only: false,
        show_rejected: false, review_status: '', manual_faces_need_review: false,
        camera: '', lens: '', tag: '', composition_pattern: '', person_id: '', person_match: 'all', tag_groups: '',
        min_score: '', max_score: '', min_aesthetic: '', max_aesthetic: '',
        min_face_quality: '', max_face_quality: '', min_composition: '', max_composition: '',
        min_sharpness: '', max_sharpness: '', min_exposure: '', max_exposure: '',
        min_color: '', max_color: '', min_contrast: '', max_contrast: '',
        min_noise: '', max_noise: '', min_dynamic_range: '', max_dynamic_range: '',
        min_face_count: '', max_face_count: '', min_eye_sharpness: '', max_eye_sharpness: '',
        min_face_sharpness: '', max_face_sharpness: '', min_face_ratio: '', max_face_ratio: '',
        min_face_confidence: '', max_face_confidence: '', min_quality_score: '', max_quality_score: '',
        min_topiq: '', max_topiq: '', min_power_point: '', max_power_point: '',
        min_leading_lines: '', max_leading_lines: '', min_isolation: '', max_isolation: '',
        min_saturation: '', max_saturation: '', min_luminance: '', max_luminance: '',
        min_histogram_spread: '', max_histogram_spread: '', min_star_rating: '', max_star_rating: '',
        min_iso: '', max_iso: '', min_aperture: '', max_aperture: '',
        min_focal_length: '', max_focal_length: '', date_from: '', date_to: '',
        search: '', type: '', sort: 'aggregate', sort_direction: 'DESC', page: 1, per_page: 64,
        similar_to: '', similarity_mode: 'visual', min_similarity: '70',
        semanticQuery: '', search_threshold: '', album_id: '',
        min_aesthetic_iaa: '', max_aesthetic_iaa: '',
        min_face_quality_iqa: '', max_face_quality_iqa: '',
        min_liqe: '', max_liqe: '',
        min_qrealign: '', max_qrealign: '',
        min_aesthetic_v25: '', max_aesthetic_v25: '',
        min_deqa: '', max_deqa: '',
        min_subject_sharpness: '', max_subject_sharpness: '',
        min_subject_prominence: '', max_subject_prominence: '',
        min_subject_placement: '', max_subject_placement: '',
        min_bg_separation: '', max_bg_separation: '',
        path_prefix: '',
      }),
      filterDrawerOpen: signal(true),
      reviewProgressVisible: signal(true), setReviewProgressVisible: vi.fn(),
      cameras: signal([]),
      lenses: signal([]),
      tags: signal([]),
      albumTags: signal<{ value: string; count: number }[]>([]),
      selectedTagIsAlbumTag: signal(false),
      tagsRevision: signal(0),
      persons: signal([]),
      types: signal([]), patterns: signal([]), colorTemps: signal([]), hueBuckets: signal([]),
      compositionPatterns: signal([]),
      metricRanges: signal({}),
      config: signal(null),
      activeFilterCount: signal(0),
      updateFilter: vi.fn(),
      updateFilterDebounced: vi.fn(),
      updateFilters: vi.fn(),
      resetFilters: vi.fn(),
      setFilterDrawerOpen: vi.fn(),
    };
    showLibraryLists(mockStore);

    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        GalleryFilterSidebarComponent,
        { provide: GalleryStore, useValue: mockStore },
        { provide: I18nService, useValue: { t: vi.fn((k: string) => k), currentLang: vi.fn(() => 'en'), translations: vi.fn(() => ({})) } },
        { provide: AuthService, useValue: { isEdition: vi.fn(() => false), identity: () => '0|', status: signal(null), token: null } },
        { provide: AlbumService, useValue: { list: vi.fn(() => of({ albums: [] })) } },
        { provide: MatDialog, useValue: { open: vi.fn() } },
      ],
    });
    component = TestBed.inject(GalleryFilterSidebarComponent);
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it.each(['openGpsFilterMap', 'openFolderPicker'] as const)('keeps the letters typed before the dialog of %s is there from the page', async action => {
    const open = vi.mocked(TestBed.inject(MatDialog).open).mockReturnValue({ afterClosed: () => of(undefined) } as never);
    await expectKeysKept(() => component[action](), open);
  });

  describe('folder lists', () => {
    const select = (patch: Record<string, string>) => {
      const store = (component as any).store;
      store.filters.set({ ...store.filters(), ...patch });
    };

    it('keeps a selected value that the folder list does not hold, without a count', () => {
      const store = (component as any).store;
      store.shownTags.set([{ value: 'beach', count: 3 }]);
      store.shownCameras.set([{ value: 'R5', count: 2 }]);
      select({ path_prefix: '/trip/', tag: 'snow', camera: 'R5', lens: 'RF 50', type: 'portrait',
        composition_pattern: 'cross', color_temp: 'warm', hue_bucket: 'red' });

      expect(component.tagOptions()).toEqual([{ value: 'beach', count: 3 }, { value: 'snow', count: null }]);
      expect(component.cameraOptions()).toEqual([{ value: 'R5', count: 2 }]);
      expect(component.lensOptions()).toEqual([{ value: 'RF 50', count: null }]);
      expect(component.typeOptions()).toEqual([{ value: 'portrait', count: null }]);
      expect(component.patternOptions()).toEqual([{ value: 'cross', count: null }]);
      expect(component.colorTempOptions()).toEqual([{ value: 'warm', count: null }]);
      expect(component.hueOptions()).toEqual([{ value: 'red', count: null }]);
    });

    it('keeps a chosen album tag in its own group, not in the content tags too', () => {
      const store = (component as any).store;
      store.shownTags.set([{ value: 'beach', count: 3 }]);
      store.shownAlbumTags.set([{ value: 'club/fair', count: 2 }]);
      store.selectedTagIsAlbumTag.set(true);
      select({ path_prefix: '/trip/', tag: 'club/fair' });
      expect(component.albumTagOptions()).toEqual([{ value: 'club/fair', count: 2 }]);
      expect(component.tagOptions()).toEqual([{ value: 'beach', count: 3 }]);

      select({ tag: 'club/picnic' });
      expect(component.albumTagOptions()).toEqual([{ value: 'club/fair', count: 2 }, { value: 'club/picnic', count: null }]);
      expect(component.tagOptions()).toEqual([{ value: 'beach', count: 3 }]);
    });

    it('adds nothing to the lists without a folder', () => {
      select({ tag: 'snow' });
      expect(component.tagOptions()).toEqual([]);
    });

    it('offers the folder persons and names a picked one from every known person', () => {
      const store = (component as any).store;
      store.shownPersons.set([{ id: 2, name: 'Bea', face_count: 1 }]);
      store.knownPersons = signal([{ id: 7, name: 'Al', face_count: 4 }, { id: 2, name: 'Bea', face_count: 1 }]);
      select({ person_id: '7' });

      expect(component.filteredPersons().map(p => p.id)).toEqual([2]);
      expect(component.selectedPersons().map(p => p.name)).toEqual(['Al']);
    });
  });

  it('counts measurement availability in the Quality tab even with no measured range', () => {
    expect(new Set((component as any).scorePresenceMetrics.map((metric: { minKey: string }) => metric.minKey))).toEqual(SCORE_PRESENCE_KEYS);
    (mockStore['filters'] as ReturnType<typeof signal<GalleryFilters>>).update(current => ({ ...current, score_presence: '{"min_sharpness":"missing_only"}' }));
    expect(component.tabActiveCounts()['quality']).toBe(1);
    expect(component.totalActiveCount()).toBe(1);
  });

  it('switches missing capture date and explicit bounds atomically', () => {
    component.onMissingDateChange(true);
    expect(mockStore['updateFilters']).toHaveBeenLastCalledWith({ no_capture_date: '1', date_from: '', date_to: '' });
    component.onDateChange('date_from', { value: new Date(2026, 10, 1) } as any);
    expect(mockStore['updateFilters']).toHaveBeenLastCalledWith({ date_from: '2026-11-01', no_capture_date: '' });
    component.onMissingDateChange(false);
    expect(mockStore['updateFilters']).toHaveBeenLastCalledWith({ no_capture_date: '' });
    expect(UNIT_PANEL['no_capture_date']).toBe('date');
  });

  it('pulls a reversed date range back into order instead of filtering everything out', () => {
    const filters = mockStore['filters'] as ReturnType<typeof signal<GalleryFilters>>;
    filters.update(current => ({ ...current, date_to: '2026-06-15' }));
    component.onDateChange('date_from', { value: new Date(2026, 10, 1) } as any);
    expect(mockStore['updateFilters']).toHaveBeenLastCalledWith({ date_from: '2026-11-01', date_to: '2026-11-01', no_capture_date: '' });

    filters.update(current => ({ ...current, date_from: '2026-11-01', date_to: '2026-11-01' }));
    component.onDateChange('date_to', { value: new Date(2026, 5, 1) } as any);
    expect(mockStore['updateFilters']).toHaveBeenLastCalledWith({ date_to: '2026-06-01', date_from: '2026-06-01', no_capture_date: '' });
  });

  describe('unavailable metrics (commercial mode)', () => {
    const ids = () => component.advancedFilterGroups().flatMap(g => g.filters.map(f => f.id));

    it('lists the extended-quality filters in default mode', () => {
      expect(ids()).toEqual(expect.arrayContaining(['liqe_range', 'aesthetic_iaa_range', 'face_quality_iqa_range']));
    });

    it('drops filters for hidden metrics but keeps the rest', () => {
      (mockStore['config'] as ReturnType<typeof signal<unknown>>).set({
        unavailable_metrics: ['liqe_score', 'aesthetic_iaa', 'face_quality_iqa'],
      });
      const shown = ids();
      expect(shown).not.toContain('liqe_range');
      expect(shown).not.toContain('aesthetic_iaa_range');
      expect(shown).not.toContain('face_quality_iqa_range');
      expect(shown).toContain('qrealign_range');
      expect(shown).toContain('face_quality_range');
    });

    it('does not count an active hidden filter in the section badge', () => {
      (mockStore['config'] as ReturnType<typeof signal<unknown>>).set({ unavailable_metrics: ['liqe_score'] });
      const filters = mockStore['filters'] as ReturnType<typeof signal<Record<string, unknown>>>;
      filters.update(f => ({ ...f, min_liqe: '4' }));
      expect(component.sectionActiveCounts()['gallery.sidebar.extended_quality']).toBe(0);
    });
  });

  describe('clampDef', () => {
    const scoreDef = {
      id: 'score_range', minKey: 'min_score', maxKey: 'max_score',
      sliderMin: 0, sliderMax: 10, step: 0.5,
    };

    it('clamps slider bounds to the data-driven range when no value is out of range', () => {
      const store = (component as any).store;
      store.metricRanges.set({ min_score: { min: 5, max: 9, buckets: [] } });
      store.filters.set({ ...store.filters(), min_score: '', max_score: '' });
      const clamped = (component as any).clampDef(scoreDef);
      expect(clamped.sliderMin).toBe(5);
      expect(clamped.sliderMax).toBe(9);
    });

    it('widens bounds so an active value below the data min stays reachable', () => {
      const store = (component as any).store;
      store.metricRanges.set({ min_score: { min: 5, max: 9, buckets: [] } });
      // A persisted/URL min of 2 sits below the data minimum of 5.
      store.filters.set({ ...store.filters(), min_score: '2', max_score: '' });
      const clamped = (component as any).clampDef(scoreDef);
      expect(clamped.sliderMin).toBeLessThanOrEqual(2); // not pinned to 5 — reachable
      expect(clamped.sliderMax).toBe(9);                // data max unchanged
    });
  });

  describe('filename search', () => {
    const input = (value: string) => ({ target: { value } }) as unknown as Event;

    afterEach(() => vi.useRealTimers());

    it('filters 400 ms after the last keystroke, once', () => {
      vi.useFakeTimers();
      const store = (component as any).store;
      component.onSidebarSearchChange(input('IMG'));
      component.onSidebarSearchChange(input('IMG_1'));
      vi.advanceTimersByTime(399);
      expect(store.updateFilter).not.toHaveBeenCalled();
      vi.advanceTimersByTime(1);
      expect(store.updateFilter).toHaveBeenCalledTimes(1);
      expect(store.updateFilter).toHaveBeenCalledWith('search', 'IMG_1');
    });

    it('cancels pending filename and semantic queries when the gallery parks', () => {
      vi.useFakeTimers();
      component.onSidebarSearchChange(input('pending filename'));
      component.onSemanticSearch(input('pending semantic'));
      component.cancelPendingSearch();
      vi.advanceTimersByTime(1000);
      expect(mockStore['updateFilter']).not.toHaveBeenCalled();

      component.onSidebarSearchChange(input('after returning'));
      vi.advanceTimersByTime(400);
      expect(mockStore['updateFilter']).toHaveBeenCalledExactlyOnceWith('search', 'after returning');
    });

    it('Enter commits at once and drops the pending debounce', () => {
      vi.useFakeTimers();
      const store = (component as any).store;
      component.onSidebarSearchChange(input('IMG'));
      component.onSidebarSearchCommit(input('IMG_2'));
      vi.advanceTimersByTime(1000);
      expect(store.updateFilter.mock.calls).toEqual([['search', 'IMG_2']]);
    });

    it('clearing semantic search cancels its pending query without cancelling the filename debounce', () => {
      vi.useFakeTimers();
      component.onSemanticSearch(input('new query'));
      component.onSidebarSearchChange(input('IMG'));
      component.clearSemanticSearch();
      vi.advanceTimersByTime(1000);
      expect(mockStore['updateFilter']).toHaveBeenCalledTimes(2);
      expect(mockStore['updateFilter']).toHaveBeenNthCalledWith(1, 'semanticQuery', '');
      expect(mockStore['updateFilter']).toHaveBeenNthCalledWith(2, 'search', 'IMG');
    });

    it('clearing the filename query cancels its debounce while preserving a pending semantic query', () => {
      vi.useFakeTimers();
      component.onSidebarSearchChange(input('IMG_2'));
      component.onSemanticSearch(input('sunset'));
      component.clearSidebarSearch();
      vi.advanceTimersByTime(1000);
      expect(mockStore['updateFilter']).toHaveBeenCalledTimes(2);
      expect(mockStore['updateFilter']).toHaveBeenNthCalledWith(1, 'search', '');
      expect(mockStore['updateFilter']).toHaveBeenNthCalledWith(2, 'semanticQuery', 'sunset');
    });

    it('a semantic keystroke does not cancel a pending filename update', () => {
      vi.useFakeTimers();
      const store = (component as any).store;
      component.onSidebarSearchChange(input('IMG'));
      component.onSemanticSearch(input('sunset'));
      vi.advanceTimersByTime(1000);
      expect(store.updateFilter).toHaveBeenCalledWith('search', 'IMG');
    });
  });

  describe('sectionActiveCounts', () => {
    it('returns 0 for all sections when no filters are active', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), hide_rejected: false });
      const counts = component.sectionActiveCounts();
      expect(counts['date']).toBe(0);
      expect(counts['content']).toBe(0);
      expect(counts['equipment']).toBe(0);
      expect(counts['refine']).toBe(0);
      expect(counts['gallery.sidebar.quality']).toBe(0);
      expect(counts['gallery.sidebar.face']).toBe(0);
    });

    it('counts date_from and date_to independently', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), date_from: '2024-01-01' });
      expect(component.sectionActiveCounts()['date']).toBe(1);
      mockStore.filters.set({ ...mockStore.filters(), date_to: '2024-12-31' });
      expect(component.sectionActiveCounts()['date']).toBe(2);
    });

    it('counts flat tags and hierarchy branches for Content, tag rules on their own and the pattern under Composition', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), tag: 'landscape' });
      expect(component.sectionActiveCounts()['content']).toBe(1);
      mockStore.filters.set({ ...mockStore.filters(), keyword_branch: '11111111-1111-4111-8111-111111111111' });
      expect(component.sectionActiveCounts()['content']).toBe(2);
      mockStore.filters.set({ ...mockStore.filters(), tag_groups: '{"any":["sea"]}' });
      expect(component.sectionActiveCounts()['content']).toBe(2);
      expect(component.sectionActiveCounts()['tag_rules']).toBe(1);
      mockStore.filters.set({ ...mockStore.filters(), composition_pattern: 'rule_of_thirds' });
      expect(component.sectionActiveCounts()['content']).toBe(2);
      expect(component.sectionActiveCounts()['gallery.sidebar.composition']).toBe(1);
      expect(component.totalActiveCount()).toBe(4);
    });

    it('counts camera and lens for equipment section', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), camera: 'Sony A7', lens: 'FE 85mm' });
      expect(component.sectionActiveCounts()['equipment']).toBe(2);
    });

    it('counts the file-type and Has RAW companion filters as equipment-section units', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), file_type: 'jpeg,raw', raw_companion: 'yes' });
      expect(component.sectionActiveCounts()['equipment']).toBe(2);
    });

    it('counts an active path_prefix for the folder section', () => {
      const mockStore = (component as any).store;
      expect(component.sectionActiveCounts()['folder']).toBe(0);
      mockStore.filters.set({ ...mockStore.filters(), path_prefix: '/photos/Family/' });
      expect(component.sectionActiveCounts()['folder']).toBe(1);
    });

    it('counts favorites_only and is_monochrome for refine, but not the default-on hide_rejected', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), favorites_only: true, is_monochrome: true, hide_rejected: true });
      expect(component.sectionActiveCounts()['refine']).toBe(2);
    });

    it('counts manual_faces_need_review once in the refine section', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), hide_rejected: false });
      const before = component.sectionActiveCounts()['refine'];
      mockStore.filters.set({ ...mockStore.filters(), manual_faces_need_review: true });
      expect(component.sectionActiveCounts()['refine']).toBe(before + 1);
    });

    it('counts active metric filters by min/max key', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), min_score: '7', min_aesthetic: '6' });
      expect(component.sectionActiveCounts()['gallery.sidebar.quality']).toBe(2);
    });

    it('counts a metric filter once even when both min and max are set', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), min_score: '5', max_score: '9' });
      expect(component.sectionActiveCounts()['gallery.sidebar.quality']).toBe(1);
    });
  });

  describe('onDynamicRangeChange', () => {
    const iaaFilter = {
      id: 'aesthetic_iaa_range', labelKey: 'gallery.aesthetic_iaa_range',
      helpKey: 'gallery.sidebar.metric_help.aesthetic_iaa_range',
      sectionKey: 'gallery.sidebar.extended_quality',
      minKey: 'min_aesthetic_iaa' as const, maxKey: 'max_aesthetic_iaa' as const,
      sliderMin: 0, sliderMax: 10, step: 0.5, spanWidth: 'w-16',
    };

    const isoFilter = {
      id: 'iso_range', labelKey: 'gallery.iso_range',
      helpKey: 'gallery.sidebar.metric_help.iso_range',
      sectionKey: 'gallery.sidebar.exposure_range',
      minKey: 'min_iso' as const, maxKey: 'max_iso' as const,
      sliderMin: 50, sliderMax: 25600, step: 50, spanWidth: 'w-20',
    };

    it('clears min filter at slider minimum', () => {
      const mockStore = (component as any).store;
      component.onDynamicRangeChange(iaaFilter, 'min', 0);
      expect(mockStore.updateFilterDebounced).toHaveBeenCalledWith('min_aesthetic_iaa', '');
    });

    it('redirects max to min when min is at default', () => {
      const mockStore = (component as any).store;
      component.onDynamicRangeChange(iaaFilter, 'max', 7.5);
      expect(mockStore.updateFilterDebounced).toHaveBeenCalledWith('min_aesthetic_iaa', '7.5');
    });

    it('clears max filter at slider maximum when min is set', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), min_aesthetic_iaa: '5' });
      component.onDynamicRangeChange(iaaFilter, 'max', 10);
      expect(mockStore.updateFilterDebounced).toHaveBeenCalledWith('max_aesthetic_iaa', '');
    });

    it('stores string value for non-boundary min', () => {
      const mockStore = (component as any).store;
      component.onDynamicRangeChange(iaaFilter, 'min', 6.5);
      expect(mockStore.updateFilterDebounced).toHaveBeenCalledWith('min_aesthetic_iaa', '6.5');
    });

    it('stores string value for non-boundary max when min is set', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), min_aesthetic_iaa: '3' });
      component.onDynamicRangeChange(iaaFilter, 'max', 7.5);
      expect(mockStore.updateFilterDebounced).toHaveBeenCalledWith('max_aesthetic_iaa', '7.5');
    });

    it('clears min at non-zero boundary (ISO 50)', () => {
      const mockStore = (component as any).store;
      component.onDynamicRangeChange(isoFilter, 'min', 50);
      expect(mockStore.updateFilterDebounced).toHaveBeenCalledWith('min_iso', '');
    });

    it('clears max at non-standard boundary (ISO 25600) when min is set', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), min_iso: '100' });
      component.onDynamicRangeChange(isoFilter, 'max', 25600);
      expect(mockStore.updateFilterDebounced).toHaveBeenCalledWith('max_iso', '');
    });
  });

  describe('folder filter', () => {
    it('clearFolderFilter empties path_prefix', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), path_prefix: '/photos/Family/' });
      component.clearFolderFilter();
      expect(mockStore.updateFilter).toHaveBeenCalledWith('path_prefix', '');
    });

    it('currentFolderName shows the last segment of the active prefix', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), path_prefix: '/photos/Family/2026/' });
      expect(component.currentFolderName()).toBe('2026');
    });
  });

  describe('semantic search threshold slider', () => {
    // Note: this suite tests the component's methods/computeds directly, the
    // same style every other describe block in this file uses -- the harness
    // never renders the template via fixture.createComponent/detectChanges,
    // so panel-visibility (@if show_semantic_search, pre-existing/unchanged)
    // is not exercised here either.
    beforeEach(() => {
      vi.useFakeTimers();
    });

    afterEach(() => {
      vi.useRealTimers();
    });

    it('searchThresholdValue mirrors the string filter as a number for the slider [value] binding', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), search_threshold: '12' });
      expect((component as any).searchThresholdValue()).toBe(12);
    });

    it('searchThresholdValue falls back to 0 when unseeded and config has not loaded', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), search_threshold: '' });
      mockStore.config.set(null);
      expect((component as any).searchThresholdValue()).toBe(0);
    });

    it('searchThresholdValue falls back to the config default (as a percent) when unseeded -- never a bare 0/blank readout while the server actually gates at its own default', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), search_threshold: '' });
      mockStore.config.set({ search_threshold_default: 0.05 });
      expect((component as any).searchThresholdValue()).toBe(5);
    });

    it('onSearchThresholdChange debounces the filter update by 400ms', () => {
      const mockStore = (component as any).store;
      component.onSearchThresholdChange(20);
      expect(mockStore.updateFilter).not.toHaveBeenCalled();

      vi.advanceTimersByTime(400);

      expect(mockStore.updateFilter).toHaveBeenCalledWith('search_threshold', '20');
    });

    it('the readout follows the drag immediately, rather than freezing for the debounce', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), search_threshold: '12' });

      component.onSearchThresholdChange(31);

      expect((component as any).searchThresholdValue()).toBe(31);
      expect(mockStore.updateFilter).not.toHaveBeenCalled();
    });

    it('drops the draft once the debounce fires, so the filter is the single source again', () => {
      const mockStore = (component as any).store;
      mockStore.filters.set({ ...mockStore.filters(), search_threshold: '12' });
      component.onSearchThresholdChange(31);

      vi.advanceTimersByTime(400);
      // The mock store never applies updateFilter, so the filter is still '12':
      // a draft that outlived the timeout would keep reading 31.
      expect((component as any).searchThresholdValue()).toBe(12);
    });

    it('a second drag replaces the draft rather than queueing a stale readout', () => {
      component.onSearchThresholdChange(31);
      vi.advanceTimersByTime(200);
      component.onSearchThresholdChange(44);

      expect((component as any).searchThresholdValue()).toBe(44);

      vi.advanceTimersByTime(400);

      expect((component as any).store.updateFilter).toHaveBeenCalledTimes(1);
      expect((component as any).store.updateFilter).toHaveBeenCalledWith('search_threshold', '44');
    });

    it('uses its own debounce timer, independent of the semantic-query search timer', () => {
      const mockStore = (component as any).store;
      const inputEvent = { target: { value: 'sunset' } } as unknown as Event;

      component.onSemanticSearch(inputEvent);
      component.onSearchThresholdChange(30);
      vi.advanceTimersByTime(400);

      expect(mockStore.updateFilter).toHaveBeenCalledWith('semanticQuery', 'sunset');
      expect(mockStore.updateFilter).toHaveBeenCalledWith('search_threshold', '30');
    });
  });

  describe('tabs: panel mapping', () => {
    const allPanels = () => TAB_IDS.flatMap(id => [...TAB_SECTIONS[id]]);

    it('lists every panel in exactly one tab', () => {
      const panels = allPanels();
      expect(new Set(panels).size).toBe(panels.length);
    });

    it('covers every metric section and every hand-written panel', () => {
      const panels = allPanels();
      for (const key of SECTION_ORDER) expect(panels, key).toContain(key);
      const handWritten = ['semantic', 'persons', 'date', 'content', 'tag_rules', 'albums', 'location', 'folder', 'equipment', 'refine', 'color_quality', 'view', 'score_presence'];
      expect(panels).toEqual(expect.arrayContaining(handWritten));
      expect(panels).toHaveLength(SECTION_ORDER.length + handWritten.length);
    });

    it('splits the panels into Find, Source, Quality, Technical and Subject, each listed in render order', () => {
      expect(TAB_IDS).toEqual(['find', 'source', 'review', 'quality', 'technical', 'subject', 'display']);
      expect(TAB_SECTIONS.find).toEqual(['semantic', 'content', 'tag_rules', 'persons', 'gallery.sidebar.moments']);
      expect(TAB_SECTIONS.source).toEqual(['date', 'location', 'folder', 'albums', 'equipment']);
      expect(TAB_SECTIONS.quality).toEqual(['gallery.sidebar.quality', 'gallery.sidebar.extended_quality', 'score_presence']);
      expect(TAB_SECTIONS.technical).toEqual(['gallery.sidebar.technical', 'gallery.sidebar.exposure_range', 'color_quality']);
      expect(TAB_SECTIONS.subject).toEqual(['gallery.sidebar.face', 'gallery.sidebar.composition', 'gallery.sidebar.saliency']);
      expect(TAB_SECTIONS.review).toEqual(['refine', 'gallery.sidebar.ratings']);
    });

    it('counts every filter control under a panel that a tab holds', () => {
      const panels = new Set(allPanels());
      for (const [unit, panel] of Object.entries(UNIT_PANEL)) expect(panels.has(panel), unit).toBe(true);
    });

    it('gives each tab its own icon', () => {
      expect(TAB_IDS.map(id => TAB_ICONS[id])).toEqual(['travel_explore', 'photo_library', 'rule', 'high_quality', 'tune', 'center_focus_strong', 'display_settings']);
    });
  });

  describe('tabs: active tab persistence', () => {
    it('defaults to find', () => {
      expect(component.activeTab()).toBe('find');
      expect(loadActiveTab()).toBe('find');
    });

    it('round-trips the selected tab through localStorage by id', () => {
      component.selectTab('subject');
      expect(localStorage.getItem('facet_sidebar_tab')).toBe('subject');
      expect(loadActiveTab()).toBe('subject');
      TestBed.resetTestingModule();
      TestBed.configureTestingModule({
        providers: [
        provideRouter([]),
          GalleryFilterSidebarComponent,
          { provide: GalleryStore, useValue: mockStore },
          { provide: I18nService, useValue: { t: vi.fn((k: string) => k), currentLang: vi.fn(() => 'en'), translations: vi.fn(() => ({})) } },
          { provide: AuthService, useValue: { isEdition: vi.fn(() => false), identity: () => '0|', status: signal(null), token: null } },
          { provide: AlbumService, useValue: { list: vi.fn(() => of({ albums: [] })) } },
          { provide: MatDialog, useValue: { open: vi.fn() } },
        ],
      });
      expect(TestBed.inject(GalleryFilterSidebarComponent).activeTab()).toBe('subject');
    });

    it('falls back to find for an id no tab has, including the retired metrics and browse tabs', () => {
      localStorage.setItem('facet_sidebar_tab', 'gone');
      expect(loadActiveTab()).toBe('find');
      localStorage.setItem('facet_sidebar_tab', 'metrics');
      expect(loadActiveTab()).toBe('find');
      localStorage.setItem('facet_sidebar_tab', 'browse');
      expect(loadActiveTab()).toBe('find');
    });

    it('forgets a half-typed person search when the tab changes', () => {
      component.sidebarPersonQuery.set('ali');
      component.selectTab('review');
      expect(component.sidebarPersonQuery()).toBe('');
    });
  });

  describe('tabs: unified active counts', () => {
    const setFilters = (patch: Record<string, unknown>) => {
      const filters = (component as any).store.filters;
      filters.set({ ...filters(), ...patch });
    };

    it('counts a min/max range once in its panel, its tab and the header', () => {
      setFilters({ min_score: '5', max_score: '9' });
      expect(component.sectionActiveCounts()['gallery.sidebar.quality']).toBe(1);
      expect(component.tabActiveCounts().quality).toBe(1);
      expect(component.tabActiveCounts().subject).toBe(0);
      expect(component.totalActiveCount()).toBe(1);
    });

    it('counts the location once however many of its keys are set', () => {
      setFilters({ gps_lat: '1', gps_lng: '2', gps_radius_km: '5' });
      expect(component.sectionActiveCounts()['location']).toBe(1);
      expect(component.totalActiveCount()).toBe(1);
    });

    it('makes each tab count the sum of its panels', () => {
      setFilters({
        camera: 'Sony', lens: 'FE', date_from: '2024-01-01', person_id: '1,2', semanticQuery: 'dog', path_prefix: '/a',
        favorites_only: true, min_star_rating: '3', min_score: '6', color_temp: 'warm', min_liqe: '2',
        min_face_quality: '4', min_composition: '5', max_composition: '8',
      });
      const panels = component.sectionActiveCounts();
      const tabs = component.tabActiveCounts();
      for (const id of TAB_IDS) {
        expect(tabs[id], id).toBe(TAB_SECTIONS[id].reduce((sum, panel) => sum + panels[panel], 0));
      }
      expect(tabs.find).toBe(2);
      expect(tabs.source).toBe(4);
      expect(tabs.review).toBe(2);
      expect(tabs.quality).toBe(2);
      expect(tabs.technical).toBe(1);
      expect(tabs.subject).toBe(2);
      expect(tabs.display).toBe(0);
    });

    it('adds the fixed-area controls (filename search, similar-to) to the header only', () => {
      setFilters({ camera: 'Sony', search: 'IMG', similar_to: '/a.jpg' });
      expect(component.fixedAreaCount()).toBe(2);
      expect(component.tabActiveCounts().source).toBe(1);
      expect(component.totalActiveCount()).toBe(3);
    });

    it('does not count the default-on hide toggles', () => {
      expect(component.totalActiveCount()).toBe(0);
    });

    it('agrees with the store-wide count the toolbar and the filter notice use', () => {
      setFilters({
        camera: 'Sony', min_score: '5', max_score: '9', gps_lat: '1', gps_lng: '2', gps_radius_km: '5',
        search: 'IMG', semanticQuery: 'dog', is_monochrome: true, min_topiq: '3', date_to: '2024-02-01',
      });
      const filters = (component as any).store.filters();
      expect(component.totalActiveCount()).toBe(countActiveFilters(filters));
      expect(component.totalActiveCount()).toBe(activeFilterUnits(filters).length);
    });

    it('puts every countable control in a panel, except the header-only filename search, similar-to and the slider-less TOPIQ range', () => {
      const every = Object.fromEntries(Object.entries(DEFAULT_FILTERS).map(([k, v]) => [k, typeof v === 'boolean' ? true : 'x']));
      const unmapped = activeFilterUnits(every as unknown as GalleryFilters).filter(unit => !UNIT_PANEL[unit]);
      expect(unmapped.sort()).toEqual(['search', 'similar_to', 'topiq']);
    });

    it('keeps a hidden metric\'s filter in the header count, so Reset can clear it, but out of every tab', () => {
      (mockStore['config'] as ReturnType<typeof signal<unknown>>).set({ unavailable_metrics: ['liqe_score'] });
      setFilters({ min_liqe: '5' });
      expect(component.totalActiveCount()).toBe(1);
      expect(TAB_IDS.reduce((sum, id) => sum + component.tabActiveCounts()[id], 0)).toBe(0);
    });
  });

  describe('tabs (rendered)', () => {
    let fixture: ComponentFixture<GalleryFilterSidebarComponent>;
    let store: Record<string, any>;
    const messages: Record<string, string> = {
      'gallery.sidebar.tabs.find': 'Find',
      'gallery.sidebar.tabs.source': 'Source',
      'gallery.sidebar.tabs.review': 'Review',
      'gallery.sidebar.tabs.quality': 'Quality',
      'gallery.sidebar.tabs.technical': 'Technical',
      'gallery.sidebar.tabs.subject': 'Subject',
      'gallery.sidebar.tabs.display': 'Display',
      'gallery.sidebar.tabs.active_count': '{label}, {count} active',
    };
    const translate = (key: string, vars?: Record<string, string | number>) =>
      Object.entries(vars ?? {}).reduce((text, [name, value]) => text.replace(`{${name}}`, String(value)), messages[key] ?? key);
    const links = () => Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('[mat-tab-link]')) as HTMLElement[];
    const settle = () => fixture.detectChanges();

    beforeEach(() => {
      TestBed.resetTestingModule();
      store = {
        ...mockStore,
        config: signal({ features: {} }),
        cardWidth: signal(220),
        colorTemps: signal([]),
        hueBuckets: signal([]),
        patterns: signal([]),
        types: signal([]),
        currentAlbum: signal(null),
        galleryMode: signal('grid'),
        gpsLocationName: signal(''),
        virtualScroll: signal(false),
        pinnedPaths: signal(null), slideshowActive: signal(false),
        setFilterDrawerOpen: vi.fn(), setUserSort: vi.fn(), resetDisplay: vi.fn(),
        previewCardWidth: vi.fn(),
        setCardWidth: vi.fn(),
        setGalleryMode: vi.fn(),
        setVirtualScroll: vi.fn(),
      };
      showLibraryLists(store);
      TestBed.configureTestingModule({
        providers: [
        provideRouter([]),
          provideNativeDateAdapter(),
          { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
          { provide: GalleryStore, useValue: store },
          { provide: I18nService, useValue: { t: vi.fn(translate), currentLang: vi.fn(() => 'en'), translations: vi.fn(() => ({})) } },
          { provide: AuthService, useValue: { isEdition: vi.fn(() => false), identity: () => '0|', status: signal(null), token: null } },
          { provide: AlbumService, useValue: { list: vi.fn(() => of({ albums: [] })) } },
          { provide: MatDialog, useValue: { open: vi.fn() } },
        ],
      });
      fixture = TestBed.createComponent(GalleryFilterSidebarComponent);
      settle();
    });

    const setFilters = (patch: Record<string, unknown>) => {
      store['filters'].set({ ...store['filters'](), ...patch });
      settle();
    };

    it('shows the file-type and Has RAW companion controls in Equipment even with no cameras or lenses', () => {
      store['cameras'] = signal([]); store['lenses'] = signal([]);
      fixture = TestBed.createComponent(GalleryFilterSidebarComponent); settle();
      fixture.componentInstance.selectTab('source'); fixture.componentInstance.onSectionToggle('equipment', true); settle();
      const root = fixture.nativeElement as HTMLElement;
      expect(root.querySelector('[data-test="file-type-filter"] mat-select[multiple]')).toBeTruthy();
      expect(root.querySelector('[data-test="raw-companion-filter"] mat-select')).toBeTruthy();
      expect(root.querySelector('#metric-help-file_type')).toBeTruthy();
      expect(root.querySelector('#metric-help-raw_companion')).toBeTruthy();
    });

    it('stores the file types and the Has RAW companion choice picked in the selects', () => {
      fixture.componentInstance.selectTab('source'); fixture.componentInstance.onSectionToggle('equipment', true); settle();
      const pick = (testId: string, value: unknown) =>
        fixture.debugElement.query(By.css(`[data-test="${testId}"] mat-select`)).triggerEventHandler('selectionChange', { value });
      pick('file-type-filter', ['jpeg', 'raw']);
      expect(store['updateFilter']).toHaveBeenCalledWith('file_type', 'jpeg,raw');
      pick('raw-companion-filter', 'no');
      expect(store['updateFilter']).toHaveBeenCalledWith('raw_companion', 'no');
    });

    it('selects the file types of a hand-written URL value', async () => {
      fixture.componentInstance.selectTab('source'); fixture.componentInstance.onSectionToggle('equipment', true);
      setFilters({ file_type: 'raw, JPEG' });
      await Promise.resolve(); settle();
      expect(fixture.nativeElement.querySelector('[data-test="file-type-filter"] .mat-mdc-select-value-text')?.textContent)
        .toBe('gallery.file_types.jpeg, gallery.file_types.raw');
    });

    it('explains the counts from a help icon button on the header row, in a popover', () => {
      const help = fixture.nativeElement.querySelector('app-context-help[data-count-help]') as HTMLElement;
      expect(help).toBeTruthy();
      expect(help.parentElement!.querySelector('[data-test="close"]')).toBeTruthy();
      const button = help.querySelector('button')!;
      expect(button.getAttribute('aria-label')).toBe('gallery.sidebar.count_scope');
      expect(button.querySelector('mat-icon')!.textContent!.trim()).toBe('help_outline');
      expect(button.getAttribute('aria-expanded')).toBe('false');
      button.click(); settle();
      expect(button.getAttribute('aria-expanded')).toBe('true');
      const overlay = TestBed.inject(OverlayContainer).getContainerElement();
      const text = overlay.querySelector('[data-context-help]')!.textContent!;
      expect(text).toContain('gallery.sidebar.count_scope_options');
      expect(text).toContain('gallery.sidebar.count_scope_types');
      expect(text).toContain('gallery.sidebar.count_scope_badges');
      expect(store['updateFilter']).not.toHaveBeenCalled();
      expect(store['updateFilters']).not.toHaveBeenCalled();
    });

    it('moves a pinned range into one shared section without changing its active value or duplicating IDs', async () => {
      component = fixture.componentInstance;
      component.selectTab('quality'); settle();
      component.filterQuery.set('score_range'); settle();
      // Search labels are translation keys in this fixture.
      const pin = () => fixture.nativeElement.querySelector('[data-pin-filter="score_range"]') as HTMLButtonElement;
      expect(pin()).not.toBeNull();
      pin().focus(); pin().click(); settle();
      expect(component.pinnedIds().has('score_range')).toBe(true);
      expect(store['updateFilter']).not.toHaveBeenCalled();
      expect(store['updateFilters']).not.toHaveBeenCalled();
      component.filterQuery.set(''); settle();
      expect(fixture.nativeElement.querySelectorAll('[data-metric="score_range"]')).toHaveLength(1);
      expect(fixture.nativeElement.querySelectorAll('#metric-help-score_range')).toHaveLength(1);
      expect(fixture.nativeElement.querySelector('[data-pinned-filters] [data-metric="score_range"]')).not.toBeNull();
      const pinsHelp = fixture.nativeElement.querySelector('[data-pinned-filters] app-context-help[data-pins-help]') as HTMLElement;
      expect(pinsHelp.parentElement!.textContent).toContain('gallery.sidebar.pins.title');
      expect(pinsHelp.querySelector('button')!.getAttribute('aria-label')).toBe('gallery.sidebar.pins.help');
      pinsHelp.querySelector('button')!.click(); settle();
      expect(TestBed.inject(OverlayContainer).getContainerElement().querySelector('[data-context-help]')!.textContent).toContain('gallery.sidebar.pins.hint');
      TestBed.inject(OverlayContainer).getContainerElement().querySelector<HTMLButtonElement>('header button')!.click(); settle();
      component.selectTab('find'); settle();
      expect(fixture.nativeElement.querySelectorAll('[data-metric="score_range"]')).toHaveLength(1);
      store['filters'].update((f: object) => ({ ...f, min_score: '6' })); settle();
      pin().focus(); pin().click(); settle();
      await fixture.whenStable(); settle();
      expect(component.activeTab()).toBe('quality');
      expect(component.pinnedIds().size).toBe(0);
      expect(store['filters']().min_score).toBe('6');
      expect(fixture.nativeElement.querySelectorAll('[data-metric="score_range"]')).toHaveLength(1);
      expect(pin().ownerDocument.activeElement).toBe(pin());
    });

    it('restores the Review rating owner and keyboard focus when unpinning personal stars', async () => {
      component = fixture.componentInstance;
      component.filterQuery.set('star_rating_range'); settle();
      const pin = () => fixture.nativeElement.querySelector('[data-pin-filter="star_rating_range"]') as HTMLButtonElement;
      pin().click(); settle(); component.filterQuery.set(''); component.selectTab('review'); settle();
      expect(fixture.nativeElement.querySelector('[data-row="rating"]')).toBeNull();
      expect(fixture.nativeElement.querySelectorAll('[data-metric="star_rating_range"]')).toHaveLength(1);
      store['filters'].update((f: object) => ({ ...f, min_star_rating: '3' })); settle();
      pin().focus(); pin().click(); settle(); await fixture.whenStable(); settle();
      const rating = fixture.nativeElement.querySelector('[data-row="rating"]') as HTMLButtonElement;
      expect(rating).not.toBeNull();
      expect(rating.ownerDocument.activeElement).toBe(rating);
      expect(fixture.nativeElement.querySelector('[data-metric="star_rating_range"]')).toBeNull();
      expect(store['filters']().min_star_rating).toBe('3');
    });

    it('never exposes pinned unavailable metrics and leaves their active criteria clearable', () => {
      component = fixture.componentInstance;
      const def = ADDITIONAL_FILTERS.find(def => def.id === 'liqe_range')!;
      component.togglePin(def); settle();
      expect(component.pinnedFilters().map(def => def.id)).toContain('liqe_range');
      store['filters'].update((f: object) => ({ ...f, min_liqe: '4' }));
      store['config'].set({ features: {}, unavailable_metrics: ['liqe_score'] }); settle();
      expect(component.pinnedFilters().map(def => def.id)).not.toContain('liqe_range');
      expect(fixture.nativeElement.querySelector('[data-metric="liqe_range"]')).toBeNull();
      expect(component.totalActiveCount()).toBeGreaterThan(0);
      expect(fixture.nativeElement.querySelector('[data-test="reset"]')).toBeNull();
    });

    it('offers a native ALL/ANY people group for read-only browsing without changing the selected IDs', () => {
      component = fixture.componentInstance;
      store['persons'].set([{ id: 1, name: 'Alice', face_count: 2 }, { id: 2, name: 'Bob', face_count: 2 }]);
      store['filters'].update((f: object) => ({ ...f, person_id: '1,2', person_match: 'all' }));
      component.selectTab('find'); component.onSectionToggle('persons', true); settle();
      const root = fixture.nativeElement as HTMLElement;
      // Scoped to the persons panel: the tag rule rows above it are comboboxes too.
      const personsPanel = [...root.querySelectorAll('mat-expansion-panel')]
        .find(panel => panel.querySelector('mat-panel-title')?.textContent?.includes('gallery.sidebar.persons'))!;
      const personInput = personsPanel.querySelector<HTMLInputElement>('input[role="combobox"]')!;
      const personLabel = root.querySelector<HTMLLabelElement>(`label[for="${personInput.id}"]`);
      expect(personLabel?.textContent).toContain('gallery.person');
      const all = root.querySelector<HTMLInputElement>('[data-person-match="all"]')!;
      const any = root.querySelector<HTMLInputElement>('[data-person-match="any"]')!;
      expect(all.checked).toBe(true); expect(any.checked).toBe(false);
      expect(any.disabled).toBe(false); any.click(); settle();
      expect(store['updateFilter']).toHaveBeenCalledExactlyOnceWith('person_match', 'any');
      expect(store['filters']().person_id).toBe('1,2');
      expect(component.sectionActiveCounts()['persons']).toBe(1);
    });

    it('renders measurement availability as a standard collapsible section with Material selects', () => {
      component = fixture.componentInstance;
      component.selectTab('quality'); settle();
      const root = fixture.nativeElement as HTMLElement;
      const panel = root.querySelector('mat-expansion-panel[data-section="score_presence"]') as HTMLElement;
      expect(panel).not.toBeNull();
      const header = panel.querySelector('mat-expansion-panel-header')!;
      expect(header.classList).toContain('!px-2');
      const icon = header.querySelector('mat-panel-title mat-icon')!;
      expect(icon.textContent?.trim()).toBe('fact_check');
      expect([...icon.classList]).toEqual(expect.arrayContaining(['!text-xl', '!w-5', '!h-5', '!leading-none', 'opacity-80']));
      expect(header.textContent).toContain('gallery.measurements.title');
      expect(header.querySelector('.bg-\\[var\\(--mat-sys-primary\\)\\]')).toBeNull();
      setFilters({ score_presence: '{"min_sharpness":"measured_only"}' });
      expect(header.querySelector('.bg-\\[var\\(--mat-sys-primary\\)\\]')?.textContent?.trim()).toBe('1');
      component.onSectionToggle('score_presence', true); settle();
      expect(panel.querySelector('select')).toBeNull();
      expect(panel.querySelectorAll('mat-form-field mat-select')).toHaveLength(2);
    });

    it('exposes selected hue and layout states to assistive technology', () => {
      component = fixture.componentInstance;
      store['hueBuckets'].set([{ value: 'red', count: 2 }, { value: 'blue', count: 3 }]);
      component.selectTab('technical'); component.onSectionToggle('color_quality', true); settle();
      const root = fixture.nativeElement as HTMLElement;
      const hues = () => Array.from(root.querySelectorAll<HTMLButtonElement>('[aria-label="gallery.hue"] button'));
      expect(hues().map(button => button.getAttribute('aria-pressed'))).toEqual(['false', 'false']);
      store['filters'].update((f: object) => ({ ...f, hue_bucket: 'red' })); settle();
      expect(hues().map(button => button.getAttribute('aria-pressed'))).toEqual(['true', 'false']);
      component.selectTab('display'); settle();
      const owner = TestBed.createComponent(GalleryViewControlsComponent);
      owner.detectChanges();
      fixture.componentRef.setInput('layoutControls', owner.componentInstance.sidebarLayoutControls()!); settle();
      const grid = root.querySelector('[aria-label="gallery.layout_grid"]')!;
      const mosaic = root.querySelector('[aria-label="gallery.layout_mosaic"]')!;
      expect([grid.getAttribute('aria-pressed'), mosaic.getAttribute('aria-pressed')]).toEqual(['true', 'false']);
      store['galleryMode'].set('mosaic'); settle();
      expect([grid.getAttribute('aria-pressed'), mosaic.getAttribute('aria-pressed')]).toEqual(['false', 'true']);
      const list = root.querySelector<HTMLButtonElement>('[data-gallery-layout="list"]')!;
      list.click(); expect(store['setGalleryMode']).toHaveBeenCalledWith('list');
      store['galleryMode'].set('list'); owner.detectChanges(); settle();
      expect(list.getAttribute('aria-pressed')).toBe('true');
      owner.destroy();
    });

    it('explains the person-group cap and refuses a stale autocomplete add at the limit', () => {
      component = fixture.componentInstance;
      const ids = Array.from({ length: 200 }, (_, i) => String(i + 1));
      store['filters'].update((f: object) => ({ ...f, person_id: ids.join(','), person_match: 'any' }));
      component.selectTab('find'); component.onSectionToggle('persons', true); settle();
      expect(fixture.nativeElement.querySelector('#person-filter-limit')).not.toBeNull();
      component.onSidebarPersonSelected({ option: { value: 201 } } as any);
      expect(store['updateFilter']).not.toHaveBeenCalled();
      expect(store['filters']().person_id).toBe(ids.join(','));
    });

    describe('tab bar', () => {
      it('exposes a labelled tablist of seven tabs with exactly the active one selected', () => {
        const nav = (fixture.nativeElement as HTMLElement).querySelector('nav[mat-tab-nav-bar]')!;
        expect(nav.getAttribute('aria-label')).toBe('gallery.sidebar.tabs.aria_label');
        expect(nav.getAttribute('role')).toBe('tablist');
        const tabs = Array.from(nav.querySelectorAll('[role="tab"]'));
        expect(tabs).toHaveLength(7);
        expect(tabs.map(t => t.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false', 'false', 'false', 'false', 'false']);
        expect((fixture.nativeElement as HTMLElement).querySelector('[role="tabpanel"]')).toBeTruthy();
      });

      it('moves the selection when a tab is clicked and stores it', () => {
        links()[1].click();
        settle();
        expect(fixture.componentInstance.activeTab()).toBe('source');
        expect(localStorage.getItem('facet_sidebar_tab')).toBe('source');
        expect(links().map(t => t.getAttribute('aria-selected'))).toEqual(['false', 'true', 'false', 'false', 'false', 'false', 'false']);
      });

      it('shows named tabs with icons, matching tooltips and accessible labels', () => {
        const items = links();
        expect(items.map(l => l.querySelector('mat-icon')!.textContent!.trim()))
          .toEqual(['travel_explore', 'photo_library', 'rule', 'high_quality', 'tune', 'center_focus_strong', 'display_settings']);
        const names = ['Find', 'Source', 'Review', 'Quality', 'Technical', 'Subject', 'Display'];
        const tooltips = fixture.debugElement.queryAll(By.css('[mat-tab-link]')).map(d => d.injector.get(MatTooltip).message);
        expect(tooltips).toEqual(names);
        expect(items.map(l => l.getAttribute('aria-label'))).toEqual(names);
        expect(items.map(link => link.querySelector('[data-filter-tab-label]')!.textContent!.trim())).toEqual(names);
      });

      it('keeps touch panning on every tooltip host the sidebar scrolls over, on every tab', () => {
        // A tooltip left on its default touch gestures sets touch-action: none on its host on a phone,
        // so a swipe starting there would not scroll the sidebar.
        const hosts = new Set<MatTooltip>();
        for (const tab of links()) {
          tab.click(); settle();
          for (const d of fixture.debugElement.queryAll(By.directive(MatTooltip))) hosts.add(d.injector.get(MatTooltip));
        }
        expect(hosts.size).toBeGreaterThan(links().length);
        expect([...hosts].filter(tip => tip.touchGestures !== 'off').map(tip => tip.message)).toEqual([]);
      });

      it('names a tab with its active count and puts the count on the icon as a corner badge', () => {
        setFilters({ camera: 'Sony', lens: 'FE' });
        const source = links()[1];
        expect(source.getAttribute('aria-label')).toBe('Source, 2 active');
        const badge = source.querySelector('[data-filter-tab-count]')!;
        expect(badge.textContent!.trim()).toBe('2');
        expect(badge.getAttribute('aria-hidden')).toBe('true');
        expect(links()[0].getAttribute('aria-label')).toBe('Find');
        expect(links()[0].querySelector('[data-filter-tab-count]')).toBeNull();
      });

      it('hides the tab bar while a filter query is typed', () => {
        fixture.componentInstance.filterQuery.set('sharp');
        settle();
        expect((fixture.nativeElement as HTMLElement).querySelector('nav[mat-tab-nav-bar]')).toBeNull();
      });

      it('finds a filter on any tab, says when nothing matches, and returns to the stored tab when cleared', () => {
        const host = fixture.nativeElement as HTMLElement;
        const quality = ADDITIONAL_FILTERS.find(d => TAB_SECTIONS.quality.includes(d.sectionKey))!;
        const subject = ADDITIONAL_FILTERS.find(d => TAB_SECTIONS.subject.includes(d.sectionKey))!;
        fixture.componentInstance.selectTab('find');
        settle();
        const stored = localStorage.getItem('facet_sidebar_tab');
        for (const def of [quality, subject]) {
          fixture.componentInstance.filterQuery.set(def.labelKey);
          settle();
          expect(host.querySelector(`[data-metric="${def.id}"]`), def.id).toBeTruthy();
          expect(host.textContent).not.toContain('gallery.sidebar.no_filters_match');
        }
        fixture.componentInstance.filterQuery.set('no-such-filter');
        settle();
        expect(host.querySelector('[data-metric]')).toBeNull();
        expect(host.textContent).toContain('gallery.sidebar.no_filters_match');
        fixture.componentInstance.filterQuery.set('');
        settle();
        expect(host.querySelector('nav[mat-tab-nav-bar]')).toBeTruthy();
        expect(fixture.componentInstance.activeTab()).toBe('find');
        expect(localStorage.getItem('facet_sidebar_tab')).toBe(stored);
      });
    });

    describe('active filters view', () => {
      const host = () => fixture.nativeElement as HTMLElement;
      const toggle = () => host().querySelector<HTMLButtonElement>('button[data-active-view]')!;
      const panelTitles = () => Array.from(host().querySelectorAll('mat-panel-title'))
        .map(t => Array.from(t.childNodes).filter(node => node.nodeType === Node.TEXT_NODE)
          .map(node => node.textContent).join('').trim());

      it('counts the active filters of the visible tabs on its icon toggle, beside Find a filter', () => {
        const badge = () => toggle().querySelector('.mat-badge-content')?.textContent?.trim() ?? '';
        expect(toggle().hasAttribute('mat-icon-button')).toBe(true);
        expect(toggle().textContent!.trim()).toBe('filter_list');
        expect(fixture.debugElement.query(By.css('button[data-active-view]')).injector.get(MatTooltip).message)
          .toBe('gallery.sidebar.active_view.show');
        expect(toggle().getAttribute('aria-pressed')).toBe('false');
        expect(toggle().getAttribute('aria-label')).toBe('gallery.sidebar.active_view.label');
        expect(badge()).toBe('');
        expect(toggle().parentElement!.querySelector('#filter-finder-input')).not.toBeNull();
        setFilters({ date_from: '2024-01-01', min_score: '5', min_face_quality: '4' });
        expect(badge()).toBe('3');
        expect(toggle().getAttribute('aria-label')).toBe('gallery.sidebar.active_view.label, 3 active');
        fixture.componentRef.setInput('portSettings', true);
        setFilters({ favorites_only: true });
        expect(fixture.componentInstance.activeViewCount()).toBe(3);
      });

      it('shows each panel with an active filter, open and in tab order, without storing that it opened them', () => {
        setFilters({ date_from: '2024-01-01', min_score: '5', min_face_quality: '4' });
        const before = { ...fixture.componentInstance.sectionStates() };
        toggle().click(); settle();
        expect(toggle().getAttribute('aria-pressed')).toBe('true');
        expect(panelTitles()).toEqual(['gallery.sidebar.date', 'gallery.sidebar.quality', 'gallery.sidebar.face']);
        const panels = Array.from(host().querySelectorAll('mat-expansion-panel'));
        expect(panels.every(panel => panel.classList.contains('mat-expanded'))).toBe(true);
        expect(links().map(link => link.getAttribute('aria-selected'))).not.toContain('true');
        fixture.componentInstance.onSectionToggle('gallery.sidebar.face', false);
        expect(fixture.componentInstance.sectionStates()).toEqual(before);
        expect(localStorage.getItem('facet_sidebar_tab')).toBeNull();
      });

      it('says when no filter is applied', () => {
        toggle().click(); settle();
        expect(host().querySelector('[data-active-view-empty]')!.textContent).toContain('gallery.sidebar.active_view.none');
        expect(host().querySelector('mat-expansion-panel')).toBeNull();
      });

      it('keeps a panel whose last filter is cleared until the view is left, so focus is not lost', () => {
        setFilters({ date_from: '2024-01-01', min_score: '5' });
        toggle().click(); settle();
        setFilters({ date_from: '' });
        expect(panelTitles()).toEqual(['gallery.sidebar.date', 'gallery.sidebar.quality']);
        toggle().click(); settle();
        toggle().click(); settle();
        expect(panelTitles()).toEqual(['gallery.sidebar.quality']);
      });

      it('does not claim that no filter is applied while only filters outside its tabs are set', () => {
        toggle().click(); settle();
        expect(fixture.componentInstance.activeViewEmptyKey()).toBe('gallery.sidebar.active_view.none');
        fixture.componentRef.setInput('portSettings', true);
        setFilters({ favorites_only: true });
        expect(fixture.componentInstance.activeViewPanels()).toEqual([]);
        expect(fixture.componentInstance.activeViewEmptyKey()).toBe('gallery.sidebar.active_view.elsewhere');
      });

      it('leaves the view when a tab is chosen, the current one included', () => {
        toggle().click(); settle();
        links()[0].click(); settle();
        expect(toggle().getAttribute('aria-pressed')).toBe('false');
        expect(fixture.componentInstance.activeTab()).toBe('find');
        expect(links()[0].getAttribute('aria-selected')).toBe('true');
        expect(panelTitles()).toContain('gallery.sidebar.persons');
      });
    });

    describe('tab content', () => {
      // The title text without its leading icon's ligature, which a title wrapped in its own
      // element is no longer separated from by whitespace.
      const titles = () => Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('mat-panel-title'))
        .map(t => Array.from(t.childNodes)
          .filter(node => node.nodeType !== Node.COMMENT_NODE && node.nodeName !== 'MAT-ICON')
          .map(node => node.textContent).join('').trim());

      it.each(['quality', 'technical', 'subject'] as const)('gives every %s metric row its own tooltip and slider description', tab => {
        const help = I18N.gallery.sidebar.metric_help as Record<string, string>;
        for (const def of ADDITIONAL_FILTERS) expect(help[def.id], def.id).toBe(def.helpKey);
        let checked = 0;
        fixture.componentInstance.selectTab(tab);
        settle();
        const definitions = new Map(ADDITIONAL_FILTERS.map(def => [def.id, def]));
        for (const rowEl of fixture.debugElement.queryAll(By.css('[data-metric]'))) {
          const def = definitions.get((rowEl.nativeElement as HTMLElement).dataset['metric']!);
          if (!def) continue;
          const tip = rowEl.query(By.directive(MatTooltip)).injector.get(MatTooltip);
          expect(tip.message, def.id).toBe(def.helpKey);
          expect(tip.position, def.id).toBe('left');
          expect(tip.showDelay, def.id).toBe(600);
          const description = (rowEl.nativeElement as HTMLElement).querySelector(`#metric-help-${def.id}`)!.textContent!.trim();
          expect(description, def.id).toBe(def.helpKey);
          for (const input of (rowEl.nativeElement as HTMLElement).querySelectorAll('input')) {
            expect(input.getAttribute('aria-describedby'), def.id).toBe(`metric-help-${def.id}`);
          }
          checked++;
        }
        if (tab === 'technical') {
          const labelTips = fixture.debugElement.queryAll(By.directive(MatTooltip))
            .filter(d => d.nativeElement.tagName === 'MAT-LABEL').map(d => d.injector.get(MatTooltip).message);
          expect(labelTips).toContain('gallery.sidebar.metric_help.quality_tier');
          expect((fixture.nativeElement as HTMLElement).querySelector('#metric-help-quality_tier')).toBeTruthy();
        }
        expect(checked).toBeGreaterThan(4);
      });

      it('renders only the active tab\'s panels', () => {
        const joined = () => titles().join('|');
        expect(joined()).toContain('gallery.sidebar.persons');
        expect(joined()).toContain('gallery.sidebar.moments');
        expect(joined()).not.toContain('gallery.sidebar.date');
        fixture.componentInstance.selectTab('source');
        settle();
        expect(joined()).toContain('gallery.sidebar.date');
        expect(joined()).not.toContain('gallery.sidebar.persons');
        fixture.componentInstance.selectTab('quality');
        settle();
        expect(joined()).toContain('gallery.sidebar.quality');
        expect(joined()).toContain('gallery.measurements.title');
        expect(joined()).not.toContain('gallery.sidebar.technical');
        expect(joined()).not.toContain('gallery.sidebar.color_quality');
        fixture.componentInstance.selectTab('technical');
        settle();
        expect(joined()).toContain('gallery.sidebar.technical');
        expect(joined()).toContain('gallery.sidebar.exposure_range');
        expect(joined()).toContain('gallery.sidebar.color_quality');
        expect(joined()).not.toContain('gallery.measurements.title');
        fixture.componentInstance.selectTab('subject');
        settle();
        expect(joined()).toContain('gallery.sidebar.face');
        expect(joined()).not.toContain('gallery.sidebar.moments');
        expect(joined()).not.toContain('gallery.sidebar.technical');
        fixture.componentInstance.selectTab('display');
        settle();
        expect(titles()).toHaveLength(0);
        expect((fixture.nativeElement as HTMLElement).querySelector('[data-section="view"]')).toBeTruthy();
      });

      const panelByTitle = (key: string) => Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('mat-expansion-panel'))
        .find(panel => panel.querySelector('mat-panel-title')!.textContent!.includes(key)) as HTMLElement | undefined;

      it('gives tag rules their own Find section, after Content, with a help button on its header row', () => {
        store['tags'].set([{ value: 'sea', count: 3 }]);
        settle();
        const order = titles();
        expect(order.indexOf('gallery.tag_groups.title')).toBe(order.indexOf('gallery.sidebar.content') + 1);
        const rules = panelByTitle('gallery.tag_groups.title')!;
        expect(rules.querySelector('app-tag-groups')).toBeTruthy();
        expect(panelByTitle('gallery.sidebar.content')!.querySelector('app-tag-groups')).toBeNull();
        const help = rules.previousElementSibling as HTMLElement;
        expect(help.matches('app-context-help[data-section-help="tag_rules"]')).toBe(true);
        expect(help.querySelector('button')!.getAttribute('aria-label')).toBe('gallery.tag_groups.help');
        help.querySelector('button')!.click(); settle();
        expect(TestBed.inject(OverlayContainer).getContainerElement().querySelector('[data-context-help]')!.textContent).toContain('gallery.tag_groups.hint');
      });

      it('lists the composition pattern in Subject, at the top of Composition, and no longer in Content', () => {
        store['patterns'].set([{ value: 'rule_of_thirds', count: 4 }]);
        settle();
        expect(panelByTitle('gallery.sidebar.content')!.textContent).not.toContain('gallery.composition_pattern');
        fixture.componentInstance.selectTab('subject');
        settle();
        const composition = panelByTitle('gallery.sidebar.composition')!;
        const select = composition.querySelector('mat-select')!;
        expect(select.closest('mat-form-field')!.querySelector('mat-label')!.textContent).toContain('gallery.composition_pattern');
        const firstMetric = composition.querySelector('[data-metric]')!;
        expect(select.compareDocumentPosition(firstMetric) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      });

      it('keeps the pattern select in Composition when every composition metric is unavailable', () => {
        store['patterns'].set([{ value: 'rule_of_thirds', count: 4 }]);
        store['config'].set({ features: {}, unavailable_metrics: ADDITIONAL_FILTERS.filter(d => d.sectionKey === 'gallery.sidebar.composition').map(d => d.minKey.replace(/^min_/, '')) });
        fixture.componentInstance.selectTab('subject');
        settle();
        const composition = panelByTitle('gallery.sidebar.composition')!;
        expect(composition.querySelector('[data-metric]')).toBeNull();
        expect(composition.querySelector('mat-select')).toBeTruthy();
      });

      it('explains every Display control in a tooltip', () => {
        store['config'].set({ features: {}, display: { thumbnail_slider: { min_px: 120, max_px: 400, step_px: 10 } } });
        fixture.componentInstance.selectTab('display');
        settle();
        const T = I18N.gallery.display_tips;
        const tip = (selector: string) => fixture.debugElement.query(By.css(selector)).injector.get(MatTooltip).message;
        const view = fixture.debugElement.query(By.css('[data-section="view"]'));
        const checkboxTips = view.queryAll(By.css('mat-checkbox')).map(box => box.injector.get(MatTooltip).message);
        expect(checkboxTips).toEqual([T.face_outlines, T.hide_details, T.fast_scrolling]);
        expect(tip('[data-card-actions]')).toBe(T.card_buttons);
        const sizeLabel = fixture.debugElement.query(By.css('[data-section="view-layout"] mat-slider')).parent!.children[0];
        expect(sizeLabel.injector.get(MatTooltip).message).toBe(T.thumbnail_size);
      });

      it('describes the focusable thumbnail slider and face-outline checkbox with the display tips', () => {
        store['config'].set({ features: {}, display: { thumbnail_slider: { min_px: 120, max_px: 400, step_px: 10 } } });
        fixture.componentInstance.selectTab('display');
        settle();
        const el = fixture.nativeElement as HTMLElement;
        const described = (control: Element | null) => (control!.getAttribute('aria-describedby') ?? '').split(' ').filter(Boolean)
          .map(id => el.ownerDocument.getElementById(id)?.textContent?.trim()).join(' ');
        expect(described(el.querySelector('input[matSliderThumb]'))).toBe(I18N.gallery.display_tips.thumbnail_size);
        expect(described(el.querySelector('[data-face-outline-toggle] input'))).toBe(I18N.gallery.display_tips.face_outlines);
      });

      it('resizes the thumbnails while the size slider moves, not only on release', () => {
        store['config'].set({ features: {}, display: { thumbnail_slider: { min_px: 120, max_px: 400, step_px: 10 } } });
        fixture.componentInstance.selectTab('display');
        settle();
        const thumb = (fixture.nativeElement as HTMLElement).querySelector<HTMLInputElement>('input[matSliderThumb]')!;
        thumb.value = '300';
        thumb.dispatchEvent(new Event('input'));
        expect(store['previewCardWidth']).toHaveBeenCalledWith(300);
        expect(store['setCardWidth']).not.toHaveBeenCalled();
        thumb.dispatchEvent(new Event('change'));
        expect(store['setCardWidth']).toHaveBeenCalledWith(300);
      });

      it('keeps the filename search reachable with / from every tab', () => {
        for (const id of TAB_IDS) {
          fixture.componentInstance.selectTab(id);
          settle();
          (document.activeElement as HTMLElement | null)?.blur();
          fixture.componentInstance.focusSearch();
          const input = (fixture.nativeElement as HTMLElement).querySelector('input[placeholder="gallery.search_placeholder"]');
          expect(input, id).toBeTruthy();
          expect(document.activeElement, id).toBe(input);
        }
      });
    });

    describe('header', () => {
      const header = () => (fixture.nativeElement as HTMLElement).querySelector('[data-test="active-count"]')!.parentElement!;

      it('puts the count badge right after the title, as its sibling', () => {
        setFilters({ camera: 'Sony' });
        const badge = (fixture.nativeElement as HTMLElement).querySelector('[data-test="active-count"]')!;
        const title = badge.previousElementSibling!;
        expect(title.textContent!.trim()).toBe('gallery.filters');
        expect(title.parentElement).toBe(badge.parentElement);
        expect(badge.textContent!.trim()).toBe('1');
      });

      it('keeps Close available without duplicating the collection Reset action', () => {
        setFilters({ camera: 'Sony' });
        expect(header().querySelector('[data-test="reset"]')).toBeNull();
        const close = header().querySelector('[data-test="close"]') as HTMLElement;
        expect(close.getAttribute('aria-label')).toBe('dialog.close');
        expect(close.querySelector('mat-icon')!.textContent!.trim()).toBe('close');
        expect(header().lastElementChild).toBe(close);
        close.click();
        expect(store['setFilterDrawerOpen']).toHaveBeenCalledWith(false);
      });

      it('shows no Reset and no badge without active filters, but keeps Close', () => {
        expect((fixture.nativeElement as HTMLElement).querySelector('[data-test="reset"]')).toBeNull();
        expect((fixture.nativeElement as HTMLElement).querySelector('[data-test="active-count"]')).toBeNull();
        expect((fixture.nativeElement as HTMLElement).querySelector('[data-test="close"]')).toBeTruthy();
      });
    });
  });

  describe('semantic search threshold slider (rendered)', () => {
    // The only block in this file that renders the template: the slider is Material
    // markup, so [value]/(valueChange) wiring and the aria attributes cannot be
    // reached through the component's methods alone.
    let fixture: ComponentFixture<GalleryFilterSidebarComponent>;
    let thumb: HTMLInputElement;

    beforeEach(() => {
      TestBed.resetTestingModule();
      const renderedStore = {
        ...mockStore,
        config: signal({ features: { show_semantic_search: true }, search_threshold_default: 0.05 }),
        cardWidth: signal(220),
        colorTemps: signal([]),
        hueBuckets: signal([]),
        patterns: signal([]),
        types: signal([]),
        currentAlbum: signal(null),
        galleryMode: signal('grid'),
        gpsLocationName: signal(''),
        virtualScroll: signal(false),
        pinnedPaths: signal(null), slideshowActive: signal(false),
        setFilterDrawerOpen: vi.fn(), setUserSort: vi.fn(), resetDisplay: vi.fn(),
        previewCardWidth: vi.fn(),
        setCardWidth: vi.fn(),
        setGalleryMode: vi.fn(),
        setVirtualScroll: vi.fn(),
      };
      showLibraryLists(renderedStore);

      TestBed.configureTestingModule({
        providers: [
        provideRouter([]),
          provideNativeDateAdapter(),
          // Tooltip hides wait for an animationend jsdom never fires unless animations are off.
          { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
          { provide: GalleryStore, useValue: renderedStore },
          { provide: I18nService, useValue: { t: vi.fn((k: string) => k), currentLang: vi.fn(() => 'en'), translations: vi.fn(() => ({})) } },
          { provide: AuthService, useValue: { isEdition: vi.fn(() => false), identity: () => '0|', status: signal(null), token: null } },
          { provide: AlbumService, useValue: { list: vi.fn(() => of({ albums: [] })) } },
          { provide: MatDialog, useValue: { open: vi.fn() } },
        ],
      });

      fixture = TestBed.createComponent(GalleryFilterSidebarComponent);
      fixture.detectChanges();
      thumb = fixture.nativeElement.querySelector('mat-slider input');
    });

    const showTab = (id: SidebarTabId) => {
      fixture.componentInstance.selectTab(id);
      fixture.detectChanges();
    };

    it('keeps literal tag rules reachable with empty catalogs and permits clearing invalid saved rules', () => {
      mockStore['types'] = signal([]); mockStore['tags'] = signal([]); mockStore['patterns'] = signal([]);
      TestBed.inject(GalleryStore).filters.update(filters => ({ ...filters, tag_groups: '{"any":false}' }));
      showTab('find');
      const editor = (fixture.nativeElement as HTMLElement).querySelector('app-tag-groups');
      expect(editor).toBeTruthy();
      expect(editor!.closest('mat-expansion-panel')!.querySelector('mat-panel-title')!.textContent).toContain('gallery.tag_groups.title');
      expect(editor!.querySelector('[role=alert]')!.textContent).toContain('gallery.tag_groups.invalid');
      editor!.querySelector<HTMLButtonElement>('[data-tag-rule-clear]')!.click();
      expect(mockStore['updateFilter']).toHaveBeenCalledWith('tag_groups', '');
    });

    it('opens Tag rules while rules are set, unless the user closed the section', () => {
      showTab('find');
      const panel = () => (fixture.nativeElement as HTMLElement).querySelector('app-tag-groups')!.closest('mat-expansion-panel')!;
      expect(panel().classList).not.toContain('mat-expanded');
      TestBed.inject(GalleryStore).filters.update(filters => ({ ...filters, tag_groups: '{"any":["sea"]}' }));
      fixture.detectChanges();
      expect(panel().classList).toContain('mat-expanded');
      expect(JSON.parse(localStorage.getItem('facet_sidebar_sections') ?? '{}')['tag_rules']).toBeUndefined();
      TestBed.inject(GalleryStore).filters.update(filters => ({ ...filters, tag_groups: '' }));
      fixture.detectChanges();
      expect(panel().classList).not.toContain('mat-expanded');
      TestBed.inject(GalleryStore).filters.update(filters => ({ ...filters, tag_groups: '{"any":["sea"]}' }));
      fixture.detectChanges();
      fixture.componentInstance.onTagRulesToggle(false);
      fixture.detectChanges();
      expect(panel().classList).not.toContain('mat-expanded');
      localStorage.removeItem('facet_sidebar_sections');
    });

    it('closes the tag-rule suggestion list when the gallery parks', () => {
      (mockStore['tags'] as WritableSignal<{ value: string; count: number }[]>).set([{ value: 'sea', count: 3 }]);
      showTab('find');
      const field = (fixture.nativeElement as HTMLElement).querySelector<HTMLInputElement>('[data-tag-rule-input]')!;
      field.focus();
      field.value = 'se'; field.dispatchEvent(new Event('input', { bubbles: true }));
      fixture.detectChanges();
      const overlay = TestBed.inject(OverlayContainer).getContainerElement();
      expect(overlay.querySelector('mat-option')).not.toBeNull();
      fixture.componentInstance.closeOverlays();
      fixture.detectChanges();
      expect(overlay.querySelector('mat-option')).toBeNull();
    });

    it('lists the advanced metric sections as top-level sections, with no wrapping panel', () => {
      const advanced = fixture.componentInstance.advancedFilterGroups();
      expect(advanced.length).toBeGreaterThan(0);
      for (const group of advanced) {
        showTab(TAB_IDS.find(id => TAB_SECTIONS[id].includes(group.sectionKey))!);
        const panels = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('mat-expansion-panel'));
        const panel = panels.find(el => el.querySelector('mat-panel-title')?.textContent?.includes(group.sectionKey));
        expect(panel, group.sectionKey).toBeDefined();
        expect(panel!.parentElement!.closest('mat-expansion-panel'), group.sectionKey).toBeNull();
      }
    });

    const row = (id: string) => (fixture.nativeElement as HTMLElement).querySelector(`[data-row="${id}"]`) as HTMLElement;
    const VALUES = 'gallery.sidebar.review.values.';
    const REVIEW_ROWS = ['decision', 'bursts', 'duplicates', 'blinks', 'brackets', 'panoramas', 'rejected', 'files'];
    const overlay = () => TestBed.inject(OverlayContainer).getContainerElement();
    const trigger = (id: string) => row(id) as HTMLButtonElement;
    const menuItems = () => Array.from(overlay().querySelectorAll('[role="menuitemradio"]')) as HTMLButtonElement[];
    const menuItem = (key: string) => menuItems().find(b => b.getAttribute('data-option') === key) as HTMLButtonElement;
    /** Opens the row's menu, as a user would, and returns its items. */
    const openMenu = (id: string) => {
      trigger(id).click();
      fixture.detectChanges();
      return menuItems();
    };
    /** Opens the row's menu and clicks the item for `key`. */
    const choose = (id: string, key: string) => {
      openMenu(id);
      menuItem(key).click();
      fixture.detectChanges();
    };
    const rowValue = (id: string) => trigger(id).querySelector('[data-value]')?.textContent?.trim();
    const toggleFilters = (patch: Record<string, unknown>) => {
      const filters = TestBed.inject(GalleryStore).filters;
      filters.update(current => ({ ...current, ...patch }));
      fixture.detectChanges();
    };

    it('renders the Review tab without any expansion panel', () => {
      showTab('review');
      expect((fixture.nativeElement as HTMLElement).querySelector('mat-expansion-panel')).toBeNull();
      expect((fixture.nativeElement as HTMLElement).querySelector('[data-section="review"]')).toBeTruthy();
    });

    it('lists the decision, then the sets, Rejected and Files, then Rating, as menu rows', () => {
      showTab('review');
      const ids = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('button[data-row][aria-haspopup="menu"]')).map(b => b.getAttribute('data-row'));
      expect(ids).toEqual([...REVIEW_ROWS, 'rating']);
    });

    it('shows the viewer defaults as the current value of every row, with nothing counted', () => {
      showTab('review');
      expect(rowValue('decision')).toBe(`${VALUES}all`);
      expect(rowValue('rejected')).toBe(`${VALUES}hidden`);
      expect(rowValue('bursts')).toBe(`${VALUES}best_frame`);
      expect(rowValue('duplicates')).toBe(`${VALUES}hidden`);
      expect(rowValue('blinks')).toBe(`${VALUES}hidden`);
      expect(rowValue('brackets')).toBe(`${VALUES}base_exposure`);
      expect(rowValue('panoramas')).toBe(`${VALUES}middle_frame`);
      expect(rowValue('files')).toBe(`${VALUES}on_disk`);
      expect(fixture.componentInstance.totalActiveCount()).toBe(0);
    });

    it('marks only the current option of an opened menu as checked', () => {
      showTab('review');
      toggleFilters({ hide_duplicates: false, duplicates_only: true });
      const items = openMenu('duplicates');
      expect(items.map(i => i.getAttribute('data-option'))).toEqual(['hide', 'all', 'only']);
      expect(items.map(i => i.getAttribute('aria-checked'))).toEqual(['false', 'false', 'true']);
      expect(items.map(i => i.querySelector('mat-icon')!.classList.contains('invisible'))).toEqual([true, true, false]);
    });

    const PATCH_CASES = Object.entries(SEGMENT_PATCHES)
      .flatMap(([id, options]) => Object.entries(options).map(([key, patch]) => [id, key, patch] as const));

    it.each(PATCH_CASES)('writes the %s=%s keys, and the row reads that value back', (id, key, patch) => {
      showTab('review');
      choose(id, key);
      expect(mockStore['updateFilters']).toHaveBeenLastCalledWith(patch);
      toggleFilters(patch);
      expect(fixture.componentInstance.reviewRows().find(r => r.id === id)!.value).toBe(key);
    });

    it.each([
      ['duplicates', { hide_duplicates: false, duplicates_only: true }, { hide_duplicates: true, duplicates_only: false }],
      ['blinks', { hide_blinks: false, blinks_only: true }, { hide_blinks: true, blinks_only: false }],
    ] as const)('lets Hide and Only exclude each other on %s', (id, onlyState, hidePatch) => {
      showTab('review');
      toggleFilters(onlyState);
      expect(rowValue(id)).toBe(`${VALUES}only_these`);
      choose(id, 'hide');
      expect(mockStore['updateFilters']).toHaveBeenLastCalledWith(hidePatch);
    });

    it('reads a stale Hide plus Only as Only, as the server treats it', () => {
      showTab('review');
      toggleFilters({ hide_blinks: true, blinks_only: true });
      expect(rowValue('blinks')).toBe(`${VALUES}only_these`);
    });

    it('counts showing trashed or moved photos as an active filter', () => {
      showTab('review');
      toggleFilters({ file_state: 'gone' });
      expect(rowValue('files')).toBe(`${VALUES}gone`);
      expect(fixture.componentInstance.totalActiveCount()).toBe(1);
    });

    it('counts a row once when it is off its default, and not for a hide toggle', () => {
      showTab('review');
      toggleFilters({ blinks_only: true, hide_blinks: false, hide_bursts: false });
      expect(fixture.componentInstance.totalActiveCount()).toBe(1);
    });

    it.each([
      ['undecided', 'undecided'], ['kept', 'kept'], ['rejected', 'rejected'],
    ] as const)('sets the decision to %s, freezes the rejected row, and thaws it after All', (value, key) => {
      showTab('review');
      expect(trigger('rejected').getAttribute('aria-disabled')).toBeNull();
      choose('decision', key);
      expect(mockStore['updateFilter']).toHaveBeenLastCalledWith('review_status', value);
      toggleFilters({ review_status: value });
      expect(rowValue('decision')).toBe(`${VALUES}${key}`);
      expect(trigger('rejected').getAttribute('aria-disabled')).toBe('true');
      // Still focusable, so its tooltip can say why it is locked.
      expect(trigger('rejected').disabled).toBe(false);
      choose('decision', 'all');
      expect(mockStore['updateFilter']).toHaveBeenLastCalledWith('review_status', '');
      toggleFilters({ review_status: '' });
      expect(trigger('rejected').getAttribute('aria-disabled')).toBeNull();
    });

    it('locks the rejected row as Shown while Files is Gone from disk, and frees it after', () => {
      showTab('review');
      toggleFilters({ file_state: 'gone' });
      expect(trigger('rejected').getAttribute('aria-disabled')).toBe('true');
      expect(rowValue('rejected')).toBe(`${VALUES}shown`);
      toggleFilters({ file_state: '' });
      expect(trigger('rejected').getAttribute('aria-disabled')).toBeNull();
      expect(rowValue('rejected')).toBe(`${VALUES}hidden`);
    });

    it('locks the rejected row as Shown while Files is All, with its own reason, and frees it after', () => {
      showTab('review');
      toggleFilters({ file_state: 'all' });
      expect(trigger('rejected').getAttribute('aria-disabled')).toBe('true');
      expect(rowValue('rejected')).toBe(`${VALUES}shown`);
      expect(fixture.componentInstance.reviewRows().find(r => r.id === 'rejected')!.lockedKey)
        .toBe('gallery.sidebar.review.rejected_locked_all');
      toggleFilters({ file_state: 'gone' });
      expect(fixture.componentInstance.reviewRows().find(r => r.id === 'rejected')!.lockedKey)
        .toBe('gallery.sidebar.review.rejected_locked_gone');
      toggleFilters({ file_state: '' });
      expect(trigger('rejected').getAttribute('aria-disabled')).toBeNull();
      expect(rowValue('rejected')).toBe(`${VALUES}hidden`);
    });

    it.each(['gone', 'all'])('choosing Files %s also clears show_rejected, so Shown is not locked over Only rejected', value => {
      showTab('review');
      toggleFilters({ show_rejected: true, hide_rejected: false });
      expect(rowValue('rejected')).toBe(`${VALUES}only_rejected`);
      choose('files', value);
      expect(mockStore['updateFilters']).toHaveBeenLastCalledWith({ file_state: value, show_rejected: false });
    });

    it('names the current value in every row trigger, so a screen reader hears "label: value"', () => {
      vi.mocked(TestBed.inject(I18nService).t).mockImplementation((k: string, vars?: Record<string, string | number>) =>
        k.endsWith('review.value_aria') ? `${vars!['label']}: ${vars!['value']}` : k);
      showTab('review');
      toggleFilters({ hide_bursts: false });
      expect(trigger('bursts').getAttribute('aria-label')).toBe(`gallery.sidebar.review.bursts: ${VALUES}all_frames`);
      expect(trigger('rejected').getAttribute('aria-label')).toBe(`gallery.sidebar.review.rejected: ${VALUES}hidden`);
      for (const id of REVIEW_ROWS) expect(trigger(id).getAttribute('aria-haspopup'), id).toBe('menu');
    });

    it.each(REVIEW_ROWS)('gives every %s menu item a title, a description line and a left-hand tooltip with the same description', id => {
      showTab('review');
      const items = openMenu(id);
      expect(items.length).toBeGreaterThanOrEqual(2);
      const descriptions = items.map(item => {
        const lines = Array.from(item.querySelectorAll('span.flex-col > span')).map(l => l.textContent!.trim());
        expect(lines[0], 'title').toMatch(/^gallery\.sidebar\.review\.values\.\w+$/);
        expect(lines[1], 'description').toMatch(/^gallery\.sidebar\.review\.desc\.\w+$/);
        return lines[1];
      });
      const tips = fixture.debugElement.queryAll(By.css('[role="menuitemradio"]')).map(d => d.injector.get(MatTooltip));
      expect(tips.map(t => t.message)).toEqual(descriptions);
      for (const tip of tips) {
        expect(tip.position).toBe('left');
        expect(tip.showDelay).toBe(600);
      }
    });

    it('gives every row, the rating button and toggle a tooltip', () => {
      vi.mocked(TestBed.inject(AuthService).isEdition).mockReturnValue(true);
      showTab('review');
      const section = (fixture.nativeElement as HTMLElement).querySelector('[data-section="review"]') as HTMLElement;
      const rowTips = fixture.debugElement.queryAll(By.css('button[data-row]:not([data-row="rating"])[aria-haspopup="menu"]')).map(d => d.injector.get(MatTooltip));
      expect(rowTips).toHaveLength(REVIEW_ROWS.length);
      for (const tip of rowTips) {
        expect(tip.message).toMatch(/^gallery\.sidebar\.refine_help\.\w+$/);
        expect(tip.position).toBe('left');
      }
      const ratingTip = fixture.debugElement.query(By.css('button[data-row="rating"]')).injector.get(MatTooltip);
      expect(ratingTip.message).toBe('gallery.sidebar.review.rating_help');
      expect(ratingTip.position).toBe('left');
      const toggles = fixture.debugElement.queryAll(By.css('[data-toggle]'));
      expect(toggles.map(d => d.nativeElement.getAttribute('data-toggle'))).toEqual(['favorites_only', 'is_monochrome', 'manual_faces_need_review']);
      for (const toggle of toggles) {
        const tip = toggle.injector.get(MatTooltip);
        expect(tip.message).toMatch(/^gallery\.sidebar\.refine_help\.\w+$/);
        expect(tip.position).toBe('left');
      }
      const select = fixture.debugElement.queryAll(By.directive(MatSelect)).filter(d => section.contains(d.nativeElement));
      expect(select.map(d => d.injector.get(MatTooltip).message)).toEqual(['gallery.sidebar.refine_help.sequence_override']);
      expect(select[0].nativeElement.closest('mat-form-field').classList.contains('mat-form-field-appearance-outline')).toBe(true);
    });

    const ratingButton = () => fixture.nativeElement.querySelector('button[data-row="rating"]') as HTMLButtonElement;
    const ratingValue = () => ratingButton().querySelector('[data-value]')!.textContent!.trim();

    it('lists the rating row, then the favorites and monochrome checkboxes, each labelled', () => {
      showTab('review');
      const quick = row('quick');
      expect(quick.firstElementChild!.textContent!.trim()).toBe('gallery.sidebar.review.quick');
      expect(Array.from(quick.querySelectorAll('[data-row], [data-toggle]')).map(e => e.getAttribute('data-row') ?? e.getAttribute('data-toggle')))
        .toEqual(['rating', 'favorites_only', 'is_monochrome']);
      expect(quick.querySelector('[data-toggle="favorites_only"]')!.textContent).toContain('gallery.favorites_only');
      expect(quick.querySelector('[data-toggle="is_monochrome"]')!.textContent).toContain('gallery.monochrome_only');
    });

    it('shows an empty star and Any while the rating is off', () => {
      showTab('review');
      expect(ratingButton().querySelector('mat-icon')!.textContent!.trim()).toBe('star_border');
      expect(ratingValue()).toBe('gallery.sidebar.review.rating_any');
    });

    it.each([
      ['any', { min_star_rating: '', max_star_rating: '' }],
      ['3', { min_star_rating: '3', max_star_rating: '' }],
      ['5', { min_star_rating: '5', max_star_rating: '' }],
      ['zero', { min_star_rating: '', max_star_rating: '0' }],
    ] as const)('sets both bounds from the %s menu entry', async (option, bounds) => {
      showTab('review');
      toggleFilters({ min_star_rating: '2', max_star_rating: '4' });
      await openMenu('rating');
      expect(menuItems().map(i => i.getAttribute('data-option'))).toEqual(['any', '1', '2', '3', '4', '5', 'zero']);
      menuItem(option).click();
      expect(mockStore['updateFilters']).toHaveBeenLastCalledWith(bounds);
    });

    it('checks the entry matching the bounds, and none for a range a link set', async () => {
      showTab('review');
      toggleFilters({ min_star_rating: '3', max_star_rating: '' });
      expect(ratingButton().querySelector('mat-icon')!.textContent!.trim()).toBe('star');
      expect(ratingValue()).toBe('gallery.sidebar.review.rating_min');
      expect(fixture.componentInstance.sectionActiveCounts()['gallery.sidebar.ratings']).toBe(1);
      await openMenu('rating');
      expect(menuItems().filter(i => i.getAttribute('aria-checked') === 'true').map(i => i.getAttribute('data-option'))).toEqual(['3']);
      toggleFilters({ min_star_rating: '2', max_star_rating: '4' });
      expect(ratingValue()).toBe('gallery.sidebar.review.rating_range');
      expect(menuItems().filter(i => i.getAttribute('aria-checked') === 'true')).toHaveLength(0);
      toggleFilters({ min_star_rating: '0', max_star_rating: '0' });
      expect(ratingValue()).toBe('gallery.zero_stars');
    });

    it('toggles favorites and monochrome as checkboxes', () => {
      showTab('review');
      const fav = fixture.nativeElement.querySelector('[data-toggle="favorites_only"] input') as HTMLInputElement;
      expect(fav.checked).toBe(false);
      fav.click();
      expect(mockStore['updateFilter']).toHaveBeenLastCalledWith('favorites_only', true);
      toggleFilters({ favorites_only: true });
      expect(fav.checked).toBe(true);
      fav.click();
      expect(mockStore['updateFilter']).toHaveBeenLastCalledWith('favorites_only', false);
    });

    it('puts the filename Search first under the header and Find a filter just above the tab bar', () => {
      const html = fixture.nativeElement as HTMLElement;
      const search = html.querySelector('input[placeholder="gallery.search_placeholder"]')!;
      const find = html.querySelector('input[placeholder="gallery.sidebar.find_filter"]')!;
      const nav = html.querySelector('nav[mat-tab-nav-bar]')!;
      const header = html.querySelector('[data-test="close"]')!;
      const order = (a: Element, b: Element) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
      expect(order(header, search)).toBe(true);
      expect(order(search, find)).toBe(true);
      expect(order(find, nav)).toBe(true);
    });

    it('offers face naming in People with no people and semantic search disabled', () => {
      TestBed.inject(GalleryStore).config.update(config => config ? {
        ...config, features: { ...config.features, show_semantic_search: false },
      } : config);
      fixture.detectChanges();
      const controls = Array.from(fixture.nativeElement.querySelectorAll('mat-checkbox')) as HTMLElement[];
      const control = controls.find(el => el.textContent?.includes('gallery.faces_need_names'))!;
      expect(control).toBeTruthy();
      expect(control.closest('mat-expansion-panel')?.textContent).toContain('gallery.sidebar.persons');
      (control.querySelector('input') as HTMLInputElement).click();
      expect(mockStore['updateFilter']).toHaveBeenCalledWith('faces_need_names', true);
    });

    it.each([false, true])('renders the manual-face review toggle only for edition (edition=%s)', edition => {
      const auth = TestBed.inject(AuthService);
      vi.mocked(auth.isEdition).mockReturnValue(edition);
      showTab('review');
      const control = fixture.nativeElement.querySelector('[data-toggle="manual_faces_need_review"]') as HTMLElement | null;
      expect(!!control).toBe(edition);
      if (control) {
        expect(control.tagName).toBe('MAT-CHECKBOX');
        (control.querySelector('input') as HTMLInputElement).click();
        expect(mockStore['updateFilter']).toHaveBeenCalledWith('manual_faces_need_review', true);
      }
    });

    it.each([false, true])('describes face naming using actions available in edition=%s', edition => {
      const auth = TestBed.inject(AuthService);
      vi.mocked(auth.isEdition).mockReturnValue(edition);
      TestBed.inject(GalleryStore).filters.update(filters => ({ ...filters, faces_need_names: true }));
      fixture.detectChanges();
      const hint = fixture.nativeElement.querySelector('#face-naming-hint');
      expect(hint.textContent).toContain(edition ? 'gallery.faces_need_names_hint' : 'gallery.faces_need_names_readonly_hint');
      const input = fixture.nativeElement.querySelector('input[aria-describedby="face-naming-hint"]');
      expect(input).toBeTruthy();
    });

    describe('Tag filter', () => {
      const store = () => TestBed.inject(GalleryStore) as unknown as Record<string, WritableSignal<unknown>>;
      const tagField = () => (Array.from(fixture.nativeElement.querySelectorAll('mat-form-field')) as HTMLElement[])
        .find(field => ['gallery.tag', 'album_tags.label'].includes(field.querySelector('mat-label')?.textContent?.trim() ?? ''));
      const texts = (root: ParentNode) => Array.from(root.querySelectorAll('mat-option')).map(o => o.textContent!.replace(/\s+/g, ' ').trim());
      const openTags = () => {
        const select = fixture.debugElement.queryAll(By.directive(MatSelect))
          .find(debug => tagField()!.contains(debug.nativeElement))!.injector.get(MatSelect);
        select.open();
        fixture.detectChanges();
        return { select, overlay: TestBed.inject(OverlayContainer).getContainerElement() };
      };

      it('lists album tags and content tags in a group each, in the order the arrow keys follow', () => {
        store()['albumTags'].set([{ value: 'club/fair', count: 9 }, { value: 'photographer[lee]', count: 4 }]);
        store()['tags'].set([{ value: 'beach', count: 3 }]);
        showTab('find');
        expect(tagField()!.querySelector('mat-label')!.textContent).toContain('gallery.tag');
        const { select, overlay } = openTags();
        expect(texts(overlay.querySelector('[data-testid="album-tag-group"]')!)).toEqual(['club/fair (9)', 'photographer[lee] (4)']);
        expect(texts(overlay.querySelector('[data-testid="content-tag-group"]')!)).toEqual(['beach (3)']);
        expect(texts(overlay)).toEqual(['gallery.all', 'club/fair (9)', 'photographer[lee] (4)', 'beach (3)']);
        expect(select.options.map(o => o.value)).toEqual(['', 'club/fair', 'photographer[lee]', 'beach']);
        overlay.querySelectorAll<HTMLElement>('mat-option')[2].click();
        expect(mockStore['updateFilter']).toHaveBeenLastCalledWith('tag', 'photographer[lee]');
      });

      it('stays a plain list without album tags, and stays there with album tags only', () => {
        store()['tags'].set([{ value: 'beach', count: 3 }]);
        showTab('find');
        const { select, overlay } = openTags();
        expect(overlay.querySelector('mat-optgroup')).toBeNull();
        expect(texts(overlay)).toEqual(['gallery.all', 'beach (3)']);
        expect(select.options.map(o => o.value)).toEqual(['', 'beach']);
        select.close();

        store()['tags'].set([]);
        fixture.detectChanges();
        expect(tagField()).toBeUndefined();
        store()['albumTags'].set([{ value: 'club/fair', count: 9 }]);
        fixture.detectChanges();
        expect(texts(openTags().overlay)).toEqual(['gallery.all', 'club/fair (9)']);
      });

      it('names the field after a chosen album tag', async () => {
        store()['albumTags'].set([{ value: 'club/fair', count: 9 }]);
        store()['selectedTagIsAlbumTag'].set(true);
        TestBed.inject(GalleryStore).filters.update(filters => ({ ...filters, tag: 'club/fair' }));
        showTab('find');
        expect(tagField()!.querySelector('mat-label')!.textContent).toContain('album_tags.label');
        // The select shows its first value one microtask after it is built.
        await fixture.whenStable();
        fixture.detectChanges();
        expect(tagField()!.querySelector('.mat-mdc-select-value')!.textContent).toContain('club/fair');
      });
    });

    it('closes its select overlay when the gallery parks', () => {
      showTab('technical');
      const select = fixture.debugElement.query(By.directive(MatSelect)).injector.get(MatSelect);
      select.open();
      fixture.detectChanges();
      expect(select.panelOpen).toBe(true);
      fixture.componentInstance.closeOverlays();
      expect(select.panelOpen).toBe(false);
    });

    it('closes an open help popover when the gallery parks', () => {
      const trigger = fixture.nativeElement.querySelector('app-context-help[data-count-help] button') as HTMLButtonElement;
      trigger.click();
      fixture.detectChanges();
      expect(trigger.getAttribute('aria-expanded')).toBe('true');
      fixture.componentInstance.closeOverlays();
      fixture.detectChanges();
      expect(trigger.getAttribute('aria-expanded')).toBe('false');
    });


    it('offers missing capture date in the date panel and applies one atomic query change', () => {
      showTab('source');
      const labels = Array.from(fixture.nativeElement.querySelectorAll('mat-checkbox')) as HTMLElement[];
      const control = labels.find(el => el.textContent?.includes('gallery.no_capture_date'))!;
      expect(control).toBeTruthy();
      expect(control.closest('mat-expansion-panel')?.textContent).toContain('gallery.sidebar.date');
      (control.querySelector('input') as HTMLInputElement).click();
      expect(mockStore['updateFilters']).toHaveBeenLastCalledWith({ no_capture_date: '1', date_from: '', date_to: '' });
    });

    it('offers no geolocation without the map feature and forwards the checkbox', () => {
      showTab('source');
      const labels = Array.from(fixture.nativeElement.querySelectorAll('mat-checkbox')) as HTMLElement[];
      const control = labels.find(el => el.textContent?.includes('gallery.no_geolocation'))!;
      expect(control).toBeTruthy();
      (control.querySelector('input') as HTMLInputElement).click();
      expect(mockStore['updateFilter']).toHaveBeenCalledWith('no_gps', '1');
    });

    it('opens the filename disclosure for its keyboard shortcut and keeps the finder clear action in its input', () => {
      fixture.componentInstance.focusSearch();
      const filename = fixture.nativeElement.querySelector('#sidebar-filename-search') as HTMLInputElement;
      expect(filename.closest('details')?.open).toBe(true);
      expect(document.activeElement).toBe(filename);
      expect(filename.type).toBe('text');
      const finder = fixture.nativeElement.querySelector('#filter-finder-input') as HTMLInputElement;
      expect(finder.labels?.[0]?.classList.contains('sr-only')).toBe(true);
      finder.value = 'score'; finder.dispatchEvent(new Event('input')); fixture.detectChanges();
      const clear = fixture.nativeElement.querySelector('[aria-label="gallery.sidebar.clear_find_filter"]') as HTMLButtonElement;
      clear.click(); fixture.detectChanges();
      expect(finder.value).toBe('');
      expect(document.activeElement).toBe(finder);
    });

    it('uses one visible semantic heading and reveals explanatory copy only on request, from the section header row', () => {
      const panel = fixture.nativeElement.querySelector('[data-semantic-search]') as HTMLElement;
      expect(panel.querySelector('mat-form-field')).toBeNull();
      const input = panel.querySelector<HTMLInputElement>('#semantic-search-input')!;
      expect(input.labels?.[0]?.classList.contains('sr-only')).toBe(true);
      expect(panel.querySelector('app-context-help, app-control-popover')).toBeNull();
      const host = fixture.nativeElement.querySelector('app-context-help[data-section-help="semantic"]') as HTMLElement;
      expect(host.closest('mat-expansion-panel-header')).toBeNull();
      expect(host.nextElementSibling!.tagName).toBe('MAT-EXPANSION-PANEL');
      expect(host.nextElementSibling!.contains(panel)).toBe(true);
      const help = host.querySelector<HTMLButtonElement>('button')!;
      expect(help.getAttribute('aria-label')).toBe('gallery.semantic_search_help');
      expect(help.getAttribute('aria-expanded')).toBe('false');
      help.click(); fixture.detectChanges();
      expect(help.getAttribute('aria-expanded')).toBe('true');
      const overlay = TestBed.inject(OverlayContainer).getContainerElement();
      const text = overlay.querySelector('[data-context-help]')?.textContent;
      expect(text).toContain('gallery.semantic_search_info');
      expect(text).toContain('gallery.semantic_search_threshold_hint');
      overlay.querySelector('header button')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); fixture.detectChanges();
      expect(overlay.querySelector('[data-context-help]')).toBeNull();
    });

    it('renders the thumb seeded from the config default, announced with its unit', () => {
      expect(thumb).toBeTruthy();
      expect(thumb.value).toBe('5');
      expect(thumb.getAttribute('aria-valuetext')).toBe('5%');
      expect(thumb.getAttribute('aria-describedby')).toBe('semantic-search-threshold-hint');
      expect(fixture.nativeElement.querySelector('#semantic-search-threshold-hint')).toBeTruthy();
    });

    it('shows the grid / mosaic layout toggle below md too', () => {
      showTab('display');
      const label = [...(fixture.nativeElement as HTMLElement).querySelectorAll('span')]
        .find(e => e.textContent?.trim() === 'gallery.layout_mode');
      expect(label).toBeTruthy();
      const row = label!.parentElement!;
      expect(row.classList.contains('hidden')).toBe(false);
      expect(row.classList.contains('flex')).toBe(true);
    });

    it('hideTooltips takes a showing tooltip off the page', async () => {
      const tooltip = fixture.debugElement.queryAll(By.directive(MatTooltip))[0].injector.get(MatTooltip);
      tooltip.show(0);
      await new Promise(resolve => setTimeout(resolve, 30));
      const container = TestBed.inject(OverlayContainer).getContainerElement();
      expect(container.querySelector('.mat-mdc-tooltip')).not.toBeNull();
      fixture.componentInstance.hideTooltips();
      await new Promise(resolve => setTimeout(resolve, 30));
      expect(container.querySelector('.mat-mdc-tooltip')).toBeNull();
      expect(tooltip._isTooltipVisible()).toBe(false);
    });

    it('wires the thumb back to the component, readout and valuetext following the drag', () => {
      thumb.value = '31';
      thumb.dispatchEvent(new Event('input'));
      thumb.dispatchEvent(new Event('change'));
      fixture.detectChanges();

      expect(fixture.nativeElement.textContent).toContain('31%');
      expect(thumb.getAttribute('aria-valuetext')).toBe('31%');
    });
  });
});
