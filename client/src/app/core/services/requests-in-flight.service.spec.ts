import { HttpClient, provideHttpClient, withInterceptors, withXhr } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { retryInterceptor } from '../interceptors/retry.interceptor';
import { RequestsInFlight, inFlightInterceptor } from './requests-in-flight.service';

describe('RequestsInFlight', () => {
  let http: HttpClient;
  let server: HttpTestingController;
  let inFlight: RequestsInFlight;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(withXhr(), withInterceptors([inFlightInterceptor, retryInterceptor])), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpClient);
    server = TestBed.inject(HttpTestingController);
    inFlight = TestBed.inject(RequestsInFlight);
  });

  it('counts a file download until it has arrived', () => {
    http.get('/api/download', { responseType: 'blob' }).subscribe();
    expect(inFlight.any()).toBe(true);
    server.expectOne('/api/download').flush(new Blob(['x']));
    expect(inFlight.any()).toBe(false);
  });

  it('counts an upload or a change until it fails or is cancelled', () => {
    http.post('/api/a', {}).subscribe({ error: () => undefined });
    const second = http.put('/api/b', {}).subscribe();
    server.expectOne('/api/a').flush('', { status: 500, statusText: 'no' });
    expect(inFlight.any()).toBe(true);
    second.unsubscribe();
    expect(inFlight.any()).toBe(false);
  });

  it('counts a download through the pause before it is retried', async () => {
    http.get('/api/download', { responseType: 'blob' }).subscribe();
    server.expectOne('/api/download').error(new ProgressEvent('error'));
    expect(inFlight.any()).toBe(true);
    const retried = await vi.waitFor(() => server.expectOne('/api/download'), { timeout: 2000 });
    expect(inFlight.any()).toBe(true);
    retried.flush(new Blob(['x']));
    expect(inFlight.any()).toBe(false);
  });

  it('does not count a plain read', () => {
    http.get('/api/photos').subscribe();
    expect(inFlight.any()).toBe(false);
    server.expectOne('/api/photos').flush([]);
  });

  it('ends a piece of work only once', () => {
    const first = inFlight.begin();
    const second = inFlight.begin();
    first();
    first();
    expect(inFlight.any()).toBe(true);
    second();
    expect(inFlight.any()).toBe(false);
  });
});
