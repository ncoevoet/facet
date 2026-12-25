import { I18N } from '../i18n/keys';

/** A page whose keyboard handler reads the actions; `global` ones are live on
 *  every page with the app's menu, and `shared` marks those that a shared album,
 *  which has no menu, keeps. Two actions may share a key only when they share no scope. */
export type ShortcutScope = 'gallery' | 'photo' | 'global' | 'shared';

/** What a row is about. The keymap dialog puts a heading over each group, and
 *  the `?` reference lists its rows in the order of `SHORTCUT_GROUPS`. */
export type ShortcutGroup = 'review' | 'view' | 'select' | 'move' | 'app';

export const SHORTCUT_GROUPS: readonly { id: ShortcutGroup; labelKey: string }[] = [
  { id: 'review', labelKey: I18N.gallery.sidebar.tabs.review },
  { id: 'view', labelKey: I18N.gallery.sidebar.tabs.display },
  { id: 'select', labelKey: I18N.shortcuts.group_select },
  { id: 'move', labelKey: I18N.nav.navigation },
  { id: 'app', labelKey: I18N.shortcuts.section_global },
];

interface ShortcutEntry {
  scopes: readonly ShortcutScope[];
  group: ShortcutGroup;
  /** The one name of the action, wherever it is listed. */
  labelKey: string;
}

/** An action whose key the user can change. */
export interface ShortcutAction extends ShortcutEntry {
  /** Stable id: the key under which the user's choice is saved. */
  id: string;
  /** Lowercased single character, or '' for an action that starts unassigned. */
  defaultKey: string;
  /** The key is pressed with Shift. Only letters: see `needsShift`. */
  shift?: true;
  /** Fixed keys that do the same thing (`0` also rejects). */
  alsoKeys?: readonly string[];
}

/** The fixed actions a page or the app shell can also run from the command palette or name in a tooltip. */
export type FixedShortcutId = 'undo' | 'redo' | 'quickStack' | 'selectAll' | 'clearSelection' | 'openPhoto' | 'back' | 'help';

/** An action on a named key or a chord, which the user cannot change. */
export interface FixedShortcut extends ShortcutEntry {
  id?: FixedShortcutId;
  keys: readonly string[];
  /** Pressed after the key of this action (`G`, then `P`). */
  after?: 'goTo';
}

/** The remappable keyboard actions. The keymap dialog, the saved-keymap loader,
 *  the `?` reference, the button tooltips and the command palette all read this
 *  table and `FIXED_SHORTCUTS`. An action added here shows in the first three at
 *  once. Its key does something, and the palette lists it, only on a page that has
 *  a `PageAction` for its id; a button names its key with the `shortcutHint` pipe. */
export const SHORTCUT_REGISTRY = [
  { id: 'favourite', defaultKey: 'f', scopes: ['gallery', 'photo'], group: 'review', labelKey: I18N.shortcuts.favorite },
  { id: 'reject', defaultKey: 'x', alsoKeys: ['0'], scopes: ['gallery', 'photo'], group: 'review', labelKey: I18N.shortcuts.reject },
  { id: 'keep', defaultKey: 'k', scopes: ['gallery', 'photo'], group: 'review', labelKey: I18N.review.shortcut },
  { id: 'focusSearch', defaultKey: '/', scopes: ['gallery'], group: 'view', labelKey: I18N.shortcuts.focus_search },
  { id: 'toggleSidebar', defaultKey: 'b', scopes: ['gallery'], group: 'view', labelKey: I18N.shortcuts.toggle_filters },
  { id: 'swapLayout', defaultKey: 'v', scopes: ['gallery'], group: 'view', labelKey: I18N.shortcuts.toggle_layout },
  { id: 'detailsPanel', defaultKey: 'i', scopes: ['gallery'], group: 'view', labelKey: I18N.shortcuts.details_panel },
  { id: 'tooltipPlace', defaultKey: 't', scopes: ['gallery'], group: 'view', labelKey: I18N.shortcuts.tooltip_place },
  { id: 'hideBursts', defaultKey: 'h', scopes: ['gallery'], group: 'view', labelKey: I18N.shortcuts.hide_bursts },
  { id: 'showHidden', defaultKey: 'h', shift: true, scopes: ['gallery'], group: 'view', labelKey: I18N.shortcuts.show_hidden },
  { id: 'zoomActual', defaultKey: 'z', scopes: ['photo'], group: 'view', labelKey: I18N.shortcuts.actual_pixels },
  { id: 'zoomIn', defaultKey: '+', scopes: ['photo'], group: 'view', labelKey: I18N.gallery.compare.rendition.zoom_in },
  { id: 'zoomOut', defaultKey: '-', scopes: ['photo'], group: 'view', labelKey: I18N.gallery.compare.rendition.zoom_out },
  { id: 'faceBoxes', defaultKey: 'f', shift: true, scopes: ['photo'], group: 'view', labelKey: I18N.shortcuts.face_boxes },
  { id: 'swapEdit', defaultKey: 'o', scopes: ['photo'], group: 'view', labelKey: I18N.shortcuts.swap_edit },
  { id: 'stack', defaultKey: 's', scopes: ['gallery'], group: 'select', labelKey: I18N.shortcuts.stack },
  { id: 'addToAlbum', defaultKey: 'a', scopes: ['gallery'], group: 'select', labelKey: I18N.albums.add_photos },
  { id: 'manualTags', defaultKey: 'l', scopes: ['gallery'], group: 'select', labelKey: I18N.gallery.selection.edit_tags },
  { id: 'setPrevious', defaultKey: '[', scopes: ['photo'], group: 'move', labelKey: I18N.shortcuts.set_previous },
  { id: 'setNext', defaultKey: ']', scopes: ['photo'], group: 'move', labelKey: I18N.shortcuts.set_next },
  { id: 'goTo', defaultKey: 'g', scopes: ['global'], group: 'app', labelKey: I18N.shortcuts.go_to },
] as const satisfies readonly ShortcutAction[];

