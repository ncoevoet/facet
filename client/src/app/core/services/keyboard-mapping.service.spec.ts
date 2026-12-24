import { TestBed } from '@angular/core/testing';
import { DEFAULT_KEYMAP, KeyboardMappingService, KEYMAP_STORAGE_KEY } from './keyboard-mapping.service';
import { isPageShortcutBlocked } from '../../shared/utils/keyboard';

describe('KeyboardMappingService', () => {
  const stored = (): unknown => JSON.parse(localStorage.getItem(KEYMAP_STORAGE_KEY)!);

  afterEach(() => localStorage.removeItem(KEYMAP_STORAGE_KEY));

  it('defaults to the built-in bindings when nothing is saved', () => {
    expect(TestBed.inject(KeyboardMappingService).keymap()).toEqual(DEFAULT_KEYMAP);
  });

  it('gives new installs the Stack shortcut S', () => {
    expect(TestBed.inject(KeyboardMappingService).keymap().stack).toBe('s');
  });

  it.each(['favourite', 'reject', 'keep', 'focusSearch', 'toggleSidebar', 'swapLayout'] as const)('preserves an older valid map assigning S to %s', action => {
    const older: Partial<typeof DEFAULT_KEYMAP> = { ...DEFAULT_KEYMAP };
    delete older.stack;
    const saved = { ...older, [action]: 's' };
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify(saved));
    const service = TestBed.inject(KeyboardMappingService);
    expect(service.keymap()).toEqual({ ...saved, stack: '' });
    expect(service.matches(new KeyboardEvent('keydown', { key: 's' }), 'stack')).toBe(false);
    expect(service.setKey('stack', 's')).toBe('in_use');
    expect(service.setKey('stack', 'q')).toBeNull();
    expect(stored()).toEqual({ ...saved, stack: 'q' });
  });

  it('keeps an explicitly unassigned Stack action after another preference is saved', () => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ ...DEFAULT_KEYMAP, stack: '', focusSearch: 's' }));
    const service = TestBed.inject(KeyboardMappingService);
    expect(service.keymap().stack).toBe('');
    service.setKey('focusSearch', 'q');
    expect(stored()).toEqual({ ...DEFAULT_KEYMAP, stack: '', focusSearch: 'q' });
  });

  /** What 1.34.0 saved: the seven actions it knew, and nothing else. */
  const V1_34 = { favourite: 'f', reject: 'x', keep: 'k', focusSearch: '/', toggleSidebar: 'b', swapLayout: 'v', stack: 's' };

  it('loads a map saved by 1.34.0 unchanged and gives the new actions their default keys', () => {
    const saved = { ...V1_34, reject: 'r', keep: 'j' };
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify(saved));
    expect(TestBed.inject(KeyboardMappingService).keymap()).toEqual({ ...DEFAULT_KEYMAP, ...saved });
  });

  it.each([
    ['i', 'detailsPanel'], ['t', 'tooltipPlace'], ['h', 'hideBursts'], ['a', 'addToAlbum'], ['l', 'manualTags'],
    ['g', 'goTo'], ['z', 'zoomActual'], ['+', 'zoomIn'], ['-', 'zoomOut'], ['[', 'setPrevious'], [']', 'setNext'], ['o', 'swapEdit'],
  ] as const)('leaves an older favourite on %s in place and the new %s action unassigned', (key, added) => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ ...V1_34, favourite: key }));
    const service = TestBed.inject(KeyboardMappingService);
    expect(service.keymap()).toEqual({ ...DEFAULT_KEYMAP, favourite: key, [added]: '' });
    expect(service.matches(new KeyboardEvent('keydown', { key }), added)).toBe(false);
  });

  it('keeps a gallery-only key that a new photo-page action uses, as the two are never live together', () => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ ...V1_34, stack: 'o' }));
    expect(TestBed.inject(KeyboardMappingService).keymap()).toEqual({ ...DEFAULT_KEYMAP, stack: 'o' });
  });

  it('lowercases a captured key and persists it per browser', () => {
    const service = TestBed.inject(KeyboardMappingService);
    service.setKey('reject', 'R');
    expect(service.keymap().reject).toBe('r');
    expect(stored()).toEqual({ ...DEFAULT_KEYMAP, reject: 'r' });
  });

  it('updates the live signal the page handlers read', () => {
    const service = TestBed.inject(KeyboardMappingService);
    const before = service.keymap().favourite;
    service.setKey('favourite', 'q');
    expect(service.keymap().favourite).toBe('q');
    expect(before).toBe(DEFAULT_KEYMAP.favourite);
  });

  it('falls back to the defaults for malformed saved values', () => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ favourite: 'ZZ', reject: 7, keep: true, focusSearch: '//', toggleSidebar: 'w' }));
    const service = TestBed.inject(KeyboardMappingService);
    expect(service.keymap().favourite).toBe(DEFAULT_KEYMAP.favourite);
    expect(service.keymap().reject).toBe(DEFAULT_KEYMAP.reject);
    expect(service.keymap().keep).toBe(DEFAULT_KEYMAP.keep);
    expect(service.keymap().focusSearch).toBe(DEFAULT_KEYMAP.focusSearch);
    expect(service.keymap().toggleSidebar).toBe('w');
  });

  it('falls back to the defaults for unparsable storage', () => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, '{not json');
    expect(TestBed.inject(KeyboardMappingService).keymap()).toEqual(DEFAULT_KEYMAP);
  });

  it('refuses a reserved key or one another action holds, and keeps the old binding', () => {
    const service = TestBed.inject(KeyboardMappingService);
    for (const key of ['0', '7', ' ', '?']) expect(service.setKey('favourite', key)).toBe('reserved');
    expect(service.setKey('favourite', 'X')).toBe('in_use');
    expect(service.keymap()).toEqual(DEFAULT_KEYMAP);
    expect(localStorage.getItem(KEYMAP_STORAGE_KEY)).toBeNull();
  });

  it.each(['r', 's', 't', 'x', 'z'])('keeps %s for the pages that use it: refused for a key that works everywhere, free for the photo page', key => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ tooltipPlace: 'q', stack: 'w', reject: 'y', zoomActual: 'u', goTo: key }));
    const service = TestBed.inject(KeyboardMappingService);
    expect(service.keymap().goTo).toBe('g');
    expect(service.setKey('goTo', key)).toBe('in_use');
    expect(service.setKey('zoomActual', key)).toBeNull();
  });

  it('refuses a character that lowercases to more than one, instead of losing it on reload', () => {
    const service = TestBed.inject(KeyboardMappingService);
    expect(service.setKey('favourite', 'İ')).toBe('reserved');
    expect(service.keymap().favourite).toBe(DEFAULT_KEYMAP.favourite);
  });

  it('ignores a saved reserved key', () => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ ...DEFAULT_KEYMAP, favourite: '7', reject: 'r' }));
    const service = TestBed.inject(KeyboardMappingService);
    expect(service.keymap().favourite).toBe(DEFAULT_KEYMAP.favourite);
    expect(service.keymap().reject).toBe('r');
  });

  it('returns two actions saved on one key to their defaults and keeps the other saved keys', () => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ ...DEFAULT_KEYMAP, favourite: 'q', reject: 'q', keep: 'j' }));
    expect(TestBed.inject(KeyboardMappingService).keymap()).toEqual({ ...DEFAULT_KEYMAP, keep: 'j' });
  });

  it('keeps a valid saved key when a reserved one beside it falls back', () => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ ...DEFAULT_KEYMAP, favourite: '7', keep: 'j' }));
    expect(TestBed.inject(KeyboardMappingService).keymap()).toEqual({ ...DEFAULT_KEYMAP, keep: 'j' });
  });

  it('leaves an action unassigned when its default is held by another saved action, and resets nothing', () => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ ...DEFAULT_KEYMAP, favourite: '7', reject: 'f', keep: 'j' }));
    expect(TestBed.inject(KeyboardMappingService).keymap()).toEqual({ ...DEFAULT_KEYMAP, favourite: '', reject: 'f', keep: 'j' });
  });

  it('resetAll restores every default and persists them', () => {
    const service = TestBed.inject(KeyboardMappingService);
    service.setKey('reject', 'r');
    service.resetAll();
    expect(service.keymap()).toEqual(DEFAULT_KEYMAP);
    expect(stored()).toEqual(DEFAULT_KEYMAP);
  });

  it('matches an event against the mapped key, case-insensitively', () => {
    const service = TestBed.inject(KeyboardMappingService);
    service.setKey('reject', 'r');
    expect(service.matches(new KeyboardEvent('keydown', { key: 'R' }), 'reject')).toBe(true);
    expect(service.matches(new KeyboardEvent('keydown', { key: 'x' }), 'reject')).toBe(false);
  });

  it('compares Shift for letters, so H and Shift+H are two shortcuts', () => {
    const service = TestBed.inject(KeyboardMappingService);
    const plain = new KeyboardEvent('keydown', { key: 'h' });
    const shifted = new KeyboardEvent('keydown', { key: 'H', shiftKey: true });
    expect([service.matches(plain, 'hideBursts'), service.matches(plain, 'showHidden')]).toEqual([true, false]);
    expect([service.matches(shifted, 'hideBursts'), service.matches(shifted, 'showHidden')]).toEqual([false, true]);
    // No action is on Shift+S, so Shift does not get in the way of S.
    expect(service.matches(new KeyboardEvent('keydown', { key: 'S', shiftKey: true }), 'stack')).toBe(true);
    // Caps Lock writes a capital without Shift.
    expect(service.matches(new KeyboardEvent('keydown', { key: 'H' }), 'hideBursts')).toBe(true);
  });

  it('gives a Shift action a key of its own: free beside the plain letter, refused beside another Shift action', () => {
    const service = TestBed.inject(KeyboardMappingService);
    expect(service.setKey('showHidden', 'b')).toBeNull();
    expect(service.matches(new KeyboardEvent('keydown', { key: 'B', shiftKey: true }), 'showHidden')).toBe(true);
    expect(service.matches(new KeyboardEvent('keydown', { key: 'B', shiftKey: true }), 'toggleSidebar')).toBe(false);
    // Shift is not compared for a character that is not a letter, so there the two would fire together.
    expect(service.setKey('showHidden', '/')).toBe('in_use');
  });

  it.each([
    ['/', 'focusSearch', { shiftKey: true }],
    ['+', 'zoomIn', {}],
    ['+', 'zoomIn', { shiftKey: true }],
    ['[', 'setPrevious', { ctrlKey: true, altKey: true, modifierAltGraph: true }],
    [']', 'setNext', { ctrlKey: true, altKey: true, modifierAltGraph: true }],
  ] as const)('reads %s as an AZERTY keyboard sends it', (key, action, modifiers) => {
    const event = new KeyboardEvent('keydown', { key, ...modifiers });
    expect(isPageShortcutBlocked(event)).toBe(false);
    expect(TestBed.inject(KeyboardMappingService).matches(event, action)).toBe(true);
  });
});
