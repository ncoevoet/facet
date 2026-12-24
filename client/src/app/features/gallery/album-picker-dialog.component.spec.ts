import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MatDialogRef } from '@angular/material/dialog';
import { Subject } from 'rxjs';
import { Album, AlbumService } from '../../core/services/album.service';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { AlbumPickerDialogComponent } from './album-picker-dialog.component';

describe('AlbumPickerDialogComponent', () => {
  const close = vi.fn();
  const identity = signal('nora');
  let albums: Subject<Album[]>;

  function open() {
    close.mockReset();
    identity.set('nora');
    albums = new Subject();
    TestBed.configureTestingModule({
      providers: [
        { provide: MatDialogRef, useValue: { close } },
        { provide: AlbumService, useValue: { listNonSmart: () => albums } },
        { provide: AuthService, useValue: { identity } },
        { provide: I18nService, useValue: { t: (key: string) => key, translations: () => ({}) } },
      ],
    });
    const fixture = TestBed.createComponent(AlbumPickerDialogComponent);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    return {
      element,
      status: () => element.querySelector('[role="status"]')!.textContent,
      load: (...names: string[]) => {
        albums.next(names.map((name, n) => ({ id: n + 1, name }) as Album));
        albums.complete();
        fixture.detectChanges();
      },
      fail: () => { albums.error(new Error('offline')); fixture.detectChanges(); },
      type: (value: string) => {
        const input = element.querySelector('input')!;
        input.value = value;
        input.dispatchEvent(new Event('input'));
        fixture.detectChanges();
        input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
      },
    };
  }

  it('finds an album by its name and closes with it on Enter', () => {
    const dialog = open();
    expect(dialog.status()).toBe('ui.labels.loading');
    dialog.load('Lisbon', 'Wedding', 'Winter');
    dialog.type('win');
    expect(close).toHaveBeenCalledExactlyOnceWith(3);
  });

  it('tells an empty library from a search without a match', () => {
    const dialog = open();
    dialog.load();
    expect(dialog.status()).toBe('albums.empty');
    TestBed.resetTestingModule();
    const other = open();
    other.load('Lisbon');
    other.type('zzz');
    expect(other.status()).toBe('albums.no_search_matches');
    expect(close).not.toHaveBeenCalled();
  });

  it('offers a new album, also when the albums cannot be read', () => {
    const dialog = open();
    dialog.fail();
    expect(dialog.element.querySelector('[role="alert"]')!.textContent).toBe('albums.list_load_error');
    (dialog.element.querySelector('[data-create-album]') as HTMLButtonElement).click();
    expect(close).toHaveBeenCalledExactlyOnceWith('create');
  });

  it('closes when another account signs in, whose albums these are not', () => {
    open().load('Lisbon');
    expect(close).not.toHaveBeenCalled();
    identity.set('omar');
    TestBed.tick();
    expect(close).toHaveBeenCalledExactlyOnceWith();
  });
});
