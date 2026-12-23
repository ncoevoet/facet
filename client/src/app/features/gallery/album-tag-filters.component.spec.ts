import type { Mock } from 'vitest';
import { signal } from '@angular/core';
import { TestBed, ComponentFixture } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of, throwError } from 'rxjs';
import { ApiService } from '../../core/services/api.service';
import { I18nService } from '../../core/services/i18n.service';
import { GalleryStore } from './gallery.store';
import { AlbumTagFiltersComponent } from './album-tag-filters.component';
import { albumTagGroups } from './album-tag-groups.util';

const FACETS = {
  tags: [
    { tag: 'club/fair', count: 1000 },
    { tag: 'club/fair/opening', count: 100 },
    { tag: 'club/fair/stalls', count: 400 },
    { tag: 'club/fair/concert', count: 500 },
    { tag: 'photographer[kim]', count: 200 },
    { tag: 'photographer[kim]/phone', count: 200 },
    { tag: 'photographer[lee]', count: 800 },
  ],
};

describe('albumTagGroups', () => {
  it('drops the event parent, labels parts by their last segment, and keeps device children out', () => {
    const groups = albumTagGroups(FACETS.tags);
    expect(groups.sets.map(c => [c.label, c.count])).toEqual([['opening', 100], ['stalls', 400], ['concert', 500]]);
    expect(groups.by.map(c => [c.label, c.count])).toEqual([['kim', 200], ['lee', 800]]);
  });

  it('leaves a one-option pull-down empty', () => {
    const groups = albumTagGroups([
      { tag: 'club/picnic', count: 50 }, { tag: 'photographer[kim]', count: 50 },
    ]);
    expect(groups).toEqual({ sets: [], by: [] });
  });

  it('keeps a chosen tag listed, alone or when the counts no longer name it', () => {
    const only = [{ tag: 'club/fair/opening', count: 10 }];
    expect(albumTagGroups(only, { album_set: 'club/fair/opening', photographer: '' }).sets.map(c => c.label)).toEqual(['opening']);
    expect(albumTagGroups([], { album_set: '', photographer: 'photographer[lee]' }).by)
      .toEqual([{ tag: 'photographer[lee]', label: 'lee', count: null }]);
  });
});

