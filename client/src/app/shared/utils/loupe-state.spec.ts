import { underDialog } from '../../../testing/layer.fixture';
import { createLoupeState } from './loupe-state';

describe('createLoupeState', () => {
  const press = (init: KeyboardEventInit) => new KeyboardEvent('keydown', { key: 'z', cancelable: true, ...init });

  it('turns the loupe on and off, and takes the key', () => {
    const loupe = createLoupeState();
    const event = press({});
    loupe.toggle(event);
    expect(event.defaultPrevented).toBe(true);
    expect(loupe.loupeActive()).toBe(true);
    loupe.toggle(press({}));
    expect(loupe.loupeActive()).toBe(false);
  });

  it('leaves the key alone under a dialog, when it is held down and with Ctrl', () => {
    const loupe = createLoupeState();
    underDialog(() => loupe.toggle(press({})));
    loupe.toggle(press({ repeat: true }));
    loupe.toggle(press({ ctrlKey: true }));
    expect(loupe.loupeActive()).toBe(false);
  });
});
