import { Component, inject, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { of, Subject, throwError } from 'rxjs';
import { ApiService } from '../../core/services/api.service';
import { I18nService } from '../../core/services/i18n.service';
import { ANNOTATION_SETTINGS_KEY, ANNOTATIONS_ENABLED_KEY, AnnotationPayload } from './annotations';
import { PhotoAnnotationLayerComponent } from './photo-annotation-layer.component';
import { PhotoAnnotationPanelComponent } from './photo-annotation-panel.component';
import { PhotoAnnotationsState } from './photo-annotations.state';

const payload: AnnotationPayload = {
  version: 1,
  title: 'Sky annotations',
  image: { width: 1000, height: 500 },
  legend: 'Solved, 1200 stars',
  groups: [
    { id: 'planet', label: 'Planets', default: true },
    { id: 'star', label: 'Stars', default: false },
  ],
  metrics: [{ key: 'mag', label: 'Max magnitude', min: -5, max: 8, step: 0.5, default: 6, direction: 'max' }],
  score: { label: 'Confidence', min: 0, max: 100, default: 65 },
  items: [
    { id: 'uranus', label: 'Uranus', group: 'planet', score: 100, shape: 'point', x: 100, y: 100, r: 5, values: { mag: 5.6 } },
    { id: 'm45', label: 'M45', group: 'planet', score: 70, shape: 'circle', x: 600, y: 300, r: 40, values: { mag: 1.6 } },
    { id: 'orion', label: 'Orion', group: 'planet', score: 100, shape: 'lines', segments: [[[0, 0], [50, 50]]], label_at: [700, 50] },
    { id: 'vega', label: 'Vega', group: 'star', score: 100, shape: 'point', x: 300, y: 400, values: { mag: 0 } },
    { id: 'weak', label: 'Weak', group: 'planet', score: 30, shape: 'point', x: 900, y: 450 },
  ],
};

@Component({
  selector: 'app-annotations-host',
  imports: [PhotoAnnotationLayerComponent, PhotoAnnotationPanelComponent],
  providers: [PhotoAnnotationsState],
  template: `<div class="relative"><app-photo-annotation-layer [transform]="zoom()" /></div><app-photo-annotation-panel />`,
})
class HostComponent {
  readonly zoom = signal('scale(2)');
  readonly state = inject(PhotoAnnotationsState);
}

describe('photo annotations layer and panel', () => {
  let api: { get: ReturnType<typeof vi.fn> };

  async function render(response: unknown = { annotations: [{ source: 'sky-labels', payload }] }) {
    TestBed.resetTestingModule();
    api = { get: vi.fn(() => of(response)) };
    TestBed.configureTestingModule({
      providers: [
        { provide: ApiService, useValue: api },
        { provide: I18nService, useValue: { t: (k: string, v?: Record<string, unknown>) => (v ? `${k} ${JSON.stringify(v)}` : k), translations: () => ({}) } },
      ],
    });
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.componentInstance.state.load('/sky.jpg');
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture;
  }

  const labels = (el: HTMLElement) => [...el.querySelectorAll('[data-annotation-layer] text')].map((t) => t.textContent!.trim());

  beforeEach(() => {
    localStorage.removeItem(ANNOTATION_SETTINGS_KEY + 'sky-labels');
    localStorage.setItem(ANNOTATIONS_ENABLED_KEY, '1');
  });
  afterEach(() => {
    localStorage.removeItem(ANNOTATION_SETTINGS_KEY + 'sky-labels');
    localStorage.removeItem(ANNOTATIONS_ENABLED_KEY);
  });

  it('reads the photo annotations once and draws the default selection with plain labels', async () => {
    const fixture = await render();
    expect(api.get).toHaveBeenCalledWith('/photo/annotations', { path: '/sky.jpg' });
    const el: HTMLElement = fixture.nativeElement;
    const svg = el.querySelector('[data-annotation-layer]')!;
    expect(svg.getAttribute('viewBox')).toBe('0 0 1000 500');
    expect(el.querySelector<HTMLElement>('app-photo-annotation-marks')!.style.transform).toBe('scale(2)');
    expect(labels(el)).toEqual(['M45', 'Uranus', 'Orion']);
    expect(el.querySelector('[data-annotation-legend]')!.textContent!.trim()).toBe('Solved, 1200 stars');
  });

  it('draws each shape in the payload frame', async () => {
    const el: HTMLElement = (await render()).nativeElement;
    const circles = [...el.querySelectorAll('[data-annotation-layer] circle')];
    expect(circles.some((c) => c.getAttribute('cx') === '600' && c.getAttribute('r') === '40')).toBe(true);
    expect(el.querySelector('[data-annotation-layer] path')!.getAttribute('d')).toBe('M0 0L50 50');
  });

  it('filters live from the panel without re-fetching', async () => {
    const fixture = await render();
    const state = fixture.componentInstance.state;
    state.setScore('sky-labels', 80);
    state.setGroup('sky-labels', 'star', true);
    state.setMetric('sky-labels', 'mag', 1);
    fixture.detectChanges();
    expect(labels(fixture.nativeElement)).toEqual(['Vega', 'Orion']);
    expect(api.get).toHaveBeenCalledTimes(1);
    expect(fixture.nativeElement.querySelector('[data-annotation-count]').textContent).toContain('"shown":2');
  });

  it('shows scores only on request, and the full tooltip on hover', async () => {
    const fixture = await render();
    const state = fixture.componentInstance.state;
    state.setShowScores('sky-labels', true);
    fixture.detectChanges();
    expect(labels(fixture.nativeElement)[1]).toBe('Uranus 100');
    state.setShowScores('sky-labels', false);
    fixture.detectChanges();
    const g = fixture.nativeElement.querySelector('[data-key$="uranus"]') as SVGGElement;
    g.dispatchEvent(new Event('pointerenter'));
    fixture.detectChanges();
    const tooltip = 'Uranus · Planets · Confidence 100 · mag 5.6';
    expect(g.querySelector('text')!.textContent!.trim()).toBe(tooltip);
    expect(g.querySelector('title')!.textContent).toBe(tooltip);
    expect(g.getAttribute('aria-label')).toBe(tooltip);
  });

  it('names a score the plugin left without a label in the language of the page', async () => {
    const unnamed = { ...payload, score: { min: 0, max: 100 } };
    const el: HTMLElement = (await render({ annotations: [{ source: 'sky-labels', payload: unnamed }] })).nativeElement;
    expect(el.querySelector('[data-annotation-score]')!.getAttribute('aria-label')).toBe('photo_annotations.score');
    expect(el.querySelector('[data-key$="uranus"]')!.getAttribute('aria-label')).toContain('photo_annotations.score 100');
  });

  it('ends the label and the tooltip on the left of a marker near the right edge', async () => {
    const edge = { ...payload, items: [{ ...payload.items[0], x: 990 }] };
    const fixture = await render({ annotations: [{ source: 'sky-labels', payload: edge }] });
    const g = fixture.nativeElement.querySelector('[data-annotation]') as SVGGElement;
    const text = () => g.querySelector('text')!;
    expect(text().getAttribute('text-anchor')).toBe('end');
    expect(Number(text().getAttribute('x'))).toBeLessThan(990);
    g.dispatchEvent(new Event('pointerenter'));
    fixture.detectChanges();
    expect(text().getAttribute('text-anchor')).toBe('end');
    expect(Number(text().getAttribute('x'))).toBeLessThan(990);
  });

  // A real browser shows the flicker this prevents (the test DOM has no hit testing), so only the class is checked.
  it('leaves the pointer to the marker, so a tooltip that moves cannot end its own hover', async () => {
    const el: HTMLElement = (await render()).nativeElement;
    const texts = [...el.querySelectorAll('[data-annotation] text')];
    expect(texts.length).toBeGreaterThan(0);
    expect(texts.every((t) => t.classList.contains('pointer-events-none'))).toBe(true);
  });

  it('does not check the items again when only the zoom changes', async () => {
    const fixture = await render();
    const drawn = fixture.componentInstance.state.views()[0].drawn[0];
    const tooltip = drawn.tooltip;
    const read = vi.fn(() => tooltip);
    Object.defineProperty(drawn, 'tooltip', { get: read });
    fixture.componentInstance.zoom.set('scale(3)');
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('app-photo-annotation-marks').style.transform).toBe('scale(3)');
    expect(read).not.toHaveBeenCalled();
  });

  it('remembers settings per source in this browser', async () => {
    const fixture = await render();
    fixture.componentInstance.state.setScore('sky-labels', 20);
    expect(JSON.parse(localStorage.getItem(ANNOTATION_SETTINGS_KEY + 'sky-labels')!).score).toBe(20);
    const again = await render();
    expect(labels(again.nativeElement)).toContain('Weak');
  });

  it('keeps a group choice after a photo whose annotations lack that group', async () => {
    const fixture = await render();
    const state = fixture.componentInstance.state;
    state.setGroup('sky-labels', 'star', true);
    api.get.mockReturnValueOnce(of({ annotations: [{ source: 'sky-labels', payload: { ...payload, groups: [{ id: 'planet' }], metrics: [] } }] }));
    await state.load('/no-stars.jpg');
    state.setGroup('sky-labels', 'planet', false);
    await state.load('/sky.jpg');
    fixture.detectChanges();
    expect(labels(fixture.nativeElement)).toEqual(['Vega']);
  });

  it('has one tab stop, and the arrow keys reach every marker without leaving the layer', async () => {
    const fixture = await render();
    const el: HTMLElement = fixture.nativeElement;
    document.body.appendChild(el);
    const outside = vi.fn();
    document.addEventListener('keydown', outside);
    const tabStop = () => el.querySelector<HTMLElement>('[data-annotation-tab-stop]')!;
    const at = () => document.activeElement!.getAttribute('aria-label')!.split(' · ')[0];
    const press = (key: string) => {
      document.activeElement!.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
      fixture.detectChanges();
      return at();
    };
    try {
      expect(el.querySelectorAll('[tabindex="0"][data-annotation]')).toHaveLength(0);
      const focus = vi.spyOn(SVGElement.prototype, 'focus');
      tabStop().focus();
      fixture.detectChanges();
      expect(at()).toBe('Uranus');
      expect(focus).toHaveBeenCalledExactlyOnceWith({ preventScroll: true });
      expect(tabStop().getAttribute('tabindex')).toBeNull(); // Shift+Tab leaves the layer
      expect(press('ArrowRight')).toBe('M45');
      expect(press('ArrowRight')).toBe('Orion');
      expect(press('ArrowRight')).toBe('Orion');
      expect(document.activeElement!.getAttribute('aria-label')).toContain('Orion');
      expect(press('ArrowLeft')).toBe('M45');
      expect(press('ArrowRight')).toBe('Orion');
      // By height the order is Orion, Uranus, M45.
      expect(press('ArrowDown')).toBe('Uranus');
      expect(press('ArrowUp')).toBe('Orion');
      expect(press('ArrowDown')).toBe('Uranus');
      expect(press('End')).toBe('Orion');
      expect(press('Home')).toBe('Uranus');
      expect(outside).not.toHaveBeenCalled();
      for (const modifier of ['altKey', 'ctrlKey', 'metaKey']) {
        const event = new KeyboardEvent('keydown', { key: 'ArrowRight', [modifier]: true, bubbles: true, cancelable: true });
        document.activeElement!.dispatchEvent(event);
        expect([event.defaultPrevented, at()]).toEqual([false, 'Uranus']);
      }
      expect(outside).toHaveBeenCalledTimes(3);
      outside.mockClear();
      press('Escape');
      expect(outside).toHaveBeenCalledOnce();
      press('End');
      (document.activeElement as SVGElement).blur();
      fixture.detectChanges();
      tabStop().focus();
      expect(at()).toBe('Orion'); // Tab comes back to the last marker
      fixture.componentInstance.state.setGroup('sky-labels', 'planet', false);
      fixture.componentInstance.state.setGroup('sky-labels', 'star', true);
      fixture.detectChanges();
      expect(tabStop().getAttribute('tabindex')).toBe('0'); // the focused marker is gone
    } finally {
      vi.restoreAllMocks();
      document.removeEventListener('keydown', outside);
      el.remove();
    }
  });

  describe('pointer', () => {
    const UNPLACED = { ...payload, items: [
      payload.items[0], { ...payload.items[0], id: 'near', label: 'Near', score: 90, y: 102 },
    ] };
    async function pointer() {
      const fixture = await render({ annotations: [{ source: 'sky-labels', payload: UNPLACED }] });
      const el: HTMLElement = fixture.nativeElement;
      document.body.appendChild(el);
      const near = el.querySelectorAll('[data-annotation]')[1];
      const send = (target: Element, type: string, pointerType: string) => {
        target.dispatchEvent(new PointerEvent(type, { pointerType, bubbles: !/enter|leave/.test(type) }));
        fixture.detectChanges();
        return labels(el);
      };
      return { el, near, send };
    }

    it.each(['touch', 'pen'])('keeps a marker tapped by %s shown until the next tap elsewhere', async type => {
      const { el, near, send } = await pointer();
      const elsewhere = document.createElement('button');
      elsewhere.addEventListener('pointerdown', event => event.stopPropagation());
      el.appendChild(elsewhere);
      try {
        expect(labels(el)).toEqual(['Uranus']);
        send(near, 'pointerenter', type);
        send(near, 'pointerdown', type);
        send(near, 'pointerup', type);
        expect(send(near, 'pointerleave', type)).toEqual(['Uranus', 'Near · Planets · Confidence 90 · mag 5.6']);
        expect(send(elsewhere, 'pointerdown', type)).toEqual(['Uranus']);
      } finally { el.remove(); }
    });

    it('shows a marker only while the mouse is on it, also after a click, and gives it no focus', async () => {
      const { el, near, send } = await pointer();
      try {
        expect(send(near, 'pointerenter', 'mouse')).toHaveLength(2);
        send(near, 'pointerdown', 'mouse');
        const down = new MouseEvent('mousedown', { bubbles: true, cancelable: true });
        near.dispatchEvent(down);
        expect(down.defaultPrevented).toBe(true);
        expect(send(near, 'pointerleave', 'mouse')).toEqual(['Uranus']);
      } finally { el.remove(); }
    });
  });

  it('gives every marker, lines included, a focus ring', async () => {
    const el: HTMLElement = (await render()).nativeElement;
    for (const mark of el.querySelectorAll('[data-annotation]')) {
      expect(mark.querySelectorAll('[class*="group-focus-visible/mark:opacity-100"]')).toHaveLength(2);
    }
  });

  it('skips an item without its geometry and draws the rest', async () => {
    const broken = { ...payload, items: [{ id: 'bad', label: 'Bad', group: 'planet', shape: 'lines' }, ...payload.items] };
    const fixture = await render({ annotations: [{ source: 'sky-labels', payload: broken }] });
    expect(labels(fixture.nativeElement)).toEqual(['M45', 'Uranus', 'Orion']);
  });

  it('draws nothing over a photo of another shape and says so', async () => {
    const fixture = await render();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('[data-annotation-mismatch]')).toBeNull();
    fixture.componentInstance.state.photoRatio.set(0.5);
    fixture.detectChanges();
    expect(el.querySelectorAll('[data-annotation]')).toHaveLength(0);
    expect(el.querySelector('[data-annotation-mismatch]')!.textContent).toContain('photo_annotations.other_shape');
  });

  it('draws nothing while the overlay is off', async () => {
    localStorage.setItem(ANNOTATIONS_ENABLED_KEY, '0');
    const fixture = await render();
    expect(fixture.componentInstance.state.available()).toBe(true);
    expect(fixture.nativeElement.querySelector('[data-annotation-layer]')).toBeNull();
    fixture.componentInstance.state.toggle();
    fixture.detectChanges();
    expect(labels(fixture.nativeElement)).toContain('Uranus');
    expect(localStorage.getItem(ANNOTATIONS_ENABLED_KEY)).toBe('1');
  });

  it('filters from the panel controls, and Reset returns to the defaults of the plugin', async () => {
    const fixture = await render();
    const el: HTMLElement = fixture.nativeElement;
    el.querySelector<HTMLInputElement>('[data-group="star"] input')!.click();
    const mag = el.querySelector<HTMLInputElement>('[data-annotation-metric="mag"]')!;
    mag.value = '2';
    mag.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    expect(labels(el)).toEqual(['M45', 'Vega', 'Orion']);
    expect(el.querySelector('[data-annotation-panel]')!.textContent).toContain('≤ 2');
    expect(localStorage.getItem(ANNOTATION_SETTINGS_KEY + 'sky-labels')).not.toBeNull();
    el.querySelector<HTMLButtonElement>('[data-annotation-reset]')!.click();
    fixture.detectChanges();
    expect(labels(el)).toEqual(['M45', 'Uranus', 'Orion']);
    expect(localStorage.getItem(ANNOTATION_SETTINGS_KEY + 'sky-labels')).toBeNull();
  });

  it('drives the score slider and both label options from the panel', async () => {
    const star = { id: 'belt-star', label: 'Alnilam', group: 'planet', score: 99, shape: 'point', x: 200, y: 200, member_of: 'orion' };
    const fixture = await render({ annotations: [{ source: 'sky-labels', payload: { ...payload, items: [...payload.items, star] } }] });
    const el: HTMLElement = fixture.nativeElement;
    const check = (attr: string) => {
      el.querySelector<HTMLInputElement>(`[${attr}] input`)!.click();
      fixture.detectChanges();
      return labels(el);
    };
    expect(labels(el)).toEqual(['M45', 'Uranus', 'Orion']);
    expect(check('data-show-members')).toEqual(['M45', 'Uranus', 'Alnilam', 'Orion']);
    expect(check('data-show-scores')).toEqual(['M45 70', 'Uranus 100', 'Alnilam 99', 'Orion 100']);
    const score = el.querySelector<HTMLInputElement>('[data-annotation-score]')!;
    score.value = '100';
    score.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    expect(labels(el)).toEqual(['Uranus 100', 'Orion 100']);
    expect(el.querySelector('[data-annotation-panel]')!.textContent).toContain('≥ 100');
  });

  it('offers a retry after a failed read only while the overlay is on', async () => {
    const fixture = await render();
    const state = fixture.componentInstance.state;
    api.get.mockReturnValueOnce(throwError(() => new Error('offline')));
    await state.load('/other.jpg');
    expect(state.available()).toBe(false);
    expect(state.canRetry()).toBe(true);
    expect(state.switchable()).toBe(true);
    state.enabled.set(false);
    expect(state.canRetry()).toBe(false);
    expect(state.switchable()).toBe(false);
    state.enabled.set(true);
    await state.retry();
    expect(api.get).toHaveBeenLastCalledWith('/photo/annotations', { path: '/other.jpg' });
    expect(state.available()).toBe(true);
    expect(state.canRetry()).toBe(false);
  });

  it('ignores payloads it cannot draw', async () => {
    const fixture = await render({ annotations: [{ source: 'x', payload: { version: 2, items: [] } }] });
    expect(fixture.componentInstance.state.available()).toBe(false);
  });

  describe('reading again', () => {
    const answer = (items: AnnotationPayload['items']) => ({ annotations: [{ source: 'sky-labels', payload: { ...payload, items } }] });
    async function focused(id = 'uranus') {
      const fixture = await render();
      const el: HTMLElement = fixture.nativeElement;
      document.body.appendChild(el);
      const mark = el.querySelector<SVGGElement>(`[data-key$="${id}"]`)!;
      mark.focus();
      fixture.detectChanges();
      const read = new Subject<unknown>();
      api.get.mockReturnValueOnce(read);
      const settle = async () => {
        fixture.detectChanges();
        await fixture.whenStable();
        fixture.detectChanges();
      };
      return { fixture, el, mark, read, settle, state: fixture.componentInstance.state };
    }

    it('keeps the overlay of the same photo until the answer is there, and the focus on a marker that stays', async () => {
      const { el, mark, read, settle, state } = await focused('m45');
      try {
        const done = state.retry();
        await settle();
        expect(labels(el)).toHaveLength(3);
        expect(document.activeElement).toBe(mark);
        // A browser drops the focus of an element that moves; the test DOM does not.
        const svg = mark.parentNode!;
        const insert = svg.insertBefore.bind(svg);
        svg.insertBefore = <N extends Node>(node: N, before: Node | null): N => {
          if ((node as Node) === document.activeElement) (node as unknown as SVGElement).blur();
          return insert(node, before) as N;
        };
        // M45 is now the smaller disc, so the two swap their painting order.
        const [first, m45] = payload.items;
        read.next(answer([{ ...first, shape: 'circle', r: 90 }, { ...m45, label: 'M45 moved' }]));
        read.complete();
        await done;
        await settle();
        expect(el.querySelectorAll('[data-annotation]')).toHaveLength(2);
        expect(el.querySelector('[data-key$="m45"]')).toBe(mark);
        expect(mark.getAttribute('aria-label')).toContain('M45 moved');
        expect(document.activeElement).toBe(mark);
      } finally { el.remove(); }
    });

    it('removes the overlay on an empty answer', async () => {
      const { el, read, settle, state } = await focused();
      try {
        const done = state.retry();
        read.next({ annotations: [] });
        read.complete();
        await done;
        await settle();
        expect(el.querySelector('[data-annotation-layer]')).toBeNull();
        expect(state.available()).toBe(false);
      } finally { el.remove(); }
    });

    it('keeps the old overlay after a failed read and offers the retry', async () => {
      const { el, mark, read, settle, state } = await focused();
      try {
        const done = state.retry();
        read.error(new Error('offline'));
        await done;
        await settle();
        expect(labels(el)).toHaveLength(3);
        expect(document.activeElement).toBe(mark);
        expect(state.canRetry()).toBe(true);
      } finally { el.remove(); }
    });

    it('forgets the hover and the tap of a marker the answer no longer has', async () => {
      const { el, read, state } = await focused();
      try {
        state.hovered.set('sky-labels\nuranus');
        state.tapped.set('sky-labels\nm45');
        const done = state.retry();
        read.next(answer([payload.items[1]]));
        read.complete();
        await done;
        expect([state.hovered(), state.tapped()]).toEqual([null, 'sky-labels\nm45']);
      } finally { el.remove(); }
    });

    it('clears at once for another photo', async () => {
      const { el, settle, state } = await focused();
      try {
        void state.load('/other.jpg');
        await settle();
        expect(el.querySelector('[data-annotation-layer]')).toBeNull();
        expect(state.available()).toBe(false);
      } finally { el.remove(); }
    });
  });

  it('cancels the read of a photo the user leaves, by stepping on or closing the page', async () => {
    const reads: Subject<unknown>[] = [];
    TestBed.resetTestingModule();
    api = { get: vi.fn(() => { reads.push(new Subject()); return reads.at(-1)!; }) };
    TestBed.configureTestingModule({ providers: [{ provide: ApiService, useValue: api }, { provide: I18nService, useValue: { t: (k: string) => k } }, PhotoAnnotationsState] });
    const state = TestBed.inject(PhotoAnnotationsState);
    state.enabled.set(true);
    const first = state.load('/a.jpg');
    expect(reads[0].observed).toBe(true);
    const second = state.load('/b.jpg');
    expect(reads.map((read) => read.observed)).toEqual([false, true]);
    await first;
    expect(state.canRetry()).toBe(false); // a cancelled read is not a failed one
    TestBed.resetTestingModule();
    expect(reads.map((read) => read.observed)).toEqual([false, false]);
    await second;
    expect(state.canRetry()).toBe(false);
    expect(api.get).toHaveBeenCalledTimes(2);
  });
});
