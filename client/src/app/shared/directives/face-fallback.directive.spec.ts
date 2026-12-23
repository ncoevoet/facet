import { Component, Pipe, PipeTransform, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FaceFallbackDirective, PERSON_FALLBACK_SRC } from './face-fallback.directive';

let templateRuns = 0;

/** Impure, so it is called once for every run of the host template. */
@Pipe({ name: 'countRuns', pure: false })
class CountRunsPipe implements PipeTransform {
  transform(value: boolean): boolean {
    templateRuns++;
    return value;
  }
}

@Component({
  imports: [FaceFallbackDirective, CountRunsPipe],
  template: `<img #fallback="appFaceFallback" appFaceFallback [src]="src()" alt="Ann" class="w-8 h-8" />
    <output>{{ fallback.failed() | countRuns }}</output>`,
})
class HostComponent {
  readonly src = signal('/person_thumbnail/1');
}

describe('FaceFallbackDirective', () => {
  let fixture: ComponentFixture<HostComponent>;
  let img: HTMLImageElement;

  const dispatch = async (type: 'error' | 'load') => {
    img.dispatchEvent(new Event(type));
    await fixture.whenStable();
  };
  const failed = () => fixture.nativeElement.querySelector('output').textContent;

  beforeEach(async () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    img = fixture.nativeElement.querySelector('img');
  });

  it('leaves a picture that loads untouched', async () => {
    await dispatch('load');

    expect(img.getAttribute('src')).toBe('/person_thumbnail/1');
    expect(failed()).toBe('false');
  });

  it('swaps a failed picture for the icon, keeping the element, name and classes', async () => {
    await dispatch('error');

    expect(img.getAttribute('src')).toBe(PERSON_FALLBACK_SRC);
    expect(fixture.nativeElement.querySelector('img')).toBe(img);
    expect(img.alt).toBe('Ann');
    expect(img.className).toBe('w-8 h-8');
    expect(failed()).toBe('true');

    await dispatch('load'); // the icon's own load
    expect(failed()).toBe('true');
  });

  it('shows the next picture when the same element gets another src', async () => {
    await dispatch('error');
    fixture.componentInstance.src.set('/person_thumbnail/2');
    await fixture.whenStable();
    await dispatch('load');

    expect(img.getAttribute('src')).toBe('/person_thumbnail/2');
    expect(failed()).toBe('false');

    await dispatch('error');
    expect(img.getAttribute('src')).toBe(PERSON_FALLBACK_SRC);
  });

  it('does not write src again when the icon itself errors', async () => {
    await dispatch('error');
    const write = vi.spyOn(HTMLImageElement.prototype, 'src', 'set');
    onTestFinished(() => { write.mockRestore(); });

    await dispatch('error');

    expect(write).not.toHaveBeenCalled();
  });

  it('runs the template no extra time for pictures that load', async () => {
    const before = templateRuns;

    for (let i = 0; i < 200; i++) await dispatch('load');

    expect(templateRuns).toBe(before);
  });
});
