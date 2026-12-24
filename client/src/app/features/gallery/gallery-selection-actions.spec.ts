import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, provideRouter } from '@angular/router';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { of } from 'rxjs';
import { signal } from '@angular/core';
import { AlbumService } from '../../core/services/album.service';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { PhotoActionsService } from '../../core/services/photo-actions.service';
import { SequenceOverrideService } from '../../core/services/sequence-override.service';
import { UndoService } from '../../core/services/undo.service';
import { UserActivityJournal } from '../../core/agent/user-activity-journal.service';
import { GalleryStore } from './gallery.store';
import { ExportEditorDialogComponent } from './export-editor-dialog.component';
import { GallerySelectionActions } from './gallery-selection-actions';

describe('GallerySelectionActions', () => {
  const selected = signal(new Set<string>());
  const wholeView = signal(false);
  const pathsInView = vi.fn<() => Promise<string[] | null>>();
  const countInView = vi.fn<() => Promise<number | null>>();
  const dialog = { open: vi.fn() };
  const snackBar = { open: vi.fn() };
  const refreshPaths = vi.fn(async () => undefined);
  const reloadTagOptions = vi.fn(async () => undefined);
  const record = vi.fn();
  const filters = signal<Record<string, string>>({});
  let albumId: string | null;
  let actions: GallerySelectionActions;

  beforeEach(() => {
    selected.set(new Set());
    wholeView.set(false);
    dialog.open.mockReset();
    snackBar.open.mockReset();
    refreshPaths.mockClear();
    reloadTagOptions.mockClear();
    record.mockClear();
    pathsInView.mockReset();
    countInView.mockReset();
    filters.set({});
    albumId = null;
    const store = {
      selectedPaths: selected,
      excludedPaths: signal(new Set<string>()),
      viewScopeSelected: wholeView,
      pathsInView, countInView,
      config: () => null,
      selectionCount: () => wholeView() ? 5 : selected().size,
      photos: () => [],
      filters,
      filterPayload: () => ({}),
      pinnedPaths: () => null,
      currentAlbum: () => null,
      albumTags: () => [{ value: 'club/fair', count: 1 }],
      reloadTagOptions,
      refreshPaths,
    };
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        { provide: GalleryStore, useValue: store },
        { provide: AuthService, useValue: { isEdition: () => true, identity: () => 'u', status: () => 's', token: 't' } },
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: { get: () => albumId } } } },
        { provide: ApiService, useValue: {} },
        { provide: AlbumService, useValue: {} },
        { provide: MatDialog, useValue: dialog },
        { provide: MatSnackBar, useValue: snackBar },
        { provide: I18nService, useValue: { t: (key: string, params?: Record<string, unknown>) => `${key}|${JSON.stringify(params ?? {})}` } },
        { provide: UserActivityJournal, useValue: { record } },
        { provide: PhotoActionsService, useValue: {} },
        { provide: UndoService, useValue: {} },
        { provide: SequenceOverrideService, useValue: {} },
      ],
    });
    actions = TestBed.runInInjectionContext(() => new GallerySelectionActions({ isActive: () => true, clearSelection: vi.fn(), albumAdded: vi.fn() }));
  });

  describe('openExportDialog on an album route', () => {
    it('exports the whole album when nothing is selected', () => {
      albumId = '7';
      actions.openExportDialog();
      expect(dialog.open).toHaveBeenCalledWith(ExportEditorDialogComponent, { width: '420px', data: { albumId: 7 } });
    });

    it('exports the selection, not the album, when photos are selected', () => {
      albumId = '7';
      selected.set(new Set(['/a.jpg']));
      actions.openExportDialog();
      expect(dialog.open).toHaveBeenCalledWith(ExportEditorDialogComponent, { width: '420px', data: { paths: ['/a.jpg'] } });
    });
  });

  describe('pickAlbumAndAdd', () => {
    const closeWith = (picked: unknown) => dialog.open.mockReturnValue({ afterClosed: () => of(picked) });

    it.each([[undefined], [['/b.jpg']]])('adds the selection, or the given photo, to the picked album (%s)', async paths => {
      selected.set(new Set(['/a.jpg']));
      const add = vi.spyOn(actions, 'addToAlbum').mockResolvedValue(undefined);
      closeWith(7);
      await actions.pickAlbumAndAdd(paths);
      expect(add).toHaveBeenCalledExactlyOnceWith(7, paths);
    });

    it('goes on to the new album dialog', async () => {
      const create = vi.spyOn(actions, 'createAlbumAndAdd').mockResolvedValue(undefined);
      closeWith('create');
      await actions.pickAlbumAndAdd(['/b.jpg']);
      expect(create).toHaveBeenCalledExactlyOnceWith(['/b.jpg']);
    });

    it('adds nothing when it is dismissed, or when the selection changed meanwhile', async () => {
      const add = vi.spyOn(actions, 'addToAlbum').mockResolvedValue(undefined);
      closeWith(undefined);
      await actions.pickAlbumAndAdd(['/b.jpg']);
      dialog.open.mockReturnValue({ afterClosed: () => { selected.set(new Set(['/c.jpg'])); return of(7); } });
      await actions.pickAlbumAndAdd();
      expect(add).not.toHaveBeenCalled();
    });
  });

  it.each([
    ['the album picker', () => actions.pickAlbumAndAdd(['/b.jpg'])],
    ['the tag editor', () => actions.openManualTagsDialog(['/b.jpg'])],
    ['the capture date', () => { selected.set(new Set(['/b.jpg'])); return actions.openCaptureDateDialog(); }],
    ['the location', () => { selected.set(new Set(['/b.jpg'])); return actions.openBatchGpsDialog(); }],
    ['the cull', () => actions.openCullDialog(['/b.jpg'])],
    ['the deletion', () => actions.deleteSelected(['/b.jpg', '/c.jpg'])],
  ])('keeps the letters typed before %s is there from the page', async (_name, open) => {
    dialog.open.mockReturnValue({ afterClosed: () => of(undefined), componentInstance: { decisionsChanged: () => false } });
    const page = vi.fn();
    const press = () => document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', bubbles: true, cancelable: true }));
    document.addEventListener('keydown', page);
    try {
      const opened = open();
      press();
      expect(page).not.toHaveBeenCalled();
      await opened;
      expect(dialog.open).toHaveBeenCalledOnce();
      press();
      expect(page).toHaveBeenCalledOnce();
    } finally { document.removeEventListener('keydown', page); }
  });

  describe('on the whole view', () => {
    let answer: (value: never) => void;
    const late = () => new Promise<never>(resolve => { answer = resolve; });
    const page = vi.fn();
    const press = () => document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'l', bubbles: true, cancelable: true }));

    beforeEach(() => {
      wholeView.set(true);
      page.mockReset();
      dialog.open.mockReturnValue({ afterClosed: () => of(undefined) });
      document.addEventListener('keydown', page);
    });
    afterEach(() => document.removeEventListener('keydown', page));

    it('opens the tag editor once while the paths are on their way, and keeps the keys typed meanwhile', async () => {
      pathsInView.mockImplementation(late);
      const first = actions.openManualTagsDialog();
      const second = actions.openManualTagsDialog();
      const album = actions.pickAlbumAndAdd();
      press();
      answer(['/a.jpg', '/b.jpg'] as never);
      await Promise.all([first, second, album]);
      expect(page).not.toHaveBeenCalled();
      expect(pathsInView).toHaveBeenCalledOnce();
      expect(dialog.open).toHaveBeenCalledOnce();
    });

    it('asks once before a batch action while the count is on its way', async () => {
      countInView.mockImplementation(late);
      const asked = [actions.copyPaths(), actions.copyPaths()];
      press();
      answer(5 as never);
      await Promise.all(asked);
      expect(page).not.toHaveBeenCalled();
      expect(countInView).toHaveBeenCalledOnce();
      expect(dialog.open).toHaveBeenCalledOnce();
    });

    it.each([['the paths', pathsInView, () => actions.openManualTagsDialog()], ['the count', countInView, () => actions.copyPaths()]])(
      'gives the keys and the mouse back when %s do not come, and opens nothing for a late answer', async (_name, request, open) => {
        request.mockImplementation(late);
        const waiting = open();
        document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
        expect(page).not.toHaveBeenCalled();
        await waiting;
        press();
        expect(page).toHaveBeenCalledOnce();
        actions.openExportDialog();
        expect(dialog.open).toHaveBeenCalledExactlyOnceWith(ExportEditorDialogComponent, expect.anything());
        answer((request === countInView ? 5 : ['/a.jpg']) as never);
        await new Promise(resolve => { setTimeout(resolve); });
        expect(dialog.open).toHaveBeenCalledOnce();
        expect(snackBar.open).not.toHaveBeenCalled();
      });

    it('takes another action once the first one has failed', async () => {
      pathsInView.mockResolvedValue(null);
      await actions.openManualTagsDialog();
      expect(dialog.open).not.toHaveBeenCalled();
      press();
      expect(page).toHaveBeenCalledOnce();
      await actions.pickAlbumAndAdd();
      expect(dialog.open).toHaveBeenCalledOnce();
    });
  });

  describe('openManualTagsDialog', () => {
    const run = async (confirmedCount: number, uncertain = false, albumTagChanged = false, action = 'add') => {
      selected.set(new Set(['/a.jpg']));
      dialog.open.mockReturnValue({ afterClosed: () => of({ confirmedCount, tag: 't', action, incomplete: false, uncertain, albumTagChanged }) });
      await actions.openManualTagsDialog();
    };

    it('toasts the singular count after an apply, without an Undo action', async () => {
      await run(1);
      expect(snackBar.open).toHaveBeenCalledTimes(1);
      expect(snackBar.open.mock.calls[0][0]).toContain('manual_tags.batch.applied|');
      expect(snackBar.open.mock.calls[0][0]).not.toContain('applied_plural');
      expect(snackBar.open.mock.calls[0][1]).toBe('');
    });

    it('picks the plural key when more than one photo changed', async () => {
      await run(3);
      expect(snackBar.open.mock.calls[0][0]).toContain('manual_tags.batch.applied_plural');
    });

    it('refreshes the whole view and the tag lists when only the album mark changed', async () => {
      await run(0, false, true, 'mark');
      expect(dialog.open.mock.calls.at(-1)![1].data.albumTags).toEqual(['club/fair']);
      expect(refreshPaths).toHaveBeenCalledExactlyOnceWith(null);
      expect(reloadTagOptions).toHaveBeenCalledOnce();
      expect(snackBar.open).toHaveBeenCalledExactlyOnceWith('album_tags.mark_updated|{}', '', { duration: 3000 });
    });

    it('records a tag write in the journal, but not a mark that wrote no photo', async () => {
      await run(0, false, true, 'mark');
      expect(record).not.toHaveBeenCalled();
      await run(1);
      expect(record).toHaveBeenCalledExactlyOnceWith('tags', ['/a.jpg'], expect.objectContaining({ action: 'add', count: 1 }));
    });

    it.each(['album_set', 'photographer'])('refreshes the whole view when %s filters it, only the photos otherwise', async key => {
      await run(1);
      expect(refreshPaths).toHaveBeenLastCalledWith(['/a.jpg']);
      filters.set({ [key]: 'club/fair/opening' });
      await run(1);
      expect(refreshPaths).toHaveBeenLastCalledWith(null);
    });

    it('opens on the given photo, and leaves the selection out of it', async () => {
      selected.set(new Set(['/a.jpg']));
      dialog.open.mockReturnValue({ afterClosed: () => of(undefined) });
      await actions.openManualTagsDialog(['/b.jpg']);
      expect(dialog.open.mock.calls.at(-1)![1].data).toMatchObject({ paths: ['/b.jpg'], count: 1, fromWholeView: false });
    });

    it('stays silent when nothing was confirmed', async () => {
      await run(0);
      expect(snackBar.open).not.toHaveBeenCalled();
    });

    it('claims no applied count when the write is uncertain and confirmed nothing', async () => {
      await run(0, true);
      expect(snackBar.open).not.toHaveBeenCalled();
    });
  });
});
