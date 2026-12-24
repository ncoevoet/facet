import { ErrorHandler } from '@angular/core';
import { provideRouter, Router } from '@angular/router';
import { TestBed } from '@angular/core/testing';
import { of, Subject, throwError } from 'rxjs';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { I18nService } from './i18n.service';
import { ApiService } from './api.service';
import { GalleryStore } from '../../features/gallery/gallery.store';
import { PhotoActionsService } from './photo-actions.service';
import { AuthService } from './auth.service';
import type { Mock } from 'vitest';
import { closesWith, dialogOnPage, expectKeysKept, fadingDialog, pageKeys } from '../../../testing/page-keys';

const mockPhoto: any = { path: '/photos/test.jpg' };

describe('PhotoActionsService', () => {
  let service: PhotoActionsService;
  let mockDialog: { open: Mock; openDialogs: unknown[] };
  let mockSnackBar: { open: Mock };
  let mockI18n: { t: Mock };
  let mockStore: { removePhotos?: Mock; config: Mock; persons: Mock; assignFace: Mock; createPerson: Mock; refreshPaths: Mock };

  // Every entry point here reaches its dialog through a dynamic `import()`, so the
  // first test to touch one pays for loading that lazy chunk inside its own
  // `waitFor` budget -- which is what makes these time out when the worker is busy.
  // Resolving them once up front leaves each test waiting only on its own promise.
  beforeAll(async () => {
    await Promise.all([
      import('../../features/gallery/photo-critique-dialog.component'),
      import('../../features/gallery/face-selector-dialog.component'),
      import('../../features/gallery/person-selector-dialog.component'),
    ]);
  });

  beforeEach(() => {
    mockDialog = {
      openDialogs: [],
      open: vi.fn(() => closesWith(null)),
    };
    mockSnackBar = { open: vi.fn() };
    mockI18n = { t: vi.fn((key: string) => key) };
    mockStore = {
      refreshPaths: vi.fn().mockResolvedValue(undefined),
      config: vi.fn(() => ({ features: { show_vlm_critique: false } })),
      persons: vi.fn(() => [
        { id: 1, name: 'Alice', face_count: 5 },
        { id: 2, name: null, face_count: 1 },
      ]),
      assignFace: vi.fn().mockResolvedValue(true),
      createPerson: vi.fn().mockResolvedValue({ id: 99, name: 'New Person', face_count: 1 }),
    };

    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        { provide: AuthService, useValue: { identity: () => '1|test', isEdition: () => true, status: () => 'status', token: 't' } },
        PhotoActionsService,
        { provide: MatDialog, useValue: mockDialog },
        { provide: MatSnackBar, useValue: mockSnackBar },
        { provide: I18nService, useValue: mockI18n },
        { provide: GalleryStore, useValue: mockStore },
      ],
    });
    service = TestBed.inject(PhotoActionsService);
  });

  it.each([
    [{ embedded: '/photos/test.jpg', unchanged: false }, 'notifications.metadata_embedded'],
    [{ embedded: null, unchanged: false }, 'notifications.metadata_sidecar_only'],
    [{ embedded: null, unchanged: true }, 'notifications.metadata_unchanged'],
  ])('says which file the metadata went to: %o', (result, message) => {
    vi.spyOn(TestBed.inject(ApiService), 'post').mockReturnValue(of({ ok: true, sidecar: '/photos/test.jpg.xmp', ...result }) as never);
    service.embedMetadata(mockPhoto);
    expect(mockSnackBar.open).toHaveBeenCalledWith(message, '', { duration: 2000 });
  });

  it.each([
    ['the question before a removal', () => service.removeFromCatalog(['/a.jpg'])],
    ['the refresh', () => service.refreshPhotos(['/a.jpg'])],
    ['the critique', () => service.openCritique(mockPhoto)],
    ['the choice of a face', () => service.openAddPerson(mockPhoto)],
  ])('keeps the letters typed before %s is there from the page', async (_name, open) => {
    mockDialog.open.mockReturnValue({ ...closesWith(undefined), componentInstance: { completed: () => [] } });
    await expectKeysKept(open, mockDialog.open);
  });

  describe('removeFromCatalog count wording', () => {
    const run = async (paths: string[]) => {
      mockStore.removePhotos = vi.fn();
      mockDialog.open.mockReturnValue({ afterClosed: () => of(true) });
      vi.spyOn(TestBed.inject(ApiService), 'post').mockReturnValue(of({ removed_catalog: paths }) as never);
      await service.removeFromCatalog(paths);
      return { confirm: mockI18n.t.mock.calls.find(call => String(call[0]).includes('remove_catalog.confirm'))?.[0],
        result: mockI18n.t.mock.calls.find(call => String(call[0]).includes('remove_catalog.result'))?.[0] };
    };

    it('uses the singular keys for one photo', async () => {
      expect(await run(['/a.jpg'])).toEqual({ confirm: 'photo_detail.remove_catalog.confirm', result: 'photo_detail.remove_catalog.result' });
    });

    it('uses the plural keys for several photos', async () => {
      expect(await run(['/a.jpg', '/b.jpg'])).toEqual({ confirm: 'photo_detail.remove_catalog.confirm_plural', result: 'photo_detail.remove_catalog.result_plural' });
    });

    it('uses the plural result key when nothing was removed', async () => {
      mockStore.removePhotos = vi.fn();
      mockDialog.open.mockReturnValue({ afterClosed: () => of(true) });
      vi.spyOn(TestBed.inject(ApiService), 'post').mockReturnValue(of({ removed_catalog: [] }) as never);
      await service.removeFromCatalog(['/a.jpg']);
      expect(mockI18n.t.mock.calls.some(call => call[0] === 'photo_detail.remove_catalog.result_plural')).toBe(true);
    });
  });

  describe('embedMetadata', () => {
    const fail = (error: unknown) => {
      vi.spyOn(TestBed.inject(ApiService), 'post').mockReturnValue(throwError(() => ({ status: 412, error })) as never);
      service.embedMetadata(mockPhoto);
    };

    it('names a capture date the server refused to replace, and its photo', () => {
      fail({ detail: 'English server message', code: 'unrestorable_date', value: 'circa 1950', source_name: 'scan.jpg' });
      expect(mockI18n.t).toHaveBeenCalledWith('export.jobs.errors.unrestorable_date', { value: 'circa 1950', name: 'scan.jpg' });
      expect(mockSnackBar.open).toHaveBeenCalledExactlyOnceWith('export.jobs.errors.unrestorable_date', '', { duration: 8000 });
    });

    it('says nothing about a photo of an account that signed out meanwhile', () => {
      vi.spyOn(TestBed.inject(AuthService), 'identity').mockReturnValueOnce('1|test').mockReturnValue('1|other');
      fail({ detail: 'English server message', code: 'unrestorable_date', value: 'circa 1950', source_name: 'scan.jpg' });
      expect(mockSnackBar.open).not.toHaveBeenCalled();
    });

    it('keeps the general message for any other failure', () => {
      fail({ detail: 'Existing metadata needs repair before exporting' });
      expect(mockSnackBar.open).toHaveBeenCalledExactlyOnceWith('notifications.metadata_embed_failed', '', { duration: 3000 });
    });
  });

  describe('refreshPhotos', () => {
    it('reports a failed import once and lets the next click open the dialog', async () => {
      const failure = new TypeError('lazy chunk missing');
      const report = vi.spyOn(TestBed.inject(ErrorHandler), 'handleError').mockImplementation(() => {});
      const loaded = await import('../../features/photo-detail/photo-refresh-dialog.component');
      vi.spyOn(service as unknown as { loadRefreshDialog(): Promise<typeof loaded> }, 'loadRefreshDialog')
        .mockRejectedValueOnce(failure).mockResolvedValueOnce(loaded);
      expect(await service.refreshPhotos(['/a.jpg'])).toEqual([]);
      expect(mockDialog.open).not.toHaveBeenCalled();
      expect(mockSnackBar.open).toHaveBeenCalledExactlyOnceWith('errors.action_load_failed', '', expect.anything());
      expect(report).toHaveBeenCalledExactlyOnceWith(failure);
      mockDialog.open.mockReturnValue({ afterClosed: () => of(['/a.jpg']), componentInstance: {} });
      expect(await service.refreshPhotos(['/a.jpg'])).toEqual(['/a.jpg']);
      expect(mockDialog.open).toHaveBeenCalledExactlyOnceWith(loaded.PhotoRefreshDialogComponent, expect.anything());
      expect(mockStore.refreshPaths).toHaveBeenCalledExactlyOnceWith(['/a.jpg']);
    });

    it('does not describe a dialog error as a loading failure', async () => {
      mockDialog.open.mockImplementationOnce(() => { throw new Error('dialog failed'); });
      await expect(service.refreshPhotos(['/a.jpg'])).rejects.toThrow('dialog failed');
      expect(mockSnackBar.open).not.toHaveBeenCalled();
    });

    it('suppresses a lazy launch after real router navigation', async () => {
      const loaded = await import('../../features/photo-detail/photo-refresh-dialog.component');
      let finish!: (module: typeof loaded) => void;
      vi.spyOn(service as unknown as { loadRefreshDialog(): Promise<typeof loaded> }, 'loadRefreshDialog')
        .mockImplementation(() => new Promise(resolve => { finish = resolve; }));
      const pending = service.refreshPhotos(['/a.jpg']);
      await TestBed.inject(Router).navigateByUrl('/?other=1');
      finish(loaded);
      expect(await pending).toEqual([]);
      expect(mockDialog.open).not.toHaveBeenCalled();
    });

    it('refreshes only returned paths and refuses duplicate launches', async () => {
      const done = new Subject<string[]>();
      mockDialog.open.mockReturnValue({ afterClosed: () => done, componentInstance: { completed: () => [] } });
      const pending = service.refreshPhotos(['/a.jpg', '/b.jpg']);
      await vi.waitFor(() => expect(mockDialog.open).toHaveBeenCalledTimes(1));
      expect(await service.refreshPhotos(['/c.jpg'])).toEqual([]);
      done.next(['/a.jpg']); done.complete();
      expect(await pending).toEqual(['/a.jpg']);
      expect(mockStore.refreshPaths).toHaveBeenCalledExactlyOnceWith(['/a.jpg']);
    });
  });

  describe('openCritique', () => {
    it('should open PhotoCritiqueDialogComponent with photo path and vlmAvailable', async () => {
      service.openCritique(mockPhoto);
      // The dialog component is lazy-loaded via dynamic import; wait for it to resolve.
      await vi.waitFor(() => expect(mockDialog.open).toHaveBeenCalled(), { timeout: 5000 });

      expect(mockDialog.open).toHaveBeenCalledWith(
        expect.any(Function),
        expect.objectContaining({
          data: { photoPath: '/photos/test.jpg', vlmAvailable: false },
          width: '95vw',
          maxWidth: '600px',
        }),
      );
    });

    it('should pass vlmAvailable=true when show_vlm_critique is true', async () => {
      mockStore.config.mockReturnValue({ features: { show_vlm_critique: true } });
      service.openCritique(mockPhoto);
      await vi.waitFor(() => expect(mockDialog.open).toHaveBeenCalled(), { timeout: 5000 });

      const call = mockDialog.open.mock.calls[0][1];
      expect(call.data.vlmAvailable).toBe(true);
    });
  });

  describe('openAddPerson', () => {
    it('reports a missing second chunk without creating or assigning anyone', async () => {
      const failure = new TypeError('person selector unavailable');
      const report = vi.spyOn(TestBed.inject(ErrorHandler), 'handleError').mockImplementation(() => {});
      vi.spyOn(service as unknown as { loadPersonSelector(): Promise<unknown> }, 'loadPersonSelector')
        .mockRejectedValueOnce(failure);
      mockDialog.open.mockReturnValueOnce(closesWith({ id: 10 }));
      service.openAddPerson(mockPhoto);
      await vi.waitFor(() => expect(report).toHaveBeenCalledExactlyOnceWith(failure));
      expect(mockSnackBar.open).toHaveBeenCalledExactlyOnceWith('errors.action_load_failed', '', expect.anything());
      expect(mockDialog.open).toHaveBeenCalledTimes(1);
      expect(mockStore.createPerson).not.toHaveBeenCalled();
      expect(mockStore.assignFace).not.toHaveBeenCalled();
    });

    it('does not submit a selection captured before switching accounts', async () => {
      const selected = new Subject<unknown>();
      mockDialog.open
        .mockReturnValueOnce(closesWith({ id: 10 }))
        .mockReturnValueOnce({ afterClosed: () => selected });
      service.openAddPerson(mockPhoto);
      await vi.waitFor(() => expect(mockDialog.open).toHaveBeenCalledTimes(2));
      vi.spyOn(TestBed.inject(AuthService), 'identity').mockReturnValue('1|other');
      selected.next({ kind: 'select', person: { id: 1, name: 'Alice' } });
      selected.complete();
      expect(mockStore.assignFace).not.toHaveBeenCalled();
      expect(mockStore.createPerson).not.toHaveBeenCalled();
    });

    it('writes what is typed after the choice of a face in the field of the person, not on the page', async () => {
      const { page } = pageKeys();
      const press = (key: string) => (document.activeElement ?? document.body)
        .dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
      const { ref: faces, closing: chosen, faded } = fadingDialog();
      const named = new Subject<unknown>();
      let load!: (module: unknown) => void;
      vi.spyOn(service as unknown as { loadPersonSelector(): Promise<unknown> }, 'loadPersonSelector')
        .mockReturnValueOnce(new Promise(resolve => { load = resolve; }));
      mockDialog.open
        .mockReturnValueOnce(faces)
        .mockReturnValueOnce({ afterClosed: () => named, getState: () => 0 });
      const container = dialogOnPage();

      const assigned = service.openAddPerson(mockPhoto);
      await vi.waitFor(() => expect(mockDialog.open).toHaveBeenCalledOnce());
      await new Promise<void>(resolve => { setTimeout(resolve); });
      container.querySelector('button')!.focus();
      chosen.next({ id: 10 });
      container.querySelector('button')!.blur();
      press('k');
      faded.next({ id: 10 });
      faded.complete();
      await new Promise<void>(resolve => { setTimeout(resolve); });
      press('i');
      load({ PersonSelectorDialogComponent: class {} });
      await vi.waitFor(() => expect(mockDialog.open).toHaveBeenCalledTimes(2));
      press('m');
      expect(page).not.toHaveBeenCalled();
      const name = container.querySelector('input')!;
      name.focus();
      expect(name.value).toBe('kim');
      named.next({ kind: 'create', name: 'Kim' });
      named.complete();
      await assigned;
      expect(mockStore.createPerson).toHaveBeenCalledExactlyOnceWith('Kim', [10], '/photos/test.jpg');
    });

    it('gives the keys back to the page when the account changes while the faces fade out', async () => {
      const { page, press } = pageKeys();
      const { ref, closing: chosen, faded } = fadingDialog();
      mockDialog.open.mockReturnValueOnce(ref);
      const assigned = service.openAddPerson(mockPhoto);
      await vi.waitFor(() => expect(mockDialog.open).toHaveBeenCalledOnce());
      await new Promise<void>(resolve => { setTimeout(resolve); });
      const faces = dialogOnPage();
      faces.querySelector('button')!.focus();
      chosen.next({ id: 10 });
      faces.querySelector('button')!.blur();
      press('k');
      expect(page).not.toHaveBeenCalled();
      vi.spyOn(TestBed.inject(AuthService), 'identity').mockReturnValue('1|other');
      faded.next({ id: 10 });
      faded.complete();
      await assigned;
      press('k');
      expect(page).toHaveBeenCalledOnce();
      expect(mockDialog.open).toHaveBeenCalledOnce();
    });

    it('should open FaceSelectorDialogComponent first', async () => {
      service.openAddPerson(mockPhoto);
      await vi.waitFor(() => expect(mockDialog.open).toHaveBeenCalled(), { timeout: 5000 });

      expect(mockDialog.open).toHaveBeenCalledWith(
        expect.any(Function),
        expect.objectContaining({ data: { photoPath: '/photos/test.jpg' } }),
      );
    });

    it('should call onAssigned callback after successful face assignment', async () => {
      const selectedFace = { id: 10 };
      const selectedResult = { kind: 'select', person: { id: 1, name: 'Alice' } };
      const onAssigned = vi.fn();

      // Dialog 1 (face selector) returns a face
      // Dialog 2 (person selector) returns a person-select result
      mockDialog.open
        .mockReturnValueOnce(closesWith(selectedFace))
        .mockReturnValueOnce(closesWith(selectedResult));

      service.openAddPerson(mockPhoto, onAssigned);
      await vi.waitFor(() => expect(mockStore.assignFace).toHaveBeenCalled(), { timeout: 5000 });

      expect(mockStore.assignFace).toHaveBeenCalledWith(10, 1, '/photos/test.jpg', 'Alice');
      expect(onAssigned).toHaveBeenCalled();
    });

    it('should NOT call onAssigned or show a success toast when assignFace fails', async () => {
      mockStore.assignFace.mockResolvedValue(false);
      const selectedFace = { id: 10 };
      const selectedResult = { kind: 'select', person: { id: 1, name: 'Alice' } };
      const onAssigned = vi.fn();

      mockDialog.open
        .mockReturnValueOnce(closesWith(selectedFace))
        .mockReturnValueOnce(closesWith(selectedResult));

      service.openAddPerson(mockPhoto, onAssigned);
      await vi.waitFor(() => expect(mockStore.assignFace).toHaveBeenCalled(), { timeout: 5000 });
      await vi.waitFor(() => expect(mockSnackBar.open).toHaveBeenCalled(), { timeout: 5000 });

      expect(onAssigned).not.toHaveBeenCalled();
      expect(mockSnackBar.open).toHaveBeenCalledWith('errors.action_failed', '', { duration: 3000 });
    });

    it('should create a new person when dialog returns kind="create"', async () => {
      const selectedFace = { id: 10 };
      const createResult = { kind: 'create', name: 'NewPerson' };
      const onAssigned = vi.fn();

      mockDialog.open
        .mockReturnValueOnce(closesWith(selectedFace))
        .mockReturnValueOnce(closesWith(createResult));

      service.openAddPerson(mockPhoto, onAssigned);
      await vi.waitFor(() => expect(mockStore.createPerson).toHaveBeenCalled(), { timeout: 5000 });

      expect(mockStore.createPerson).toHaveBeenCalledWith('NewPerson', [10], '/photos/test.jpg');
      expect(mockStore.assignFace).not.toHaveBeenCalled();
      expect(onAssigned).toHaveBeenCalled();
    });

    it('should not open person selector when face dialog is cancelled', async () => {
      mockDialog.open.mockReturnValue(closesWith(null));

      service.openAddPerson(mockPhoto);
      await vi.waitFor(() => expect(mockDialog.open).toHaveBeenCalled(), { timeout: 5000 });

      // Only the face selector should have been opened
      expect(mockDialog.open).toHaveBeenCalledTimes(1);
      expect(mockStore.assignFace).not.toHaveBeenCalled();
    });

    it('opens the shared server-backed selector without a gallery dropdown snapshot', async () => {
      const selectedFace = { id: 10 };
      mockDialog.open
        .mockReturnValueOnce(closesWith(selectedFace))
        .mockReturnValueOnce(closesWith(null));

      service.openAddPerson(mockPhoto);
      await vi.waitFor(() => expect(mockDialog.open).toHaveBeenCalledTimes(2), { timeout: 5000 });

      expect(mockDialog.open.mock.calls[1][1]).not.toHaveProperty('data');
    });
  });
});


