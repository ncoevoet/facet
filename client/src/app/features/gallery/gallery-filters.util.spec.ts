import { describe, it, expect, beforeEach } from 'vitest';
import serverFilterKeys from './gallery-filters.generated.json';
import goldenAlbum from './testing/smart-album-stored.json';
import {
  DEFAULT_FILTERS,
  type GalleryFilters,
  type ViewFilterParams,
  anyHideToggleActive,
  applyQueryParams,
  filterUnit,
  buildApiParams,
  buildByPathsFilters,
  BY_PATHS_MAX,
  buildSyncParams,
  seededSearchThreshold,
  semanticSortPatch,
  RELEVANCE_SORT,
  smartAlbumFilterJson,
  applySavedAlbumFilters,
  exclusiveHidePatch,
  reviewStatusPatch,
  setScopePatch,
  activeFilterKeys,
  activeFilterUnits,
  countActiveFilters,
  loadDisplayOptionsFromStorage,
  saveDisplayOptionsToStorage,
  DISPLAY_OPTIONS_KEY,
  TOOLTIP_MODES,
  PANEL_ACTIVATIONS,
  FILE_TYPES,
  fileTypeTokens,
  resolveAlbumId,
} from './gallery-filters.util';

function filters(overrides: Partial<GalleryFilters> = {}): GalleryFilters {
  return { ...DEFAULT_FILTERS, ...overrides };
}

describe('explicit keyword branch scope', () => {
  it.each([false, null, 0, [], {}, 'not-a-node'])('refuses malformed saved branch rules instead of broadening the collection: %j', value => {
    expect(() => applySavedAlbumFilters(DEFAULT_FILTERS, JSON.stringify({ keyword_branch: value }), '7')).toThrow('Invalid keyword branch identity');
  });
  it('round trips branch identity across API, URL and saved rules, including a cleared album override', () => {
    const id = '11111111-1111-4111-8111-111111111111';
    const active = filters({ keyword_branch: id, album_id: '7' });
    expect(buildApiParams(active, false, undefined)['keyword_branch']).toBe(id);
    expect(buildByPathsFilters(active, false, undefined)['keyword_branch']).toBe(id);
    const opened = applySavedAlbumFilters(DEFAULT_FILTERS, smartAlbumFilterJson(active), '7');
    expect(opened.keyword_branch).toBe(id); expect(countActiveFilters(active)).toBe(1);
    const cleared = { ...opened, keyword_branch: '' };
    const url = buildSyncParams(cleared, undefined);
    expect(url['keyword_branch']).toBe('');
    expect(applyQueryParams(opened, url).keyword_branch).toBe('');
    expect(applySavedAlbumFilters(active, '{}', '8').keyword_branch).toBe('');
  });
});

describe('activeFilterKeys', () => {
  it('is empty for defaults', () => {
    expect(activeFilterKeys(DEFAULT_FILTERS)).toEqual([]);
  });
  it('names string and flag filters in a stable order, whatever order they were set in', () => {
    const a = activeFilterKeys(filters({ is_monochrome: true, tag: 'beach', camera: 'Canon' }));
    const b = activeFilterKeys(filters({ camera: 'Nikon', tag: 'x', is_monochrome: true }));
    expect(a).toEqual(['camera', 'tag', 'is_monochrome']);
    expect(b).toEqual(a);
  });
  it('lists every flag after the string filters, in declaration order', () => {
    const f = filters({
      faces_need_names: true, manual_faces_need_review: true, is_monochrome: true, duplicates_only: true,
      blinks_only: true, show_rejected: true, favorites_only: true,
      semanticQuery: 'dog', similar_to: '/a.jpg', camera: 'Canon',
    });
    expect(activeFilterKeys(f)).toEqual([
      'camera', 'similar_to', 'semanticQuery',
      'favorites_only', 'show_rejected', 'blinks_only', 'duplicates_only', 'is_monochrome',
      'manual_faces_need_review', 'faces_need_names',
    ]);
    expect(countActiveFilters(f)).toBe(10);
  });
});

describe('countActiveFilters', () => {
  it('counts a min/max range and the location keys once', () => {
    expect(countActiveFilters(filters({ min_score: '5', max_score: '9' }))).toBe(1);
    expect(countActiveFilters(filters({ gps_lat: '1', gps_lng: '2', gps_radius_km: '5' }))).toBe(1);
    expect(activeFilterUnits(filters({ min_score: '5', max_score: '9', camera: 'Canon' }))).toEqual(['camera', 'score']);
  });
  it.each([
    ['min_score', 'score'], ['max_score', 'score'], ['gps_lat', 'gps'], ['gps_lng', 'gps'], ['gps_radius_km', 'gps'],
    ['no_gps', 'gps'], ['camera', 'camera'], ['semanticQuery', 'semanticQuery'], ['tag', 'tag'], ['tag_groups', 'tag_groups'],
  ])('maps the filter key %s to the control %s', (key, unit) => {
    expect(filterUnit(key)).toBe(unit);
  });
  it('counts a single tag and tag rules as two controls, as the chips show them', () => {
    expect(countActiveFilters(filters({ tag: 'sea', tag_groups: '{"any":["sky"]}' }))).toBe(2);
  });
  it('returns 0 for defaults', () => {
    expect(countActiveFilters(DEFAULT_FILTERS)).toBe(0);
  });
  it('counts non-empty string filters', () => {
    expect(countActiveFilters(filters({ camera: 'Canon', tag: 'beach' }))).toBe(2);
  });
  it('counts favorites_only and is_monochrome', () => {
    expect(countActiveFilters(filters({ favorites_only: true, is_monochrome: true }))).toBe(2);
  });
  it('counts similar_to and semanticQuery', () => {
    expect(countActiveFilters(filters({ similar_to: '/p.jpg', semanticQuery: 'dog' }))).toBe(2);
  });
  it('never counts the ephemeral set-scope fields', () => {
    // They deliberately escape RANGE_AND_SELECT_KEYS so a set-scoped gallery
    // needs its own dismissible chip -- the badge must stay silent about it.
    expect(countActiveFilters(filters({
      sequence_kind: 'bracket', sequence_group_id: '1', burst_group_id: '5', duplicate_group_id: '9',
    }))).toBe(0);
  });
});

