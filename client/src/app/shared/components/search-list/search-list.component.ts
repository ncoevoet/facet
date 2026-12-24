import {
  afterRenderEffect, ChangeDetectionStrategy, Component, computed, effect, ElementRef, inject, input, linkedSignal, output, signal,
} from '@angular/core';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { i18nKeys } from '../../../core/i18n/keys';
import { PluralKeyPipe } from '../../pipes/plural-key.pipe';
import { TranslatePipe } from '../../pipes/translate.pipe';
import { isImeKeystroke } from '../../utils/keyboard';

export interface SearchListItem {
  /** Already in the interface language: it is what the typed words are looked up in. */
  label: string;
  /** More about the line, shown after the label and searched with it. */
  detail?: string;
  icon?: string;
  /** Its key caps, shown on the right. */
  keys?: readonly string[];
}

/** The marks written for an apostrophe: phones and texts type `’`, keyboards `'`. */
const APOSTROPHES = /[\u2018\u2019\u02BB\u02BC\u2032\uFF07`\u00B4]/g;

/** Without case and accents and with one apostrophe, so `editer` finds `Éditer` and `l'` finds `l’`. */
function searchable(text: string): string {
  return text.normalize('NFD').replace(/\p{M}/gu, '').replace(APOSTROPHES, "'").toLowerCase();
}

/** Without a new letter for this long (ms), the number of lines left is read out. */
const RESULT_COUNT_DELAY_MS = 700;

/**
 * A search field over a list, worked from the keyboard: focus stays in the field, the arrow
 * keys move the marked line and Enter picks it. The command palette and the album picker use it.
 */
@Component({
  selector: 'app-search-list',
  imports: [MatFormFieldModule, MatIconModule, MatInputModule, PluralKeyPipe, TranslatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'block' },
  template: `
    <mat-form-field class="w-full" subscriptSizing="dynamic">
      <mat-label>{{ label() }}</mat-label>
      <mat-icon matPrefix aria-hidden="true">search</mat-icon>
      <input matInput role="combobox" autocomplete="off" spellcheck="false"
        aria-autocomplete="list" aria-expanded="true" [attr.aria-controls]="listId"
        [attr.aria-activedescendant]="matches().length ? listId + '-' + active() : null"
        [value]="query()" (input)="query.set($any($event.target).value)" (keydown)="onKeydown($event)" />
    </mat-form-field>
    <ul #list role="listbox" tabindex="-1" [id]="listId" [attr.aria-label]="label()" class="m-0 mt-2 max-h-[50vh] list-none overflow-y-auto p-0"
      (mousedown)="$event.preventDefault()" (click)="pickClicked(list, $event)" (keydown)="onKeydown($event)">
      @for (item of matches(); track item) {
        <li role="option" [id]="listId + '-' + $index" [attr.aria-selected]="$index === active()"
          class="flex min-h-11 cursor-pointer items-center gap-3 rounded-lg px-3 py-1.5 text-sm hover:bg-[var(--mat-sys-surface-container-high)] aria-selected:bg-[var(--mat-sys-secondary-container)] aria-selected:text-[var(--mat-sys-on-secondary-container)]">
          @if (item.icon) { <mat-icon class="shrink-0" aria-hidden="true">{{ item.icon }}</mat-icon> }
          <span class="min-w-0 flex-1 break-words">{{ item.label }}@if (item.detail) { <span class="opacity-75">{{ ' · ' + item.detail }}</span> }</span>
          @if (item.keys?.length) {
            <span class="flex shrink-0 gap-1">
              @for (key of item.keys; track $index) {
                <kbd class="rounded border border-[var(--mat-sys-outline-variant)] bg-[var(--mat-sys-surface-container-high)] px-1.5 py-0.5 font-mono text-xs text-[var(--mat-sys-on-surface)]">{{ key }}</kbd>
              }
            </span>
          }
        </li>
      }
    </ul>
    <p role="status" class="m-0 text-sm text-[var(--mat-sys-on-surface-variant)]" [class.p-3]="!matches().length">{{ matches().length ? '' : emptyLabel() }}</p>
    <p class="sr-only" aria-live="polite" data-testid="result-count">{{ resultCount() ? (resultCount() | pluralKey:I18N.shortcuts.results:I18N.shortcuts.results_plural | translate:{ count: resultCount() }) : '' }}</p>
  `,
})
export class SearchListComponent<T extends SearchListItem> {
  readonly items = input.required<readonly T[]>();
  /** Names the field and the list. */
  readonly label = input.required<string>();
  /** Shown and read out when no line matches. */
  readonly emptyLabel = input.required<string>();
  readonly picked = output<T>();

  protected readonly I18N = i18nKeys();
  // One dialog with a list is open at a time.
  protected readonly listId = 'search-list';
  protected readonly query = signal('');
  protected readonly matches = computed(() => {
    const words = searchable(this.query()).split(/\s+/);
    return this.items().filter(item => words.every(word => searchable(`${item.label} ${item.detail ?? ''}`).includes(word)));
  });
  protected readonly active = linkedSignal({ source: this.matches, computation: () => 0 });
  /** The number read out: it follows the matches once the typing rests. At 0 `emptyLabel` speaks instead. */
  protected readonly resultCount = signal(0);

  constructor() {
    const host = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
    afterRenderEffect(() => {
      this.matches();
      host.querySelector(`#${this.listId}-${this.active()}`)?.scrollIntoView?.({ block: 'nearest' });
    });
    effect(onCleanup => {
      const count = this.matches().length;
      const timer = setTimeout(() => this.resultCount.set(count), RESULT_COUNT_DELAY_MS);
      onCleanup(() => clearTimeout(timer));
    });
  }

  /** One handler for the whole list: its lines are no controls of their own, and the field keeps the focus. */
  protected pickClicked(list: HTMLElement, event: Event): void {
    const option = (event.target as Element).closest('[role="option"]');
    const item = option && this.matches()[[...list.querySelectorAll('[role="option"]')].indexOf(option)];
    if (item) this.picked.emit(item);
  }

  protected onKeydown(event: KeyboardEvent): void {
    const count = this.matches().length;
    if (!count || isImeKeystroke(event)) return;
    if (event.key === 'Enter') {
      if (!event.repeat) this.picked.emit(this.matches()[this.active()]);
    } else if (event.key === 'ArrowDown') {
      this.active.update(at => (at + 1) % count);
    } else if (event.key === 'ArrowUp') {
      this.active.update(at => (at + count - 1) % count);
    } else {
      return;
    }
    event.preventDefault();
  }
}
