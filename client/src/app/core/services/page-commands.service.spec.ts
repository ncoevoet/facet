import { TestBed } from '@angular/core/testing';
import { I18N } from '../i18n/keys';
import { KeyboardMappingService } from './keyboard-mapping.service';
import { PageActions, pageCommands, PageCommandsService, runPageAction } from './page-commands.service';

describe('page commands', () => {
  let keymap: KeyboardMappingService;
  const run = vi.fn();
  const press = (init: KeyboardEventInit) => new KeyboardEvent('keydown', { cancelable: true, ...init });

  beforeEach(() => {
    localStorage.clear();
    run.mockReset();
    keymap = TestBed.inject(KeyboardMappingService);
  });
  afterEach(() => localStorage.clear());

  it('runs the action of the pressed key, only while it is enabled', () => {
    let enabled = true;
    const actions: PageActions = { hideBursts: { enabled: () => enabled, run } };
    const event = press({ key: 'h' });
    expect(runPageAction(event, keymap, actions)).toBe(true);
    expect(event.defaultPrevented).toBe(true);
    enabled = false;
    const refused = press({ key: 'h' });
    expect(runPageAction(refused, keymap, actions)).toBe(false);
    expect(refused.defaultPrevented).toBe(false);
    expect(run).toHaveBeenCalledOnce();
  });

  it('does not repeat a held key, unless the action says so, nor take a composing one', () => {
    const once: PageActions = { hideBursts: { enabled: () => true, run } };
    expect(runPageAction(press({ key: 'h', repeat: true }), keymap, once)).toBe(false);
    expect(runPageAction(press({ key: 'h', isComposing: true }), keymap, once)).toBe(false);
    expect(runPageAction(press({ key: '+', repeat: true }), keymap, { zoomIn: { enabled: () => true, run, repeats: true } })).toBe(true);
  });

  it('lists the enabled actions with their live key, in registry order', () => {
    const actions: PageActions = {
      selectAll: { enabled: () => true, run }, addToAlbum: { enabled: () => false, run }, toggleSidebar: { enabled: () => true, run },
    };
    keymap.setKey('toggleSidebar', 'n');
    expect(pageCommands(keymap.keymap(), actions).map(({ labelKey, keys }) => ({ labelKey, keys }))).toEqual([
      { labelKey: I18N.shortcuts.toggle_filters, keys: ['N'] },
      { labelKey: I18N.shortcuts.select_all, keys: ['Ctrl', 'A'] },
    ]);
  });

  it('does not run a listed line whose action has stopped being possible', () => {
    let enabled = true;
    const [line] = pageCommands(keymap.keymap(), { hideBursts: { enabled: () => enabled, run } });
    enabled = false;
    line.run();
    expect(run).not.toHaveBeenCalled();
    enabled = true;
    line.run();
    expect(run).toHaveBeenCalledOnce();
  });

  it('gives back only its own source', () => {
    const service = TestBed.inject(PageCommandsService);
    const gallery = service.provide(() => pageCommands(keymap.keymap(), { hideBursts: { enabled: () => true, run } }));
    const photo = service.provide(() => []);
    gallery();
    expect(service.commands()).toEqual([]);
    photo();
    service.provide(() => pageCommands(keymap.keymap(), { hideBursts: { enabled: () => true, run } }));
    expect(service.commands()).toHaveLength(1);
  });
});
