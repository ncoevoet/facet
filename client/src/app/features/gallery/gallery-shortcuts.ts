import { I18N } from '../../core/i18n/keys';
import {
  actionKeys, FIXED_SHORTCUTS, fixedKeys, SHORTCUT_GROUPS, SHORTCUT_REGISTRY, ShortcutAction, ShortcutActionId, ShortcutKeys, ShortcutScope,
} from '../../core/services/shortcut-registry';

/** The keyboard references, one builder per page. They feed the `?` shortcuts
 *  dialog and, for the gallery, the help dialog the user menu opens on the
 *  gallery routes. Every row comes from the shortcut registry, so they can never
 *  list different keys, and they show the keys the user actually remapped. */
export interface ShortcutRow { keys: readonly string[]; labelKey: string; }

export interface ShortcutSection { titleKey: string; rows: ShortcutRow[]; noteKey?: string; }

/** The rows live in all of `scopes`, group by group, the remappable ones of a group first. */
function scopeRows(map: ShortcutKeys, ...scopes: ShortcutScope[]): ShortcutRow[] {
  return SHORTCUT_GROUPS.flatMap(({ id: group }) => {
    const here = (row: Pick<ShortcutAction, 'scopes' | 'group'>) => row.group === group && scopes.every(scope => row.scopes.includes(scope));
    return [
      ...SHORTCUT_REGISTRY.filter(here).map((action: ShortcutAction & { id: ShortcutActionId }) => (
        { keys: [...(action.alsoKeys ?? []), ...actionKeys(map, action.id)], labelKey: action.labelKey })),
      ...FIXED_SHORTCUTS.filter(here).map(row => row.after ? { keys: fixedKeys(map, row), labelKey: row.labelKey } : row),
    ];
  });
}

export function galleryShortcutSection(map: ShortcutKeys): ShortcutSection {
  return { titleKey: I18N.shortcuts.section_gallery, rows: scopeRows(map, 'gallery') };
}

/** @param shared the photo page of a shared album, where few of the keys work */
export function photoShortcutSection(map: ShortcutKeys, shared = false): ShortcutSection {
  return { titleKey: I18N.shortcuts.section_detail, rows: shared ? scopeRows(map, 'photo', 'shared') : scopeRows(map, 'photo') };
}

export function globalShortcutSection(map: ShortcutKeys, shared = false): ShortcutSection {
  return shared ? { titleKey: I18N.shortcuts.section_global, rows: scopeRows(map, 'global', 'shared') }
    : { titleKey: I18N.shortcuts.section_global, rows: scopeRows(map, 'global'), noteKey: I18N.shortcuts.global_note };
}
