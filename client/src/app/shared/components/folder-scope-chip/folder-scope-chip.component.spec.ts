import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { saveGalleryFolder } from '../../../../testing/gallery-folder';
import { I18nService } from '../../../core/services/i18n.service';
import { OpenFolderService } from '../../../core/services/open-folder.service';
import { FolderScopeChipComponent } from './folder-scope-chip.component';

describe('FolderScopeChipComponent', () => {
  function render(folder: string) {
    saveGalleryFolder(folder);
    TestBed.configureTestingModule({
      imports: [FolderScopeChipComponent],
      providers: [provideRouter([]), { provide: I18nService, useValue: { t: (key: string) => key, translations: () => ({}), locale: signal('en') } }],
    });
    TestBed.inject(OpenFolderService).sync();
    const fixture = TestBed.createComponent(FolderScopeChipComponent);
    fixture.detectChanges();
    return { fixture, chip: () => (fixture.nativeElement as HTMLElement).querySelector('[data-folder-scope-chip]') };
  }
  afterEach(() => saveGalleryFolder(''));

  it('shows nothing while no folder is open', () => {
    expect(render('').chip()).toBeNull();
  });

  it('names the open folder and shows the whole library on its button', () => {
    const { fixture, chip } = render('/photos/2019/Rome/');
    expect(chip()!.textContent).toContain('folders.scope_label');
    const name = chip()!.querySelector('[title]')!;
    expect(name.textContent).toBe('Rome');
    expect(name.getAttribute('title')).toBe('/photos/2019/Rome/');
    const clear = chip()!.querySelector('button')!;
    expect(clear.getAttribute('aria-label')).toBe('folders.scope_clear');
    clear.click();
    fixture.detectChanges();
    expect(TestBed.inject(OpenFolderService).folder()).toBe('');
    expect(chip()).toBeNull();
  });
});