describe('album Set and Photographer pull-downs', () => {
  it('send both as one album_tags list, never as their own keys', () => {
    const p = buildApiParams(filters({ album_set: 'club/fair/opening', photographer: 'photographer[lee]' }), false, undefined);
    expect(p['album_tags']).toBe('club/fair/opening,photographer[lee]');
    expect(p).not.toHaveProperty('album_set');
    expect(p).not.toHaveProperty('photographer');
    expect(buildApiParams(filters({ photographer: 'photographer[kim]' }), false, undefined)['album_tags']).toBe('photographer[kim]');
    expect(buildApiParams(filters(), false, undefined)).not.toHaveProperty('album_tags');
  });
  it('are never saved into an album, and opening an album clears them', () => {
    const json = JSON.parse(smartAlbumFilterJson(filters({ album_set: 'club/fair/opening', photographer: 'photographer[lee]', camera: 'Canon' })));
    expect(json).toMatchObject({ camera: 'Canon' });
    expect(json).not.toHaveProperty('album_set');
    expect(json).not.toHaveProperty('photographer');
    const opened = applySavedAlbumFilters(filters({ album_set: 'a/b', photographer: 'photographer[x]' }), '{}', '7');
    expect([opened.album_set, opened.photographer, opened.album_id]).toEqual(['', '', '7']);
  });
  it('ride in the URL', () => {
    const f = applyQueryParams(DEFAULT_FILTERS, { album_set: 'club/fair/stalls', photographer: 'photographer[lee]' });
    expect([f.album_set, f.photographer]).toEqual(['club/fair/stalls', 'photographer[lee]']);
  });
});

describe('buildApiParams', () => {
  it('always includes pagination + sort', () => {
    expect(buildApiParams(DEFAULT_FILTERS, false, undefined)).toMatchObject({
      page: 1, per_page: 64, sort: 'aggregate', sort_direction: 'DESC',
    });
  });
  it('omits empty string filters but includes non-empty ones', () => {
    const p = buildApiParams(filters({ camera: 'Canon' }), false, undefined);
    expect(p['camera']).toBe('Canon');
    expect(p['lens']).toBeUndefined();
  });
  it('encodes hide_* booleans only when true', () => {
    const p = buildApiParams(filters({ hide_blinks: true, hide_bursts: false }), false, undefined);
    expect(p['hide_blinks']).toBe(true);
    expect(p['hide_bursts']).toBeUndefined();
  });
  it('drops album_id for smart albums but keeps it otherwise', () => {
    expect(buildApiParams(filters({ album_id: '7' }), true, undefined)['album_id']).toBeUndefined();
    expect(buildApiParams(filters({ album_id: '7' }), false, undefined)['album_id']).toBe('7');
  });
  it('sends the set-scope fields to the API when set', () => {
    const p = buildApiParams(filters({ sequence_kind: 'bracket', sequence_group_id: '1' }), false, undefined);
    expect(p['sequence_kind']).toBe('bracket');
    expect(p['sequence_group_id']).toBe('1');
  });
});

describe('buildApiParams semantic search', () => {
  it('emits semantic_q alone while the slider sits on the seed', () => {
    const p = buildApiParams(filters({ semanticQuery: 'sunset', search_threshold: '5' }), false, 0.05);
    expect(p['semantic_q']).toBe('sunset');
    expect(p).not.toHaveProperty('semantic_threshold');
  });
  it('emits semantic_threshold as a fraction once off the seed', () => {
    expect(buildApiParams(filters({ semanticQuery: 'sunset', search_threshold: '12' }), false, 0.05)['semantic_threshold']).toBe(0.12);
  });
  it('omits the threshold when the seed is unknown and the slider unset', () => {
    expect(buildApiParams(filters({ semanticQuery: 'sunset', search_threshold: '' }), false, undefined))
      .not.toHaveProperty('semantic_threshold');
  });
  it('emits neither key without a query', () => {
    const p = buildApiParams(filters({ search_threshold: '12' }), false, 0.05);
    expect(p).not.toHaveProperty('semantic_q');
    expect(p).not.toHaveProperty('semantic_threshold');
  });
  it('changes the serialised params on a slider-only move', () => {
    const at = (t: string) => JSON.stringify(buildApiParams(filters({ semanticQuery: 'x', search_threshold: t }), false, 0.05));
    expect(at('12')).not.toBe(at('5'));
  });
});

