import { Component, inject } from '@angular/core';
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
  template: `<div class="relative"><app-photo-annotation-layer transform="scale(2)" /></div><app-photo-annotation-panel />`,
})
class HostComponent {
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
    expect((svg as SVGElement).style.transform).toBe('scale(2)');
    expect(labels(el)).toEqual(['Uranus', 'M45', 'Orion']);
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
    expect(labels(fixture.nativeElement)).toEqual(['Orion', 'Vega']);
    expect(api.get).toHaveBeenCalledTimes(1);
    expect(fixture.nativeElement.querySelector('[data-annotation-count]').textContent).toContain('"shown":2');
  });

  it('shows scores only on request, and the full tooltip on hover', async () => {
    const fixture = await render();
    const state = fixture.componentInstance.state;
    state.setShowScores('sky-labels', true);
    fixture.detectChanges();
    expect(labels(fixture.nativeElement)[0]).toBe('Uranus 100');
    state.setShowScores('sky-labels', false);
    fixture.detectChanges();
    const g = fixture.nativeElement.querySelector('[data-annotation]') as SVGGElement;
    g.dispatchEvent(new Event('pointerenter'));
    fixture.detectChanges();
    expect(labels(fixture.nativeElement)[0]).toBe('Uranus · Confidence 100 · mag 5.6');
    expect(g.querySelector('title')!.textContent).toBe('Uranus · Confidence 100 · mag 5.6');
  });

  it('remembers settings per source in this browser', async () => {
    const fixture = await render();
    fixture.componentInstance.state.setScore('sky-labels', 20);
    expect(JSON.parse(localStorage.getItem(ANNOTATION_SETTINGS_KEY + 'sky-labels')!).score).toBe(20);
    const again = await render();
    expect(labels(again.nativeElement)).toContain('Weak');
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
    expect(labels(el)).toEqual(['M45', 'Orion', 'Vega']);
    expect(el.querySelector('[data-annotation-panel]')!.textContent).toContain('≤ 2');
    el.querySelector<HTMLButtonElement>('[data-annotation-reset]')!.click();
    fixture.detectChanges();
    expect(labels(el)).toEqual(['Uranus', 'M45', 'Orion']);
  });

  it('offers a retry after a failed read only while the overlay is on', async () => {
    const fixture = await render();
    const state = fixture.componentInstance.state;
    api.get.mockReturnValueOnce(throwError(() => new Error('offline')));
    await state.load('/other.jpg');
    expect(state.available()).toBe(false);
    expect(state.canRetry()).toBe(true);
    state.enabled.set(false);
    expect(state.canRetry()).toBe(false);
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

  it('drops a response for a photo the user already left', async () => {
    const slow = new Subject<unknown>();
    TestBed.resetTestingModule();
    api = { get: vi.fn(() => slow) };
    TestBed.configureTestingModule({ providers: [{ provide: ApiService, useValue: api }, PhotoAnnotationsState] });
    const state = TestBed.inject(PhotoAnnotationsState);
    const first = state.load('/a.jpg');
    void state.load(null);
    slow.next({ annotations: [{ source: 'sky-labels', payload }] });
    slow.complete();
    await first;
    expect(state.available()).toBe(false);
  });
});
