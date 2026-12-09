import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { I18nService } from '../../core/services/i18n.service';
import { CullFilePreviewComponent, CullItem } from './cull-file-preview.component';

const item = (path: string, extra: Partial<CullItem> = {}): CullItem =>
  ({ path, files: [path], size_bytes: 1000, ...extra });

describe('CullFilePreviewComponent', () => {
  function build(items: CullItem[], canUndo = true) {
    TestBed.configureTestingModule({
      imports: [CullFilePreviewComponent],
      providers: [{ provide: I18nService, useValue: {
        translations: () => ({}),
        locale: signal('en'),
        t: (key: string, vars?: Record<string, string | number>) => `${key} ${JSON.stringify(vars ?? {})}`,
      } }],
    });
    const fixture = TestBed.createComponent(CullFilePreviewComponent);
    fixture.componentRef.setInput('items', items);
    fixture.componentRef.setInput('canUndo', canUndo);
    fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    const tiles = () => [...root.querySelectorAll('li[data-tile]')] as HTMLElement[];
    const button = (key: string) => [...root.querySelectorAll('button')]
      .find(el => el.textContent?.includes(`cull.file_preview.${key}`))!;
    return { fixture, root, tiles, button };
  }

  it('renders 24 photos per page, including the final page and previous', () => {
    const { fixture, root, tiles, button } = build(Array.from({ length: 49 }, (_, n) => item(`/photos/${n}.jpg`)));
    expect(tiles()).toHaveLength(24);
    const url = new URL(root.querySelector('img')!.getAttribute('src')!, 'http://facet.test');
    expect(url.pathname).toBe('/thumbnail');
    expect(Object.fromEntries(url.searchParams)).toEqual({
      path: '/photos/0.jpg', size: '320', v: '3', 'ngsw-bypass': '1', session: expect.stringMatching(/^[a-f0-9]{32}$/),
    });
    expect(button('previous').getAttribute('aria-disabled')).toBe('true');
    button('next').click(); fixture.detectChanges();
    expect(root.querySelector('img')?.alt).toBe('24.jpg');
    button('next').click(); fixture.detectChanges();
    expect(tiles()).toHaveLength(1);
    expect(root.querySelector('img')?.alt).toBe('48.jpg');
    expect(button('next').getAttribute('aria-disabled')).toBe('true');
    expect(root.textContent).toContain('"start":49,"end":49,"total":49');
    button('previous').click(); fixture.detectChanges();
    expect(root.querySelector('img')?.alt).toBe('24.jpg');
  });

  it('shows what identifies each photo: name, capture date, score, category, size and companions', () => {
    const { tiles } = build([item('/p/shot.jpg', {
      files: ['/p/shot.jpg', '/p/shot.CR3', '/p/shot.xmp'], size_bytes: 2_500_000,
      date_taken: '2026:11:01 16:11:28', aggregate: 7.14, category: 'landscape',
    })]);
    const text = tiles()[0].textContent!;
    expect(text).toContain('shot.jpg');
    expect(text).toContain('2026');
    expect(text).toContain('photo_detail.assessment.score');
    expect(text).toContain('7.1');
    expect(text).toContain('category_names.landscape');
    expect(text).toContain('2.5 MB');
    expect(text).toContain('cull.file_preview.companions {"count":2}');
  });

  it('enlarges a photo, lists every file the action touches, and returns focus to its trigger', async () => {
    const { fixture, root, tiles, button } = build([item('/photos/été & #1.jpg', { files: ['/disk/été & #1.jpg', '/disk/été & #1.xmp'] })]);
    const trigger = tiles()[0].querySelector('button') as HTMLButtonElement;
    trigger.click(); fixture.detectChanges();
    await fixture.whenStable();
    expect(document.activeElement).toBe(button('back'));
    const image = root.querySelector('figure img') as HTMLImageElement;
    expect(image.alt).toBe('été & #1.jpg');
    expect(image.getAttribute('src')).toContain('size=1920');
    expect([...root.querySelectorAll('figure [data-files] li')].map(li => li.textContent)).toEqual(['/disk/été & #1.jpg', '/disk/été & #1.xmp']);
    expect(tiles()).toHaveLength(1);
    button('back').click(); fixture.detectChanges();
    expect(root.querySelector('figure')).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });

  it('requests thumbnails by the library identity, not the disk file', () => {
    const { fixture, root, tiles } = build([item('/remote/mapped.jpg', { files: ['/disk/mapped.jpg'] })]);
    const url = new URL(tiles()[0].querySelector('img')!.getAttribute('src')!, 'http://facet.test');
    expect(url.searchParams.get('path')).toBe('/remote/mapped.jpg');
    (tiles()[0].querySelector('button') as HTMLButtonElement).click(); fixture.detectChanges();
    expect(root.querySelector('figure img')?.getAttribute('src')).toContain('path=%2Fremote%2Fmapped.jpg');
    expect(root.querySelector('figure [data-files]')?.textContent).toContain('/disk/mapped.jpg');
  });

  it('says a thumbnail is unavailable instead of showing a broken image', () => {
    const { fixture, tiles } = build([item('/a.jpg'), item('/b.CR3')]);
    tiles()[1].querySelector('img')!.dispatchEvent(new Event('error')); fixture.detectChanges();
    expect(tiles()[1].querySelector('img')).toBeNull();
    expect(tiles()[1].textContent).toContain('cull.file_preview.unavailable');
    expect(tiles()[0].querySelector('img')).not.toBeNull();
  });

  it('says the enlarged photo is unavailable, and tries the next photo again', () => {
    const { fixture, root, tiles } = build([item('/a.jpg'), item('/b.jpg')]);
    (tiles()[0].querySelector('button') as HTMLButtonElement).click(); fixture.detectChanges();
    root.querySelector('figure img')!.dispatchEvent(new Event('error')); fixture.detectChanges();
    expect(root.querySelector('figure img')).toBeNull();
    expect(root.querySelector('figure p[role="status"]')?.textContent).toContain('cull.file_preview.unavailable');
    expect(root.querySelector('figure figcaption')?.textContent).toContain('a.jpg');
    (root.querySelector('button[aria-label="cull.file_preview.next_photo {}"]') as HTMLButtonElement).click(); fixture.detectChanges();
    expect(root.querySelector('figure img')?.getAttribute('alt')).toBe('b.jpg');
    expect(root.querySelector('figure p[role="status"]')).toBeNull();
  });

  it('emits Undo reject for one photo and disables it while that photo is pending', () => {
    const { fixture, tiles } = build([item('/a.jpg'), item('/b.jpg')]);
    const emitted: string[] = [];
    fixture.componentInstance.undoReject.subscribe(path => emitted.push(path));
    const undo = (n: number) => [...tiles()[n].querySelectorAll('button')]
      .find(b => b.textContent?.includes('cull.file_preview.undo_reject'))! as HTMLButtonElement;
    undo(1).click();
    expect(emitted).toEqual(['/b.jpg']);
    fixture.componentRef.setInput('pending', new Set(['/b.jpg'])); fixture.detectChanges();
    expect(undo(1).getAttribute('aria-disabled')).toBe('true');
    expect(undo(0).getAttribute('aria-disabled')).toBeNull();
    undo(1).click();
    expect(emitted).toEqual(['/b.jpg']);
  });

  it('moves focus to the undo button that takes an undone tile\'s place', async () => {
    const { fixture, tiles } = build([item('/a.jpg'), item('/b.jpg'), item('/c.jpg')]);
    fixture.componentRef.setInput('canUndo', true); fixture.detectChanges();
    const undo = (n: number) => [...tiles()[n].querySelectorAll('button')]
      .find(b => b.textContent?.includes('cull.file_preview.undo_reject'))! as HTMLButtonElement;
    undo(1).focus();
    undo(1).click();
    fixture.componentRef.setInput('items', [item('/a.jpg'), item('/c.jpg')]);
    fixture.detectChanges();
    await fixture.whenStable();
    expect(document.activeElement).toBe(undo(1));
    expect(tiles()[1].textContent).toContain('c.jpg');
  });

  it('leaves focus alone after a failed undo, even when a later refresh drops that photo', async () => {
    const { fixture, tiles } = build([item('/a.jpg'), item('/b.jpg'), item('/c.jpg')]);
    fixture.componentRef.setInput('canUndo', true); fixture.detectChanges();
    const undo = (n: number) => [...tiles()[n].querySelectorAll('button')]
      .find(b => b.textContent?.includes('cull.file_preview.undo_reject'))! as HTMLButtonElement;
    undo(1).click();
    fixture.componentRef.setInput('pending', new Set(['/b.jpg'])); fixture.detectChanges();
    fixture.componentRef.setInput('pending', new Set()); fixture.detectChanges(); // failed: the tile stays
    await fixture.whenStable();
    undo(0).focus();
    fixture.componentRef.setInput('items', [item('/a.jpg'), item('/c.jpg')]); fixture.detectChanges();
    await fixture.whenStable();
    expect(document.activeElement).toBe(undo(0));
  });

  it('keeps the enlarged photo when a disabled page button is clicked', () => {
    const { fixture, root, tiles, button } = build(Array.from({ length: 30 }, (_, n) => item(`/p${n}.jpg`)));
    (tiles()[0].querySelector('button') as HTMLButtonElement).click(); fixture.detectChanges();
    button('previous').click(); fixture.detectChanges();
    expect(root.querySelector('figure img')?.getAttribute('alt')).toBe('p0.jpg');
  });

  it('offers no Undo reject when the action is not on rejects', () => {
    const { root } = build([item('/a.jpg')], false);
    expect(root.textContent).not.toContain('cull.file_preview.undo_reject');
  });

  it('keeps the page and the enlarged photo across a refreshed preview, clamped when it shrank', () => {
    const items = Array.from({ length: 30 }, (_, n) => item(`/p${n}.jpg`));
    const { fixture, root, tiles, button } = build(items);
    button('next').click(); fixture.detectChanges();
    (tiles()[0].querySelector('button') as HTMLButtonElement).click(); fixture.detectChanges();
    expect(root.querySelector('figure img')?.getAttribute('alt')).toBe('p24.jpg');
    // An undo elsewhere refreshes the list: same page, same enlarged photo.
    fixture.componentRef.setInput('items', items.filter(i => i.path !== '/p3.jpg')); fixture.detectChanges();
    expect(root.querySelector('figure img')?.getAttribute('alt')).toBe('p24.jpg');
    expect(root.textContent).toContain('"start":25,"end":29,"total":29');
    // The enlarged photo left the list and the list fits on one page now: the
    // nearest remaining photo takes its place.
    fixture.componentRef.setInput('items', items.slice(0, 5)); fixture.detectChanges();
    expect(root.querySelector('figure img')?.getAttribute('alt')).toBe('p4.jpg');
    expect(tiles().map(t => t.querySelector('img')?.alt)).toEqual(['p0.jpg', 'p1.jpg', 'p2.jpg', 'p3.jpg', 'p4.jpg']);
  });

  it('after an undo in the enlarged view, the next photo is shown', () => {
    const items = [item('/a.jpg'), item('/b.jpg'), item('/c.jpg')];
    const { fixture, root, tiles } = build(items);
    (tiles()[1].querySelector('button') as HTMLButtonElement).click(); fixture.detectChanges();
    fixture.componentRef.setInput('items', [items[0], items[2]]); fixture.detectChanges();
    expect(root.querySelector('figure img')?.getAttribute('alt')).toBe('c.jpg');
  });

  it('steps through photos from the enlarged view, across pages, by button and arrow key', () => {
    const { fixture, root, tiles } = build(Array.from({ length: 26 }, (_, n) => item(`/p${n}.jpg`)));
    const iconButton = (key: string) => root.querySelector(`button[aria-label="cull.file_preview.${key} {}"]`) as HTMLButtonElement;
    const shown = () => root.querySelector('figure img')?.getAttribute('alt');
    (tiles()[23].querySelector('button') as HTMLButtonElement).click(); fixture.detectChanges();
    expect(root.textContent).toContain('cull.file_preview.position {"index":24,"total":26}');
    iconButton('next_photo').click(); fixture.detectChanges();
    expect(shown()).toBe('p24.jpg');
    expect(root.textContent).toContain('"start":25,"end":26,"total":26');
    root.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight' })); fixture.detectChanges();
    expect(shown()).toBe('p25.jpg');
    expect(iconButton('next_photo').getAttribute('aria-disabled')).toBe('true');
    root.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft' })); fixture.detectChanges();
    expect(shown()).toBe('p24.jpg');
  });

  it("offers Undo reject in the enlarged view, with the photo's details", () => {
    const { fixture, root, tiles } = build([item('/p/shot.jpg', { date_taken: '2026:11:01 16:11:28', aggregate: 7.14, category: 'landscape' })]);
    const emitted: string[] = [];
    fixture.componentInstance.undoReject.subscribe(path => emitted.push(path));
    (tiles()[0].querySelector('button') as HTMLButtonElement).click(); fixture.detectChanges();
    const caption = root.querySelector('figcaption')!;
    expect(caption.textContent).toContain('7.1');
    expect(caption.textContent).toContain('category_names.landscape');
    ([...caption.querySelectorAll('button')].find(b => b.textContent?.includes('cull.file_preview.undo_reject')) as HTMLButtonElement).click();
    expect(emitted).toEqual(['/p/shot.jpg']);
  });
});
