import { HttpClient, provideHttpClient, withInterceptors, withXhr } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { historyStepInterceptor } from './history-step.interceptor';

describe('historyStepInterceptor', () => {
  let client: HttpClient;
  let http: HttpTestingController;
  const answers: string[] = [];
  const send = (method: string, url: string) =>
    client.request(method, url, { body: {} }).subscribe({ next: () => answers.push(url), error: () => answers.push(`${url} failed`) });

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
});
