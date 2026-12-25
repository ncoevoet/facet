import { Injectable, signal } from '@angular/core';
import {
  isLetter, needsShift, SHORTCUT_REGISTRY, ShortcutAction, ShortcutActionId, ShortcutKeys, ShortcutScope, shareScope, shortcutAction,
} from './shortcut-registry';

export const DEFAULT_KEYMAP = Object.fromEntries(
  SHORTCUT_REGISTRY.map(a => [a.id, a.defaultKey]),
) as ShortcutKeys;

const ACTION_IDS: ShortcutActionId[] = SHORTCUT_REGISTRY.map(a => a.id);

/** The own letters of the pages that have no list of actions here: an action that works on every page may not take
 *  them. `T` and `S` are tie and skip on the comparison page. `S`, `X` and `R` answer a suggested stack, and `Z` turns on
 *  the loupe of the culling, scenes and junk pages. */
const OTHER_PAGES_KEYS = ['r', 's', 't', 'x', 'z'];

/** Whether `key` is held by an action other than `action` that shares a page with it.
 *  `H` and `Shift+H` are two keys; `/` and Shift with `/` are one, as Shift is not compared there. */
function heldInScope(map: Partial<ShortcutKeys>, action: ShortcutActionId, key: string): boolean {
  const own = shortcutAction(action);
  if (own.scopes.includes('global') && OTHER_PAGES_KEYS.includes(key)) return true;
  return ACTION_IDS.some(other => {
    const holder: ShortcutAction = shortcutAction(other);
    return other !== action && map[other] === key && needsShift(holder, key) === needsShift(own, key) && shareScope(own, holder);
  });
}

export const KEYMAP_STORAGE_KEY = 'facet_keymap';

/** Keys no action may take: 1–5 rate and 0 rejects, and 6–9 are held back
 *  with them so no digit ever triggers an action; Space selects the focused
 *  photo and ? opens the shortcut reference. */
const RESERVED_KEYS = new Set(['0', '1', '2', '3', '4', '5', '6', '7', '8', '9', ' ', '?']);

/** The stored form of a pressed key — lowercased, one character, not
 *  reserved — or null when no action may take it. Lowercasing can lengthen a
 *  character (`İ` becomes two code units), so length is checked after it. */
export function assignableKey(key: string): string | null {
  const k = key.toLowerCase();
  return k.length === 1 && !RESERVED_KEYS.has(k) ? k : null;
}

/** The saved keys, checked against the registry of this version. A saved key that no
 *  other action of the same page holds is kept, and an action saved without a key stays
 *  without one. Every other action (new in this version, a reserved key, or a key two
 *  actions were saved on) gets its default when that key is free, and no key when an
 *  older choice already uses it, so one keystroke never fires two actions. */
function load(): ShortcutKeys {
  try {
    const raw = localStorage.getItem(KEYMAP_STORAGE_KEY);
    if (!raw) return { ...DEFAULT_KEYMAP };
    const saved = JSON.parse(raw) as Partial<Record<ShortcutActionId, unknown>>;
    const valid: Partial<Record<ShortcutActionId, string>> = {};
    for (const action of ACTION_IDS) {
      const v = saved[action];
      const key = typeof v === 'string' ? assignableKey(v) : null;
      if (key) valid[action] = key;
    }
    const kept: Partial<Record<ShortcutActionId, string>> = {};
    for (const action of ACTION_IDS) {
      const key = saved[action] === '' ? '' : valid[action];
      if (key !== undefined && !(key && heldInScope(valid, action, key))) kept[action] = key;
    }
    return Object.fromEntries(ACTION_IDS.map(action =>
      [action, kept[action] ?? (heldInScope(kept, action, DEFAULT_KEYMAP[action]) ? '' : DEFAULT_KEYMAP[action])])) as ShortcutKeys;
  } catch {
    return { ...DEFAULT_KEYMAP };
  }
}

/** Per-browser keyboard mapping for the gallery and photo-page actions,
 *  persisted in localStorage. Defaults match the built-in bindings; the user
 *  can reassign the primary key of each action from the settings dialog. */
@Injectable({ providedIn: 'root' })
export class KeyboardMappingService {
  readonly keymap = signal<ShortcutKeys>(load());

  /** Assigns `key` to `action`. Refuses a key no action may take
   *  (`'reserved'`) or one held by another action on a page this one is
   *  live on (`'in_use'`). */
  setKey(action: ShortcutActionId, key: string): 'reserved' | 'in_use' | null {
    const k = assignableKey(key);
    if (!k) return 'reserved';
    const map = this.keymap();
    if (heldInScope(map, action, k)) return 'in_use';
    this.save({ ...map, [action]: k });
    return null;
  }

  resetAll(): void {
    this.save({ ...DEFAULT_KEYMAP });
  }

  private save(map: ShortcutKeys): void {
    this.keymap.set(map);
    try { localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify(map)); } catch { /* session-only */ }
  }

  /** The action `event` is the key of on a page, if any. */
  actionOf(event: KeyboardEvent, scope: ShortcutScope): ShortcutActionId | undefined {
    return SHORTCUT_REGISTRY.find(({ id, scopes }: ShortcutAction & { id: ShortcutActionId }) =>
      (scopes.includes(scope) || scopes.includes('global')) && this.matches(event, id))?.id;
  }

  /** Whether `event` is the key currently mapped to `action`. Shift counts for a letter
   *  only, as some keyboards need it to type `/` or `+`, and only where `F` and `Shift+F`
   *  are two shortcuts: a letter without such a twin works with Shift held down too. */
  matches(event: KeyboardEvent, action: ShortcutActionId): boolean {
    const map = this.keymap();
    const key = map[action];
    if (!key || event.key.toLowerCase() !== key) return false;
    const row = shortcutAction(action);
    if (!isLetter(key) || event.shiftKey === needsShift(row, key)) return true;
    return event.shiftKey && !SHORTCUT_REGISTRY.some((other: ShortcutAction & { id: ShortcutActionId }) =>
      !!other.shift && map[other.id] === key && shareScope(other, row));
  }
}
