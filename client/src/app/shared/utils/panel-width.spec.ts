import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { localSettings } from './local-settings';
import { PanelSide, PanelWidth } from './panel-width';

describe('PanelWidth', () => {
  const KEY = 'panel_width_spec';
  afterEach(() => {
    TestBed.resetTestingModule();
    vi.unstubAllGlobals(); vi.restoreAllMocks();
    localSettings.removeItem(KEY); document.body.style.userSelect = '';
  });

  const create = (side: 'left' | 'right') =>
    TestBed.runInInjectionContext(() => new PanelWidth({ storageKey: KEY, defaultWidth: 300, min: 200, max: 400, side }));
  const target = () => {
    const element = document.createElement('div');
    element.setPointerCapture = vi.fn(); element.releasePointerCapture = vi.fn();
    return element;
  };
  const pointer = (type: string, clientX: number, currentTarget: HTMLElement, init: PointerEventInit = {}) => {
    const event = new PointerEvent(type, { clientX, pointerId: 1, isPrimary: true, button: 0, ...init });
    Object.defineProperty(event, 'currentTarget', { value: currentTarget });
    return event;
  };

  /** Holds the queued frame back until `paint()`, as a browser does between two pointer moves. */
  const stubFrames = () => {
    let queued: FrameRequestCallback | null = null;
    const cancel = vi.fn(() => { queued = null; });
    vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => { queued = callback; return 1; });
    vi.stubGlobal('cancelAnimationFrame', cancel);
    return { cancel, paint: () => { const callback = queued; queued = null; callback?.(0); } };
  };

  it.each([['left', 350], ['right', 250]] as const)('a %s panel follows its handle 50px to the right to %ipx on release', (side, expected) => {
    stubFrames();
    document.body.style.userSelect = 'text';
    const panel = create(side), handle = target();
    expect(panel.dragging()).toBe(false);
    panel.start(pointer('pointerdown', 100, handle));
    expect(panel.dragging()).toBe(true);
    panel.move(pointer('pointermove', 150, handle));
    expect(document.body.style.userSelect).toBe('none');
    panel.finish(pointer('pointerup', 150, handle));
    expect(panel.dragging()).toBe(false);
    expect(document.body.style.userSelect).toBe('text');
    expect(panel.width()).toBe(expected);
    expect(localStorage.getItem(KEY)).toBe(String(expected));
  });

  it('a pointer between two pixels, as on a scaled screen, still gives a whole number of pixels', () => {
    const { paint } = stubFrames();
    const panel = create('right'), handle = target();
    const at = (type: string, x: number) => Object.defineProperty(pointer(type, 0, handle), 'clientX', { value: x });
    panel.start(at('pointerdown', 500.4));
    panel.move(at('pointermove', 460.27));
    paint();
    expect(panel.width()).toBe(340);
    panel.finish(at('pointerup', 460.27));
    expect(localStorage.getItem(KEY)).toBe('340');
  });

  it('clamps a drag and restores the starting width when the drag is cancelled', () => {
    const { paint } = stubFrames();
    document.body.style.userSelect = 'text';
    const panel = create('right'), handle = target();
    panel.start(pointer('pointerdown', 500, handle));
    panel.move(pointer('pointermove', 0, handle));
    panel.finish(pointer('pointerup', 0, handle));
    expect(panel.width()).toBe(400);
    panel.start(pointer('pointerdown', 500, handle));
    panel.move(pointer('pointermove', 600, handle)); paint();
    expect(panel.width()).toBe(300);
    panel.finish(pointer('pointercancel', 600, handle), true);
    expect(panel.width()).toBe(400);
    expect(panel.dragging()).toBe(false);
    expect(document.body.style.userSelect).toBe('text');
    expect(localStorage.getItem(KEY)).toBe('400');
  });

  it('ends the drag when the handle leaves the page, which reports the lost capture on the document', () => {
    const { paint } = stubFrames();
    const panel = create('left'), handle = target();
    panel.start(pointer('pointerdown', 100, handle));
    panel.move(pointer('pointermove', 150, handle)); paint();
    document.dispatchEvent(new PointerEvent('lostpointercapture', { pointerId: 2 }));
    expect(panel.dragging(), 'another pointer changes nothing').toBe(true);
    document.dispatchEvent(new PointerEvent('lostpointercapture', { pointerId: 1 }));
    expect(panel.dragging()).toBe(false);
    expect(panel.width()).toBe(300);
    expect(document.body.style.userSelect).toBe('');
    panel.start(pointer('pointerdown', 100, handle));
    expect(panel.dragging(), 'the handle can be dragged again').toBe(true);
  });

  it('undoes a drag still running when its page is left', () => {
    const { cancel, paint } = stubFrames();
    document.body.style.userSelect = 'text';
    const panel = create('left'), handle = target();
    panel.start(pointer('pointerdown', 100, handle));
    panel.move(pointer('pointermove', 150, handle)); paint();
    panel.move(pointer('pointermove', 160, handle));
    TestBed.resetTestingModule();
    expect(document.body.style.userSelect).toBe('text');
    expect(cancel).toHaveBeenCalledOnce();
    expect(panel.width()).toBe(300);
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it.each<[string, PointerEventInit]>([['a secondary button', { button: 2 }], ['a second finger', { isPrimary: false }]])('ignores %s', (_case, init) => {
    const panel = create('left');
    panel.start(pointer('pointerdown', 100, target(), init));
    expect(panel.dragging()).toBe(false);
    expect(document.body.style.userSelect).toBe('');
  });

  it('keeps following the pointer that started the drag', () => {
    const { paint } = stubFrames();
    const panel = create('left'), handle = target();
    panel.start(pointer('pointerdown', 100, handle));
    panel.start(pointer('pointerdown', 180, handle, { pointerId: 2 }));
    panel.move(pointer('pointermove', 190, handle, { pointerId: 2 })); paint();
    expect(panel.width()).toBe(300);
    panel.move(pointer('pointermove', 120, handle)); paint();
    expect(panel.width()).toBe(320);
  });

  it('falls back to the default width when storage is blocked', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked'); });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked'); });
    const panel = create('right');
    expect(panel.width()).toBe(300);
    panel.key(new KeyboardEvent('keydown', { key: 'ArrowLeft' }));
    expect(panel.width()).toBe(316);
  });

  it('keeps a width the storage refused for the rest of the session', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked'); });
    create('right').key(new KeyboardEvent('keydown', { key: 'ArrowLeft' }));
    expect(create('right').width()).toBe(316);
  });

  describe('when the room and the side change', () => {
    const max = signal(400);
    const side = signal<PanelSide>('left');
    const key = (panel: PanelWidth, name: string) => panel.key(new KeyboardEvent('keydown', { key: name }));
    const createLive = () => TestBed.runInInjectionContext(() =>
      new PanelWidth({ storageKey: KEY, defaultWidth: 300, min: 200, max, side }));

    beforeEach(() => { max.set(400); side.set('left'); });

    it('narrows to the room there is and comes back to the chosen width, which stays stored', () => {
      localStorage.setItem(KEY, '380');
      const panel = createLive();
      expect(panel.width()).toBe(380);
      max.set(250);
      expect([panel.width(), panel.max()]).toEqual([250, 250]);
      expect(localStorage.getItem(KEY)).toBe('380');
      max.set(400);
      expect(panel.width()).toBe(380);
    });

    it('keeps the stored width when a drag or a key at the limit changes nothing', () => {
      const { paint } = stubFrames();
      localStorage.setItem(KEY, '380');
      const panel = createLive(), handle = target();
      max.set(250);
      panel.start(pointer('pointerdown', 100, handle));
      panel.move(pointer('pointermove', 180, handle)); paint();
      panel.finish(pointer('pointerup', 180, handle));
      key(panel, 'ArrowRight');
      key(panel, 'End');
      expect(localStorage.getItem(KEY)).toBe('380');
      max.set(400);
      expect(panel.width()).toBe(380);
    });

    it('starts a drag and a key step from the width on screen, not from the stored one', () => {
      const { paint } = stubFrames();
      localStorage.setItem(KEY, '380');
      const panel = createLive(), handle = target();
      max.set(250);
      panel.start(pointer('pointerdown', 100, handle));
      panel.move(pointer('pointermove', 90, handle)); paint();
      expect(panel.width()).toBe(240);
      panel.finish(pointer('pointerup', 90, handle));
      expect(localStorage.getItem(KEY)).toBe('240');
      key(panel, 'ArrowLeft');
      expect(panel.width()).toBe(224);
    });

    it('puts the stored width back when a drag in a small window is cancelled', () => {
      const { paint } = stubFrames();
      localStorage.setItem(KEY, '380');
      const panel = createLive(), handle = target();
      max.set(250);
      panel.start(pointer('pointerdown', 100, handle));
      panel.move(pointer('pointermove', 80, handle)); paint();
      expect(panel.width()).toBe(230);
      key(panel, 'Escape');
      expect([panel.width(), panel.dragging()]).toEqual([250, false]);
      max.set(400);
      expect(panel.width()).toBe(380);
      expect(localStorage.getItem(KEY)).toBe('380');
    });

    it('follows the handle on the side the panel is on now', () => {
      const panel = createLive();
      key(panel, 'ArrowRight');
      expect(panel.width()).toBe(316);
      side.set('right');
      key(panel, 'ArrowRight');
      expect(panel.width()).toBe(300);
    });

    it('goes back to the default width and forgets the stored one on a reset', () => {
      localStorage.setItem(KEY, '380');
      const panel = createLive();
      panel.reset();
      expect(panel.width()).toBe(300);
      expect(localStorage.getItem(KEY)).toBeNull();
    });
  });
});