describe('AlbumTagFiltersComponent', () => {
  let fixture: ComponentFixture<AlbumTagFiltersComponent>;
  let mockApi: { get: Mock };
  let store: {
    currentAlbum: ReturnType<typeof signal<{ id: number } | null>>;
    filters: ReturnType<typeof signal<{ album_set: string; photographer: string }>>;
    tagsRevision: ReturnType<typeof signal<number>>;
    filterDrawerOpen: ReturnType<typeof signal<boolean>>;
    filterPayload: Mock;
    updateFilter: Mock;
  };

  async function render() {
    fixture = TestBed.createComponent(AlbumTagFiltersComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  const field = (id: string) => fixture.nativeElement.querySelector(`[data-testid="${id}"]`) as HTMLElement | null;

  async function options(id: string): Promise<string[]> {
    (field(id)!.querySelector('.mat-mdc-select-trigger') as HTMLElement).click();
    fixture.detectChanges();
    await fixture.whenStable();
    const texts = ([...document.querySelectorAll('mat-option')] as HTMLElement[]).map(o => o.textContent!.trim());
    (document.querySelector('.cdk-overlay-backdrop') as HTMLElement | null)?.click();
    fixture.detectChanges();
    await fixture.whenStable();
    return texts;
  }

  beforeEach(() => {
    mockApi = { get: vi.fn(() => of(FACETS)) };
    store = {
      currentAlbum: signal<{ id: number } | null>({ id: 3 }),
      filters: signal({ album_set: '', photographer: '' }),
      tagsRevision: signal(0),
      filterDrawerOpen: signal(true),
      filterPayload: vi.fn(() => {
        const { album_set, photographer } = store.filters();
        const albumTags = [album_set, photographer].filter(Boolean).join(',');
        return { album_id: String(store.currentAlbum()?.id ?? 0), page: '1', ...(albumTags ? { album_tags: albumTags } : {}) };
      }),
      updateFilter: vi.fn(async (k: 'album_set' | 'photographer', v: string) =>
        store.filters.update(f => ({ ...f, [k]: v }))),
    };
    TestBed.configureTestingModule({
      imports: [AlbumTagFiltersComponent, NoopAnimationsModule],
      providers: [
        { provide: ApiService, useValue: mockApi },
        { provide: GalleryStore, useValue: store },
        { provide: I18nService, useValue: { t: (k: string) => k, translations: () => ({}) } },
      ],
    });
  });

  it('asks for the view without album_tags or page and offers All plus each set and photographer', async () => {
    await render();
    expect(mockApi.get).toHaveBeenCalledWith('/album_tags/facets', { album_id: '3' });
    expect(await options('album-set-filter')).toEqual(['gallery.all', 'opening (100)', 'stalls (400)', 'concert (500)']);
    expect(await options('album-photographer-filter')).toEqual(['gallery.all', 'kim (200)', 'lee (800)']);
  });

  it('each pull-down writes its own filter key, so a set and a photographer combine', async () => {
    await render();
    (field('album-set-filter')!.querySelector('.mat-mdc-select-trigger') as HTMLElement).click();
    fixture.detectChanges();
    await fixture.whenStable();
    ([...document.querySelectorAll('mat-option')] as HTMLElement[])[1].click();
    expect(store.updateFilter).toHaveBeenLastCalledWith('album_set', 'club/fair/opening');
    fixture.detectChanges();
    await fixture.whenStable();
    (field('album-photographer-filter')!.querySelector('.mat-mdc-select-trigger') as HTMLElement).click();
    fixture.detectChanges();
    await fixture.whenStable();
    ([...document.querySelectorAll('mat-option')] as HTMLElement[])[2].click();
    expect(store.updateFilter).toHaveBeenLastCalledWith('photographer', 'photographer[lee]');
    expect(store.filters()).toEqual({ album_set: 'club/fair/opening', photographer: 'photographer[lee]' });
  });

  it('choosing an option does not refetch the options; a tag write does', async () => {
    await render();
    expect(mockApi.get).toHaveBeenCalledTimes(1);
    store.filters.set({ album_set: 'club/fair/stalls', photographer: 'photographer[kim]' });
    fixture.detectChanges();
    await fixture.whenStable();
    expect(mockApi.get).toHaveBeenCalledTimes(1);
    store.tagsRevision.set(1);
    fixture.detectChanges();
    await fixture.whenStable();
    expect(mockApi.get).toHaveBeenCalledTimes(2);
  });

  // The body is built on idle with the panel shut, and its late read of an album deleted meanwhile answered 404.
  it('asks nothing while the controls are shut, and asks once they open', async () => {
    store.filterDrawerOpen.set(false);
    await render();
    expect(mockApi.get).not.toHaveBeenCalled();
    expect(field('album-set-filter')).toBeNull();

    store.filterDrawerOpen.set(true);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(mockApi.get).toHaveBeenCalledExactlyOnceWith('/album_tags/facets', { album_id: '3' });
    expect(field('album-set-filter')).not.toBeNull();
  });

  it('keeps the field of an active filter when the view no longer carries its tag', async () => {
    mockApi.get.mockReturnValue(of({ tags: [] }));
    store.filters.set({ album_set: 'club/fair/stalls', photographer: '' });
    await render();
    expect(field('album-set-filter')!.querySelector('.mat-mdc-select-value')!.textContent).toContain('stalls');
    expect(await options('album-set-filter')).toEqual(['gallery.all', 'stalls']);
    expect(field('album-photographer-filter')).toBeNull();
  });

  it('does not ask again on reopening an unchanged view', async () => {
    await render();
    store.filterDrawerOpen.set(false);
    fixture.detectChanges();
    await fixture.whenStable();
    store.filterDrawerOpen.set(true);
    fixture.detectChanges();
    await fixture.whenStable();
    expect(mockApi.get).toHaveBeenCalledTimes(1);
    expect(field('album-set-filter')).not.toBeNull();
  });

  it('asks again on the next opening after a failed read, not before', async () => {
    mockApi.get.mockReturnValueOnce(throwError(() => new Error('failed')));
    await render();
    expect(mockApi.get).toHaveBeenCalledTimes(1);
    expect(field('album-set-filter')).toBeNull();
    store.filterDrawerOpen.set(false);
    fixture.detectChanges();
    await fixture.whenStable();
    expect(mockApi.get).toHaveBeenCalledTimes(1);

    store.filterDrawerOpen.set(true);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(mockApi.get).toHaveBeenCalledTimes(2);
    expect(field('album-set-filter')).not.toBeNull();
  });

  it('drops the options of a view changed while shut and asks for the new one only on opening', async () => {
    await render();
    store.filterDrawerOpen.set(false);
    store.currentAlbum.set({ id: 4 });
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(mockApi.get).toHaveBeenCalledTimes(1);
    expect(field('album-set-filter')).toBeNull();

    store.filterDrawerOpen.set(true);
    fixture.detectChanges();
    await fixture.whenStable();
    expect(mockApi.get).toHaveBeenCalledTimes(2);
    expect(mockApi.get).toHaveBeenLastCalledWith('/album_tags/facets', { album_id: '4' });
  });

  it('renders nothing outside an album', async () => {
    store.currentAlbum.set(null);
    await render();
    expect(mockApi.get).not.toHaveBeenCalled();
    expect(field('album-set-filter')).toBeNull();
    expect(field('album-photographer-filter')).toBeNull();
  });
});
