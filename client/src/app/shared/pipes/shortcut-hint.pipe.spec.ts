import { TestBed } from '@angular/core/testing';
import { I18nService } from '../../core/services/i18n.service';
import { KeyboardMappingService, KEYMAP_STORAGE_KEY } from '../../core/services/keyboard-mapping.service';
import { ShortcutHintPipe } from './shortcut-hint.pipe';

describe('ShortcutHintPipe', () => {
  let pipe: ShortcutHintPipe;
  let keymap: KeyboardMappingService;

  beforeEach(() => {
    localStorage.removeItem(KEYMAP_STORAGE_KEY);
    TestBed.configureTestingModule({
      providers: [{ provide: I18nService, useValue: { t: (_key: string, vars: Record<string, string>) => `${vars['label']} (${vars['key']})` } }],
    });
    keymap = TestBed.inject(KeyboardMappingService);
    pipe = TestBed.runInInjectionContext(() => new ShortcutHintPipe());
  });

  afterEach(() => {
    keymap.resetAll();
    localStorage.removeItem(KEYMAP_STORAGE_KEY);
  });

  it('names the key, with Shift when it is part of it, and the fixed keys', () => {
    expect(pipe.transform('Filters', 'toggleSidebar')).toBe('Filters (B)');
    expect(pipe.transform('Face boxes', 'faceBoxes')).toBe('Face boxes (Shift+F)');
    expect(pipe.transform('Back', 'back')).toBe('Back (Backspace)');
  });

  it('follows a remapped key, and names none for an action without a key', () => {
    keymap.setKey('toggleSidebar', 'n');
    expect(pipe.transform('Filters', 'toggleSidebar')).toBe('Filters (N)');
    keymap.keymap.update(map => ({ ...map, toggleSidebar: '' }));
    expect(pipe.transform('Filters', 'toggleSidebar')).toBe('Filters');
    expect(pipe.transform('Tile fit')).toBe('Tile fit');
  });
});