describe('buildSyncParams', () => {
  it('round-trips cleared saved criteria, false flags and default sort direction', () => {
    const saved = JSON.stringify({ camera: 'Canon', tag: 'birds', min_score: '7', no_gps: '1',
      show_rejected: true, blinks_only: true, duplicates_only: true,
      manual_faces_need_review: true, faces_need_names: true, sort_direction: 'ASC' });
    const base = applySavedAlbumFilters({ ...DEFAULT_FILTERS }, saved, '7');
    const current = { ...DEFAULT_FILTERS, album_id: '7' };
    const query = buildSyncParams(current, undefined, undefined, saved);
    expect(applyQueryParams(base, query)).toEqual(current);
    expect(query).not.toHaveProperty('max_aperture');
  });

  it('ignores malformed, unknown and excluded saved keys in URL overrides', () => {
    const current = { ...DEFAULT_FILTERS, album_id: '7' };
    const ordinary = buildSyncParams(current, undefined);
    for (const saved of ['{', 'null', '[]', '{"unknown":"x","page":42,"semanticQuery":"dog","sequence_group_id":"9"}']) {
      expect(buildSyncParams(current, undefined, undefined, saved)).toEqual(ordinary);
    }
    expect(buildSyncParams(DEFAULT_FILTERS, undefined, undefined, '{"camera":"Canon"}'))
      .toEqual(buildSyncParams(DEFAULT_FILTERS, undefined));
  });

  it('captures semantic visibility even when it matches this browser defaults', () => {
    expect(buildSyncParams(DEFAULT_FILTERS, undefined)).toEqual({ sort: 'aggregate', type: '',
      hide_blinks: 'true', hide_bursts: 'true', hide_duplicates: 'true', hide_brackets: 'true', hide_panoramas: 'true',
      hide_rejected: 'true', favorites_only: 'false', is_monochrome: 'false' });
  });
  it('writes the sort even when it equals the viewer default, so a remembered sort cannot override a link', () => {
    expect(buildSyncParams(filters({ sort: 'date_taken' }), undefined)['sort']).toBe('date_taken');
    expect(buildSyncParams(filters({ sort: 'date_taken' }), { sort: 'date_taken' })['sort']).toBe('date_taken');
    expect(buildSyncParams(filters({ sort: 'aggregate' }), { sort: 'aggregate' })['sort']).toBe('aggregate');
  });
  it('includes similarity_mode only when non-visual and similar_to is set', () => {
    expect(
      buildSyncParams(filters({ similar_to: '/p.jpg', similarity_mode: 'color' }), undefined)['similarity_mode'],
    ).toBe('color');
  });
  it('emits hide_blinks=false when it differs from the true default', () => {
    expect(buildSyncParams(filters({ hide_blinks: false }), undefined)['hide_blinks']).toBe('false');
  });
  it('emits search_threshold only when semanticQuery is set', () => {
    expect(
      buildSyncParams(filters({ semanticQuery: 'dog', search_threshold: '12' }), undefined)['search_threshold'],
    ).toBe('12');
    expect(
      buildSyncParams(filters({ search_threshold: '12' }), undefined)['search_threshold'],
    ).toBeUndefined();
  });
  it('omits a search_threshold still sitting on the server seed, emits a changed one', () => {
    // 0.05 seeds '5'. Emitting the seed froze it into every shared link, so a
    // later server-side recalibration could never reach an existing bookmark.
    expect(
      buildSyncParams(filters({ semanticQuery: 'dog', search_threshold: '5' }), undefined, 0.05)['search_threshold'],
    ).toBeUndefined();
    expect(
      buildSyncParams(filters({ semanticQuery: 'dog', search_threshold: '12' }), undefined, 0.05)['search_threshold'],
    ).toBe('12');
  });
  it('never writes the set-scope fields to the URL', () => {
    // sequence_group_id is renumbered from 1 on every detection pass, so a
    // bookmarked/shared URL carrying it would silently resolve to a
    // different set later -- it must stay in-memory only.
    const p = buildSyncParams(filters({
      sequence_kind: 'bracket', sequence_group_id: '1', burst_group_id: '5', duplicate_group_id: '9',
    }), undefined);
    expect(p['sequence_kind']).toBeUndefined();
    expect(p['sequence_group_id']).toBeUndefined();
    expect(p['burst_group_id']).toBeUndefined();
    expect(p['duplicate_group_id']).toBeUndefined();
  });
});

describe('applyQueryParams', () => {
  it('overlays string params', () => {
    const r = applyQueryParams(DEFAULT_FILTERS, { camera: 'Nikon', tag: 'sky' });
    expect(r.camera).toBe('Nikon');
    expect(r.tag).toBe('sky');
  });
  it.each([['gone', 'gone'], ['all', 'all'], ['trashed', ''], ['', '']])(
    'reads file_state=%s from the URL as %s and sends only a known value', (value, expected) => {
      const r = applyQueryParams(DEFAULT_FILTERS, { file_state: value });
      expect(r.file_state).toBe(expected);
      expect(buildApiParams(r, true, 0.15)['file_state']).toBe(expected || undefined);
    });
  it('parses boolean params', () => {
    const r = applyQueryParams(DEFAULT_FILTERS, { hide_blinks: 'false', favorites_only: 'true' });
    expect(r.hide_blinks).toBe(false);
    expect(r.favorites_only).toBe(true);
  });
  it('validates similarity_mode against the allowlist', () => {
    expect(applyQueryParams(DEFAULT_FILTERS, { similarity_mode: 'bogus' }).similarity_mode).toBe('visual');
    expect(applyQueryParams(DEFAULT_FILTERS, { similarity_mode: 'color' }).similarity_mode).toBe('color');
  });
  it('accepts every tooltip mode and ignores anything else', () => {
    // The parser silently drops unknown values, so a mode missing from the
    // allowlist is un-shareable via URL rather than visibly broken.
    for (const mode of TOOLTIP_MODES) {
      expect(applyQueryParams(DEFAULT_FILTERS, { tooltip_mode: mode }).tooltip_mode).toBe(mode);
    }
    expect(applyQueryParams(DEFAULT_FILTERS, { tooltip_mode: 'sidebar' }).tooltip_mode)
      .toBe(DEFAULT_FILTERS.tooltip_mode);
  });
  it('accepts every panel activation and ignores anything else', () => {
    for (const activation of PANEL_ACTIVATIONS) {
      expect(applyQueryParams(DEFAULT_FILTERS, { panel_activation: activation }).panel_activation)
        .toBe(activation);
    }
    expect(applyQueryParams(DEFAULT_FILTERS, { panel_activation: 'bogus' }).panel_activation)
      .toBe(DEFAULT_FILTERS.panel_activation);
  });
  it('parses page as int with fallback to 1', () => {
    expect(applyQueryParams(DEFAULT_FILTERS, { page: '3' }).page).toBe(3);
    expect(applyQueryParams(DEFAULT_FILTERS, { page: 'x' }).page).toBe(1);
  });
  it('ignores the set-scope fields even if present in the URL', () => {
    // A crafted or stale URL must not resurrect a scope the server would
    // resolve against a since-renumbered group id.
    const r = applyQueryParams(DEFAULT_FILTERS, {
      sequence_kind: 'bracket', sequence_group_id: '1', burst_group_id: '5', duplicate_group_id: '9',
    });
    expect(r.sequence_kind).toBe('');
    expect(r.sequence_group_id).toBe('');
    expect(r.burst_group_id).toBe('');
    expect(r.duplicate_group_id).toBe('');
  });
  it('round-trips through buildSyncParams', () => {
    const original = filters({ camera: 'Canon', min_score: '7', hide_blinks: false, favorites_only: true });
    const restored = applyQueryParams(DEFAULT_FILTERS, buildSyncParams(original, undefined));
    expect(restored.camera).toBe('Canon');
    expect(restored.min_score).toBe('7');
    expect(restored.hide_blinks).toBe(false);
    expect(restored.favorites_only).toBe(true);
  });
  it('round-trips search_threshold only when emitted alongside semanticQuery', () => {
    const original = filters({ semanticQuery: 'dog', search_threshold: '12' });
    const restored = applyQueryParams(DEFAULT_FILTERS, buildSyncParams(original, undefined));
    expect(restored.search_threshold).toBe('12');
  });
  it('drops a non-numeric search_threshold rather than forwarding threshold=NaN', () => {
    // `+'abc' / 100` is NaN, which the API rejects with a 422 the gallery shows
    // only as a bare load error. '' is the meaningful value: the server then
    // resolves its own per-model default.
    expect(applyQueryParams(DEFAULT_FILTERS, { search_threshold: 'abc' }).search_threshold).toBe('');
  });
  it('clamps an out-of-range search_threshold to the slider span', () => {
    expect(applyQueryParams(DEFAULT_FILTERS, { search_threshold: '900' }).search_threshold).toBe('50');
    expect(applyQueryParams(DEFAULT_FILTERS, { search_threshold: '-3' }).search_threshold).toBe('0');
    expect(applyQueryParams(DEFAULT_FILTERS, { search_threshold: '7.6' }).search_threshold).toBe('8');
  });
});

