import { inject, Pipe, PipeTransform } from '@angular/core';
import { I18N } from '../../core/i18n/keys';
import { I18nService } from '../../core/services/i18n.service';
import { KeyboardMappingService } from '../../core/services/keyboard-mapping.service';
import { FixedShortcutId, ShortcutActionId, shortcutKeys } from '../../core/services/shortcut-registry';

/**
 * Puts the current key of an action behind the translated text of its button: "Filters (B)". The text
 * stays as it is without an action, or while the action has no key. Impure, because the user can change
 * the key and the language while the button is on screen.
 */
@Pipe({ name: 'shortcutHint', pure: false })
export class ShortcutHintPipe implements PipeTransform {
  private readonly i18n = inject(I18nService);
  private readonly keymap = inject(KeyboardMappingService).keymap;

  transform(label: string, action?: ShortcutActionId | FixedShortcutId | null): string {
    const keys = action ? shortcutKeys(this.keymap(), action) : [];
    return keys.length ? this.i18n.t(I18N.shortcuts.with_key, { label, key: keys.join('+') }) : label;
  }
}
