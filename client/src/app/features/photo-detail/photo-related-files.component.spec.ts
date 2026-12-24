import { OverlayContainer } from '@angular/cdk/overlay';
import { computed, signal } from '@angular/core';
import { By } from '@angular/platform-browser';
import { PhotoLogicalAssetComponent } from './photo-logical-asset.component';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { NavigationCancel, NavigationStart, Router } from '@angular/router';
import { Subject } from 'rxjs';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import type { components } from '../../core/api/schema';
import type { RelatedFilesResponse } from '../../core/api/types';
import { makePhoto } from '../../../testing/photo.fixture';
import { PhotoRelatedFilesComponent } from './photo-related-files.component';

describe('PhotoRelatedFilesComponent', () => {
  const primary = { name: 'shot.jpg', kind: 'photo', state: 'available', indexed: true, raw_download: false } as const;
  const response: RelatedFilesResponse = {
    inventory_state: 'checked', indexed_images_only: false, multiple_raw_candidates: false, basename_sidecar_unverified: true,
    files: [
      primary,
      { name: 'shot.CR2', kind: 'raw', state: 'available', indexed: true, raw_download: true },
      { name: 'shot.xmp', kind: 'xmp_basename', state: 'available', indexed: false, raw_download: false },
    ],
  };
  /** Only the photo itself on disk, and no notice to give. */
  const alone: RelatedFilesResponse = { ...response, basename_sidecar_unverified: false, files: [primary] };
  const versionGroup: components['schemas']['LogicalAssetContext'] = {
    asset: { asset_id: 'a'.repeat(32), revision: 1, primary_path: '/shot.jpg', members: [] }, can_group: false, candidates: [],
  };
  let auth: { status: ReturnType<typeof signal<object | null>>; session: () => string | null; isEdition: () => boolean; token: string };
  let events: Subject<NavigationStart | NavigationCancel>;
  let http: HttpTestingController;
  beforeEach(() => {
    const status = signal<object | null>({ user_id: 'alice' });
    auth = { status, session: computed(() => (status() as { user_id?: string } | null)?.user_id ?? null), isEdition: () => true, token: 'one' };
    events = new Subject();
    TestBed.configureTestingModule({
      imports: [PhotoRelatedFilesComponent],
      providers: [provideHttpClient(), provideHttpClientTesting(),
        { provide: AuthService, useValue: auth }, { provide: Router, useValue: { events } },
        { provide: I18nService, useValue: { t: (key: string) => key, translations: () => ({}) } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
  });
  // The inline RAW/JPEG list has its own spec; here its read is only acknowledged.
  afterEach(() => { try { http.match(request => request.url.startsWith('/api/logical_assets/by-photo')); http.verify(); } finally { TestBed.resetTestingModule(); } });
  function render(path = '/shot.jpg') {
    const fixture = TestBed.createComponent(PhotoRelatedFilesComponent);
    fixture.componentRef.setInput('photo', makePhoto({ path })); fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    return { fixture, root, trigger: () => root.querySelector<HTMLElement>('mat-expansion-panel-header')! };
  }
  const related = (path = '/shot.jpg') => http.expectOne(`/api/photo/related_files?path=${path}`);
  const isOpen = (root: HTMLElement) => root.querySelector('mat-expansion-panel-header')!.getAttribute('aria-expanded') === 'true';
  /** The RAW/JPEG list renders inline in the open panel and reads its own state. */
  const logical = (path = '/shot.jpg') => http.expectOne(`/api/logical_assets/by-photo?path=${path}`);

  it('reads the inventory up front, lists the companions but never the photo itself, and closes on Escape', () => {
    const { fixture, root, trigger } = render(); document.body.appendChild(root);
    const request = related();
    expect(request.request.method).toBe('GET'); request.flush(response); fixture.detectChanges();
    expect(isOpen(root)).toBe(false);
    trigger().click(); fixture.detectChanges();
    expect([...root.querySelectorAll('li bdi')].map(name => name.textContent)).toEqual(['shot.CR2', 'shot.xmp']);
    expect(root.textContent).not.toContain('related_files.photo');
    expect(root.textContent).toContain('related_files.raw_download');
    expect(root.textContent).toContain('related_files.basename_unverified');
    expect(root.querySelector('a')).toBeNull(); expect([...root.querySelectorAll('button')].filter(button => !button.closest('app-context-help'))).toHaveLength(0);
    const event = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    trigger().dispatchEvent(event); fixture.detectChanges();
    expect(event.defaultPrevented).toBe(true); expect(isOpen(root)).toBe(false);
    expect(document.activeElement).toBe(trigger()); expect(root.textContent).not.toContain('shot.CR2');
    http.expectNone('/api/photo/related_files?path=/shot.jpg');
    fixture.destroy(); root.remove();
  });

  it('leaves the section out when nothing but the photo itself is there', () => {
    const { fixture, root } = render();
    related().flush(alone); fixture.detectChanges();
    expect(root.querySelector('mat-expansion-panel')).toBeNull();
    logical().flush({ asset: null, can_group: false, candidates: [{ path: '/shot.jpg', name: 'shot.jpg', kind: 'jpeg' }] });
    fixture.detectChanges();
    expect(root.querySelector('mat-expansion-panel')).toBeNull();
    expect(root.textContent!.trim()).toBe('');
  });

  it('keeps the section for a photo alone on disk that belongs to a version group', () => {
    const { fixture, root, trigger } = render();
    related().flush(alone); fixture.detectChanges();
    logical().flush(versionGroup); fixture.detectChanges();
    expect(root.querySelector('mat-expansion-panel[data-related-files]')).not.toBeNull();
    trigger().click(); fixture.detectChanges();
    expect(root.querySelectorAll('li')).toHaveLength(0);
    expect(root.querySelector('[data-logical-asset]')).not.toBeNull();
  });

  it.each<Partial<RelatedFilesResponse>>([
    { inventory_state: 'unavailable' }, { multiple_raw_candidates: true }, { basename_sidecar_unverified: true },
  ])('keeps the section for a photo alone on disk when there is a notice to give: %o', notice => {
    const { fixture, root } = render();
    related().flush({ ...alone, ...notice }); fixture.detectChanges();
    expect(root.querySelector('mat-expansion-panel[data-related-files]')).not.toBeNull();
  });

  it('keeps the section when the version group cannot be read, which offers its own retry once open', () => {
    const { fixture, root, trigger } = render();
    related().flush(alone); fixture.detectChanges();
    logical().flush({}, { status: 503, statusText: 'Unavailable' }); fixture.detectChanges();
    trigger().click(); fixture.detectChanges();
    logical().flush({}, { status: 503, statusText: 'Unavailable' }); fixture.detectChanges();
    expect(root.querySelector('[data-logical-asset] [role="alert"]')).not.toBeNull();
  });

  it.each(['missing', 'link', 'unavailable'] as const)('lists the photo itself when its own file is %s', state => {
    const { fixture, root, trigger } = render();
    related().flush({ ...alone, inventory_state: 'unavailable', files: [{ ...primary, state }] }); fixture.detectChanges();
    trigger().click(); fixture.detectChanges();
    expect(root.querySelectorAll('li')).toHaveLength(1);
    expect(root.querySelector('li')!.textContent).toContain('related_files.photo');
    expect(root.querySelector('li')!.textContent).toContain('related_files.' + state);
    expect(root.querySelector('li')!.textContent).not.toContain('related_files.indexed');
  });

  it('closes the section it hides, so later edits of the photo do not read it', () => {
    const { fixture, root, trigger } = render();
    const edit = () => { fixture.componentRef.setInput('photo', makePhoto({ path: '/shot.jpg' })); fixture.detectChanges(); };
    related().flush(alone); fixture.detectChanges();
    logical().flush(versionGroup); fixture.detectChanges();
    trigger().click(); fixture.detectChanges();
    logical().flush(versionGroup); fixture.detectChanges();
    edit(); related().flush(alone); fixture.detectChanges();
    http.match(request => request.url.startsWith('/api/logical_assets/by-photo')).forEach(request => request.flush({ ...versionGroup, asset: null })); fixture.detectChanges();
    expect(root.querySelector('mat-expansion-panel')).toBeNull();
    edit();
    http.expectNone('/api/photo/related_files?path=/shot.jpg');
  });

  it('asks for the version group of each photo anew and drops the read of the one left behind', () => {
    const { fixture, root } = render();
    const show = (path: string) => { fixture.componentRef.setInput('photo', makePhoto({ path })); fixture.detectChanges(); };
    related().flush(alone); fixture.detectChanges();
    const left = logical();
    show('/next.jpg');
    expect(left.cancelled).toBe(true);
    related('/next.jpg').flush(alone); fixture.detectChanges();
    logical('/next.jpg').flush(versionGroup); fixture.detectChanges();
    expect(root.querySelector('mat-expansion-panel')).not.toBeNull();
    show('/last.jpg');
    related('/last.jpg').flush(alone); fixture.detectChanges();
    expect(root.querySelector('mat-expansion-panel')).toBeNull();
    logical('/last.jpg').flush({ ...versionGroup, asset: null }); fixture.detectChanges();
    expect(root.querySelector('mat-expansion-panel')).toBeNull();
  });

  it('reads again after an edit of the photo only once the section is open', () => {
    const { fixture, root, trigger } = render();
    related().flush(response); fixture.detectChanges();
    const edit = () => { fixture.componentRef.setInput('photo', makePhoto({ path: '/shot.jpg' })); fixture.detectChanges(); };
    edit(); http.expectNone('/api/photo/related_files?path=/shot.jpg');
    trigger().click(); fixture.detectChanges();
    related().flush({ ...response, files: [primary, response.files[1]] }); fixture.detectChanges();
    expect(root.querySelectorAll('li')).toHaveLength(1); expect(isOpen(root)).toBe(true);
    edit();
    const reread = related();
    expect(root.querySelector('mat-expansion-panel'), 'the section stays while it is read again').not.toBeNull();
    reread.flush(response); fixture.detectChanges();
    expect(root.querySelectorAll('li')).toHaveLength(2);
  });

  it('cancels obsolete photo reads and offers a fresh retry for an offline result or HTTP failure', () => {
    const { fixture, root, trigger } = render();
    const old = related();
    fixture.componentRef.setInput('photo', makePhoto({ path: '/next.jpg' })); fixture.detectChanges();
    expect(old.cancelled).toBe(true);
    related('/next.jpg').flush({ ...response, inventory_state: 'unavailable', files: [{ ...primary, state: 'missing' }] });
    fixture.detectChanges();
    trigger().click(); fixture.detectChanges();
    expect(root.textContent).toContain('related_files.unchecked');
    root.querySelector<HTMLButtonElement>('[data-related-retry]')!.click();
    related('/next.jpg').flush({}, { status: 503, statusText: 'Unavailable' });
    fixture.detectChanges(); expect(root.querySelector('[role="alert"]')).not.toBeNull();
    root.querySelector<HTMLButtonElement>('[data-related-files] button')!.click();
    related('/next.jpg').flush(response); fixture.detectChanges();
    expect(root.textContent).toContain('shot.CR2'); expect(root.querySelector('[role="alert"]')).toBeNull();
  });

  it('clears owner data, holds reads during navigation and reads again after a rotated credential', () => {
    const { fixture, root, trigger } = render();
    related().flush(response); fixture.detectChanges();
    trigger().click(); fixture.detectChanges();
    logical().flush({ asset: null, can_group: false, candidates: [] });
    expect(root.textContent).toContain('shot.CR2');
    auth.status.set(null); fixture.detectChanges();
    expect(root.querySelector('mat-expansion-panel')).toBeNull(); http.expectNone(() => true);
    events.next(new NavigationStart(1, '/persons'));
    auth.status.set({ user_id: 'bob' }); fixture.detectChanges(); http.expectNone(() => true);
    events.next(new NavigationCancel(1, '/persons', 'cancelled')); fixture.detectChanges();
    const request = related();
    auth.token = 'two'; request.flush(response); fixture.detectChanges();
    expect(root.textContent).not.toContain('shot.CR2');
    related().flush(response); fixture.detectChanges();
    expect(isOpen(root)).toBe(false);
    trigger().click(); fixture.detectChanges(); expect(root.textContent).toContain('shot.CR2');
  });

  it('asks again for the version group when its answer arrives under a rotated credential', () => {
    const { fixture, root } = render();
    const alone = { ...response, files: [] };
    related().flush(alone); fixture.detectChanges();
    const group = logical();
    auth.token = 'two'; group.flush(versionGroup); fixture.detectChanges();
    expect(root.querySelector('mat-expansion-panel')).toBeNull();
    related().flush(alone); fixture.detectChanges();
    logical().flush(versionGroup); fixture.detectChanges();
    expect(root.querySelector('mat-expansion-panel')).not.toBeNull();
  });

  it('renders inventory warnings, every candidate label and relays logical changes', () => {
    const { fixture, root, trigger } = render();
    related().flush({ ...response,
      indexed_images_only: true, multiple_raw_candidates: true,
      files: [
        { name: 'shot.jpeg', kind: 'jpeg', state: 'missing', indexed: true, raw_download: false },
        { name: 'shot.jpg.xmp', kind: 'xmp_full', state: 'unavailable', indexed: false, raw_download: false },
        { name: 'fallback.xmp', kind: 'xmp_fallback', state: 'link', indexed: false, raw_download: false },
      ],
    }); fixture.detectChanges();
    trigger().click(); fixture.detectChanges();
    const text = root.textContent!;
    for (const label of ['jpeg', 'missing', 'xmp_full', 'unavailable', 'xmp_fallback', 'link', 'indexed', 'multiple_raw']) {
      expect(text).toContain('related_files.' + label);
    }
    root.querySelector<HTMLButtonElement>('app-context-help button')!.click(); fixture.detectChanges();
    const help = TestBed.inject(OverlayContainer).getContainerElement();
    expect(help.textContent).toContain('related_files.multi_user_scope');
    const emitted = vi.fn(); fixture.componentInstance.logicalApplied.subscribe(emitted);
    const child = fixture.debugElement.query(By.directive(PhotoLogicalAssetComponent)).componentInstance as PhotoLogicalAssetComponent;
    const change = { operation: 'dissolve' as const, assetId: 'a'.repeat(32), primaryPath: null, members: ['/shot.jpg'] };
    child.applied.emit(change);
    expect(emitted).toHaveBeenCalledExactlyOnceWith(change);
  });

  it('labels Adobe ACR and darktable DTDATA files as sidecars', () => {
    const { fixture, root, trigger } = render(); trigger.click(); fixture.detectChanges();
    http.expectOne('/api/photo/related_files?path=/shot.jpg').flush({ ...response, files: [
      { name: 'shot.acr', kind: 'acr', state: 'available', indexed: false, raw_download: false },
      { name: 'shot.jpg.dtdata', kind: 'dtdata', state: 'available', indexed: false, raw_download: false },
    ] }); fixture.detectChanges();
    const rows = [...root.querySelectorAll('li')];
    expect(rows.map(row => row.querySelector('mat-icon')!.textContent)).toEqual(['description', 'description']);
    expect(rows[0].textContent).toContain('related_files.acr');
    expect(rows[1].textContent).toContain('related_files.dtdata');
  });

  it('lists the RAW/JPEG photo inline once the panel opens, with the help icon beside the file list', () => {
    const { fixture, root, trigger } = render();
    related().flush(response); fixture.detectChanges();
    http.expectNone('/api/logical_assets/by-photo?path=/shot.jpg');
    trigger().click(); fixture.detectChanges();
    logical().flush({ asset: null, can_group: false, candidates: [] }); fixture.detectChanges();
    const inline = root.querySelector<HTMLElement>('[data-logical-asset]')!;
    expect(inline.tagName).toBe('SECTION');
    expect(root.querySelector('details, summary')).toBeNull();
    expect(inline.textContent).toContain('logical_assets.title');
    expect(inline.textContent).toContain('logical_assets.no_candidates');
    const help = root.querySelector<HTMLButtonElement>('[data-related-list] app-context-help button')!;
    expect(help.getAttribute('aria-label')).toBe('related_files.help_title');
    expect(help.textContent!.trim()).toBe('help_outline');
  });
});
