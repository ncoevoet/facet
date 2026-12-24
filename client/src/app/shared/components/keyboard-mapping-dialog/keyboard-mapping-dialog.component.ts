import { ChangeDetectionStrategy, Component, computed, DestroyRef, inject, signal } from '@angular/core';
import { DOCUMENT } from '@angular/common';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { TranslatePipe } from '../../../shared/pipes/translate.pipe';
import { i18nKeys, I18N } from '../../../core/i18n/keys';
import { KeyboardMappingService } from '../../../core/services/keyboard-mapping.service';
import {
  actionKeys, FIXED_SHORTCUTS, fixedKeys, needsShift, SHORTCUT_GROUPS, SHORTCUT_REGISTRY, shortcutAction, ShortcutActionId, ShortcutScope,
} from '../../../core/services/shortcut-registry';
import { isCommandChord } from '../../utils/keyboard';

/** The page a shortcut is limited to, or null when it works on more than one. */
function pageKey({ scopes }: { scopes: readonly ShortcutScope[] }): string | null {
  if (scopes.length !== 1 || scopes[0] === 'global') return null;
  return scopes[0] === 'photo' ? I18N.shortcuts.section_detail : I18N.shortcuts.section_gallery;
}

/** Lets the user reassign the primary key of each gallery and photo-page
 *  action. Click a row to enter capture mode, press the new key; Esc or Tab
 *  backs out, and a key held by another action or a reserved key is refused
 *  with an inline message. Modifier combos and multi-character key names
 *  (arrows, Home, F-keys) leave capture armed. The keys that cannot be changed
 *  are listed under the same headings, as plain rows. */
@Component({
  selector: 'app-keyboard-mapping-dialog',
  standalone: true,
  imports: [MatButtonModule, MatDialogModule, MatIconModule, TranslatePipe],
  changeDetection: ChangeDetectionStrategy.Eager,
  template: `
    <h2 mat-dialog-title class="!flex !items-center !gap-3 !text-base !font-semibold !m-0 !px-6 !pt-5 !pb-0 before:!content-none">
      <span class="w-9 h-9 rounded-lg bg-[var(--mat-sys-primary-container)] flex items-center justify-center shrink-0">
        <mat-icon aria-hidden="true" class="!text-xl !leading-none !w-5 !h-5 text-[var(--mat-sys-on-primary-container)]">keyboard</mat-icon>
      </span>
      <span class="flex flex-col">
        <span class="!text-base !font-semibold">{{ I18N.shortcuts.keymap_title | translate }}</span>
        <span class="!text-xs !font-normal text-[var(--mat-sys-on-surface-variant)] mt-0.5">{{ I18N.shortcuts.keymap_hint | translate }}</span>
      </span>
    </h2>
    <mat-dialog-content class="!px-6 !pb-1">
      @for (group of groups; track group.id) {
        <section class="flex flex-col gap-0.5" [attr.aria-labelledby]="'keymap-' + group.id">
          <h3 [id]="'keymap-' + group.id" class="m-0 px-2.5 pt-3 pb-1 text-xs font-medium text-[var(--mat-sys-on-surface-variant)]">{{ group.labelKey | translate }}</h3>
          @for (action of group.actions; track action.id) {
            <button type="button" [attr.data-keymap-row]="action.id"
                    class="w-full flex items-center gap-3 px-2.5 py-1.5 rounded-lg text-left transition-colors hover:bg-[var(--mat-sys-surface-container)]"
                    [class.!bg-[var(--mat-sys-surface-container)]]="capturing() === action.id"
                    (click)="startCapture(action.id, $event)">
              <span class="flex-1 text-sm">{{ action.labelKey | translate }}</span>
              @if (action.pageKey) { <span class="text-xs text-[var(--mat-sys-on-surface-variant)]">{{ action.pageKey | translate }}</span> }
              @if (capturing() === action.id) {
                <kbd class="px-2 py-1 rounded-md border border-[var(--mat-sys-primary)] bg-[var(--mat-sys-surface-container-high)] font-mono text-xs text-[var(--mat-sys-primary)] min-w-[3.5rem] text-center animate-pulse">
                  {{ I18N.shortcuts.press_key | translate }}
                </kbd>
              } @else {
                <kbd class="px-2 py-1 rounded-md border border-[var(--mat-sys-outline-variant)] bg-[var(--mat-sys-surface-container-high)] font-mono text-xs min-w-[3.5rem] text-center">
                  @if (keyLabels()[action.id]) {
                    {{ keyLabels()[action.id] }}
                  } @else {
                    {{ I18N.shortcuts.unassigned | translate }}
                  }
                </kbd>
              }
            </button>
          }
          @for (row of group.fixed; track $index) {
            <div data-keymap-fixed class="flex items-center gap-3 px-2.5 py-1.5 text-[var(--mat-sys-on-surface-variant)]">
              <span class="flex-1 text-sm">{{ row.labelKey | translate }}</span>
              @if (row.pageKey) { <span class="text-xs">{{ row.pageKey | translate }}</span> }
              <span class="flex shrink-0 gap-1">
                @for (key of row.keys(); track $index) {
                  <kbd class="px-1.5 py-0.5 rounded border border-[var(--mat-sys-outline-variant)] font-mono text-xs">{{ key }}</kbd>
                } @empty {
                  <span class="text-xs">{{ I18N.shortcuts.unassigned | translate }}</span>
                }
              </span>
            </div>
          }
        </section>
      }
    </mat-dialog-content>
    <mat-dialog-actions class="!flex-col !items-stretch !px-6 !pb-5">
      <p role="status" class="text-xs text-[var(--mat-sys-error)] mb-0" [class.mt-2]="error()">
        @if (error(); as message) {
          {{ message | translate }}
        }
      </p>
      <div class="flex items-center">
        <button mat-button (click)="resetAll()">{{ I18N.shortcuts.reset_keys | translate }}</button>
        <span class="flex-1"></span>
        <button mat-flat-button mat-dialog-close class="!rounded-lg !px-5">{{ I18N.dialog.ok | translate }}</button>
      </div>
    </mat-dialog-actions>
  `,
})
export class KeyboardMappingDialogComponent {
  protected readonly I18N = i18nKeys();
  private readonly mapping = inject(KeyboardMappingService);
  protected readonly groups = SHORTCUT_GROUPS.map(group => ({
    ...group,
    actions: SHORTCUT_REGISTRY.filter(action => action.group === group.id).map(action => ({ ...action, pageKey: pageKey(action) })),
    fixed: FIXED_SHORTCUTS.filter(row => row.group === group.id)
      .map(row => ({ labelKey: row.labelKey, pageKey: pageKey(row), keys: computed(() => fixedKeys(this.mapping.keymap(), row)) })),
  }));
  private readonly capturingAction = signal<ShortcutActionId | null>(null);
  private readonly errorMessage = signal('');
  protected readonly capturing = this.capturingAction.asReadonly();
  protected readonly error = this.errorMessage.asReadonly();
  protected readonly keyLabels = computed(() => {
    const map = this.mapping.keymap();
    return Object.fromEntries(SHORTCUT_REGISTRY.map(a => [a.id, actionKeys(map, a.id).join('+')]));
  });

