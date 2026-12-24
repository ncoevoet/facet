import { TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { I18nService } from '../../../core/services/i18n.service';
import type { PageCommand } from '../../../core/services/page-commands.service';
import { CommandPaletteDialogComponent } from './command-palette-dialog.component';

describe('CommandPaletteDialogComponent', () => {
  const words: Record<string, string> = { filters: 'Panneau des filtres', persons: 'Personnes', keep: 'Garder' };

  it('searches in the interface language, shows the keys, and closes with the chosen command without running it', () => {
    const close = vi.fn();
    const run = vi.fn();
    const data: PageCommand[] = [
      { labelKey: 'filters', keys: ['B'], run },
      { labelKey: 'persons', icon: 'people', keys: ['G', 'P'], run },
      { labelKey: 'keep', detail: '3 sélectionnées', keys: [], run },
    ];
    TestBed.configureTestingModule({
      providers: [
        { provide: MAT_DIALOG_DATA, useValue: data },
        { provide: MatDialogRef, useValue: { close } },
        { provide: I18nService, useValue: { t: (key: string) => words[key] ?? key, translations: () => ({}) } },
      ],
    });
    const fixture = TestBed.createComponent(CommandPaletteDialogComponent);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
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
});
