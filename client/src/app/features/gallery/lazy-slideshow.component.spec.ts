import { InteractivityChecker } from '@angular/cdk/a11y';
import { signal } from '@angular/core';
import { DeferBlockBehavior, DeferBlockState, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { I18nService } from '../../core/services/i18n.service';
import { makePhoto } from '../../../testing/photo.fixture';
import { LazySlideshowComponent } from './lazy-slideshow.component';
import { SlideshowComponent } from './slideshow.component';
import { underDialog } from '../../../testing/layer.fixture';

describe('LazySlideshowComponent', () => {
  function create() {
    TestBed.configureTestingModule({
      deferBlockBehavior: DeferBlockBehavior.Manual,
      providers: [{ provide: I18nService, useValue: { t: (key: string) => key, translations: signal({}), locale: signal('en') } }],
    });
    const fixture = TestBed.createComponent(LazySlideshowComponent);
    const closed = vi.fn(), loadMore = vi.fn();
    fixture.componentInstance.closed.subscribe(closed);
    fixture.componentInstance.loadMore.subscribe(loadMore);
    const show = async (state: DeferBlockState) => (await fixture.getDeferBlocks())[0].render(state);
    return { fixture, closed, loadMore, show };
  }

  it('passes the view through to the slideshow and its events back', async () => {
    const { fixture, closed, loadMore, show } = create();
    fixture.componentRef.setInput('photos', [makePhoto({ path: '/a.jpg' })]);
    fixture.componentRef.setInput('hasMore', true);
    fixture.componentRef.setInput('transitionType', 'kenburns');
    fixture.componentRef.setInput('loading', true);
    await show(DeferBlockState.Complete);
    const slideshow = fixture.debugElement.query(By.directive(SlideshowComponent)).componentInstance as SlideshowComponent;
    expect(slideshow.photos().map(photo => photo.path)).toEqual(['/a.jpg']);
    expect(slideshow.hasMore()).toBe(true);
    expect(slideshow.transitionType()).toBe('kenburns');
    expect(slideshow.loading()).toBe(true);
    slideshow.loadMore.emit();
    slideshow.closed.emit();
    expect(loadMore).toHaveBeenCalledOnce();
    expect(closed).toHaveBeenCalledOnce();
  });

  it('can be closed with its button or Escape while it downloads', async () => {
    const { fixture, closed, show } = create();
    await show(DeferBlockState.Loading);
    const button = (fixture.nativeElement as HTMLElement).querySelector('button');
    expect(button?.getAttribute('aria-label')).toBe('slideshow.close');
    button?.click();
    expect(closed).toHaveBeenCalledTimes(1);
    underDialog(() => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })));
    expect(closed).toHaveBeenCalledTimes(1);
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    expect(closed).toHaveBeenCalledTimes(2);
  });

  it.each([
    { outcome: 'opened', state: DeferBlockState.Complete, focused: '[role="dialog"]' },
    { outcome: 'failed', state: DeferBlockState.Error, focused: '[role="alert"] button' },
  ])('holds the focus while it downloads and once it $outcome, and gives it back on close', async ({ state, focused }) => {
    const { fixture, show } = create();
    // jsdom lays nothing out, so the CDK takes every element for a hidden one.
    vi.spyOn(TestBed.inject(InteractivityChecker), 'isVisible').mockReturnValue(true);
    const host = fixture.nativeElement as HTMLElement;
    const opener = document.body.appendChild(document.createElement('button'));
    try {
      opener.focus();
      await show(DeferBlockState.Loading);
      expect(document.activeElement?.getAttribute('aria-label')).toBe('slideshow.close');
      await show(state);
      expect(host.querySelector(focused)).not.toBeNull();
      expect(document.activeElement).toBe(host.querySelector(focused));
      fixture.destroy();
      expect(document.activeElement).toBe(opener);
    } finally {
      opener.remove();
    }
  });

  it('leaves Escape to the slideshow once it is loaded', async () => {
    const { closed, show } = create();
    await show(DeferBlockState.Complete);
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    expect(closed).toHaveBeenCalledOnce();
  });

  it('offers a page reload or a way out when the download fails', async () => {
    const { fixture, closed, show } = create();
    await show(DeferBlockState.Error);
    const alert = (fixture.nativeElement as HTMLElement).querySelector('[role="alert"]');
    expect(alert?.textContent).toContain('errors.action_load_failed');
    const reload = vi.spyOn(fixture.componentInstance as unknown as { reload(): void }, 'reload').mockImplementation(() => undefined);
    const [reloadButton, closeButton] = Array.from(alert?.querySelectorAll('button') ?? []);
    expect(reloadButton.textContent).toContain('pwa.reload');
    reloadButton.click();
    expect(reload).toHaveBeenCalledOnce();
    expect(closed).not.toHaveBeenCalled();
    closeButton.click();
    expect(closed).toHaveBeenCalledOnce();
  });
});