export type ShortcutActionId = (typeof SHORTCUT_REGISTRY)[number]['id'];

/** The key of each remappable action: one lowercased character, '' when unassigned. */
export type ShortcutKeys = Record<ShortcutActionId, string>;

/** Ctrl/Cmd+Z presses the snackbar's Undo while one is showing, or cancels a
 *  culling decision still counting down, and otherwise reverts the newest
 *  history entry that is not yet reverted (UndoService, HistoryUndoService).
 *  Fixed, not remappable: the keymap dialog maps only unmodified keys and every
 *  remappable handler stands down while Ctrl/Cmd is held, so neither chord can
 *  collide with a remapped key on any page. */
export const UNDO_SHORTCUT_ROW: FixedShortcut = { id: 'undo', keys: ['⌘/Ctrl', 'Z'], scopes: ['gallery', 'photo'], group: 'review', labelKey: I18N.shortcuts.undo };

/** Ctrl/Cmd+Shift+Z re-applies the newest change undone from the history. Listed
 *  wherever the Undo row is. */
export const REDO_SHORTCUT_ROW: FixedShortcut = { id: 'redo', keys: ['⌘/Ctrl', 'Shift', 'Z'], scopes: ['gallery', 'photo'], group: 'review', labelKey: I18N.shortcuts.redo };

/** The pages `G` jumps to, by the letter pressed after it, with the path of
 *  each in the main menu. The letters are fixed; `G` itself can be remapped. */
export const GO_TO_PAGES = [
  { letter: 'g', path: '/', labelKey: I18N.nav.gallery },
  { letter: 'p', path: '/persons', labelKey: I18N.nav.persons },
  { letter: 'a', path: '/albums', labelKey: I18N.nav.albums },
  { letter: 'm', path: '/map', labelKey: I18N.nav.map },
  { letter: 'c', path: '/culling', labelKey: I18N.nav.culling },
  { letter: 's', path: '/stats', labelKey: I18N.nav.stats },
] as const;

