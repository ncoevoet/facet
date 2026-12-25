import { TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { I18nService } from '../../../core/services/i18n.service';
import type { PageCommand } from '../../../core/services/page-commands.service';
import { CommandPaletteDialogComponent } from './command-palette-dialog.component';

describe('CommandPaletteDialogComponent', () => {
  const words: Record<string, string> = { filters: 'Panneau des filtres', persons: 'Personnes', keep: 'Garder' };

  const open = (data: PageCommand[]) => {
    const close = vi.fn();
    TestBed.configureTestingModule({
      providers: [
        { provide: MAT_DIALOG_DATA, useValue: data },
        { provide: MatDialogRef, useValue: { close } },
        { provide: I18nService, useValue: { t: (key: string) => words[key] ?? key, translations: () => ({}) } },
      ],
    });
    const fixture = TestBed.createComponent(CommandPaletteDialogComponent);
    fixture.detectChanges();
    return { fixture, close, element: fixture.nativeElement as HTMLElement };
  };

  it('searches in the interface language, shows the keys, and closes with the chosen command without running it', () => {
    const run = vi.fn();
    const data: PageCommand[] = [
      { labelKey: 'filters', keys: ['B'], run },
      { labelKey: 'persons', icon: 'people', keys: ['G', 'P'], run },
      { labelKey: 'keep', detail: '3 sélectionnées', keys: [], run },
    ];
    const { fixture, close, element } = open(data);
    const lines = () => [...element.querySelectorAll('[role="option"] > span:nth-of-type(1)')].map(line => line.textContent!.replace(/\s+/g, ' ').trim());
    expect(lines()).toEqual(['Panneau des filtres', 'Personnes', expect.stringMatching(/^Garder ?· 3 sélectionnées$/)]);
    expect([...element.querySelectorAll('kbd')].map(key => key.textContent)).toEqual(['B', 'G', 'P']);
    const input = element.querySelector('input')!;
    input.value = 'selectionnees garder';
    input.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    expect(lines()).toHaveLength(1);
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
    expect(close).toHaveBeenCalledExactlyOnceWith(data[2]);
    expect(run).not.toHaveBeenCalled();
  });

  const WINDOWS = 'Windows NT 10.0; Win64; x64';
  const MAC = 'Macintosh; Intel Mac OS X 10_15_7';
  it.each([
    [WINDOWS, 'k', { ctrlKey: true }, true], [WINDOWS, 'k', { ctrlKey: true, repeat: true }, true], [MAC, 'k', { metaKey: true }, true],
    // Deletes to the end of the line there.
    [MAC, 'k', { ctrlKey: true }, false],
    [WINDOWS, 'k', {}, false], [WINDOWS, 'a', { ctrlKey: true }, false],
  ])('keeps the browser from answering its own keys once it is open (%s, %s, %o: %s)', (userAgent, key, modifier, kept) => {
    vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(userAgent);
    onTestFinished(() => { vi.restoreAllMocks(); });
    const { element } = open([{ labelKey: 'filters', keys: ['B'], run: vi.fn() }]);
    const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...modifier });
    element.querySelector('input')!.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(kept);
  });
});