describe('photo refresh dismissal with a real Material dialog', () => {
  it.each(['not started', 'partial'])(
    'returns completed paths after Escape when %s and the component is disposed', async mode => {
      const { provideHttpClient } = await import('@angular/common/http');
      const { provideHttpClientTesting, HttpTestingController } = await import('@angular/common/http/testing');
      const { MatDialogState } = await import('@angular/material/dialog');
      TestBed.configureTestingModule({ providers: [
        provideRouter([]), provideHttpClient(), provideHttpClientTesting(),
        { provide: AuthService, useValue: { identity: () => 'alice', isEdition: () => true } },
        { provide: I18nService, useValue: { t: (key: string) => key, translations: () => ({}) } },
        { provide: GalleryStore, useValue: { refreshPaths: vi.fn().mockResolvedValue(undefined) } },
      ] });
      const service = TestBed.inject(PhotoActionsService);
      const dialog = TestBed.inject(MatDialog);
      const http = TestBed.inject(HttpTestingController);
      const pending = service.refreshPhotos(['/a.jpg', '/b.jpg']);
      await vi.waitFor(() => expect(dialog.openDialogs).toHaveLength(1));
      const ref = dialog.openDialogs[0];
      await vi.waitFor(() => expect(ref.getState()).toBe(MatDialogState.OPEN));
      if (mode === 'partial') {
        const run = ref.componentInstance.run();
        http.expectOne('/api/photos/refresh').flush({ refreshed: ['/a.jpg'], failed: [{ path: '/b.jpg', reason: 'failed' }] });
        await run;
        // A refreshed photo may have gained or lost GPS, so the Map link is re-checked.
        http.expectOne('/api/photos/map/count').flush({ count: 0 });
      }
      document.querySelector('mat-dialog-container h2')!.dispatchEvent(new KeyboardEvent('keydown',
        { key: 'Escape', keyCode: 27, bubbles: true, cancelable: true }));
      expect(await pending).toEqual(mode === 'partial' ? ['/a.jpg'] : []);
      expect(ref.componentInstance).toBeNull();
      expect(TestBed.inject(GalleryStore).refreshPaths).toHaveBeenCalledTimes(mode === 'partial' ? 1 : 0);
      http.verify();
    },
  );
});