describe('smartAlbumFilterJson', () => {
  it('drops the relevance sort with the semantic query it ranks', () => {
    const saved = JSON.parse(smartAlbumFilterJson(filters({
      semanticQuery: 'sunset', sort: RELEVANCE_SORT, sort_direction: 'DESC', camera: 'X100V',
    })));
    expect(saved).toEqual({ camera: 'X100V', type: '' });
  });

  it.each([true, false])('saves and reopens rejected-only=%s as a boolean without broadening the view', showRejected => {
    const stored = smartAlbumFilterJson(filters({ show_rejected: showRejected, review_status: 'kept', camera: 'Canon' }));
    const saved = JSON.parse(stored);
    expect(saved.show_rejected).toBe(showRejected ? true : undefined);
    const reopened = applySavedAlbumFilters(filters(), stored, '42');
    expect(reopened).toMatchObject({ show_rejected: showRejected, review_status: 'kept', camera: 'Canon', album_id: '42' });
    expect(buildApiParams(reopened, true, 0.15)).toMatchObject({ review_status: 'kept', camera: 'Canon' });
    expect(buildApiParams(reopened, true, 0.15)['show_rejected']).toBe(showRejected ? '1' : undefined);
    expect(JSON.parse(smartAlbumFilterJson(reopened))).toEqual(saved);
  });

  it('keeps an ordinary sort', () => {
    const saved = JSON.parse(smartAlbumFilterJson(filters({ sort: 'date_taken', sort_direction: 'ASC' })));
    expect(saved.sort).toBe('date_taken');
    expect(saved.sort_direction).toBe('ASC');
  });
});

describe('applySavedAlbumFilters (golden fixture shared with the agent create_album tool)', () => {
  const stored = JSON.stringify(goldenAlbum.stored);

  it('lays the stored client form over the store with booleans kept and person_id / type populated', () => {
    const result = applySavedAlbumFilters(filters(), stored, '42');
    expect(result.album_id).toBe('42');
    expect(result.person_id).toBe('9001');
    expect(result.type).toBe('portrait');
    expect(result.favorites_only).toBe(true);
    expect(result.is_monochrome).toBe(true);
    const slice = Object.fromEntries(Object.keys(goldenAlbum.stored).map(k => [k, (result as unknown as Record<string, unknown>)[k]]));
    expect(slice).toEqual(goldenAlbum.stored);
  });

  it('serialises back to the same JSON, so the album auto-save does not rewrite what the agent stored', () => {
    const again = JSON.parse(smartAlbumFilterJson(applySavedAlbumFilters(filters(), stored, '42')));
    // The store always carries its sort; everything the agent stored is unchanged.
    expect(again).toEqual({ ...goldenAlbum.stored, sort: 'aggregate', sort_direction: 'DESC' });
  });
});

describe('applySavedAlbumFilters and the hide_rejected / favorites_only exclusion', () => {
  it('turns hide_rejected off for a favourites-only album, as the store does, so a rejected favourite is listed', () => {
    const result = applySavedAlbumFilters({ ...filters(), hide_rejected: true }, JSON.stringify({ favorites_only: true }), '7');
    expect(result.favorites_only).toBe(true);
    expect(result.hide_rejected).toBe(false);
  });

  it('keeps the viewer hide_rejected for an album that is not favourites-only', () => {
    const result = applySavedAlbumFilters({ ...filters(), hide_rejected: true }, JSON.stringify({ min_score: '6' }), '7');
    expect(result.hide_rejected).toBe(true);
  });
});

describe('exclusiveHidePatch', () => {
  it('clears the companion of whichever is turned on, and nothing when both are off', () => {
    expect(exclusiveHidePatch({ hide_rejected: true })).toEqual({ favorites_only: false, show_rejected: false });
    expect(exclusiveHidePatch({ favorites_only: true })).toEqual({ hide_rejected: false, show_rejected: false });
    expect(exclusiveHidePatch({ hide_rejected: false, favorites_only: false })).toEqual({});
  });
  it('show_rejected clears both companions and nothing else', () => {
    expect(exclusiveHidePatch({ show_rejected: true })).toEqual({ hide_rejected: false, favorites_only: false });
    expect(exclusiveHidePatch({ show_rejected: false })).toEqual({});
    expect(exclusiveHidePatch({ blinks_only: true })).toEqual({});
  });
});

describe('reviewStatusPatch', () => {
  it('a review status clears the semantic and similar queries', () => {
    expect(reviewStatusPatch({ review_status: 'kept' })).toEqual({ similar_to: '', semanticQuery: '', show_rejected: false });
  });
  it('undecided also sorts oldest first', () => {
    expect(reviewStatusPatch({ review_status: 'undecided' }))
      .toEqual({ similar_to: '', semanticQuery: '', show_rejected: false, sort: 'date_taken', sort_direction: 'ASC' });
  });
  it('a semantic or similar query clears the review status, and unrelated updates change nothing', () => {
    expect(reviewStatusPatch({ semanticQuery: 'dog' })).toEqual({ review_status: '' });
    expect(reviewStatusPatch({ similar_to: '/a.jpg' })).toEqual({ review_status: '' });
    expect(reviewStatusPatch({ review_status: '', semanticQuery: '' })).toEqual({});
  });
  it('a review status clears "Only rejected" without sorting when the caller opts out', () => {
    expect(reviewStatusPatch({ review_status: 'undecided' }, false))
      .toEqual({ similar_to: '', semanticQuery: '', show_rejected: false });
    const seeded = applyQueryParams(DEFAULT_FILTERS, { review_status: 'undecided', show_rejected: 'true' });
    expect(seeded.show_rejected).toBe(false);
    expect(applyQueryParams(DEFAULT_FILTERS, { show_rejected: 'true' }).show_rejected).toBe(true);
  });
});

