import { TestBed } from '@angular/core/testing';
import { HttpContext, provideHttpClient, withXhr } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { AlbumService, Album, AlbumPhotosResponse } from './album.service';
import { HANDLE_SERVER_ERROR_LOCALLY } from '../utils/http-error-context';

const MOCK_ALBUM: Album = {
  id: 1,
  name: 'Vacation',
  description: 'Summer 2025',
  cover_photo_path: '/photos/cover.jpg',
  first_photo_path: '/photos/first.jpg',
  is_smart: false,
  is_shared: false,
  smart_filter_json: null,
  scoring_context: null,
  photo_count: 42,
  created_at: '2025-06-01T00:00:00Z',
  updated_at: '2025-06-15T00:00:00Z',
};

describe('AlbumService', () => {
  let service: AlbumService;
  let httpTesting: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [AlbumService, provideHttpClient(withXhr()), provideHttpClientTesting()],
    });
    service = TestBed.inject(AlbumService);
    httpTesting = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpTesting.verify();
  });

  describe('list()', () => {
    it('should GET /api/albums', () => {
      const mockResponse = { albums: [MOCK_ALBUM], total: 1, has_more: false };

      service.list().subscribe((data) => {
        expect(data).toEqual(mockResponse);
      });

      const req = httpTesting.expectOne('/api/albums');
      expect(req.request.method).toBe('GET');
      req.flush(mockResponse);
    });

    it('passes the caller’s local error handling context to the list request', () => {
      service.list({ page: 2 }, new HttpContext().set(HANDLE_SERVER_ERROR_LOCALLY, true)).subscribe();
      const req = httpTesting.expectOne(r => r.url === '/api/albums');
      expect(req.request.context.get(HANDLE_SERVER_ERROR_LOCALLY)).toBe(true);
      req.flush({ albums: [], total: 0, has_more: false });
    });

    it('should pass query params', () => {
      service.list({ page: 1, per_page: 20 }).subscribe();

      const req = httpTesting.expectOne((r) => r.url === '/api/albums');
      expect(req.request.params.get('page')).toBe('1');
      expect(req.request.params.get('per_page')).toBe('20');
      req.flush({ albums: [], total: 0, has_more: false });
    });
  });

  describe('listNonSmart()', () => {
    function page(number: number) {
      return httpTesting.expectOne(req => req.url === '/api/albums' &&
        req.params.get('type') === 'manual' && req.params.get('page') === String(number));
    }

    it('emits the complete scope list once, keeping server order across page boundaries', () => {
      const next = vi.fn();
      service.listNonSmart(() => true).subscribe(next);
      const first = page(1);
      const size = Number(first.request.params.get('per_page'));
      expect(size).toBe(200);
      const albums = Array.from({ length: size }, (_, id) => ({ ...MOCK_ALBUM, id }));
      first.flush({ albums, total: size + 1, has_more: true });
      expect(next).not.toHaveBeenCalled();
      const last = { ...MOCK_ALBUM, id: size, name: 'Older album' };
      page(2).flush({ albums: [last], total: size + 1, has_more: false });
      expect(next).toHaveBeenCalledExactlyOnceWith([...albums, last]);
    });

    it('restarts once when an edit moves the unseen album to the front', () => {
      const next = vi.fn();
      service.listNonSmart(() => true).subscribe(next);
      const albums = Array.from({ length: 201 }, (_, i) => ({ ...MOCK_ALBUM, id: 201 - i }));
      page(1).flush({ albums: albums.slice(0, 200), total: 201, has_more: true });
      // Album 1 moved to the front. The second page now repeats album 2.
      page(2).flush({ albums: [albums[199]], total: 201, has_more: false });
      expect(next).not.toHaveBeenCalled();
      const reordered = [albums[200], ...albums.slice(0, 200)];
      page(1).flush({ albums: reordered.slice(0, 200), total: 201, has_more: true });
      page(2).flush({ albums: reordered.slice(200), total: 201, has_more: false });
      expect(next).toHaveBeenCalledExactlyOnceWith(reordered);
    });

    it('gives up without publishing a partial list if the total keeps changing', () => {
      const next = vi.fn(), complete = vi.fn();
      service.listNonSmart(() => true).subscribe({ next, complete });
      const albums = Array.from({ length: 200 }, (_, i) => ({ ...MOCK_ALBUM, id: i + 1 }));
      for (let attempt = 0; attempt < 2; attempt++) {
        page(1).flush({ albums, total: 201, has_more: true });
        page(2).flush({ albums: [], total: 200, has_more: false });
      }
      expect(next).not.toHaveBeenCalled();
      expect(complete).toHaveBeenCalledOnce();
    });

    it('discards partial results on a failed page and starts fresh on retry', () => {
      const albums = service.listNonSmart(() => true);
      const next = vi.fn(), error = vi.fn();
      albums.subscribe({ next, error });
      page(1).flush({ albums: [MOCK_ALBUM], total: 2, has_more: true });
      page(2).flush({}, { status: 503, statusText: 'Unavailable' });
      expect(error).toHaveBeenCalledOnce();
      expect(next).not.toHaveBeenCalled();
      albums.subscribe(next);
      page(1).flush({ albums: [], total: 0, has_more: false });
      expect(next).toHaveBeenCalledExactlyOnceWith([]);
    });

    it('stops paging and drops the list if the signed-in account changes', () => {
      const next = vi.fn();
      let current = true;
      service.listNonSmart(() => current).subscribe(next);
      page(1).flush({ albums: [MOCK_ALBUM], total: 3, has_more: true });
      current = false;
      page(2).flush({ albums: [{ ...MOCK_ALBUM, id: 2 }], total: 3, has_more: true });
      expect(next).not.toHaveBeenCalled();
    });

    it('cancels outstanding pages when the picker is destroyed', () => {
      const next = vi.fn();
      const sub = service.listNonSmart(() => true).subscribe(next);
      page(1).flush({ albums: [MOCK_ALBUM], total: 2, has_more: true });
      const second = page(2);
      sub.unsubscribe();
      expect(second.cancelled).toBe(true);
      expect(next).not.toHaveBeenCalled();
    });
  });

  describe('create()', () => {
    it('should POST /api/albums with name and defaults', () => {
      service.create('My Album').subscribe((data) => {
        expect(data).toEqual(MOCK_ALBUM);
      });

      const req = httpTesting.expectOne('/api/albums');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({
        name: 'My Album',
        description: '',
        is_smart: false,
        smart_filter_json: null,
      });
      req.flush(MOCK_ALBUM);
    });

    it('should POST with description and smart filter', () => {
      const filter = '{"tag":"landscape"}';
      service.create('Smart', 'A smart album', true, filter).subscribe();

      const req = httpTesting.expectOne('/api/albums');
      expect(req.request.body).toEqual({
        name: 'Smart',
        description: 'A smart album',
        is_smart: true,
        smart_filter_json: filter,
      });
      req.flush(MOCK_ALBUM);
    });
  });

  describe('get()', () => {
    it('should GET /api/albums/:id', () => {
      service.get(1).subscribe((data) => {
        expect(data).toEqual(MOCK_ALBUM);
      });

      const req = httpTesting.expectOne('/api/albums/1');
      expect(req.request.method).toBe('GET');
      req.flush(MOCK_ALBUM);
    });
  });

  describe('update()', () => {
    it('should PUT /api/albums/:id with updates', () => {
      const updates = { name: 'Renamed', description: 'Updated' };

      service.update(1, updates).subscribe((data) => {
        expect(data).toEqual(MOCK_ALBUM);
      });

      const req = httpTesting.expectOne('/api/albums/1');
      expect(req.request.method).toBe('PUT');
      expect(req.request.body).toEqual(updates);
      req.flush(MOCK_ALBUM);
    });
  });

  describe('delete()', () => {
    it('should DELETE /api/albums/:id', () => {
      service.delete(1).subscribe((data) => {
        expect(data).toEqual({ ok: true });
      });

      const req = httpTesting.expectOne('/api/albums/1');
      expect(req.request.method).toBe('DELETE');
      req.flush({ ok: true });
    });
  });

  describe('addPhotos()', () => {
    it('should POST photo paths to /api/albums/:id/photos', () => {
      const paths = ['/photos/a.jpg', '/photos/b.jpg'];

      service.addPhotos(1, paths).subscribe((data) => {
        expect(data).toEqual({ ok: true, photo_count: 44 });
      });

      const req = httpTesting.expectOne('/api/albums/1/photos');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ photo_paths: paths });
      req.flush({ ok: true, photo_count: 44 });
    });
  });

  describe('removePhotos()', () => {
    it('should DELETE with body to /api/albums/:id/photos', () => {
      const paths = ['/photos/a.jpg'];

      service.removePhotos(1, paths).subscribe((data) => {
        expect(data).toEqual({ ok: true, photo_count: 41 });
      });

      const req = httpTesting.expectOne('/api/albums/1/photos');
      expect(req.request.method).toBe('DELETE');
      expect(req.request.body).toEqual({ photo_paths: paths });
      req.flush({ ok: true, photo_count: 41 });
    });
  });

  describe('getPhotos()', () => {
    it('should GET /api/albums/:id/photos', () => {
      const mockResponse: AlbumPhotosResponse = {
        photos: [],
        total: 0,
        page: 1,
        per_page: 64,
        has_more: false,
      };

      service.getPhotos(1).subscribe((data) => {
        expect(data).toEqual(mockResponse);
      });

      const req = httpTesting.expectOne('/api/albums/1/photos');
      expect(req.request.method).toBe('GET');
      req.flush(mockResponse);
    });

    it('should pass query params for pagination and sorting', () => {
      service.getPhotos(1, { page: 2, per_page: 32, sort: 'date' }).subscribe();

      const req = httpTesting.expectOne((r) => r.url === '/api/albums/1/photos');
      expect(req.request.params.get('page')).toBe('2');
      expect(req.request.params.get('per_page')).toBe('32');
      expect(req.request.params.get('sort')).toBe('date');
      req.flush({ photos: [], total: 0, page: 2, per_page: 32, has_more: false });
    });
  });

  describe('share()', () => {
    it('should POST to /api/albums/:id/share', () => {
      const mockResponse = { share_url: 'http://example.com/shared/1?token=abc', share_token: 'abc' };

      service.share(1).subscribe((data) => {
        expect(data).toEqual(mockResponse);
      });

      const req = httpTesting.expectOne('/api/albums/1/share');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({});
      req.flush(mockResponse);
    });
  });

  describe('revokeShare()', () => {
    it('should DELETE /api/albums/:id/share', () => {
      service.revokeShare(1).subscribe((data) => {
        expect(data).toEqual({ ok: true });
      });

      const req = httpTesting.expectOne('/api/albums/1/share');
      expect(req.request.method).toBe('DELETE');
      req.flush({ ok: true });
    });
  });

  describe('getShared()', () => {
    it('should GET /api/shared/album/:id with token param', () => {
      const mockResponse = { album: MOCK_ALBUM, photos: [], total: 0 };

      service.getShared(1, 'my-token').subscribe((data) => {
        expect(data).toEqual(mockResponse);
      });

      const req = httpTesting.expectOne((r) => r.url === '/api/shared/album/1');
      expect(req.request.method).toBe('GET');
      expect(req.request.params.get('token')).toBe('my-token');
      req.flush(mockResponse);
    });
  });

  describe('setScoringContext()', () => {
    it('should PUT the scoring context to /api/albums/:id/scoring_context', () => {
      const mockResponse = { updated: 5, conflicts: 2 };

      service.setScoringContext(1, 'party_event').subscribe((data) => {
        expect(data).toEqual(mockResponse);
      });

      const req = httpTesting.expectOne('/api/albums/1/scoring_context');
      expect(req.request.method).toBe('PUT');
      expect(req.request.body).toEqual({ scoring_context: 'party_event' });
      req.flush(mockResponse);
    });
  });

  describe('getSuggestedContext()', () => {
    it('should GET /api/albums/:id/suggested_context', () => {
      const mockResponse = { suggested: 'party_event', moment: 'celebration', share: 0.82, counts: { celebration: 41 } };

      service.getSuggestedContext(1).subscribe((data) => {
        expect(data).toEqual(mockResponse);
      });

      const req = httpTesting.expectOne('/api/albums/1/suggested_context');
      expect(req.request.method).toBe('GET');
      req.flush(mockResponse);
    });
  });

  // F6: clearing a scoring context is its own endpoint, distinct from setScoringContext.
  describe('clearScoringContext()', () => {
    it('should DELETE /api/albums/:id/scoring_context', () => {
      const mockResponse = { ok: true, cleared: 5 };

      service.clearScoringContext(1).subscribe((data) => {
        expect(data).toEqual(mockResponse);
      });

      const req = httpTesting.expectOne('/api/albums/1/scoring_context');
      expect(req.request.method).toBe('DELETE');
      req.flush(mockResponse);
    });
  });
});
