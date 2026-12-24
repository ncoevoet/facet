import { signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { NEVER, of, Subject, throwError } from 'rxjs';
import { Router } from '@angular/router';
import { AuthService } from '../../core/services/auth.service';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ApiService } from '../../core/services/api.service';
import { ExportService, ExportPreviewRequest } from '../../core/services/export.service';
import { I18nService } from '../../core/services/i18n.service';
import { ExportEditorDialogComponent, ExportEditorDialogData } from './export-editor-dialog.component';

describe('ExportEditorDialogComponent', () => {
  let component: ExportEditorDialogComponent;
  let previewExport: ReturnType<typeof vi.fn>;
  let applyExport: ReturnType<typeof vi.fn>;
  let sidecarJob: ReturnType<typeof vi.fn>;
  let dialogClose: ReturnType<typeof vi.fn>;
  let apiPost: ReturnType<typeof vi.fn>;
  let snackBarOpen: ReturnType<typeof vi.fn>;

  function build(data: ExportEditorDialogData = { albumId: 7 }) {
    previewExport = vi.fn((request: ExportPreviewRequest) => of({
      request, preview_token: 'preview', receipt_id: 'job', expires_at: 9999999999,
      selected_paths: ['/a.jpg'], items: [], ready: 1, missing: 0,
      mode: request.mode ?? 'sidecars', target_dir: request.target_dir ?? null, writer: null,
    }));
    applyExport = vi.fn(() => of({ id: 'job', state: 'completed', started_at: 1, total: 5, processed: 5, written: 5, skipped: 0, errors: 0 }));
    sidecarJob = vi.fn();
    dialogClose = vi.fn();
    apiPost = vi.fn(() => of({}));
    snackBarOpen = vi.fn();
    TestBed.configureTestingModule({
      providers: [
        { provide: ExportService, useValue: { previewExport, applyExport, sidecarJob, recentSidecarJobs: () => of([]) } },
        { provide: AuthService, useValue: { status: signal(null), identity: () => 'alice', isEdition: () => true } },
        { provide: Router, useValue: { url: '/', events: NEVER } },
        { provide: ApiService, useValue: { post: apiPost } },
        { provide: MatSnackBar, useValue: { open: snackBarOpen } },
        // `translations` is only read once the real template renders: the
        // translate pipe subscribes to the bundle even when `t` is stubbed.
        { provide: I18nService, useValue: { t: (k: string) => k, translations: signal({}) } },
        { provide: MatDialogRef, useValue: { close: dialogClose, beforeClosed: () => new Subject() } },
        { provide: MAT_DIALOG_DATA, useValue: data },
      ],
    });
    component = TestBed.runInInjectionContext(() => new ExportEditorDialogComponent());
  }

  it('says how many files were already up to date', async () => {
    build();
    applyExport.mockReturnValue(of({ id: 'job', state: 'completed', started_at: 1, total: 5, processed: 5, written: 2, unchanged: 3, skipped: 0, errors: 0 }));
    const translate = vi.spyOn(TestBed.inject(I18nService), 't');
    await component.previewExport();
    await component.confirmPreview();
    expect(translate).toHaveBeenCalledWith('export.jobs.counts', { written: 2, unchanged: 3, skipped: 0, errors: 0 });
    expect(snackBarOpen).toHaveBeenCalledWith('export.jobs.counts', '', { duration: 2500 });
  });

  it('clears errorDetail and closes on success', async () => {
    build();
    component.mode.set('copy');
    component.targetDir.set('/dest');
    await component.previewExport();
    expect(dialogClose).not.toHaveBeenCalled();
    expect(applyExport).not.toHaveBeenCalled();
    await component.confirmPreview();
    expect(dialogClose).toHaveBeenCalled();
    expect(component.errorDetail()).toBeNull();
  });

  it('retries an uncertain confirmation with the same preview and receipt', async () => {
    build();
    component.mode.set('copy'); component.targetDir.set('/dest');
    await component.previewExport();
    const preview = component.preview();
    applyExport.mockReturnValueOnce(throwError(() => new Error('connection lost')));
    await component.confirmPreview();
    expect(component.uncertainReceipt()).toBe('job');
    expect(component.preview()).toBe(preview);
    await component.retryConfirmation();
    expect(applyExport).toHaveBeenCalledTimes(2);
    expect(applyExport).toHaveBeenNthCalledWith(1, preview);
    expect(applyExport).toHaveBeenNthCalledWith(2, preview);
    expect(component.uncertainReceipt()).toBeNull();
    expect(dialogClose).toHaveBeenCalled();
  });

  describe('lost-response alert', () => {
    const LOST = 'export.preview.uncertain';

    async function renderPreview() {
      build();
      const fixture = TestBed.createComponent(ExportEditorDialogComponent);
      const instance = fixture.componentInstance;
      instance.mode.set('copy'); instance.targetDir.set('/dest');
      await instance.previewExport();
      fixture.detectChanges();
      return { fixture, instance, el: fixture.nativeElement as HTMLElement };
    }

    it('is not rendered while the confirm request is in flight', async () => {
      const { fixture, instance, el } = await renderPreview();
      const pending = new Subject<never>();
      applyExport.mockReturnValueOnce(pending);
      const confirming = instance.confirmPreview();
      fixture.detectChanges();
      expect(applyExport).toHaveBeenCalledTimes(1);
      expect(instance.submitting()).toBe(true);
      expect(el.textContent).not.toContain(LOST);
      expect(el.querySelector('[role="alert"]')).toBeNull();
      pending.error(new Error('connection lost'));
      await confirming;
      fixture.detectChanges();
      expect(el.textContent).toContain(LOST);
      expect(el.querySelector('[role="alert"]')).not.toBeNull();
    });

    it('is rendered after a 5xx failure', async () => {
      const { fixture, el } = await renderPreview();
      applyExport.mockReturnValueOnce(throwError(() => new HttpErrorResponse({ status: 502 })));
      await fixture.componentInstance.confirmPreview();
      fixture.detectChanges();
      expect(fixture.componentInstance.uncertainReceipt()).toBe('job');
      expect(el.textContent).toContain(LOST);
    });
  });

  it('discards a definitely rejected confirmation and displays its reason', async () => {
    build(); component.mode.set('copy'); component.targetDir.set('/dest');
    await component.previewExport();
    applyExport.mockReturnValueOnce(throwError(() => new HttpErrorResponse({ status: 422, error: { detail: 'Invalid destination' } })));
    await component.confirmPreview();
    expect(component.preview()).toBeNull(); expect(component.uncertainReceipt()).toBeNull();
    expect(component.errorDetail()).toBe('Invalid destination'); expect(dialogClose).not.toHaveBeenCalled();
  });

  it('keeps the original receipt and preview after a failed status lookup', async () => {
    build(); component.mode.set('copy'); component.targetDir.set('/dest');
    await component.previewExport(); const preview = component.preview();
    applyExport.mockReturnValueOnce(throwError(() => new Error('lost response')));
    await component.confirmPreview();
    sidecarJob.mockReturnValueOnce(throwError(() => new HttpErrorResponse({ status: 404 })));
    await component.recoverConfirmation();
    expect(sidecarJob).toHaveBeenCalledWith('job');
    expect(component.uncertainReceipt()).toBe('job'); expect(component.preview()).toBe(preview);
    expect(component.errorDetail()).toBe('export.jobs.read_failed');
  });

  it('surfaces the server-supplied reason instead of swallowing it', async () => {
    build();
    component.mode.set('copy');
    component.targetDir.set('/dest');
    previewExport.mockReturnValueOnce(throwError(() => ({
      error: { detail: 'target_dir is not an allowed export location. Configure viewer.export.allowed_target_dirs' },
    })));
    await component.previewExport();
    expect(dialogClose).not.toHaveBeenCalled();
    expect(component.errorDetail()).toBe(
      'target_dir is not an allowed export location. Configure viewer.export.allowed_target_dirs',
    );
  });

  it('translates a refused capture date and names it with its photo', async () => {
    build();
    const translate = vi.spyOn(TestBed.inject(I18nService), 't');
    previewExport.mockReturnValueOnce(throwError(() => ({
      error: { detail: 'English server message', code: 'unrestorable_date', value: 'circa 1950', source_name: 'scan.jpg' },
    })));
    await component.previewExport();
    expect(component.errorDetail()).toBe('export.jobs.errors.unrestorable_date');
    expect(translate).toHaveBeenCalledWith('export.jobs.errors.unrestorable_date', { value: 'circa 1950', name: 'scan.jpg' });
  });

  it('translates a refusal for metadata that needs repair and names the photo', async () => {
    build();
    const translate = vi.spyOn(TestBed.inject(I18nService), 't');
    previewExport.mockReturnValueOnce(throwError(() => ({
      error: { detail: 'English server message', code: 'metadata_repair', source_name: 'scan.jpg' },
    })));
    await component.previewExport();
    expect(component.errorDetail()).toBe('export.jobs.errors.metadata_repair_photo');
    expect(translate).toHaveBeenCalledWith('export.jobs.errors.metadata_repair_photo', { name: 'scan.jpg' });
  });

  it('falls back to null errorDetail when the error has no detail', async () => {
    build();
    component.mode.set('copy');
    component.targetDir.set('/dest');
    previewExport.mockReturnValueOnce(throwError(() => new Error('boom')));
    await component.previewExport();
    expect(component.errorDetail()).toBeNull();
  });

  it('sends a view-scoped selection as filters, never as a path list', async () => {
    build({ filters: { type: 'aerial', hide_bursts: '1' }, exclude: ['a.jpg'], count: 129 });
    component.overwrite.set(true);
    await component.previewExport();
    expect(previewExport).toHaveBeenCalledWith({ filters: { type: 'aerial', hide_bursts: '1' }, exclude: ['a.jpg'], overwrite: true, mode: 'sidecars', target_dir: null, include_companions: false });
    expect(applyExport).not.toHaveBeenCalled();
    const captured = component.preview();
    await component.confirmPreview();
    expect(applyExport).toHaveBeenCalledWith(captured);
    expect(dialogClose).toHaveBeenCalled();
  });

  it('enables the sidecar run for a filters-only selection', () => {
    build({ filters: { type: 'aerial' } });
    expect(component.canRun()).toBe(true);
  });

  it('does not crash on a non-string detail (FastAPI validation error list)', async () => {
    build();
    component.mode.set('copy');
    component.targetDir.set('/dest');
    previewExport.mockReturnValueOnce(throwError(() => ({
      error: { detail: [{ loc: ['body', 'target_dir'], msg: 'field required' }] },
    })));
    await component.previewExport();
    expect(component.errorDetail()).toBeNull();
  });

  // A view-scoped export sends a filter, so the dialog is the only place the
  // user can learn how many photos it is about to write sidecars for — the
  // cull dialog, which the same selection opens, has always said so.
  describe('how many photos the run will touch', () => {
    function render(data: ExportEditorDialogData): HTMLElement {
      build(data);
      const fixture = TestBed.createComponent(ExportEditorDialogComponent);
      fixture.detectChanges();
      return fixture.nativeElement as HTMLElement;
    }

    it('states the count a view-scoped selection stands for', () => {
      const el = render({ filters: { type: 'aerial' }, exclude: [], count: 129 });

      expect(el.textContent).toContain('129');
      expect(el.textContent).toContain('cull.selected');
    });

    it('falls back to the length of an explicit path selection', () => {
      const el = render({ paths: ['/a.jpg', '/b.jpg', '/c.jpg'] });

      expect(el.textContent).toContain('3');
      expect(el.textContent).toContain('cull.selected');
    });

    // An album export's rows are the album's, whatever they are: no count
    // reaches the client, so it states none rather than a wrong one.
    it('states nothing when neither a count nor a path list is given', () => {
      const el = render({ albumId: 7 });

      expect(el.textContent).not.toContain('cull.selected');
    });
  });

  describe('Lightroom manifest download', () => {
    let createObjectURLSpy: ReturnType<typeof vi.spyOn>;
    let clickSpy: ReturnType<typeof vi.fn>;

    beforeEach(() => {
      createObjectURLSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock');
      vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
      clickSpy = vi.fn();
      const realCreateElement = document.createElement.bind(document);
      vi.spyOn(document, 'createElement').mockImplementation((tag: string) => {
        const el = realCreateElement(tag);
        if (tag === 'a') (el as HTMLAnchorElement).click = clickSpy as unknown as () => void;
        return el;
      });
      vi.spyOn(document.body, 'appendChild').mockImplementation(((n: Node) => n) as typeof document.body.appendChild);
      vi.spyOn(document.body, 'removeChild').mockImplementation(((n: Node) => n) as typeof document.body.removeChild);
    });

    afterEach(() => {
      vi.restoreAllMocks();
    });

    it('posts the dialog scope (explicit paths) and saves the manifest as a file', async () => {
      build({ paths: ['/a.jpg', '/b.jpg'] });
      apiPost.mockReturnValueOnce(of({ version: 2, generated_at: 'x', photos: [], pending_corrections: 0 }));

      await component.downloadManifest();

      expect(apiPost).toHaveBeenCalledWith('/lightroom/manifest', { paths: ['/a.jpg', '/b.jpg'] });
      expect(createObjectURLSpy).toHaveBeenCalled();
      expect(clickSpy).toHaveBeenCalledTimes(1);
      expect(snackBarOpen).not.toHaveBeenCalled();
    });

    it('posts a view-scoped filter selection', async () => {
      build({ filters: { type: 'aerial' }, exclude: ['a.jpg'] });
      apiPost.mockReturnValueOnce(of({ version: 2, generated_at: 'x', photos: [], pending_corrections: 0 }));

      await component.downloadManifest();

      expect(apiPost).toHaveBeenCalledWith('/lightroom/manifest', {
        filters: { type: 'aerial' }, exclude: ['a.jpg'],
      });
    });

    it('maps an album-only scope onto the gallery album_id filter key', async () => {
      build({ albumId: 7 });
      apiPost.mockReturnValueOnce(of({ version: 2, generated_at: 'x', photos: [], pending_corrections: 0 }));

      expect(component.canDownloadManifest()).toBe(true);
      await component.downloadManifest();

      expect(apiPost).toHaveBeenCalledWith('/lightroom/manifest', { filters: { album_id: '7' } });
    });

    it('warns when pending_corrections is greater than zero', async () => {
      build({ paths: ['/a.jpg'] });
      apiPost.mockReturnValueOnce(of({ version: 2, generated_at: 'x', photos: [], pending_corrections: 3 }));

      await component.downloadManifest();

      expect(snackBarOpen).toHaveBeenCalledWith(
        expect.stringContaining('export.lightroom.pending_corrections'), '', expect.anything(),
      );
    });

    it('shows no pending-corrections warning when the count is zero', async () => {
      build({ paths: ['/a.jpg'] });
      apiPost.mockReturnValueOnce(of({ version: 2, generated_at: 'x', photos: [], pending_corrections: 0 }));

      await component.downloadManifest();

      expect(snackBarOpen).not.toHaveBeenCalled();
    });
  });

  describe('Lightroom state import', () => {
    function fileEvent(text: string): Event {
      const file = new File([text], 'facet_manifest.json', { type: 'application/json' });
      const input = document.createElement('input');
      Object.defineProperty(input, 'files', { value: [file] });
      return { target: input } as unknown as Event;
    }

    it('parses the file and POSTs the parsed body', async () => {
      build();
      apiPost.mockReturnValueOnce(of({ matched: 3, unmatched: 1, changed: 2 }));

      await component.onImportFileSelected(fileEvent('{"format":"facet-lightroom-state","version":1,"photos":[]}'));

      expect(apiPost).toHaveBeenCalledWith('/lightroom/import', {
        format: 'facet-lightroom-state', version: 1, photos: [],
      });
      expect(snackBarOpen).toHaveBeenCalledWith(
        expect.stringContaining('export.lightroom.imported'), '', expect.anything(),
      );
    });

    it('shows an error and makes no request for invalid JSON', async () => {
      build();

      await component.onImportFileSelected(fileEvent('not json'));

      expect(apiPost).not.toHaveBeenCalled();
      expect(snackBarOpen).toHaveBeenCalledWith('export.lightroom.invalid_json', '', expect.anything());
    });

    it('surfaces the server detail on a 400/413 error', async () => {
      build();
      apiPost.mockReturnValueOnce(throwError(() => ({ error: { detail: 'Lightroom state file is too large' } })));

      await component.onImportFileSelected(fileEvent('{"format":"facet-lightroom-state","version":1,"photos":[]}'));

      expect(component.lightroomErrorDetail()).toBe('Lightroom state file is too large');
      expect(snackBarOpen).toHaveBeenCalledWith('export.lightroom.import_failed', '', expect.anything());
    });
  });
});