describe('setScopePatch', () => {
  const cleared = { sequence_group_id: '', sequence_kind: '', burst_group_id: '', duplicate_group_id: '' };
  it('burst and duplicate release their own hide toggle', () => {
    expect(setScopePatch('burst', '3')).toEqual({ ...cleared, burst_group_id: '3', hide_bursts: false });
    expect(setScopePatch('duplicate', '5')).toEqual({ ...cleared, duplicate_group_id: '5', hide_duplicates: false });
  });
  it('a bracket releases hide_brackets, any other sequence kind hide_panoramas', () => {
    expect(setScopePatch('sequence', '4', 'bracket'))
      .toEqual({ ...cleared, sequence_kind: 'bracket', sequence_group_id: '4', hide_brackets: false });
    expect(setScopePatch('sequence', '9', 'hdr_panorama'))
      .toEqual({ ...cleared, sequence_kind: 'hdr_panorama', sequence_group_id: '9', hide_panoramas: false });
  });
});

describe('seededSearchThreshold', () => {
  it('renders a 0-1 fraction as a whole percent string', () => {
    expect(seededSearchThreshold(0.05)).toBe('5');
    expect(seededSearchThreshold(0.15)).toBe('15');
  });
  it('returns "" for anything not a finite number, so /search omits threshold', () => {
    expect(seededSearchThreshold(undefined)).toBe('');
    expect(seededSearchThreshold(null)).toBe('');
    expect(seededSearchThreshold(NaN)).toBe('');
  });
});

describe('display options storage', () => {
  beforeEach(() => localStorage.clear());
  it('saves and loads the display subset', () => {
    saveDisplayOptionsToStorage(filters({ hide_details: false, tooltip_mode: 'click', is_monochrome: true }));
    const loaded = loadDisplayOptionsFromStorage();
    expect(loaded.hide_details).toBe(false);
    expect(loaded.tooltip_mode).toBe('click');
    expect(loaded.is_monochrome).toBe(true);
  });
  it('saves and loads panel_activation, same channel as tooltip_mode', () => {
    saveDisplayOptionsToStorage(filters({ panel_activation: 'click' }));
    expect(loadDisplayOptionsFromStorage().panel_activation).toBe('click');
  });
  it('returns {} when storage is empty', () => {
    expect(loadDisplayOptionsFromStorage()).toEqual({});
  });
  it('returns {} on malformed JSON', () => {
    localStorage.setItem(DISPLAY_OPTIONS_KEY, '{bad');
    expect(loadDisplayOptionsFromStorage()).toEqual({});
  });
});

describe('per-channel clipping filters', () => {
  const CLIPPING = {
    min_channel_clip_highlight: '5',
    max_channel_clip_shadow: '2',
  };

  it('reaches the API', () => {
    const p = buildApiParams(filters(CLIPPING), false, undefined);
    expect(p['min_channel_clip_highlight']).toBe('5');
    expect(p['max_channel_clip_shadow']).toBe('2');
  });

  it('round-trips through the URL', () => {
    // Unlike the ephemeral set-scope fields, this is a real filter: a link to
    // "everything with blown highlights" has to survive being bookmarked.
    const synced = buildSyncParams(filters(CLIPPING), undefined);
    expect(synced['min_channel_clip_highlight']).toBe('5');
    expect(synced['max_channel_clip_shadow']).toBe('2');

    const restored = applyQueryParams(DEFAULT_FILTERS, synced);
    expect(restored.min_channel_clip_highlight).toBe('5');
    expect(restored.max_channel_clip_shadow).toBe('2');
  });

  it('counts towards the active-filter badge', () => {
    expect(countActiveFilters(filters(CLIPPING))).toBe(2);
  });

  it('is absent from the defaults, so it never filters until asked for', () => {
    expect(DEFAULT_FILTERS.min_channel_clip_highlight).toBe('');
    expect(buildApiParams(DEFAULT_FILTERS, false, undefined)['min_channel_clip_highlight']).toBeUndefined();
  });
});

describe('file type and RAW companion filters', () => {
  const FT = { file_type: 'jpeg,raw', raw_companion: 'yes' };

  it('lists the four server file types', () => {
    expect([...FILE_TYPES]).toEqual(['jpeg', 'raw', 'heif', 'other']);
  });

  it('reads a value as the server does: any letter case, spaces around the commas, no empty or double entry', () => {
    expect(fileTypeTokens(' raw, JPEG,,Raw')).toEqual(['raw', 'jpeg']);
    for (const none of ['', ' , ', null, undefined]) expect(fileTypeTokens(none)).toEqual([]);
  });

  it('reaches the API as the comma list and yes/no', () => {
    const p = buildApiParams(filters(FT), false, undefined);
    expect(p['file_type']).toBe('jpeg,raw');
    expect(p['raw_companion']).toBe('yes');
  });

  it('round-trips through the URL', () => {
    const synced = buildSyncParams(filters(FT), undefined);
    expect(synced['file_type']).toBe('jpeg,raw');
    const restored = applyQueryParams(DEFAULT_FILTERS, synced);
    expect(restored.file_type).toBe('jpeg,raw');
    expect(restored.raw_companion).toBe('yes');
  });

  it('is saved in a smart album and restored from it', () => {
    const json = smartAlbumFilterJson(filters({ ...FT, tag: 'plate-solved' }));
    expect(JSON.parse(json)).toMatchObject({ file_type: 'jpeg,raw', raw_companion: 'yes', tag: 'plate-solved' });
    const reopened = applySavedAlbumFilters(DEFAULT_FILTERS, json, '7');
    expect(reopened.file_type).toBe('jpeg,raw');
    expect(reopened.raw_companion).toBe('yes');
  });

  it('counts each control once on the badge and is off by default', () => {
    expect(countActiveFilters(filters(FT))).toBe(2);
    expect(buildApiParams(DEFAULT_FILTERS, false, undefined)['file_type']).toBeUndefined();
  });

  it('is a key the server accepts', () => {
    expect(serverFilterKeys).toContain('file_type');
    expect(serverFilterKeys).toContain('raw_companion');
  });
});

