import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { NEVER, Subject, of, throwError } from 'rxjs';
import { provideRouter } from '@angular/router';
import { AuthService } from '../../core/services/auth.service';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ApiService } from '../../core/services/api.service';
import { I18nService } from '../../core/services/i18n.service';
import { ALL_REJECTS_SCOPE, CullDialogComponent } from './cull-dialog.component';
import { DEFAULT_FILTERS, applyQueryParams } from './gallery-filters.util';

describe('CullDialogComponent', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [
      provideRouter([]),
      { provide: AuthService, useValue: { identity: () => 'alice', isEdition: () => true } },
    ] });
  });
  let component: CullDialogComponent;
  let post: ReturnType<typeof vi.fn>;
  let dialogClose: ReturnType<typeof vi.fn>;
  let snackOpen: ReturnType<typeof vi.fn>;
  let snackAction: Subject<void>;
  let snackDismiss: ReturnType<typeof vi.fn>;
  let beforeClosed: Subject<void>;

  function build(paths = ['/a.jpg', '/b.jpg'], trashAvailable?: boolean, allowTrash?: boolean) {
    post = vi.fn(() => of({ would_copy: paths, skipped: [] }));
    dialogClose = vi.fn();
    snackAction = new Subject<void>();
    snackDismiss = vi.fn();
    snackOpen = vi.fn(() => ({ onAction: () => snackAction, dismiss: snackDismiss }));
    beforeClosed = new Subject<void>();
    TestBed.configureTestingModule({
      providers: [
        { provide: ApiService, useValue: { post } },
        { provide: MatSnackBar, useValue: { open: snackOpen } },
        { provide: I18nService, useValue: { t: (k: string) => k, locale: signal('en') } },
        { provide: MatDialogRef, useValue: { close: dialogClose, beforeClosed: () => beforeClosed } },
        { provide: MAT_DIALOG_DATA, useValue: { paths, trashAvailable, allowTrash } },
      ],
    });
    component = TestBed.runInInjectionContext(() => new CullDialogComponent());
  }

  function set<T>(name: string, value: T) {
    (component as unknown as Record<string, { set(v: T): void }>)[name].set(value);
  }
  function read<T>(name: string): T {
    return (component as unknown as Record<string, () => T>)[name]();
  }
  function actions(): string[] {
    return (component as unknown as { actions: string[] }).actions;
  }

  it('defaults to the additive copy action and needs a target', () => {
    build();
    expect(read<string>('action')).toBe('copy_keeps');
    expect(read<boolean>('needsTarget')).toBe(true);
  });

  it('trash does not require a target dir', () => {
    build();
    (component as unknown as { setAction(a: string): void }).setAction('trash_rejects');
    expect(read<boolean>('needsTarget')).toBe(false);
  });

  it('omits trash_rejects from actions when trashAvailable is false', () => {
    build(['/a.jpg', '/b.jpg'], false);
    expect(actions()).not.toContain('trash_rejects');
  });

  it('omits trash_rejects from actions when trashAvailable is not passed (fail-closed)', () => {
    build();
    expect(actions()).not.toContain('trash_rejects');
  });

  it('includes trash_rejects in actions when trashAvailable is true', () => {
    build(['/a.jpg', '/b.jpg'], true);
    expect(actions()).toContain('trash_rejects');
  });

  it('a preset action is the only one offered and previews on open', () => {
    post = vi.fn(() => of({ would_trash: ['/r.jpg'], skipped: [], matched: 1 }));
    const filters = { show_rejected: '1' };
    TestBed.configureTestingModule({
      providers: [
        { provide: ApiService, useValue: { post } },
        { provide: MatSnackBar, useValue: { open: vi.fn() } },
        { provide: I18nService, useValue: { t: (k: string) => k, locale: signal('en') } },
        { provide: MatDialogRef, useValue: { close: vi.fn(), beforeClosed: () => NEVER } },
        { provide: MAT_DIALOG_DATA,
          useValue: { paths: [], filters, trashAvailable: true, action: 'trash_rejects' } },
      ],
    });
    component = TestBed.runInInjectionContext(() => new CullDialogComponent());

    expect(actions()).toEqual(['trash_rejects']);
    expect(post).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledWith('/cull/apply', expect.objectContaining({
      action: 'trash_rejects', filters, dry_run: true, include_companions: false,
    }));
  });

  describe('trash availability message', () => {
    function buildRendered(trashAvailable?: boolean, allowTrash?: boolean) {
      TestBed.configureTestingModule({
        imports: [CullDialogComponent],
        providers: [
          { provide: ApiService, useValue: { post: vi.fn(() => of({ would_copy: [], skipped: [] })) } },
          { provide: MatSnackBar, useValue: { open: vi.fn() } },
          { provide: I18nService, useValue: { t: (k: string) => k, translations: () => ({}), locale: signal('en') } },
          { provide: MatDialogRef, useValue: { close: vi.fn(), beforeClosed: () => NEVER } },
          { provide: MAT_DIALOG_DATA, useValue: { paths: ['/a.jpg'], trashAvailable, allowTrash } },
        ],
      });
      const fixture = TestBed.createComponent(CullDialogComponent);
      fixture.detectChanges();
      return fixture;
    }

    function paragraphs(fixture: ReturnType<typeof buildRendered>): string[] {
      return Array.from(fixture.debugElement.nativeElement.querySelectorAll('p'))
        .map((el) => (el as HTMLElement).textContent?.trim() ?? '');
    }

    it('shows cull.trash_disabled when the operator has not enabled trashing', () => {
      const fixture = buildRendered(false, false);
      expect(paragraphs(fixture)).toContain('cull.trash_disabled');
    });

    it('shows cull.trash_missing_pkg when enabled but the send2trash package is missing', () => {
      const fixture = buildRendered(false, true);
      expect(paragraphs(fixture)).toContain('cull.trash_missing_pkg');
    });

    it('falls back to cull.trash_disabled when allowTrash is not passed (fail-closed)', () => {
      const fixture = buildRendered(false, undefined);
      expect(paragraphs(fixture)).toContain('cull.trash_disabled');
    });

    it('shows neither message when trashAvailable is true', () => {
      const fixture = buildRendered(true, true);
      expect(paragraphs(fixture).some((p) => p.startsWith('cull.trash_'))).toBe(false);
    });
  });

  it('preview posts dry_run=true and stores the photos, file count and total size', async () => {
    build(['/a.jpg', '/b.jpg']);
    const items = [
      { path: '/a.jpg', files: ['/a.jpg', '/a.CR3'], size_bytes: 300 },
      { path: '/b.jpg', files: ['/b.jpg'], size_bytes: 200 },
    ];
    post.mockReturnValueOnce(of({ would_copy: ['/a.jpg', '/a.CR3', '/b.jpg'], items, skipped: ['/gone.jpg'] }));
    set('targetDir', '/dest');
    await component.runPreview();
    expect(post).toHaveBeenCalledWith('/cull/apply', expect.objectContaining({ dry_run: true, target_dir: '/dest' }));
    expect(read<object>('preview')).toMatchObject({ items, files: 3, bytes: 500, skipped: ['/gone.jpg'] });
  });

  describe('changing a decision from the preview', () => {
    function buildTrash(response: object) {
      build(['/a.jpg', '/b.jpg'], true);
      (component as unknown as { setAction(a: string): void }).setAction('trash_rejects');
      post.mockReturnValue(of(response));
    }
    const undo = (path: string) => (component as unknown as { undoReject(p: string): Promise<void> }).undoReject(path);
    const markGone = () => (component as unknown as { markGone(): Promise<void> }).markGone();
    const trashPreview = (paths: string[], skipped: string[] = []) => ({
      would_trash: paths, items: paths.map(path => ({ path, files: [path], size_bytes: 1 })),
      skipped, matched: paths.length, preview_digest: 'd'.repeat(64),
    });

    it('Undo reject moves the photo to undecided, refreshes the preview in place and flags the change', async () => {
      buildTrash(trashPreview(['/a.jpg', '/b.jpg']));
      await component.runPreview();
      const before = read<object>('preview');
      const review = new Subject<object>();
      post.mockImplementationOnce(() => review);
      const pending = undo('/a.jpg');
      expect(post).toHaveBeenLastCalledWith('/photos/batch_review', { photo_paths: ['/a.jpg'], decision: 'undecided' });
      expect(read<ReadonlySet<string>>('pending').has('/a.jpg')).toBe(true);
      // Apply waits for the undo and the refreshed preview.
      await component.apply();
      expect(post).not.toHaveBeenCalledWith('/cull/apply', expect.objectContaining({ dry_run: false }));
      post.mockReturnValueOnce(of(trashPreview(['/b.jpg'])));
      review.next({}); review.complete();
      expect(read<object>('preview')).toBe(before); // kept on screen while the refresh loads
      await pending;
      expect(post).toHaveBeenLastCalledWith('/cull/apply', expect.objectContaining({ dry_run: true }));
      expect(read<{ items: { path: string }[] }>('preview').items.map(i => i.path)).toEqual(['/b.jpg']);
      expect(read<ReadonlySet<string>>('pending').size).toBe(0);
      expect(component.decisionsChanged()).toBe(true);
      expect(snackOpen).toHaveBeenCalledWith('cull.file_preview.undone', 'cull.file_preview.reject_again', expect.anything());
    });

    it('Reject again on the snackbar puts the photo back in the operation', async () => {
      buildTrash(trashPreview(['/a.jpg', '/b.jpg']));
      await component.runPreview();
      post.mockReturnValueOnce(of({})).mockReturnValueOnce(of(trashPreview(['/b.jpg'])));
      await undo('/a.jpg');
      post.mockReturnValueOnce(of({})).mockReturnValueOnce(of(trashPreview(['/a.jpg', '/b.jpg'])));
      snackAction.next();
      expect(post).toHaveBeenCalledWith('/photos/batch_review', { photo_paths: ['/a.jpg'], decision: 'rejected' });
      await vi.waitFor(() => expect(read<{ items: unknown[] }>('preview').items).toHaveLength(2));
      expect(read<ReadonlySet<string>>('pending').size).toBe(0);
    });

    it('a failed Undo reject keeps the preview and the decision flag unchanged', async () => {
      buildTrash(trashPreview(['/a.jpg']));
      await component.runPreview();
      post.mockReturnValueOnce(throwError(() => new Error('boom')));
      await undo('/a.jpg');
      expect(read<{ items: unknown[] }>('preview').items).toHaveLength(1);
      expect(component.decisionsChanged()).toBe(false);
      expect(read<ReadonlySet<string>>('pending').size).toBe(0);
      expect(snackOpen).toHaveBeenCalledWith('cull.file_preview.undo_failed', '', expect.anything());
    });

    it('a refresh asked for while a preview is loading runs once that one lands', async () => {
      buildTrash(trashPreview(['/a.jpg', '/b.jpg']));
      const first = new Subject<object>();
      post.mockImplementationOnce(() => first);
      const loading = component.runPreview();
      void component.runPreview(true);
      expect(post).toHaveBeenCalledTimes(1);
      first.next(trashPreview(['/a.jpg', '/b.jpg'])); first.complete();
      await loading;
      await vi.waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    });

    it('Mark as gone sends the skipped photos, reports the unconfirmed ones and refreshes', async () => {
      buildTrash(trashPreview(['/a.jpg'], ['/gone1.jpg', '/gone2.jpg', '/offline.jpg']));
      await component.runPreview();
      post.mockReturnValueOnce(of({ marked: ['/gone1.jpg', '/gone2.jpg'], already_marked: 0, unconfirmed: 1 }));
      post.mockReturnValueOnce(of(trashPreview(['/a.jpg'], ['/offline.jpg'])));
      await markGone();
      expect(post).toHaveBeenCalledWith('/photos/mark_missing', { paths: ['/gone1.jpg', '/gone2.jpg', '/offline.jpg'] });
      expect(read<number>('unconfirmed')).toBe(1);
      expect(read<{ skipped: string[] }>('preview').skipped).toEqual(['/offline.jpg']);
      expect(component.decisionsChanged()).toBe(true);
      expect(read<boolean>('marking')).toBe(false);
    });

    it('an Undo reject that lands after the dialog closed opens no Reject again snackbar', async () => {
      // Cancel waits for the request, but navigating away or switching account still closes the dialog.
      buildTrash(trashPreview(['/a.jpg']));
      await component.runPreview();
      const review = new Subject<object>();
      post.mockImplementationOnce(() => review);
      const pending = undo('/a.jpg');
      beforeClosed.next();
      review.next({}); review.complete();
      await pending;
      expect(snackOpen).not.toHaveBeenCalled();
      expect(read<ReadonlySet<string>>('pending').size).toBe(0);
    });

    it('closing the dialog dismisses the open Reject again snackbar', async () => {
      buildTrash(trashPreview(['/a.jpg', '/b.jpg']));
      await component.runPreview();
      post.mockReturnValueOnce(of({})).mockReturnValueOnce(of(trashPreview(['/b.jpg'])));
      await undo('/a.jpg');
      expect(snackOpen).toHaveBeenCalledWith('cull.file_preview.undone', 'cull.file_preview.reject_again', expect.anything());
      expect(snackDismiss).not.toHaveBeenCalled();
      beforeClosed.next();
      expect(snackDismiss).toHaveBeenCalledTimes(1);
    });

    it('a failed Mark as gone toasts the server detail and releases the button', async () => {
      buildTrash(trashPreview(['/a.jpg'], ['/gone1.jpg']));
      await component.runPreview();
      post.mockReturnValueOnce(throwError(() => ({ error: { detail: 'mark_missing refused' } })));
      await markGone();
      expect(snackOpen).toHaveBeenCalledWith('mark_missing refused', '', expect.anything());
      expect(read<boolean>('marking')).toBe(false);
      expect(component.decisionsChanged()).toBe(false);
    });

    it('a failed Mark as gone without a detail falls back to cull.gone.failed', async () => {
      buildTrash(trashPreview(['/a.jpg'], ['/gone1.jpg']));
      await component.runPreview();
      post.mockReturnValueOnce(throwError(() => new Error('boom')));
      await markGone();
      expect(snackOpen).toHaveBeenCalledWith('cull.gone.failed', '', expect.anything());
      expect(read<boolean>('marking')).toBe(false);
    });

    it('Mark as gone announces a single photo with the singular key', async () => {
      buildTrash(trashPreview(['/a.jpg'], ['/gone1.jpg']));
      await component.runPreview();
      post.mockReturnValueOnce(of({ marked: ['/gone1.jpg'], already_marked: 0, unconfirmed: 0 }));
      post.mockReturnValueOnce(of(trashPreview(['/a.jpg'])));
      await markGone();
      expect(snackOpen).toHaveBeenCalledWith('cull.gone.marked_one', '', expect.anything());
    });

    it('apply does nothing while Mark as gone is in flight', async () => {
      buildTrash(trashPreview(['/a.jpg'], ['/gone1.jpg']));
      await component.runPreview();
      const marking = new Subject<object>();
      post.mockImplementationOnce(() => marking);
      const pending = markGone();
      expect(read<boolean>('marking')).toBe(true);
      await component.apply();
      expect(post).not.toHaveBeenCalledWith('/cull/apply', expect.objectContaining({ dry_run: false }));
      post.mockReturnValueOnce(of(trashPreview(['/a.jpg'])));
      marking.next({ marked: [], already_marked: 0, unconfirmed: 1 }); marking.complete();
      await pending;
    });

    it('Mark as gone that marks nothing does not ask the page behind to reload', async () => {
      buildTrash(trashPreview(['/a.jpg'], ['/offline.jpg']));
      await component.runPreview();
      post.mockReturnValueOnce(of({ marked: [], already_marked: 0, unconfirmed: 1 }));
      await markGone();
      expect(component.decisionsChanged()).toBe(false);
    });
  });

  it('apply posts dry_run=false and closes with true', async () => {
    build();
    set('targetDir', '/dest');
    await component.runPreview();
    await component.apply();
    expect(post).toHaveBeenCalledWith('/cull/apply', expect.objectContaining({ dry_run: false }));
    expect(dialogClose).toHaveBeenCalledWith(true);
  });

  it('a partial failure keeps the dialog open but flags the change, since some files already moved', async () => {
    build();
    set('targetDir', '/dest');
    await component.runPreview();
    post.mockReturnValueOnce(of({ errors: ['/b.jpg'] }));
    await component.apply();
    expect(component.decisionsChanged()).toBe(true);
    expect(read<boolean>('partialFailure')).toBe(true);
    expect(dialogClose).not.toHaveBeenCalled();
  });

  it('does not close on apply error', async () => {
    build();
    set('targetDir', '/dest');
    await component.runPreview();
    post.mockReturnValueOnce(throwError(() => new Error('boom')));
    await component.apply();
    expect(dialogClose).not.toHaveBeenCalled();
  });

  it('surfaces the server-supplied reason in the dialog on apply failure', async () => {
    build();
    set('targetDir', '/dest');
    await component.runPreview();
    post.mockReturnValueOnce(throwError(() => ({
      error: { detail: 'target_dir is not an allowed export location. Configure viewer.export.allowed_target_dirs' },
    })));
    await component.apply();
    expect(read<string | null>('errorDetail')).toBe(
      'target_dir is not an allowed export location. Configure viewer.export.allowed_target_dirs',
    );
  });

  it('surfaces the server-supplied reason in the dialog on preview failure', async () => {
    build();
    set('targetDir', '/dest');
    await component.runPreview();
    post.mockReturnValueOnce(throwError(() => ({ error: { detail: 'no allowed roots configured' } })));
    await component.runPreview();
    expect(read<string | null>('errorDetail')).toBe('no allowed roots configured');
  });

  it('titles a failed dry run "Could not preview" and keeps the toast out when the inline error shows', async () => {
    build();
    set('targetDir', '/dest');
    post.mockReturnValueOnce(throwError(() => ({ error: { detail: 'no allowed roots configured' } })));
    await component.runPreview();
    expect(read<string>('errorTitleKey')).toBe('cull.preview_error');
    expect(snackOpen).not.toHaveBeenCalled();
  });

  it('still toasts a dry-run failure that has no detail to show inline', async () => {
    build();
    set('targetDir', '/dest');
    post.mockReturnValueOnce(throwError(() => new Error('boom')));
    await component.runPreview();
    expect(snackOpen).toHaveBeenCalledTimes(1);
  });

  it('keeps the apply failure title for a failed apply', async () => {
    build();
    set('targetDir', '/dest');
    await component.runPreview();
    post.mockReturnValueOnce(throwError(() => ({ error: { detail: 'nope' } })));
    await component.apply();
    expect(read<string>('errorTitleKey')).toBe('cull.error');
  });

  it('preserves the server cap detail for ordinary filtered previews', async () => {
    build();
    set('targetDir', '/dest');
    post.mockReturnValueOnce(throwError(() => ({ status: 412,
      error: { detail: 'This view holds 10001 photos. Narrow the filters and try again.' } })));
    await component.runPreview();
    expect(read<string | null>('errorDetail')).toBe(
      'This view holds 10001 photos. Narrow the filters and try again.');
  });

  it('falls back to null errorDetail when the error has no detail', async () => {
    build();
    set('targetDir', '/dest');
    await component.runPreview();
    post.mockReturnValueOnce(throwError(() => new Error('boom')));
    await component.apply();
    expect(read<string | null>('errorDetail')).toBeNull();
  });

  it('clears a prior errorDetail on a new attempt', async () => {
    build();
    set('targetDir', '/dest');
    await component.runPreview();
    post.mockReturnValueOnce(throwError(() => ({ error: { detail: 'first failure' } })));
    await component.apply();
    expect(read<string | null>('errorDetail')).toBe('first failure');

    post.mockReturnValueOnce(of({ would_copy: [], skipped: [] }));
    await component.runPreview();
    expect(read<string | null>('errorDetail')).toBeNull();
  });

  describe('include_sequence_siblings', () => {
    it('request body carries include_sequence_siblings as the checkbox sets it', async () => {
      build();
      set('targetDir', '/dest');
      set('includeSequenceSiblings', true);
      await component.runPreview();
      expect(post).toHaveBeenCalledWith(
        '/cull/apply',
        expect.objectContaining({ include_sequence_siblings: true }),
      );
    });

    it('sameRequest is false when only include_sequence_siblings differs, so a stale preview is not reused across a toggle', async () => {
      build();
      set('targetDir', '/dest');
      const response = new Subject<{ would_copy: string[]; skipped: string[] }>();
      post.mockReturnValueOnce(response);

      const pending = component.runPreview();
      // Toggle after the request went out but before the response lands --
      // the in-flight request no longer matches the current form.
      set('includeSequenceSiblings', true);
      response.next({ would_copy: ['/a.jpg'], skipped: [] });
      response.complete();
      await pending;

      expect(read('preview')).toBeNull();
    });
  });

  describe('view-scoped body() (filters/exclude/count)', () => {
    function buildFiltered(
      filters: Record<string, string>,
      exclude: string[] = [],
      count?: number,
      paths: string[] = ['/a.jpg', '/b.jpg'],
    ) {
      post = vi.fn(() => of({ would_copy: [], skipped: [] }));
      dialogClose = vi.fn();
      TestBed.configureTestingModule({
        providers: [
          { provide: ApiService, useValue: { post } },
          { provide: MatSnackBar, useValue: { open: vi.fn() } },
          { provide: I18nService, useValue: { t: (k: string) => k, locale: signal('en') } },
          { provide: MatDialogRef, useValue: { close: dialogClose, beforeClosed: () => NEVER } },
          { provide: MAT_DIALOG_DATA, useValue: { paths, filters, exclude, count } },
        ],
      });
      component = TestBed.runInInjectionContext(() => new CullDialogComponent());
    }

    it('sends the filter and exclude list instead of a path list', async () => {
      buildFiltered({ camera: 'Canon' }, ['/skip.jpg'], 650);
      set('targetDir', '/dest');

      await component.runPreview();

      expect(post).toHaveBeenCalledWith('/cull/apply', expect.objectContaining({
        paths: undefined,
        filters: { camera: 'Canon' },
        exclude: ['/skip.jpg'],
      }));
    });

    it('carries the same filter/exclude shape into the destructive apply request', async () => {
      buildFiltered({ camera: 'Canon' }, ['/skip.jpg'], 650);
      set('targetDir', '/dest');

      await component.runPreview();
      await component.apply();

      expect(post).toHaveBeenCalledWith('/cull/apply', expect.objectContaining({
        paths: undefined,
        filters: { camera: 'Canon' },
        exclude: ['/skip.jpg'],
      }));
    });

    it('falls count back to paths.length when data.count is absent', () => {
      buildFiltered({ camera: 'Canon' }, [], undefined, ['/a.jpg', '/b.jpg', '/c.jpg']);

      expect((component as unknown as { count: number }).count).toBe(3);
    });
  });

  describe('preview rendering', () => {
    let dialogRef: { close: ReturnType<typeof vi.fn>; beforeClosed: () => typeof NEVER; disableClose: boolean | undefined };

    function buildRendered(paths = ['/a.jpg', '/b.jpg']) {
      post = vi.fn(() => of({ would_copy: paths, skipped: [] }));
      dialogRef = { close: vi.fn(), beforeClosed: () => NEVER, disableClose: false };
      TestBed.configureTestingModule({
        imports: [CullDialogComponent],
        providers: [
          { provide: ApiService, useValue: { post } },
          { provide: MatSnackBar, useValue: { open: vi.fn(() => ({ onAction: () => NEVER, dismiss: vi.fn() })) } },
          { provide: I18nService, useValue: { t: (k: string) => k, translations: () => ({}), locale: signal('en') } },
          { provide: MatDialogRef, useValue: dialogRef },
          { provide: MAT_DIALOG_DATA, useValue: { paths } },
        ],
      });
      const fixture = TestBed.createComponent(CullDialogComponent);
      fixture.detectChanges();
      return fixture;
    }

    function paragraphs(fixture: ReturnType<typeof buildRendered>): string[] {
      return Array.from(fixture.debugElement.nativeElement.querySelectorAll('p, li'))
        .map((el) => (el as HTMLElement).textContent?.trim() ?? '');
    }

    it('skipped photos render the gone-from-disk block with Mark as gone', async () => {
      const fixture = buildRendered();
      post.mockReturnValueOnce(of({ would_copy: ['/a.jpg'], items: [{ path: '/a.jpg', files: ['/a.jpg'], size_bytes: 1 }],
        skipped: ['/x.jpg', '/y.jpg'], matched: 1 }));
      const comp = fixture.componentInstance as unknown as { targetDir: { set(v: string): void } };
      comp.targetDir.set('/dest');
      await fixture.componentInstance.runPreview();
      fixture.detectChanges();
      const root = fixture.nativeElement as HTMLElement;
      expect(paragraphs(fixture)).toContain('cull.gone.title');
      expect([...root.querySelectorAll('button')].some(b => b.textContent?.includes('cull.gone.mark'))).toBe(true);
      // The gallery link belongs to the all-rejects dialog only.
      expect(root.textContent).not.toContain('cull.open_gallery');
    });

    describe('a decision or file-state request in flight holds the dialog open', () => {
      // The page behind reads `decisionsChanged` once, when the dialog closes: a request
      // landing after Cancel would never reload it.
      const trashPreview = (paths: string[], skipped: string[] = []) => ({
        would_trash: paths, items: paths.map(path => ({ path, files: [path], size_bytes: 1 })),
        skipped, matched: paths.length, preview_digest: 'd'.repeat(64),
      });
      interface Hosted { setAction(a: string): void; markGone(): Promise<void>; undoReject(p: string): Promise<void> }

      async function previewed() {
        const fixture = buildRendered();
        (fixture.componentInstance as unknown as Hosted).setAction('trash_rejects');
        post.mockReturnValueOnce(of(trashPreview(['/a.jpg'], ['/gone.jpg'])));
        await fixture.componentInstance.runPreview();
        fixture.detectChanges();
        return fixture;
      }

      function cancel(fixture: ReturnType<typeof buildRendered>): HTMLButtonElement {
        return [...(fixture.nativeElement as HTMLElement).querySelectorAll('button')]
          .find(b => b.textContent?.includes('cull.cancel')) as HTMLButtonElement;
      }

      it('while Mark as gone is pending, Cancel is disabled and disableClose is set; both are restored once it lands', async () => {
        const fixture = await previewed();
        expect(cancel(fixture).disabled).toBe(false);
        expect(dialogRef.disableClose).toBe(false);

        const marking = new Subject<object>();
        post.mockImplementationOnce(() => marking);
        const pending = (fixture.componentInstance as unknown as Hosted).markGone();
        fixture.detectChanges();
        expect(cancel(fixture).disabled).toBe(true);
        expect(dialogRef.disableClose).toBe(true);

        post.mockReturnValueOnce(of(trashPreview(['/a.jpg'])));
        marking.next({ marked: ['/gone.jpg'], already_marked: 0, unconfirmed: 0 }); marking.complete();
        await pending;
        fixture.detectChanges();
        expect(cancel(fixture).disabled).toBe(false);
        expect(dialogRef.disableClose).toBe(false);
        expect(fixture.componentInstance.decisionsChanged()).toBe(true);
      });

      it('while an Undo reject is pending, Cancel is disabled and disableClose is set; both are restored once it lands', async () => {
        const fixture = await previewed();
        const review = new Subject<object>();
        post.mockImplementationOnce(() => review);
        const pending = (fixture.componentInstance as unknown as Hosted).undoReject('/a.jpg');
        fixture.detectChanges();
        expect(cancel(fixture).disabled).toBe(true);
        expect(dialogRef.disableClose).toBe(true);

        post.mockReturnValueOnce(of(trashPreview([], ['/gone.jpg'])));
        review.next({}); review.complete();
        await pending;
        fixture.detectChanges();
        expect(cancel(fixture).disabled).toBe(false);
        expect(dialogRef.disableClose).toBe(false);
        expect(fixture.componentInstance.decisionsChanged()).toBe(true);
      });

      it('a failed Mark as gone releases Cancel and disableClose too', async () => {
        const fixture = await previewed();
        post.mockReturnValueOnce(throwError(() => new Error('boom')));
        await (fixture.componentInstance as unknown as Hosted).markGone();
        fixture.detectChanges();
        expect(cancel(fixture).disabled).toBe(false);
        expect(dialogRef.disableClose).toBe(false);
      });
    });

    it('matched: 0 renders the cull.nothing_matched message', async () => {
      const fixture = buildRendered();
      post.mockReturnValueOnce(of({ would_copy: [], skipped: [], matched: 0 }));
      const comp = fixture.componentInstance as unknown as { targetDir: { set(v: string): void } };
      comp.targetDir.set('/dest');
      await fixture.componentInstance.runPreview();
      fixture.detectChanges();

      const text = paragraphs(fixture);
      expect(text).toContain('cull.nothing_matched');
      expect(fixture.nativeElement.textContent).not.toContain('cull.file_preview.stat_photos');
    });

    it('every matched photo already gone: no empty stats, and nothing to apply', async () => {
      const fixture = buildRendered();
      post.mockReturnValueOnce(of({ would_copy: [], items: [], skipped: ['/a.jpg', '/b.jpg'], matched: 2 }));
      (fixture.componentInstance as unknown as { targetDir: { set(v: string): void } }).targetDir.set('/dest');
      await fixture.componentInstance.runPreview();
      fixture.detectChanges();

      const root = fixture.nativeElement as HTMLElement;
      expect(root.querySelector('dl')).toBeNull();
      expect(root.textContent).toContain('cull.gone.title');
      const apply = [...root.querySelectorAll('button')].find(b => b.textContent?.includes('cull.apply')) as HTMLButtonElement;
      expect(apply.disabled).toBe(true);
    });

    it('sequence_siblings: 4 renders the siblings line', async () => {
      const fixture = buildRendered();
      post.mockReturnValueOnce(of({ would_copy: ['/a.jpg'], skipped: [], matched: 1, sequence_siblings: 4 }));
      const comp = fixture.componentInstance as unknown as { targetDir: { set(v: string): void } };
      comp.targetDir.set('/dest');
      await fixture.componentInstance.runPreview();
      fixture.detectChanges();

      expect(paragraphs(fixture)).toContain('4 cull.sequence_siblings');
    });
  });

  describe('ALL_REJECTS_SCOPE', () => {
    it('shows every reject even when a saved filter would narrow the gallery', () => {
      const saved = { ...DEFAULT_FILTERS, favorites_only: true, is_monochrome: true, hide_rejected: true };
      const opened = applyQueryParams(saved, ALL_REJECTS_SCOPE);
      expect(opened.show_rejected).toBe(true);
      expect(opened.favorites_only).toBe(false);
      expect(opened.is_monochrome).toBe(false);
    });
  });
});
