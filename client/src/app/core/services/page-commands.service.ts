import { Injectable } from '@angular/core';
import { isImeKeystroke } from '../../shared/utils/keyboard';
import { KeyboardMappingService } from './keyboard-mapping.service';
import {
  FIXED_SHORTCUTS, FixedShortcutId, SHORTCUT_REGISTRY, ShortcutActionId, ShortcutKeys, shortcutKeys,
} from './shortcut-registry';

/** What one action does on the page that is open. */
export interface PageAction {
  /** Whether it would do something now. When not, its key does nothing and the palette leaves it out. */
  enabled(): boolean;
  run(): void;
  /** Holding the key down keeps running it. */
  repeats?: true;
}

export type PageActions = Partial<Record<ShortcutActionId | FixedShortcutId, PageAction>>;

/** One line of the command palette. */
export interface PageCommand {
  labelKey: string;
  /** More about it, already in the interface language. */
  detail?: string;
  icon?: string;
  /** Its key caps; empty for a command without a key. */
  keys: readonly string[];
  run(): void;
}

/** The actions that can run now, in the order of the registry, as palette lines. */
export function pageCommands(map: ShortcutKeys, actions: PageActions): PageCommand[] {
  return [...SHORTCUT_REGISTRY, ...FIXED_SHORTCUTS].flatMap(row => {
    const id = 'id' in row ? row.id : undefined;
    const action = id && actions[id];
    return id && action?.enabled() ? [{ labelKey: row.labelKey, keys: shortcutKeys(map, id), run: () => { if (action.enabled()) action.run(); } }] : [];
  });
}

/** Runs the remappable action of `actions` that `event` is the key of. False when there is none or it cannot run now. */
export function runPageAction(event: KeyboardEvent, keymap: KeyboardMappingService, actions: PageActions): boolean {
  const pressed = SHORTCUT_REGISTRY.find(row => actions[row.id] && keymap.matches(event, row.id));
  const action = pressed && actions[pressed.id];
  if (!action || (event.repeat && !action.repeats) || isImeKeystroke(event) || !action.enabled()) return false;
  event.preventDefault();
  action.run();
  return true;
}

/** Lets the open page hand its commands to the command palette, which the app shell owns. */
@Injectable({ providedIn: 'root' })
export class PageCommandsService {
  private source: (() => PageCommand[]) | null = null;

  /** What the open page can run now. */
  commands(): PageCommand[] { return this.source?.() ?? []; }

  /** Makes `source` the page's commands. The returned function takes them back, unless another page has replaced them. */
  provide(source: () => PageCommand[]): () => void {
    this.source = source;
    return () => { if (this.source === source) this.source = null; };
  }
}
