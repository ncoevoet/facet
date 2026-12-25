import { I18N } from '../i18n/keys';
import {
  FIXED_SHORTCUTS, needsShift, REDO_SHORTCUT_ROW, SHORTCUT_GROUPS, SHORTCUT_REGISTRY, shareScope, ShortcutAction, UNDO_SHORTCUT_ROW,
} from './shortcut-registry';
import { assignableKey, DEFAULT_KEYMAP } from './keyboard-mapping.service';
import { galleryShortcutSection, globalShortcutSection, photoShortcutSection } from '../../features/gallery/gallery-shortcuts';
import { CULLING_SHORTCUT_SECTIONS, STACK_SHORTCUT_SECTIONS } from '../../features/gallery/culling-shortcuts';
import { isPageShortcutBlocked } from '../../shared/utils/keyboard';

describe('SHORTCUT_REGISTRY', () => {
  it('has unique ids, and every default is assignable', () => {
    const ids = SHORTCUT_REGISTRY.map(a => a.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const a of SHORTCUT_REGISTRY) expect(assignableKey(a.defaultKey)).toBe(a.defaultKey);
  });

  it('gives no two actions on the same page the same default key', () => {
    const chord = (a: ShortcutAction) => (needsShift(a, a.defaultKey) ? 'Shift+' : '') + a.defaultKey;
    for (const a of SHORTCUT_REGISTRY) {
      for (const b of SHORTCUT_REGISTRY) {
        if (a !== b && a.defaultKey && shareScope(a, b)) expect(chord(b), `${a.id} vs ${b.id}`).not.toBe(chord(a));
      }
    }
  });

  it('gives Shift to letters only, where it can be told apart', () => {
    for (const a of SHORTCUT_REGISTRY as readonly ShortcutAction[]) if (a.shift) expect(needsShift(a, a.defaultKey), a.id).toBe(true);
  });

  it('puts every row in one of the listed groups', () => {
    const groups = SHORTCUT_GROUPS.map(group => group.id);
    for (const row of [...SHORTCUT_REGISTRY, ...FIXED_SHORTCUTS]) expect(groups).toContain(row.group);
  });

  it('is the source of the default keymap', () => {
    expect(Object.keys(DEFAULT_KEYMAP)).toEqual(SHORTCUT_REGISTRY.map(a => a.id));
  });

  it('treats actions on disjoint pages as free to share a key', () => {
    expect(shareScope({ scopes: ['gallery'] }, { scopes: ['photo'] })).toBe(false);
    expect(shareScope({ scopes: ['gallery', 'photo'] }, { scopes: ['photo'] })).toBe(true);
    expect(shareScope({ scopes: ['global'] }, { scopes: ['photo'] })).toBe(true);
  });

  it.each([
    ['gallery', galleryShortcutSection],
    ['photo', photoShortcutSection],
    ['global', globalShortcutSection],
  ] as const)('lists every %s action in that page\'s ? reference, under the registry label', (scope, build) => {
    const labels = build(DEFAULT_KEYMAP).rows.map(r => r.labelKey);
    for (const a of [...SHORTCUT_REGISTRY, ...FIXED_SHORTCUTS].filter(x => (x.scopes as readonly string[]).includes(scope))) {
      expect(labels).toContain(a.labelKey);
    }
    // The dialog tracks its rows by label.
    expect(new Set(labels).size).toBe(labels.length);
  });

  it('shows the user\'s key, not the default, and an empty key list when unassigned', () => {
    const rows = galleryShortcutSection({ ...DEFAULT_KEYMAP, reject: 'r', stack: '' }).rows;
    const byLabel = (id: string) => rows.find(r => r.labelKey === SHORTCUT_REGISTRY.find(a => a.id === id)!.labelKey)!;
    expect(byLabel('reject').keys).toEqual(['0', 'R']);
    expect(byLabel('stack').keys).toEqual([]);
  });

  it('lists the photo page\'s own keys, with Shift where the action needs it', () => {
    const keysOf = (map: typeof DEFAULT_KEYMAP, label: string) => photoShortcutSection(map).rows.find(row => row.labelKey === label)?.keys;
    expect(keysOf(DEFAULT_KEYMAP, I18N.shortcuts.actual_pixels)).toEqual(['Z']);
    expect(keysOf({ ...DEFAULT_KEYMAP, keep: 'z', zoomActual: '' }, I18N.shortcuts.actual_pixels)).toEqual([]);
    expect(keysOf(DEFAULT_KEYMAP, I18N.shortcuts.face_boxes)).toEqual(['Shift', 'F']);
    expect(keysOf(DEFAULT_KEYMAP, I18N.photo_detail.back)).toEqual(['Backspace']);
  });

  it('shows the go-to letters after the key that starts them, and none once that key is unassigned', () => {
    const persons = (map: typeof DEFAULT_KEYMAP) => globalShortcutSection(map).rows.find(row => row.labelKey === I18N.nav.persons)!.keys;
    expect(persons(DEFAULT_KEYMAP)).toEqual(['G', 'P']);
    expect(persons({ ...DEFAULT_KEYMAP, goTo: 'j' })).toEqual(['J', 'P']);
    expect(persons({ ...DEFAULT_KEYMAP, goTo: '' })).toEqual([]);
  });

  it('lists Ctrl/Cmd+Z on every page that offers a snackbar Undo', () => {
    expect(galleryShortcutSection(DEFAULT_KEYMAP).rows).toContain(UNDO_SHORTCUT_ROW);
    // The photo page's face menu offers Undo for "Ignore detection".
    expect(photoShortcutSection(DEFAULT_KEYMAP).rows).toContain(UNDO_SHORTCUT_ROW);
    expect(CULLING_SHORTCUT_SECTIONS[0].rows).toContain(UNDO_SHORTCUT_ROW);
    expect(STACK_SHORTCUT_SECTIONS[0].rows).toContain(UNDO_SHORTCUT_ROW);
  });

  it('lists Ctrl/Cmd+Shift+Z right after Ctrl/Cmd+Z wherever the Undo row is', () => {
    const sections = [galleryShortcutSection(DEFAULT_KEYMAP), photoShortcutSection(DEFAULT_KEYMAP), ...CULLING_SHORTCUT_SECTIONS, ...STACK_SHORTCUT_SECTIONS];
    for (const { rows } of sections) {
      const undo = rows.indexOf(UNDO_SHORTCUT_ROW);
      if (undo >= 0) expect(rows[undo + 1]).toBe(REDO_SHORTCUT_ROW);
      else expect(rows).not.toContain(REDO_SHORTCUT_ROW);
    }
  });

  it('gives the fixed undo/redo chords a modifier, so an action remapped to Z cannot collide with them', () => {
    for (const row of [UNDO_SHORTCUT_ROW, REDO_SHORTCUT_ROW]) expect(row.keys[0]).toBe('⌘/Ctrl');
    const blocked = (init: KeyboardEventInit) => isPageShortcutBlocked(new KeyboardEvent('keydown', { key: 'z', ...init }));
    expect(blocked({})).toBe(false);
    expect(blocked({ ctrlKey: true })).toBe(true);
    expect(blocked({ metaKey: true })).toBe(true);
  });
});
