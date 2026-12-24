import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, provideRouter } from '@angular/router';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { of } from 'rxjs';
import { signal } from '@angular/core';
import { AlbumService } from '../../core/services/album.service';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { DownloadProgressService } from '../../core/services/download-progress.service';
import { I18nService } from '../../core/services/i18n.service';
import { PhotoActionsService } from '../../core/services/photo-actions.service';
import { SequenceOverrideService } from '../../core/services/sequence-override.service';
import { UndoService } from '../../core/services/undo.service';
import { UserActivityJournal } from '../../core/agent/user-activity-journal.service';
import { GalleryStore } from './gallery.store';
import { ExportEditorDialogComponent } from './export-editor-dialog.component';
import { GallerySelectionActions } from './gallery-selection-actions';
import { closesWith, dialogOnPage, expectKeysKept, fadingDialog, pageKeys } from '../../../testing/page-keys';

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
        { provide: ApiService, useValue: { downloadUrl: (path: string) => path } },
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
    it.each([[undefined], [['/b.jpg']]])('adds the selection, or the given photo, to the picked album (%s)', async paths => {
      selected.set(new Set(['/a.jpg']));
      const add = vi.spyOn(actions, 'addToAlbum').mockResolvedValue(undefined);
      dialog.open.mockReturnValue(closesWith(7));
      await actions.pickAlbumAndAdd(paths);
      expect(add).toHaveBeenCalledExactlyOnceWith(7, paths);
    });

    it('goes on to the new album dialog', async () => {
      const create = vi.spyOn(actions, 'createAlbumAndAdd').mockResolvedValue(undefined);
      dialog.open.mockReturnValue(closesWith('create'));
      await actions.pickAlbumAndAdd(['/b.jpg']);
      expect(create).toHaveBeenCalledExactlyOnceWith(['/b.jpg']);
    });

    it.each(['create', undefined])('keeps the letters typed while it closes from the page only for a new album (%s)', async picked => {
      const { page, press } = pageKeys();
      vi.spyOn(actions, 'createAlbumAndAdd').mockResolvedValue(undefined);
      const { ref, closing, faded } = fadingDialog();
      dialog.open.mockReturnValue(ref);
      const picker = dialogOnPage();
      try {
        const added = actions.pickAlbumAndAdd(['/b.jpg']);
        await vi.waitFor(() => expect(dialog.open).toHaveBeenCalled());
        await new Promise<void>(resolve => { setTimeout(resolve); });
        picker.querySelector('input')!.focus();
        closing.next(picked);
        press('k');
        expect(page).toHaveBeenCalledTimes(picked ? 0 : 1);
        faded.next(picked);
        await added;
        press('k');
        expect(page).toHaveBeenCalledTimes(picked ? 1 : 2);
      } finally {
        faded.next(undefined);
      }
    });

    it('writes the letters typed while it closes in the name of the new album', async () => {
      const { page, press } = pageKeys();
      const { ref, closing, faded } = fadingDialog();
      const { ref: next, faded: created } = fadingDialog();
      dialog.open.mockReturnValueOnce(ref).mockReturnValueOnce(next);
      const container = dialogOnPage();
      const added = actions.pickAlbumAndAdd(['/b.jpg']);
      await vi.waitFor(() => expect(dialog.open).toHaveBeenCalledOnce());
      await new Promise<void>(resolve => { setTimeout(resolve); });
      container.querySelector('button')!.focus();
      closing.next('create');
      container.querySelector('button')!.blur();
      press('x');
      faded.next('create');
      faded.complete();
      await vi.waitFor(() => expect(dialog.open).toHaveBeenCalledTimes(2));
      press('k');
      expect(page).not.toHaveBeenCalled();
      const name = container.querySelector('input')!;
      name.focus();
      expect(name.value).toBe('xk');
      created.next(undefined);
      created.complete();
      await added;
    });

    it('adds nothing when it is dismissed, or when the selection changed meanwhile', async () => {
      const add = vi.spyOn(actions, 'addToAlbum').mockResolvedValue(undefined);
      const create = vi.spyOn(actions, 'createAlbumAndAdd').mockResolvedValue(undefined);
      // Escape closes with undefined, the Cancel button with ''.
      for (const closed of [undefined, '']) {
        dialog.open.mockReturnValue(closesWith(closed));
        await actions.pickAlbumAndAdd(['/b.jpg']);
      }
      dialog.open.mockReturnValue({ beforeClosed: () => of(7), afterClosed: () => { selected.set(new Set(['/c.jpg'])); return of(7); } });
      await actions.pickAlbumAndAdd();
      expect(add).not.toHaveBeenCalled();
      expect(create).not.toHaveBeenCalled();
    });
  });

  it.each([
    ['the album picker', () => actions.pickAlbumAndAdd(['/b.jpg'])],
    ['the tag editor', () => actions.openManualTagsDialog(['/b.jpg'])],
    ['the capture date', () => { selected.set(new Set(['/b.jpg'])); return actions.openCaptureDateDialog(); }],
    ['the location', () => { selected.set(new Set(['/b.jpg'])); return actions.openBatchGpsDialog(); }],
    ['the cull', () => actions.openCullDialog(['/b.jpg'])],
    ['the deletion', () => actions.deleteSelected(['/b.jpg', '/c.jpg'])],
    ['the rating preview', () => { selected.set(new Set(['/b.jpg'])); return actions.batchRate(3); }],
  ])('keeps the letters typed before %s is there from the page', async (_name, open) => {
    dialog.open.mockReturnValue({ ...closesWith(), componentInstance: { decisionsChanged: () => false } });
    await expectKeysKept(open, dialog.open);
  });

  it.each([
    ['the question of a large download', () => actions.downloadSelected('original', undefined, Array.from({ length: 500 }, (_, i) => `/${i}.jpg`))],
    ['the export', () => actions.openExportDialog(['/b.jpg'])],
  ])('keeps the letters typed before %s has the focus from the page', async (_name, open) => {
    const { page, press } = pageKeys();
    const { ref, faded } = fadingDialog();
    dialog.open.mockReturnValue(ref);
    const opened = open();
    await new Promise<void>(resolve => { setTimeout(resolve); });
    expect(dialog.open).toHaveBeenCalledOnce();
    press('k');
    expect(page).not.toHaveBeenCalled();
    faded.next(false);
    faded.complete();
    await opened;
    press('k');
    expect(page).toHaveBeenCalledOnce();
  });

  describe('on the whole view', () => {
    let answer: (value: never) => void;
    const late = () => new Promise<never>(resolve => { answer = resolve; });
    let page: ReturnType<typeof pageKeys>['page'];
    let press: ReturnType<typeof pageKeys>['press'];

    beforeEach(() => {
      wholeView.set(true);
      dialog.open.mockReturnValue(closesWith());
      ({ page, press } = pageKeys());
    });

    it('keeps the keys typed while the paths of a large download are on their way for its question', async () => {
      pathsInView.mockImplementation(late);
      const asked = actions.downloadSelected();
      press('l');
      answer(Array.from({ length: 51 }, (_, i) => `/${i}.jpg`) as never);
      await asked;
      expect(page).not.toHaveBeenCalled();
      expect(dialog.open).toHaveBeenCalledOnce();
    });

    const click = () => document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }));

    it.each([
      ['a few photos', 'a click', click, 1], ['a few photos', 'Escape', () => press('Escape'), 1],
      ['many photos', 'a click', click, 51], ['many photos', 'Escape', () => press('Escape'), 51],
    ])('asks nothing about %s once %s ended the wait, and then starts only the small download', async (_size, _how, giveUp, count) => {
      const run = vi.spyOn(TestBed.inject(DownloadProgressService), 'run').mockResolvedValue(undefined);
      pathsInView.mockImplementation(late);
      const asked = actions.downloadSelected();
      giveUp();
      answer(Array.from({ length: count }, (_, i) => `/a/${i}.jpg`) as never);
      await asked;
      expect(dialog.open).not.toHaveBeenCalled();
      expect(run.mock.calls).toEqual(count === 1 ? [[[{ url: '/a/0.jpg', filename: '0.jpg' }]]] : []);
    });

    it('opens the tag editor once while the paths are on their way, and keeps the keys typed meanwhile', async () => {
      pathsInView.mockImplementation(late);
      const first = actions.openManualTagsDialog();
      const second = actions.openManualTagsDialog();
      const album = actions.pickAlbumAndAdd();
      press('l');
      answer(['/a.jpg', '/b.jpg'] as never);
      await Promise.all([first, second, album]);
      expect(page).not.toHaveBeenCalled();
      expect(pathsInView).toHaveBeenCalledOnce();
      expect(dialog.open).toHaveBeenCalledOnce();
    });

    it('asks once before a batch action while the count is on its way', async () => {
      countInView.mockImplementation(late);
      const asked = [actions.copyPaths(), actions.copyPaths()];
      press('l');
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
        press('Escape');
        expect(page).not.toHaveBeenCalled();
        await waiting;
        press('l');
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
      press('l');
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
