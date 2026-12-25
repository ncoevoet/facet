import { ChangeDetectionStrategy, Component, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { KeyboardMappingService } from '../../core/services/keyboard-mapping.service';
import { Size, fitFactor } from './zoom-math';
import { ZoomPanDirective } from './zoom-pan.directive';

@Component({
  selector: 'app-zoom-host',
  imports: [ZoomPanDirective],
  changeDetection: ChangeDetectionStrategy.Eager,
  template: `
    <div [appZoomPan]="key()" [imageSize]="size()" #zoom="zoomPan">
      <img alt="" [style.transform]="zoom.transform()" />
    </div>
  `,
})
class ZoomHostComponent {
  readonly key = signal('a');
  readonly size = signal<Size | null>(null);
}

describe('ZoomPanDirective', () => {
  let fixture: ComponentFixture<ZoomHostComponent>;
  let panel: HTMLElement;
  let img: HTMLImageElement;

  const wheel = (deltaY: number, at: MouseEventInit = {}) => {
    const event = new WheelEvent('wheel', { deltaY, cancelable: true, ...at });
    panel.dispatchEvent(event);
    fixture.detectChanges();
    return event;
  };

  const pointer = (type: string, clientX: number, clientY: number, pointerId = 1) => {
    panel.dispatchEvent(new PointerEvent(type, { clientX, clientY, pointerId, bubbles: true }));
    fixture.detectChanges();
  };

  const sizePanel = (width: number, height: number) => {
    Object.defineProperty(panel, 'clientWidth', { value: width, configurable: true });
    Object.defineProperty(panel, 'clientHeight', { value: height, configurable: true });
    panel.getBoundingClientRect = () => new DOMRect(0, 0, width, height);
  };

  /** jsdom has no Touch: the handlers only read the points. */
  const touch = (type: string, ...points: [number, number][]) => {
    const event = new Event(type, { cancelable: true });
    Object.defineProperty(event, 'touches', { value: points.map(([clientX, clientY]) => ({ clientX, clientY })) });
    panel.dispatchEvent(event);
    fixture.detectChanges();
  };

  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [ZoomHostComponent] });
    fixture = TestBed.createComponent(ZoomHostComponent);
    fixture.detectChanges();
    panel = fixture.nativeElement.querySelector('div');
    img = fixture.nativeElement.querySelector('img');
  });

  afterEach(() => TestBed.resetTestingModule());

  it('zooms with the wheel within 0.5x and 5x and keeps the page from scrolling', () => {
    const event = wheel(-1);
    expect(event.defaultPrevented).toBe(true);
    expect(img.style.transform).toBe('scale(1.15) translate(0px, 0px)');
    for (let i = 0; i < 40; i++) wheel(-1);
    expect(img.style.transform).toBe('scale(5) translate(0px, 0px)');
    for (let i = 0; i < 80; i++) wheel(1);
    expect(img.style.transform).toBe('scale(0.5) translate(0px, 0px)');
  });

  it('pans only while zoomed in, clamped to the panel', () => {
    Object.defineProperty(panel, 'clientWidth', { value: 400 });
    Object.defineProperty(panel, 'clientHeight', { value: 300 });
    pointer('pointerdown', 0, 0);
    pointer('pointermove', 50, 0);
    pointer('pointerup', 50, 0);
    expect(img.style.transform).toBe('');
    let scale = 1;
    for (let i = 0; i < 7; i++) { wheel(-1); scale *= 1.15; }
    pointer('pointerdown', 0, 0);
    expect(panel.classList).toContain('cursor-grabbing');
    pointer('pointermove', 10000, 0);
    pointer('pointerup', 10000, 0);
    expect(panel.classList).not.toContain('cursor-grabbing');
    expect(img.style.transform).toBe(`scale(${scale}) translate(${400 * (scale - 1) / (2 * scale)}px, 0px)`);
  });

  it('provides bounded explicit zoom steps and centers an image below Fit', () => {
    const zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
    Object.defineProperty(panel, 'clientWidth', { value: 400 });
    Object.defineProperty(panel, 'clientHeight', { value: 300 });
    zoom.zoomStep(1); fixture.detectChanges();
    expect(img.style.transform).toBe('scale(1.25) translate(0px, 0px)');
    pointer('pointerdown', 0, 0); pointer('pointermove', 40, 20); pointer('pointerup', 40, 20);
    expect(zoom.panX()).not.toBe(0);
    // The first of the two stops at Fit.
    zoom.zoomStep(-4); zoom.zoomStep(-4); fixture.detectChanges();
    expect(img.style.transform).toBe('scale(0.5) translate(0px, 0px)');
    zoom.zoomStep(40); zoom.zoomStep(40); fixture.detectChanges();
    expect(img.style.transform).toBe('scale(5) translate(0px, 0px)');
    zoom.reset(); fixture.detectChanges(); expect(img.style.transform).toBe('');
  });

  it('zooms, pans in all directions within bounds, and fits from the focused canvas', () => {
    Object.defineProperty(panel, 'clientWidth', { value: 400 });
    Object.defineProperty(panel, 'clientHeight', { value: 300 });
    const key = (value: string) => {
      const event = new KeyboardEvent('keydown', { key: value, bubbles: true, cancelable: true });
      panel.dispatchEvent(event); fixture.detectChanges(); return event;
    };
    expect(key('ArrowRight').defaultPrevented).toBe(false);
    expect(key('+').defaultPrevented).toBe(true);
    expect(key('ArrowRight').defaultPrevented).toBe(true);
    expect(img.style.transform).toBe('scale(1.25) translate(-32px, 0px)');
    key('ArrowLeft'); key('ArrowUp');
    expect(img.style.transform).toBe('scale(1.25) translate(0px, 30px)');
    key('ArrowDown'); key('Home'); key('+');
    for (let i = 0; i < 20; i++) key('ArrowRight');
    expect(img.style.transform).toBe('scale(1.25) translate(-40px, 0px)');
    expect(key('Tab').defaultPrevented).toBe(false);
    key('Home'); expect(img.style.transform).toBe('');
    key('-'); expect(img.style.transform).toBe('scale(0.75) translate(0px, 0px)');
  });

  it('keeps zooming out with the minus key below Fit instead of jumping back to Fit', () => {
    const zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
    wheel(1); wheel(1);
    const below = zoom.scale();
    expect(below).toBeLessThan(1);
    panel.dispatchEvent(new KeyboardEvent('keydown', { key: '-', bubbles: true, cancelable: true }));
    expect(zoom.scale()).toBeLessThan(below);
    expect(zoom.scale()).toBeGreaterThanOrEqual(0.5);
  });

  it('suspends panning while two pointers are down and re-anchors on the one left', () => {
    const zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
    Object.defineProperty(panel, 'clientWidth', { value: 400 });
    Object.defineProperty(panel, 'clientHeight', { value: 300 });
    zoom.zoomStep(4); fixture.detectChanges();
    expect(zoom.scale()).toBe(2);
    pointer('pointerdown', 0, 0, 1);
    pointer('pointerdown', 200, 0, 2);
    expect(panel.classList).not.toContain('cursor-grabbing');
    pointer('pointermove', 10, 0, 1); pointer('pointermove', 210, 0, 2); pointer('pointermove', 20, 0, 1);
    expect(zoom.panX()).toBe(0);
    pointer('pointerup', 210, 0, 2);
    expect(panel.classList).toContain('cursor-grabbing');
    pointer('pointermove', 40, 0, 1);
    expect(zoom.panX()).toBe(10);
    pointer('pointerup', 40, 0, 1);
    expect(panel.classList).not.toContain('cursor-grabbing');
  });

  it('leaves nested controls, modified shortcuts and IME input alone', () => {
    wheel(-1);
    const button = document.createElement('button'); panel.append(button);
    const nested = new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true, cancelable: true });
    button.dispatchEvent(nested);
    expect(nested.defaultPrevented).toBe(false);
    for (const modifiers of [{ ctrlKey: true }, { metaKey: true }, { altKey: true }, { isComposing: true }]) {
      const event = new KeyboardEvent('keydown', { key: '+', cancelable: true, ...modifiers });
      panel.dispatchEvent(event); expect(event.defaultPrevented).toBe(false);
    }
    fixture.detectChanges();
    expect(img.style.transform).toBe('scale(1.15) translate(0px, 0px)');
  });

  it('leaves a zoom key the user gave to another photo action to the page, and zooms on the keys chosen for it', () => {
    const keymap = TestBed.inject(KeyboardMappingService);
    const key = (value: string) => {
      const event = new KeyboardEvent('keydown', { key: value, bubbles: true, cancelable: true });
      panel.dispatchEvent(event); fixture.detectChanges(); return event;
    };
    const seenByPage: string[] = [];
    const page = (event: KeyboardEvent) => seenByPage.push(event.key);
    try {
      keymap.setKey('zoomIn', 'm');
      keymap.setKey('favourite', '+');
      document.body.append(fixture.nativeElement);
      document.addEventListener('keydown', page);
      expect(key('+').defaultPrevented).toBe(false);
      expect(seenByPage).toEqual(['+']);
      expect(img.style.transform).toBe('');
      key('m');
      expect(img.style.transform).toBe('scale(1.25) translate(0px, 0px)');
      key('-');
      expect(img.style.transform).toBe('');
    } finally {
      document.removeEventListener('keydown', page);
      fixture.nativeElement.remove();
      keymap.resetAll();
    }
  });

  it('reaches every zoomed edge using the fitted aspect ratio and reclamps on zoom-out', () => {
    const zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
    Object.defineProperty(panel, 'clientWidth', { value: 400 });
    Object.defineProperty(panel, 'clientHeight', { value: 300 });
    Object.defineProperties(img, { naturalWidth: { value: 800 }, naturalHeight: { value: 400 } });
    zoom.zoomStep(16); fixture.detectChanges();
    expect(panel.classList).toContain('touch-none');
    pointer('pointerdown', 0, 0); pointer('pointermove', -10000, -10000); pointer('pointerup', -10000, -10000);
    expect(zoom.panX()).toBe(-160); expect(zoom.panY()).toBe(-70);
    while (zoom.scale() > 1.25) zoom.zoomStep(-1);
    fixture.detectChanges();
    expect(zoom.scale()).toBe(1.25);
    expect(zoom.panX()).toBe(-40); expect(zoom.panY()).toBe(0);
    zoom.reset(); fixture.detectChanges();
    expect(panel.classList).not.toContain('touch-none');
  });

  it('ends the previous drag when the displayed photo changes', () => {
    wheel(-1); pointer('pointerdown', 0, 0);
    expect(panel.classList).toContain('cursor-grabbing');
    fixture.componentInstance.key.set('next-photo'); fixture.detectChanges();
    pointer('pointermove', 200, 100);
    expect(panel.classList).not.toContain('cursor-grabbing');
    expect(img.style.transform).toBe('');
  });

  describe('actual pixels', () => {
    let zoom: ZoomPanDirective;
    const doubleClick = (clientX: number, clientY: number) => {
      panel.dispatchEvent(new MouseEvent('dblclick', { clientX, clientY })); fixture.detectChanges();
    };

    beforeEach(() => {
      zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
      sizePanel(400, 300);
      vi.stubGlobal('devicePixelRatio', 1);
      fixture.componentInstance.size.set({ width: 4000, height: 3000 }); fixture.detectChanges();
    });
    afterEach(() => vi.unstubAllGlobals());

    /** The image point under a panel position, in fitted-image pixels from its centre. */
    const under = (x: number, y: number) =>
      [(x - 200) / zoom.scale() - zoom.panX(), (y - 150) / zoom.scale() - zoom.panY()];

    it('a double-click shows them where it was made, and the next one fits the image', () => {
      const point = under(300, 100);
      doubleClick(300, 100);
      expect(zoom.scale()).toBe(10);
      expect(under(300, 100)[0]).toBeCloseTo(point[0], 9);
      expect(under(300, 100)[1]).toBeCloseTo(point[1], 9);
      doubleClick(10, 10);
      expect(img.style.transform).toBe('');
    });

    it('count screen pixels, not CSS pixels', () => {
      vi.stubGlobal('devicePixelRatio', 2);
      zoom.showActualPixels();
      expect(zoom.scale()).toBe(5);
    });

    it('fall back to 2x when Fit already shows the whole image at full size, or its size is unknown', () => {
      for (const size of [{ width: 200, height: 150 }, null]) {
        zoom.reset(); fixture.componentInstance.size.set(size); fixture.detectChanges();
        zoom.toggleActualPixels();
        expect(zoom.scale()).toBe(2);
      }
    });

    it.each([[1, 40], [2, 20]])('are not the limit: at %s screen pixels per CSS pixel the wheel goes on to 400%%', (ratio, limit) => {
      vi.stubGlobal('devicePixelRatio', ratio);
      for (let i = 0; i < 60; i++) wheel(-1);
      expect(zoom.scale()).toBe(limit);
      expect(zoom.maximumScale()).toBe(limit);
    });

    it.each(['showActualPixels', 'toggleActualPixels'] as const)('are reached from below Fit too (%s)', action => {
      wheel(1);
      expect(zoom.scale()).toBeLessThan(1);
      zoom[action](); fixture.detectChanges();
      expect(zoom.scale()).toBe(10);
      expect(zoom.atActualPixels()).toBe(true);
    });

    it('do not take over a 2x view of a small image when the panel shrinks', () => {
      fixture.componentInstance.size.set({ width: 300, height: 225 }); fixture.detectChanges();
      wheel(1);
      zoom.showActualPixels(); fixture.detectChanges();
      expect(zoom.scale()).toBe(2);
      sizePanel(200, 150);
      zoom.measure(); fixture.detectChanges();
      expect(zoom.scale()).toBe(2);
    });

    it('are not reported at Fit, and 2x stays reachable, when the image is as large as the panel', () => {
      fixture.componentInstance.size.set({ width: 400, height: 300 }); fixture.detectChanges();
      zoom.measure();
      expect(zoom.atActualPixels()).toBe(false);
      zoom.showActualPixels();
      expect(zoom.scale()).toBe(2);
    });

    it('let go of the 2x stand-in once the size shows a small image', () => {
      fixture.componentInstance.size.set(null); fixture.detectChanges();
      zoom.showActualPixels(); fixture.detectChanges();
      fixture.componentInstance.size.set({ width: 300, height: 225 }); fixture.detectChanges();
      expect(zoom.scale()).toBe(2);
      sizePanel(200, 150);
      zoom.measure(); fixture.detectChanges();
      expect(zoom.scale()).toBe(2);
    });

    it('a step in does not zoom out after the panel grew and lowered the limit', () => {
      for (let i = 0; i < 60; i++) wheel(-1);
      expect(zoom.scale()).toBe(40);
      sizePanel(800, 600);
      wheel(-1);
      expect(zoom.maximumScale()).toBe(20);
      expect(zoom.scale()).toBe(40);
      wheel(1);
      expect(zoom.scale()).toBeCloseTo(40 / 1.15, 9);
    });

    it('take larger button steps the deeper the zoom is', () => {
      zoom.zoomStep(4);
      expect(zoom.scale()).toBe(2);
      zoom.zoomStep(1);
      expect(zoom.scale()).toBe(2.5);
      zoom.zoomStep(3);
      expect(zoom.scale()).toBe(4);
      zoom.zoomStep(1);
      expect(zoom.scale()).toBe(5);
    });

    it('are reported only while they are shown', () => {
      expect(zoom.atActualPixels()).toBe(false);
      zoom.showActualPixels();
      expect(zoom.atActualPixels()).toBe(true);
      wheel(-1);
      expect(zoom.atActualPixels()).toBe(false);
      fixture.componentInstance.size.set({ width: 200, height: 150 }); fixture.detectChanges();
      zoom.reset(); zoom.showActualPixels();
      expect(zoom.scale()).toBe(2);
      expect(zoom.atActualPixels()).toBe(false);
    });

    it('asked for before the size is known or right, are shown once it is', () => {
      fixture.componentInstance.size.set(null); fixture.detectChanges();
      zoom.showActualPixels(); fixture.detectChanges();
      expect(zoom.scale()).toBe(2);
      fixture.componentInstance.size.set({ width: 2000, height: 1500 }); fixture.detectChanges();
      expect(zoom.scale()).toBe(5);
      fixture.componentInstance.size.set({ width: 4000, height: 3000 }); fixture.detectChanges();
      expect(zoom.scale()).toBe(10);
      expect(zoom.atActualPixels()).toBe(true);
    });

    it('stay when the panel changes size, but not after another zoom', () => {
      zoom.showActualPixels(); fixture.detectChanges();
      sizePanel(800, 600);
      zoom.measure(); fixture.detectChanges();
      expect(zoom.scale()).toBe(5);
      // Close to the image's own size, then past it: never a jump to 2x, never below Fit.
      for (const [width, scale] of [[3900, 4000 / 3900], [4400, 4000 / 3900]]) {
        sizePanel(width, width * 0.75);
        zoom.measure(); fixture.detectChanges();
        expect(zoom.scale()).toBeCloseTo(scale, 9);
      }
      wheel(-1);
      const chosen = zoom.scale();
      fixture.componentInstance.size.set({ width: 8000, height: 6000 }); fixture.detectChanges();
      expect(zoom.scale()).toBe(chosen);
    });
  });

  it('keeps the point under the cursor still while the wheel zooms, and returns to an exact Fit', () => {
    const zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
    sizePanel(400, 300);
    for (let i = 0; i < 6; i++) wheel(-1, { clientX: 300, clientY: 150 });
    expect(100 / zoom.scale() - zoom.panX()).toBeCloseTo(100, 9);
    for (let i = 0; i < 6; i++) wheel(1);
    expect(zoom.scale()).toBe(1);
    expect(img.style.transform).toBe('');
  });

  describe('in a panel wider than the image', () => {
    let zoom: ZoomPanDirective;
    /** Where the image point first seen at `offset` from the centre is drawn now. */
    const drawnAt = (offset: number, axis: 'panX' | 'panY') => zoom.scale() * (offset + zoom[axis]());

    beforeEach(() => {
      zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
      sizePanel(1200, 400);
      // Drawn 600 wide at Fit, 300 to each side of the centre.
      Object.defineProperty(img, 'naturalWidth', { value: 600 });
      Object.defineProperty(img, 'naturalHeight', { value: 400 });
    });

    it('stays centred while that side fits, and brings the point back under the cursor once the image reaches it', () => {
      const at = { clientX: 750, clientY: 120 }; // 150 right of the centre, 80 above it
      while (zoom.scale() * 1.2 < 2) {
        wheel(-1, at);
        expect(zoom.panX()).toBe(0);
        expect(drawnAt(-80, 'panY')).toBeCloseTo(-80, 9);
      }
      // Reached at (600 - 150) / (300 - 150) = 3 times Fit.
      while (zoom.scale() < 3) wheel(-1, at);
      expect(drawnAt(150, 'panX')).toBeCloseTo(150, 9);
      while (zoom.scale() > 2) wheel(1, at);
      while (zoom.scale() < 3) wheel(-1, { clientX: 752, clientY: 121 });
      expect(drawnAt(150, 'panX')).toBeCloseTo(150, 9);
      expect(drawnAt(-80, 'panY')).toBeCloseTo(-80, 9);
    });

    it('zooms around the point now under the cursor after the cursor or the view has moved', () => {
      for (let i = 0; i < 12; i++) wheel(-1, { clientX: 750, clientY: 200 });
      const under = () => (300 / zoom.scale()) - zoom.panX();
      const moved = under();
      wheel(-1, { clientX: 900, clientY: 200 });
      expect(under()).toBeCloseTo(moved, 9);
      pointer('pointerdown', 0, 0); pointer('pointermove', 90, 0); pointer('pointerup', 90, 0);
      const panned = under();
      wheel(1, { clientX: 900, clientY: 200 });
      expect(under()).toBeCloseTo(panned, 9);
    });
  });

  it('keeps a press for panning: no text selection starts, and no native drag', () => {
    expect(panel.classList).toContain('select-none');
    const drag = new Event('dragstart', { bubbles: true, cancelable: true });
    img.dispatchEvent(drag);
    expect(drag.defaultPrevented).toBe(true);
  });

  it('stops at Fit when a step from any scale would jump over it, in both directions', () => {
    const zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
    zoom.zoomStep(0.24); // 1.06
    expect(zoom.scale()).toBeCloseTo(1.06, 9);
    wheel(1);
    expect(zoom.scale()).toBe(1);
    wheel(1);
    expect(zoom.scale()).toBeLessThan(1);
    zoom.zoomStep(0.2);
    wheel(-1);
    expect(zoom.scale()).toBe(1);
  });

  it('carries on a drag from the new view when the wheel zooms during it', () => {
    const zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
    sizePanel(400, 300);
    for (let i = 0; i < 6; i++) wheel(-1, { clientX: 200, clientY: 150 });
    pointer('pointerdown', 200, 150);
    pointer('pointermove', 230, 150);
    // Around another point than the one dragged, so the pan moves under the drag.
    wheel(-1, { clientX: 300, clientY: 150 });
    const pan = zoom.panX();
    pointer('pointermove', 230, 150);
    expect(zoom.panX()).toBeCloseTo(pan, 9);
    pointer('pointermove', 240, 150);
    expect(zoom.panX()).toBeCloseTo(pan + 10 / zoom.scale(), 9);
  });

  describe('with two fingers', () => {
    let zoom: ZoomPanDirective;
    /** The image point under a panel position, in fitted-image pixels from its centre. */
    const under = (x: number, y: number) =>
      [(x - 200) / zoom.scale() - zoom.panX(), (y - 150) / zoom.scale() - zoom.panY()];

    beforeEach(() => {
      zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
      sizePanel(400, 300);
    });

    it('zooms around the midpoint of a pinch and carries that point with the fingers', () => {
      touch('touchstart', [210, 150], [310, 150]);
      const point = under(260, 150);
      touch('touchmove', [160, 150], [360, 150]);
      expect(zoom.scale()).toBe(2);
      expect(under(260, 150)[0]).toBeCloseTo(point[0], 9);
      touch('touchmove', [190, 170], [390, 170]);
      expect(under(290, 170)[0]).toBeCloseTo(point[0], 9);
      expect(under(290, 170)[1]).toBeCloseTo(point[1], 9);
    });

    it('takes the point under the new midpoint when another pair of fingers carries on', () => {
      touch('touchstart', [150, 150], [250, 150]);
      touch('touchmove', [50, 150], [350, 150]);
      touch('touchend', [50, 150], [350, 150]);
      // The first move of the new pair only measures it.
      touch('touchmove', [250, 150], [350, 150]);
      const point = under(300, 150);
      touch('touchmove', [250, 150], [350, 150]);
      expect(under(300, 150)[0]).toBeCloseTo(point[0], 9);
    });

    it.each([[300, 0.25], [300, 0.1], [600, 0.25]])('starts to zoom from Fit with fingers %s px apart spreading %s px a move', (apart, step) => {
      touch('touchstart', [50, 150], [50 + apart, 150]);
      for (let move = 1; move * step <= 100; move++) touch('touchmove', [50, 150], [50 + apart + move * step, 150]);
      expect(zoom.scale()).toBeCloseTo((apart + 100) / apart, 2);
    });
  });

  it('takes the pan limits from the given image size, and pulls the view back when it changes', () => {
    const zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
    Object.defineProperty(panel, 'clientWidth', { value: 400 });
    Object.defineProperty(panel, 'clientHeight', { value: 300 });
    for (let i = 0; i < 4; i++) zoom.zoomStep(1);
    fixture.detectChanges();
    expect(zoom.scale()).toBe(2);
    pointer('pointerdown', 0, 0); pointer('pointermove', 1000, 1000); pointer('pointerup', 1000, 1000);
    expect([zoom.panX(), zoom.panY()]).toEqual([100, 75]);
    // A square image is 300 wide in this panel, 600 at 2x: 100 px past each side, 50 before the scale.
    fixture.componentInstance.size.set({ width: 6000, height: 6000 }); fixture.detectChanges();
    expect([zoom.panX(), zoom.panY()]).toEqual([50, 75]);
  });

  describe('when a crop of the picture and the whole of it take turns', () => {
    const crop = { width: 6000, height: 3375 }, whole = { width: 6000, height: 4000 };
    let zoom: ZoomPanDirective;
    const show = (size: Size) => { fixture.componentInstance.size.set(size); fixture.detectChanges(); };
    /** Image pixels from the middle of the picture to the middle of the panel. */
    const middle = (size: Size) => -zoom.panX() / fitFactor(size, { width: 1400, height: 700 });

    beforeEach(() => {
      vi.stubGlobal('devicePixelRatio', 1);
      zoom = fixture.debugElement.children[0].injector.get(ZoomPanDirective);
      // Wider than both, so Fit draws the crop larger than the whole.
      sizePanel(1400, 700);
      show(crop);
    });
    afterEach(() => vi.unstubAllGlobals());

    it('keeps the middle of the view on the same part of it, at actual pixels', () => {
      zoom.showActualPixels({ clientX: 1100, clientY: 350 } as MouseEvent); fixture.detectChanges();
      const before = middle(crop);
      expect(before).toBeGreaterThan(1000);
      show(whole);
      expect(zoom.atActualPixels()).toBe(true);
      expect(middle(whole)).toBeCloseTo(before, 6);
      show(crop);
      expect(zoom.atActualPixels()).toBe(true);
      expect(middle(crop)).toBeCloseTo(before, 6);
    });

    it('does so at a chosen zoom too, which stays', () => {
      zoom.zoomStep(12); fixture.detectChanges();
      pointer('pointerdown', 0, 0); pointer('pointermove', -400, 0); pointer('pointerup', -400, 0);
      const before = middle(crop);
      expect(before).toBeGreaterThan(400);
      show(whole);
      expect(zoom.scale()).toBe(4);
      expect(middle(whole)).toBeCloseTo(before, 6);
    });

    it('lets a drag go on from there', () => {
      zoom.zoomStep(12); fixture.detectChanges();
      pointer('pointerdown', 0, 0); pointer('pointermove', -400, 0);
      show(whole);
      const pan = zoom.panX();
      pointer('pointermove', -440, 0);
      expect(zoom.panX()).toBeCloseTo(pan - 10, 9);
    });
  });

  it('resets on a double-click while zoomed and when the bound value changes', () => {
    wheel(-1);
    panel.dispatchEvent(new MouseEvent('dblclick'));
    fixture.detectChanges();
    expect(img.style.transform).toBe('');
    wheel(-1);
    fixture.componentInstance.key.set('b');
    fixture.detectChanges();
    expect(img.style.transform).toBe('');
  });
});
