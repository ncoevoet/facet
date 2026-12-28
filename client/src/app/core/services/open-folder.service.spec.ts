import { TestBed } from '@angular/core/testing';
import { NavigationEnd, Router } from '@angular/router';
import { Subject } from 'rxjs';
import { saveGalleryFolder } from '../../../testing/gallery-folder';
import { GALLERY_SESSION_QUERY_KEY } from '../../features/gallery/gallery-filters.util';
import { resetPrivateImageSession } from '../../shared/utils/private-image-session';
import { OpenFolderService } from './open-folder.service';

describe('OpenFolderService', () => {
  let events: Subject<unknown>;
  let service: OpenFolderService;
  const visit = (url: string) => events.next(new NavigationEnd(1, url, url));

  beforeEach(() => {
    events = new Subject();
    TestBed.configureTestingModule({ providers: [{ provide: Router, useValue: { events } }] });
    service = TestBed.inject(OpenFolderService);
  });
  afterEach(() => saveGalleryFolder(''));

  it('takes over the folder of the last gallery view when a page opens', () => {
    saveGalleryFolder('/photos/2019/');
    expect(service.folder()).toBe('');
    service.sync();
    expect(service.folder()).toBe('/photos/2019/');
    expect(service.params()).toEqual({ path_prefix: '/photos/2019/' });
    saveGalleryFolder('');
    service.sync();
    expect(service.folder()).toBe('');
    expect(service.params()).toEqual({});
  });

  it('shows the whole library when the saved view cannot be read', () => {
    sessionStorage.setItem(GALLERY_SESSION_QUERY_KEY, '{broken');
    service.sync();
    expect(service.params()).toEqual({});
  });

  it('keeps the same parameters object until the folder changes', () => {
    saveGalleryFolder('/photos/2019/');
    service.sync();
    const params = service.params();
    service.sync();
    expect(service.params()).toBe(params);
  });

  it('stays cleared on the next pages and follows the same folder again after a gallery visit', () => {
    saveGalleryFolder('/photos/2019/');
    service.sync();
    service.clear();
    expect(service.folder()).toBe('');
    for (const url of ['/timeline/2019', '/album/5', '/album/5?sort=aggregate']) {
      visit(url);
      service.sync();
      expect(service.folder(), url).toBe('');
    }
    visit('/?path_prefix=%2Fphotos%2F2019%2F');
    service.sync();
    expect(service.folder()).toBe('/photos/2019/');
  });

  it('drops the folder when the account changes, until the new account opens the gallery', () => {
    saveGalleryFolder('/photos/private/');
    service.sync();
    resetPrivateImageSession();
    expect(service.folder()).toBe('');
    service.sync();
    expect(service.folder()).toBe('');
    saveGalleryFolder('/photos/shared/');
    visit('/');
    service.sync();
    expect(service.folder()).toBe('/photos/shared/');
  });
});
