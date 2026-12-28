import { TestBed } from '@angular/core/testing';
import { saveGalleryFolder } from '../../../testing/gallery-folder';
import { OpenFolderService } from '../../core/services/open-folder.service';
import { StatsFiltersService } from './stats-filters.service';

describe('StatsFiltersService', () => {
  let service: StatsFiltersService;

  beforeEach(() => {
    TestBed.configureTestingModule({});
    service = TestBed.inject(StatsFiltersService);
  });

  it('should initialize filterCategory to empty string', () => {
    expect(service.filterCategory()).toBe('');
  });

  it('should initialize dateFrom to empty string', () => {
    expect(service.dateFrom()).toBe('');
  });

  it('should initialize dateTo to empty string', () => {
    expect(service.dateTo()).toBe('');
  });

  it('should update filterCategory', () => {
    service.filterCategory.set('portrait');
    expect(service.filterCategory()).toBe('portrait');
  });

  it('should update dateFrom', () => {
    service.dateFrom.set('2025-01-01');
    expect(service.dateFrom()).toBe('2025-01-01');
  });

  it('should update dateTo', () => {
    service.dateTo.set('2025-12-31');
    expect(service.dateTo()).toBe('2025-12-31');
  });

  it('sends only the filters in use, and the open folder', () => {
    expect(service.params()).toEqual({});
    service.dateTo.set('2025-12-31');
    expect(service.params()).toEqual({ date_to: '2025-12-31' });
    service.dateFrom.set('2025-01-01');
    service.filterCategory.set('portrait');
    saveGalleryFolder('/photos/2025/');
    TestBed.inject(OpenFolderService).sync();
    expect(service.params()).toEqual({
      path_prefix: '/photos/2025/', date_from: '2025-01-01', date_to: '2025-12-31', category: 'portrait',
    });
    saveGalleryFolder('');
  });
});