describe('anyHideToggleActive', () => {
  const allOff: ViewFilterParams = {
    hide_blinks: '0',
    hide_bursts: '0',
    hide_duplicates: '0',
    hide_brackets: '0',
    hide_panoramas: '0',
  };
  const keys: (keyof ViewFilterParams)[] = [
    'hide_blinks', 'hide_bursts', 'hide_duplicates', 'hide_brackets', 'hide_panoramas',
  ];

  it('returns false when every toggle is off', () => {
    expect(anyHideToggleActive(allOff)).toBe(false);
  });

  it.each(keys)('returns true when only %s is on', key => {
    expect(anyHideToggleActive({ ...allOff, [key]: '1' })).toBe(true);
  });
});

 describe('review status codec', () => {
  it.each(['undecided', 'kept', 'rejected'] as const)('round trips %s and overrides hide rejected', review_status => {
    const f = filters({ review_status });
    expect(applyQueryParams(DEFAULT_FILTERS, buildSyncParams(f, undefined)).review_status).toBe(review_status);
    expect(buildApiParams(f, false, undefined)).toMatchObject({ review_status });
    expect(buildApiParams(f, false, undefined)['hide_rejected']).toBeUndefined();
  });
  it('ignores invalid review statuses', () => {
    expect(applyQueryParams(DEFAULT_FILTERS, { review_status: 'bad' }).review_status).toBe('');
  });
});

describe('review URL normalization', () => {
  it('drops relevance after a review status clears a semantic query', () => {
    expect(applyQueryParams(DEFAULT_FILTERS, { review_status: 'kept', semanticQuery: 'sunset', sort: RELEVANCE_SORT }))
      .toMatchObject({ semanticQuery: '', sort: 'aggregate' });
  });

  it('clears ranked searches and retains ordinary filters', () => {
    expect(applyQueryParams(DEFAULT_FILTERS, { review_status: 'kept', semanticQuery: 'sunset', similar_to: '/a.jpg', search: 'beach', album_id: '3' }))
      .toMatchObject({ review_status: 'kept', semanticQuery: '', similar_to: '', search: 'beach', album_id: '3' });
  });
});

// The only keys POST /photos/by_paths accepts in `filters` (any other is a 422), generated from
// `gallery_filter_keys()` by scripts/dump_filter_keys.py; tests/test_dump_filter_keys.py fails CI when stale.
const SERVER_FILTER_KEYS: ReadonlySet<string> = new Set<string>(serverFilterKeys);

describe('buildByPathsFilters', () => {
  it('carries the view filters but no paging or sort', () => {
    const p = buildByPathsFilters(filters({ hide_rejected: true, camera: 'Canon', album_id: '4', min_score: '7' }), false, undefined);
    expect(p).toMatchObject({ hide_rejected: true, camera: 'Canon', album_id: '4', min_score: '7' });
    for (const key of ['page', 'per_page', 'sort', 'sort_direction']) expect(p).not.toHaveProperty(key);
  });
  it('strips both semantic keys, which by_paths would 422', () => {
    const p = buildByPathsFilters(filters({ semanticQuery: 'sunset', search_threshold: '12', camera: 'Canon' }), false, 0.05);
    expect(p).toMatchObject({ camera: 'Canon' });
    expect(p).not.toHaveProperty('semantic_q');
    expect(p).not.toHaveProperty('semantic_threshold');
  });
  it('sends the already-resolved type without overwriting explicit All photos', () => {
    expect(buildByPathsFilters(filters({ type: 'top_picks' }), false, undefined)['type']).toBe('top_picks');
    expect(buildByPathsFilters(filters(), false, undefined)['type']).toBe('');
    expect(buildByPathsFilters(filters({ type: 'portrait' }), false, undefined)['type']).toBe('portrait');
  });
  it('sends an empty type for a person view, as GET /photos resolves it', () => {
    expect(buildByPathsFilters(filters({ person_id: '3' }), false, undefined)['type']).toBe('');
  });
  it('drops album_id for a smart album', () => {
    expect(buildByPathsFilters(filters({ album_id: '4' }), true, undefined)).not.toHaveProperty('album_id');
  });
  it('emits only keys the server accepts, so none can 422', () => {
    const every: Record<string, unknown> = {};
    for (const [key, value] of Object.entries(DEFAULT_FILTERS)) every[key] = typeof value === 'boolean' ? true : 'x';
    const emitted = Object.keys(buildByPathsFilters(filters(every as Partial<GalleryFilters>), false, undefined));
    expect(emitted.length).toBeGreaterThan(20);
    expect(emitted.filter(key => !SERVER_FILTER_KEYS.has(key))).toEqual([]);
  });
  it('chunks at the server cap', () => {
    expect(BY_PATHS_MAX).toBe(500);
  });
});

describe('explicit All photos round trip', () => {
  it('clears seeded type and personal visibility defaults through URL, sync and both photo reads', () => {
    const base = filters({ type: 'top_picks', hide_rejected: true, favorites_only: true, is_monochrome: true, review_status: 'undecided' });
    const query = { type: '', hide_rejected: 'false', favorites_only: 'false', is_monochrome: 'false', review_status: '' };
    const selected = applyQueryParams(base, query);
    expect(selected).toMatchObject({ type: '', hide_rejected: false, favorites_only: false, is_monochrome: false, review_status: '' });
    const sync = buildSyncParams(selected, { type: 'top_picks', hide_rejected: true });
    expect(sync).toHaveProperty('type', '');
    expect(applyQueryParams(base, sync).type).toBe('');
    expect(applyQueryParams(base, sync)).toMatchObject({ hide_rejected: false, favorites_only: false, is_monochrome: false });
    expect(buildApiParams(selected, false, undefined)).toHaveProperty('type', '');
    expect(buildByPathsFilters(selected, false, undefined)).toHaveProperty('type', '');
    const saved = smartAlbumFilterJson(selected);
    expect(JSON.parse(saved)).toHaveProperty('type', '');
    expect(applySavedAlbumFilters(base, saved, '4').type).toBe('');
  });
});

