import { HttpClient, provideHttpClient, withInterceptors, withXhr } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { RequestsInFlight, inFlightInterceptor } from './requests-in-flight.service';

describe('RequestsInFlight', () => {
  let http: HttpClient;
  let server: HttpTestingController;
  let inFlight: RequestsInFlight;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(withXhr(), withInterceptors([inFlightInterceptor])), provideHttpClientTesting()],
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