/** The keys the user cannot change. */
export const FIXED_SHORTCUTS: readonly FixedShortcut[] = [
  { keys: ['1', '–', '5'], scopes: ['gallery', 'photo'], group: 'review', labelKey: I18N.shortcuts.rate },
  UNDO_SHORTCUT_ROW,
  REDO_SHORTCUT_ROW,
  { keys: ['Space'], scopes: ['gallery'], group: 'select', labelKey: I18N.shortcuts.toggle_select },
  { keys: ['Shift', '←', '→', '↑', '↓'], scopes: ['gallery'], group: 'select', labelKey: I18N.shortcuts.extend_selection },
  { id: 'selectAll', keys: ['Ctrl', 'A'], scopes: ['gallery'], group: 'select', labelKey: I18N.shortcuts.select_all },
  { id: 'clearSelection', keys: ['Esc'], scopes: ['gallery'], group: 'select', labelKey: I18N.shortcuts.clear_selection },
  { id: 'quickStack', keys: ['⌘/Ctrl', 'Shift', 'S'], scopes: ['gallery'], group: 'select', labelKey: I18N.shortcuts.quick_stack },
  { keys: ['←', '→', '↑', '↓'], scopes: ['gallery'], group: 'move', labelKey: I18N.shortcuts.navigate },
  { keys: ['PageUp', 'PageDown'], scopes: ['gallery'], group: 'move', labelKey: I18N.shortcuts.page_move },
  { id: 'openPhoto', keys: ['Enter'], scopes: ['gallery'], group: 'move', labelKey: I18N.shortcuts.open_detail },
  { keys: ['Shift', 'F10'], scopes: ['gallery'], group: 'move', labelKey: I18N.shortcuts.context_menu },
  { keys: ['↑', '↓'], scopes: ['photo'], group: 'move', labelKey: I18N.shortcuts.navigate },
  { keys: ['←', '→'], scopes: ['photo'], group: 'move', labelKey: I18N.shortcuts.navigate_set },
  { keys: ['Esc'], scopes: ['photo', 'shared'], group: 'move', labelKey: I18N.shortcuts.close },
  { id: 'back', keys: ['Backspace'], scopes: ['photo'], group: 'move', labelKey: I18N.photo_detail.back },
  ...GO_TO_PAGES.map(page => ({ keys: [page.letter.toUpperCase()], after: 'goTo', scopes: ['global'], group: 'app', labelKey: page.labelKey }) as const),
  { keys: ['⌘/Ctrl', 'K'], scopes: ['global'], group: 'app', labelKey: I18N.shortcuts.palette },
  { id: 'help', keys: ['?'], scopes: ['global', 'shared'], group: 'app', labelKey: I18N.shortcuts.show_help },
];

export function shortcutAction(id: ShortcutActionId): ShortcutAction {
  return SHORTCUT_REGISTRY.find(a => a.id === id)!;
}

/** Whether an action on `key` is pressed with Shift. Only a letter keeps the
 *  Shift of its action: `/` and `+` need Shift on some keyboards and not on
 *  others, so for them Shift says nothing. */
export function needsShift(action: Pick<ShortcutAction, 'shift'>, key: string): boolean {
  return !!action.shift && isLetter(key);
}

/** Whether Shift changes `key` into its capital, so that Shift is part of the shortcut. */
export function isLetter(key: string): boolean {
  return key.toLowerCase() !== key.toUpperCase();
}

/** Whether two actions are ever live on the same page, so must not share a key. */
export function shareScope(a: Pick<ShortcutAction, 'scopes'>, b: Pick<ShortcutAction, 'scopes'>): boolean {
  return a.scopes.includes('global') || b.scopes.includes('global') || a.scopes.some(s => b.scopes.includes(s));
}

/** The key caps of a remappable action, the user's key only; empty when unassigned. */
export function actionKeys(map: ShortcutKeys, id: ShortcutActionId): string[] {
  const key = map[id];
  if (!key) return [];
  return needsShift(shortcutAction(id), key) ? ['Shift', key.toUpperCase()] : [key.toUpperCase()];
}

/** The key caps of a fixed action; empty when it follows an action without a key. */
export function fixedKeys(map: ShortcutKeys, row: FixedShortcut): readonly string[] {
  if (!row.after) return row.keys;
  const before = actionKeys(map, row.after);
  return before.length ? [...before, ...row.keys] : [];
}

/** The key caps that jump to a page of the menu; empty when it has no letter. */
export function goToKeys(map: ShortcutKeys, path: string): string[] {
  const page = GO_TO_PAGES.find(entry => entry.path === path);
  const before = actionKeys(map, 'goTo');
  return page && before.length ? [...before, page.letter.toUpperCase()] : [];
}

/** The key caps of any action with an id, remappable or fixed. */
export function shortcutKeys(map: ShortcutKeys, id: ShortcutActionId | FixedShortcutId): readonly string[] {
  const fixed = FIXED_SHORTCUTS.find(row => row.id === id);
  return fixed ? fixedKeys(map, fixed) : actionKeys(map, id as ShortcutActionId);
}