describe('relevance sort', () => {
  it('never leaves sort=relevance when no_gps clears the semantic query', () => {
    const f = applyQueryParams(DEFAULT_FILTERS, { no_gps: '1', semanticQuery: 'sunset' });
    expect(f.semanticQuery).toBe('');
    expect(f.sort).not.toBe(RELEVANCE_SORT);
    const g = applyQueryParams(DEFAULT_FILTERS, { no_gps: '1', semanticQuery: 'sunset', sort: RELEVANCE_SORT });
    expect(g.semanticQuery).toBe('');
    expect(g.sort).not.toBe(RELEVANCE_SORT);
  });

  const defaults = { sort: 'aggregate', sort_direction: 'DESC' };
  it('is implied by a semantic query, so a link carrying only the query loads as relevance', () => {
    const restored = applyQueryParams(DEFAULT_FILTERS, { semanticQuery: 'dog' });
    expect(restored).toMatchObject({ sort: RELEVANCE_SORT, sort_direction: 'DESC' });
  });
  it('keeps an explicit sort next to the query', () => {
    expect(applyQueryParams(DEFAULT_FILTERS, { semanticQuery: 'dog', sort: 'date_taken', sort_direction: 'ASC' }))
      .toMatchObject({ sort: 'date_taken', sort_direction: 'ASC' });
  });
  it('drops a relevance sort that arrives without a query', () => {
    expect(applyQueryParams(DEFAULT_FILTERS, { sort: RELEVANCE_SORT }).sort).toBe('aggregate');
  });
  it('does not write the implied sort, but writes any other one even when it equals the default', () => {
    expect(buildSyncParams(filters({ semanticQuery: 'dog', sort: RELEVANCE_SORT }), undefined)).not.toHaveProperty('sort');
    expect(buildSyncParams(filters({ semanticQuery: 'dog', sort: 'aggregate' }), undefined)['sort']).toBe('aggregate');
  });
  it('round-trips every sort/direction combination under a query', () => {
    for (const sort of [RELEVANCE_SORT, 'aggregate', 'date_taken']) {
      for (const sort_direction of ['DESC', 'ASC']) {
        const original = filters({ semanticQuery: 'dog', sort, sort_direction });
        const restored = applyQueryParams(DEFAULT_FILTERS, buildSyncParams(original, undefined));
        expect(restored).toMatchObject({ sort, sort_direction });
      }
    }
  });
  it('sends sort=relevance to the API', () => {
    expect(buildApiParams(filters({ semanticQuery: 'dog', sort: RELEVANCE_SORT }), false, 0.05)['sort']).toBe(RELEVANCE_SORT);
  });
  it('semanticSortPatch selects relevance on a new query and restores the default on clear', () => {
    expect(semanticSortPatch(DEFAULT_FILTERS, { semanticQuery: 'dog' }, defaults)).toEqual({ sort: RELEVANCE_SORT, sort_direction: 'DESC' });
    const active = filters({ semanticQuery: 'dog', sort: RELEVANCE_SORT, sort_direction: 'ASC' });
    expect(semanticSortPatch(active, { semanticQuery: '' }, { sort: 'date_taken', sort_direction: 'DESC' }))
      .toEqual({ sort: 'date_taken', sort_direction: 'DESC' });
  });
  it('semanticSortPatch leaves other cases alone', () => {
    expect(semanticSortPatch(filters({ semanticQuery: 'dog' }), { semanticQuery: 'cat' }, defaults)).toEqual({});
    expect(semanticSortPatch(filters({ semanticQuery: 'dog', sort: 'date_taken' }), { semanticQuery: '' }, defaults)).toEqual({});
    expect(semanticSortPatch(DEFAULT_FILTERS, { semanticQuery: 'dog', sort: 'date_taken' }, defaults)).toEqual({});
    expect(semanticSortPatch(DEFAULT_FILTERS, { camera: 'Canon' }, defaults)).toEqual({});
  });
});

describe('no geolocation filter', () => {
  it('round trips through URL, API, and filter count and clears radius/search conflicts', () => {
    const f = applyQueryParams(DEFAULT_FILTERS, { no_gps: '1', gps_lat: '0', gps_lng: '0', gps_radius_km: '5', semanticQuery: 'sunset', similar_to: '/photo.jpg' });
    expect(f).toMatchObject({ no_gps: '1', gps_lat: '', gps_lng: '', gps_radius_km: '', semanticQuery: '', similar_to: '' });
    expect(buildApiParams(f, false, undefined)).toMatchObject({ no_gps: '1' });
    expect(applyQueryParams(DEFAULT_FILTERS, buildSyncParams(f, undefined)).no_gps).toBe('1');
    expect(countActiveFilters(f)).toBe(1);
  });
});


describe('manual face review filter', () => {
  it('round trips the URL and smart album, and scopes membership and all-filtered actions', () => {
    const f = filters({ manual_faces_need_review: true });
    expect(countActiveFilters(f)).toBe(1);
    expect(buildApiParams(f, false, undefined)['manual_faces_need_review']).toBe('1');
    expect(buildByPathsFilters(f, false, undefined)['manual_faces_need_review']).toBe('1');
    const url = buildSyncParams(f, undefined);
    expect(url['manual_faces_need_review']).toBe('true');
    expect(applyQueryParams(filters(), url as Record<string, string>).manual_faces_need_review).toBe(true);
    const stored = smartAlbumFilterJson(f);
    expect(JSON.parse(stored).manual_faces_need_review).toBe(true);
    expect(applySavedAlbumFilters(filters(), stored, '7').manual_faces_need_review).toBe(true);
  });
});

describe('faces without names filter', () => {
  it('round trips the URL and smart album, and scopes membership and all-filtered actions', () => {
    const f = filters({ faces_need_names: true });
    expect(countActiveFilters(f)).toBe(1);
    expect(buildApiParams(f, false, undefined)['faces_need_names']).toBe('1');
    expect(buildByPathsFilters(f, false, undefined)['faces_need_names']).toBe('1');
    const url = buildSyncParams(f, undefined);
    expect(url['faces_need_names']).toBe('true');
    expect(applyQueryParams(filters(), url as Record<string, string>).faces_need_names).toBe(true);
    const stored = smartAlbumFilterJson(f);
    expect(JSON.parse(stored).faces_need_names).toBe(true);
    expect(applySavedAlbumFilters(filters(), stored, '7').faces_need_names).toBe(true);
  });
});

