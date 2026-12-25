import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA } from '@angular/material/dialog';
import { I18nService } from '../../../core/services/i18n.service';
import { DEFAULT_KEYMAP, KEYMAP_STORAGE_KEY } from '../../../core/services/keyboard-mapping.service';
import { ShortcutsDialogComponent } from './shortcuts-dialog.component';

describe('ShortcutsDialogComponent', () => {
  /** Each row as "label=keys", the label being the raw i18n key (the stub
   *  translates a key to itself), grouped by the section heading. */
  let rendered: HTMLElement;
  function rowsBySection(data?: { shared: boolean }): Record<string, string[]> {
    // Some tests render the dialog twice in one test; reset keeps re-configure legal.
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      imports: [ShortcutsDialogComponent],
      providers: [
        { provide: I18nService, useValue: { translations: signal({}), t: (key: string) => key } },
        { provide: MAT_DIALOG_DATA, useValue: data ?? { shared: false } },
      ],
    });
    const fixture = TestBed.createComponent(ShortcutsDialogComponent);
    fixture.detectChanges();
    rendered = fixture.nativeElement;
    const result: Record<string, string[]> = {};
    for (const heading of Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('h3'))) {
      const rows = Array.from(heading.nextElementSibling?.children ?? []);
      result[heading.textContent!.trim()] = rows.map(row => {
        const label = row.querySelector('span')!.textContent!.trim();
        const keys = Array.from(row.querySelectorAll('kbd')).map(k => k.textContent!.trim()).join(' ');
        return `${label}=${keys}`;
      });
    }
    return result;
  }

  it('lists the slideshow keys', () => {
    expect(rowsBySection()['shortcuts.section_slideshow']).toEqual([
      'shortcuts.play_pause=Space',
      'slideshow.prev=←',
      'slideshow.next=→',
      'slideshow.fullscreen=F',
      'slideshow.close=Esc',
    ]);
  });

  it('lists the gallery view keys /, B and V', () => {
    expect(rowsBySection()['shortcuts.section_gallery']).toEqual(expect.arrayContaining([
      'shortcuts.focus_search=/',
      'shortcuts.toggle_filters=B',
      'shortcuts.toggle_layout=V',
    ]));
  });

  it('lists the gallery-only Stack shortcut with its edition-only label', () => {
    const sections = rowsBySection();
    expect(sections['shortcuts.section_gallery']).toContain('shortcuts.stack=S');
    expect(sections['shortcuts.section_gallery']).toContain('shortcuts.quick_stack=⌘/Ctrl Shift S');
    expect(sections['shortcuts.section_detail'].some(row => row.startsWith('shortcuts.stack='))).toBe(false);
  });

  it('renders an unassigned Stack action while preserving an older S binding', () => {
    const older: Partial<typeof DEFAULT_KEYMAP> = { ...DEFAULT_KEYMAP };
    delete older.stack;
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ ...older, focusSearch: 's' }));
    try {
      const sections = rowsBySection();
      expect(sections['shortcuts.section_gallery']).toContain('shortcuts.focus_search=S');
      expect(rendered.textContent).toContain('shortcuts.unassigned');
      expect(sections['shortcuts.section_gallery']).toContain('shortcuts.stack=');
    } finally { localStorage.removeItem(KEYMAP_STORAGE_KEY); }
  });

  it('lists the go-to letters and the action search under Global', () => {
    expect(rowsBySection()['shortcuts.section_global']).toEqual(expect.arrayContaining([
      'shortcuts.go_to=G',
      'nav.gallery=G G',
      'nav.stats=G S',
      'shortcuts.palette=⌘/Ctrl K',
      'shortcuts.show_help=?',
    ]));
  });

  it('lists the darkroom keys, G and S among them, and says that the global keys do not work there', () => {
    const sections = rowsBySection();
    expect(sections['culling.shortcuts.darkroom_title']).toEqual(expect.arrayContaining([
      'culling.shortcuts.grid=G', 'culling.stack_group=S', 'culling.shortcuts.confirm_next=Space',
    ]));
    const notes = [...rendered.querySelectorAll('[data-note]')];
    expect(notes.map(note => note.textContent)).toEqual(['shortcuts.global_note']);
    expect(notes[0].parentElement!.querySelector('h3')!.textContent).toBe('shortcuts.section_global');
  });

  it('lists in a shared album only the keys that work there', () => {
    expect(rowsBySection({ shared: true })).toEqual({
      'shortcuts.section_detail': ['shortcuts.close=Esc'],
      'shortcuts.section_slideshow': expect.arrayContaining(['shortcuts.play_pause=Space']),
      'shortcuts.section_global': ['shortcuts.show_help=?'],
    });
    expect(rendered.querySelector('[data-note]')).toBeNull();
  });

  it('lists the photo page rating keys 1-5, 0/X and F', () => {
    expect(rowsBySection()['shortcuts.section_detail']).toEqual(expect.arrayContaining([
      'shortcuts.rate=1 – 5',
      'shortcuts.reject=0 X',
      'shortcuts.favorite=F',
    ]));
  });

  it('lists the photo page\'s Up/Down collection keys apart from Left/Right, which walk the group or stack first', () => {
    const rows = rowsBySection()['shortcuts.section_detail'];
    expect(rows).toEqual(expect.arrayContaining(['shortcuts.navigate=↑ ↓', 'shortcuts.navigate_set=← →']));
    expect(rows).not.toContain('shortcuts.navigate=← →');
  });

  it('shows a remapped Stack key only in the gallery reference', () => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ ...DEFAULT_KEYMAP, stack: 'q' }));
    try { expect(rowsBySection()['shortcuts.section_gallery']).toContain('shortcuts.stack=Q'); }
    finally { localStorage.removeItem(KEYMAP_STORAGE_KEY); }
  });

  it('lists the keys in effect, not the defaults, once the user remapped one', () => {
    localStorage.setItem(KEYMAP_STORAGE_KEY, JSON.stringify({ ...DEFAULT_KEYMAP, reject: 'r' }));
    try {
      for (const section of ['shortcuts.section_gallery', 'shortcuts.section_detail']) {
        expect(rowsBySection()[section]).toEqual(expect.arrayContaining([
          'shortcuts.reject=0 R',
        ]));
      }
    } finally {
      localStorage.removeItem(KEYMAP_STORAGE_KEY);
    }
  });
});
