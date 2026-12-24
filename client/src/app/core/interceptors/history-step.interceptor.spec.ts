import { HttpClient, provideHttpClient, withInterceptors, withXhr } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { UndoService } from '../services/undo.service';
import { HISTORY_STEP_TIMEOUT_MS, historyStepInterceptor } from './history-step.interceptor';

describe('historyStepInterceptor', () => {
  let client: HttpClient;
  let http: HttpTestingController;
  const answers: string[] = [];
  const send = (method: string, url: string, body = {}) =>
    client.request(method, url, { body }).subscribe({ next: () => answers.push(url), error: () => answers.push(`${url} failed`) });

  beforeEach(() => {
    answers.length = 0;
    TestBed.configureTestingModule({
      providers: [provideHttpClient(withXhr(), withInterceptors([historyStepInterceptor])), provideHttpClientTesting()],
    });
    client = TestBed.inject(HttpClient);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => { try { http.verify(); } finally { TestBed.resetTestingModule(); } });

  it.each([['undo', true], ['redo', true], ['undo', false]])('holds every write while an %s is on its way, and sends them once it ends (answered: %s)', (step, answered) => {
    send('POST', `/api/organization_history/${step}`);
    const running = http.expectOne(`/api/organization_history/${step}`);
    send('POST', '/api/photo/set_rating');
    send('DELETE', '/api/stacks/1');
    send('GET', '/api/photos');
    http.expectOne('/api/photos').flush({});
    http.expectNone(request => request.method !== 'GET');
    if (answered) running.flush({});
    else running.flush({}, { status: 409, statusText: 'Conflict' });
    http.expectOne('/api/photo/set_rating').flush({});
    http.expectOne('/api/stacks/1').flush({});
    expect(answers.slice(1)).toEqual([
      `/api/organization_history/${step}${answered ? '' : ' failed'}`, '/api/photo/set_rating', '/api/stacks/1',
    ]);
  });

  it('holds nothing for the restore of a chosen entry, and drops a held write its caller gave up', () => {
    send('POST', '/api/organization_history/7/revert');
    send('POST', '/api/photo/set_rating');
    http.expectOne('/api/organization_history/7/revert').flush({});
    http.expectOne('/api/photo/set_rating').flush({});
    send('POST', '/api/organization_history/undo');
    send('POST', '/api/photo/set_rating').unsubscribe();
    http.expectOne('/api/organization_history/undo').flush({});
    http.expectNone('/api/photo/set_rating');
  });

  it.each([
    '/api/auth/logout', '/api/auth/edition/login', '/api/photos/by_paths', '/api/photos/keeper_hints', '/api/photos/key_subjects',
    '/api/culling-group/faces', '/api/culling-group/subjects', '/api/culling/plan', '/api/stacks/suggestions',
    '/api/person/7/face_boxes', '/api/caption', '/api/stacks/regroup/preview', '/api/geo/resolve_maps_link',
    '/api/comparison/suggest_filters', '/api/lightroom/manifest', '/api/critique/vlm',
  ])('never holds %s, which is no change', url => {
    const undo = TestBed.inject(UndoService);
    send('POST', '/api/organization_history/undo');
    const running = http.expectOne('/api/organization_history/undo');
    send('POST', url);
    http.expectOne(url).flush({});
    expect(undo.changeCount()).toBe(0);
    running.flush({});
  });

  it.each([
    ['/api/photos/batch_gps', { preview: true }, { preview: false }],
    ['/api/culling/auto', { dry_run: true }, { dry_run: false }],
    ['/api/cull/apply', { dry_run: true }, { dry_run: false }],
  ])('never holds the preview %s asks for in its body, only the write', (url, preview, write) => {
    const undo = TestBed.inject(UndoService);
    send('POST', '/api/organization_history/undo');
    const running = http.expectOne('/api/organization_history/undo');
    send('POST', url, preview);
    http.expectOne(url).flush({});
    expect(undo.changeCount()).toBe(0);
    send('POST', url, write);
    http.expectNone(url);
    expect(undo.changeCount()).toBe(1);
    running.flush({});
    http.expectOne(url).flush({});
  });

  it.each([
    ['PUT', '/api/photo/gps', 1], ['POST', '/api/photos/capture_date/apply', 1], ['POST', '/api/culling/auto', 1],
    ['PUT', '/api/caption', 1], ['POST', '/api/stacks/suggestions/dismissals', 1], ['POST', '/api/organization_history/7/revert', 0],
  ])('counts a held %s %s as a new change (%i)', (method, url, changes) => {
    const undo = TestBed.inject(UndoService);
    send('POST', '/api/organization_history/undo');
    const running = http.expectOne('/api/organization_history/undo');
    send(method, url);
    http.expectNone(url);
    expect(undo.changeCount()).toBe(changes);
    running.flush({});
    http.expectOne(url).flush({});
    // Only a write that had to wait is counted here: UndoService counts the others itself.
    send(method, url);
    http.expectOne(url).flush({});
    expect(undo.changeCount()).toBe(changes);
  });

  it('sends the writes it holds when the page closes, and holds none after that', () => {
    send('POST', '/api/organization_history/undo');
    const running = http.expectOne('/api/organization_history/undo');
    send('POST', '/api/photo/set_rating');
    window.dispatchEvent(new Event('pagehide'));
    http.expectOne('/api/photo/set_rating').flush({});
    send('POST', '/api/culling-groups/confirm');
    http.expectOne('/api/culling-groups/confirm').flush({});
    running.flush({});
  });

  it('stops waiting for an undo the server does not answer, and sends the writes it held', () => {
    vi.useFakeTimers();
    try {
      send('POST', '/api/organization_history/undo');
      const running = http.expectOne('/api/organization_history/undo');
      send('POST', '/api/photo/set_rating');
      vi.advanceTimersByTime(HISTORY_STEP_TIMEOUT_MS - 1);
      http.expectNone('/api/photo/set_rating');
      vi.advanceTimersByTime(1);
      expect(running.cancelled).toBe(true);
      expect(answers).toEqual(['/api/organization_history/undo failed']);
      http.expectOne('/api/photo/set_rating').flush({});
    } finally { vi.useRealTimers(); }
  });
});