describe('review and location URL coexistence', () => {
  it('retains both ordinary filters while clearing incompatible ranked and radius modes', () => {
    const f = applyQueryParams(DEFAULT_FILTERS, { review_status: 'kept', no_gps: '1', semanticQuery: 'sunset', similar_to: '/a.jpg', gps_lat: '0', gps_lng: '0', gps_radius_km: '5' });
    expect(f).toMatchObject({ review_status: 'kept', no_gps: '1', semanticQuery: '', similar_to: '', gps_lat: '', gps_lng: '', gps_radius_km: '' });
    expect(applyQueryParams(DEFAULT_FILTERS, buildSyncParams(f, undefined))).toMatchObject({ review_status: 'kept', no_gps: '1' });
    expect(buildApiParams(f, false, undefined)).toMatchObject({ review_status: 'kept', no_gps: '1' });
  });
});


describe('person match groups', () => {
  it('keeps ANY through URL, API, by-path and smart rules without counting a second filter', () => {
    const f = filters({ person_id: '1,2', person_match: 'any' });
    const url = buildSyncParams(f, undefined);
    expect(url['person_match']).toBe('any');
    const restored = applyQueryParams(DEFAULT_FILTERS, url);
    expect(restored.person_match).toBe('any');
    expect(buildApiParams(restored, false, undefined)).toMatchObject({ person_id: '1,2', person_match: 'any' });
    expect(buildByPathsFilters(restored, false, undefined)).toMatchObject({ person_id: '1,2', person_match: 'any' });
    expect(JSON.parse(smartAlbumFilterJson(f))).toMatchObject({ person_id: '1,2', person_match: 'any' });
    expect(activeFilterUnits(f)).toEqual(['person_id']);
    expect(countActiveFilters(f)).toBe(1);
    expect(applySavedAlbumFilters(f, '{"person_id":"2,3"}', '7').person_match).toBe('all');
    expect(applySavedAlbumFilters(DEFAULT_FILTERS, smartAlbumFilterJson(f), '7').person_match).toBe('any');
  });

  it('omits inactive/default modes and never treats an invalid URL mode as ANY', () => {
    const empty = filters({ person_match: 'any' });
    expect(buildSyncParams(empty, undefined)).not.toHaveProperty('person_match');
    expect(buildApiParams(empty, false, undefined)).not.toHaveProperty('person_match');
    expect(JSON.parse(smartAlbumFilterJson(empty))).not.toHaveProperty('person_match');
    expect(countActiveFilters(empty)).toBe(0);
    expect(buildApiParams(filters({ person_id: '1,2' }), false, undefined)).not.toHaveProperty('person_match');
    expect(applyQueryParams(DEFAULT_FILTERS, { person_id: '1,2', person_match: 'bad' }).person_match).toBe('all');
    expect(() => applySavedAlbumFilters(DEFAULT_FILTERS, '{"person_id":"1,2","person_match":"bad"}', '1')).toThrow();
  });
});


describe('person group smart-album working override', () => {
  it('keeps explicit ALL and a cleared group across a saved-ANY album reload', () => {
    const saved = '{"person_id":"1,2","person_match":"any"}';
    const base = applySavedAlbumFilters(DEFAULT_FILTERS, saved, '7');
    const all = { ...base, person_match: 'all' as const };
    const restoredAll = applyQueryParams(base, buildSyncParams(all, undefined));
    expect(restoredAll.person_match).toBe('all');
    expect(restoredAll.person_id).toBe('1,2');
    expect(buildApiParams(restoredAll, true, undefined)).not.toHaveProperty('person_match');
    const cleared = { ...all, person_id: '' };
    const restoredCleared = applyQueryParams(base, buildSyncParams(cleared, undefined));
    expect(restoredCleared.person_id).toBe('');
    expect(restoredCleared.person_match).toBe('all');
    expect(buildApiParams(restoredCleared, true, undefined)).not.toHaveProperty('person_id');
  });
});


describe('missing capture date scope', () => {
  it('round trips missing-only through URL API and saved rules, with an explicit album clear', () => {
    const missing = filters({ no_capture_date: '1', album_id: 'album' });
    expect(buildApiParams(missing, false, undefined)['no_capture_date']).toBe('1');
    expect(buildByPathsFilters(missing, false, undefined)['no_capture_date']).toBe('1');
    const saved = smartAlbumFilterJson(missing);
    expect(JSON.parse(saved).no_capture_date).toBe('1');
    const opened = applySavedAlbumFilters(DEFAULT_FILTERS, saved, 'album');
    const cleared = { ...opened, no_capture_date: '' };
    const url = buildSyncParams(cleared, undefined);
    expect(url['no_capture_date']).toBe('');
    expect(applyQueryParams(opened, url).no_capture_date).toBe('');
    expect(applyQueryParams(DEFAULT_FILTERS, { no_capture_date: 'false' }).no_capture_date).toBe('');
    expect(countActiveFilters(missing)).toBe(1);
    const datedAlbum = applySavedAlbumFilters(DEFAULT_FILTERS, JSON.stringify({ date_from: '2026-01-01', date_to: '2026-12-31' }), 'album');
    const missingInstead = { ...datedAlbum, no_capture_date: '1', date_from: '', date_to: '' };
    const restored = applyQueryParams(datedAlbum, buildSyncParams(missingInstead, undefined));
    expect(restored).toMatchObject({ no_capture_date: '1', date_from: '', date_to: '' });
    expect(buildApiParams(restored, true, undefined)).not.toHaveProperty('date_from');
  });
});

describe('resolveAlbumId', () => {
  it.each<[string | undefined, string | null, string]>([
    ['7', null, '7'], ['', '3', '3'], [undefined, '3', '3'], ['7', '3', '7'], ['0', '3', ''], ['', null, ''], [undefined, null, ''],
  ])('query %s over path %s opens "%s"', (query, path, expected) => {
    expect(resolveAlbumId(query, path)).toBe(expected);
  });
});