  constructor() {
    // Capture phase on document: runs before the dialog overlay's Escape
    // handler on body and before page shortcuts (the photo page's Escape goes
    // back), so a key pressed while capturing reaches nothing else.
    const document = inject(DOCUMENT);
    const listener = (event: KeyboardEvent) => this.onKeydown(event);
    document.addEventListener('keydown', listener, true);
    inject(DestroyRef).onDestroy(() => document.removeEventListener('keydown', listener, true));
  }

  protected startCapture(action: ShortcutActionId, event: MouseEvent): void {
    event.stopPropagation();
    this.errorMessage.set('');
    this.capturingAction.set(action);
  }

  protected resetAll(): void {
    this.mapping.resetAll();
    this.errorMessage.set('');
    this.capturingAction.set(null);
  }

  private onKeydown(event: KeyboardEvent): void {
    const action = this.capturingAction();
    if (!action) return;
    if (event.key === 'Tab') {
      this.capturingAction.set(null);
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    if (event.key === 'Escape') {
      this.capturingAction.set(null);
      return;
    }
    if (event.key.length !== 1 || isCommandChord(event)) return;
    // Shift with the `é` key of a French keyboard types 2, so an accented letter counts for a Shift action only when Shift typed it.
    if (needsShift(shortcutAction(action), event.key) && !event.shiftKey && !/[a-z]/i.test(event.key)) return;
    const refused = this.mapping.setKey(action, event.key);
    this.errorMessage.set(refused === 'reserved' ? I18N.shortcuts.key_reserved : refused === 'in_use' ? I18N.shortcuts.key_in_use : '');
    this.capturingAction.set(null);
  }
}
