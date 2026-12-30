import { computed, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { AuthService } from '../../core/services/auth.service';
import { I18nService } from '../../core/services/i18n.service';
import { makePhoto } from '../../../testing/photo.fixture';
import { PhotoMadeFromComponent } from './photo-made-from.component';

describe('PhotoMadeFromComponent', () => {
  let http: HttpTestingController;
  beforeEach(() => {
    const status = signal({ user_id: 'alice' });
    TestBed.configureTestingModule({
      imports: [PhotoMadeFromComponent],
      providers: [provideHttpClient(), provideHttpClientTesting(),
        { provide: AuthService, useValue: { status, session: computed(() => status().user_id), token: 'one' } },
        { provide: I18nService, useValue: { t: (key: string, vars?: { count?: number }) => `${key}:${vars?.count}`, translations: () => ({}) } }],
    });
    http = TestBed.inject(HttpTestingController);
  });
  afterEach(() => { try { http.verify(); } finally { TestBed.resetTestingModule(); } });

  async function render(reply: object) {
    const fixture = TestBed.createComponent(PhotoMadeFromComponent);
    const opened: string[] = [];
    fixture.componentInstance.opened.subscribe(path => opened.push(path));
    fixture.componentRef.setInput('photo', makePhoto({ path: '/pano.jpg' }));
    fixture.detectChanges();
    await fixture.whenStable();
    http.expectOne('/api/photo/made_from?path=/pano.jpg').flush(reply);
    fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    const group = (id: string) => root.querySelector<HTMLElement>(`[data-made-from="${id}"]`);
    return { root, opened, group };
  }
  const photo = (path: string) => ({ path, preview_revision: 'r1' });

  it('lists the photos it was made from and opens the clicked one', async () => {
    const { opened, group } = await render({ made_from: [photo('/a.jpg'), photo('/b.jpg')], used_in: [] });
    expect(group('used-in')).toBeNull();
    expect(group('sources')!.querySelector('h2')!.textContent).toContain('photo_detail.made_from.sources_plural:2');
    const buttons = group('sources')!.querySelectorAll('button');
    expect([...buttons].map(button => button.querySelector('img')!.src).map(src => /a\.jpg|b\.jpg/.exec(src)?.[0])).toEqual(['a.jpg', 'b.jpg']);
    buttons[1].click();
    expect(opened).toEqual(['/b.jpg']);
  });

  it('lists the photo made from it', async () => {
    const { group } = await render({ made_from: [], used_in: [photo('/made.jpg')] });
    expect(group('sources')).toBeNull();
    expect(group('used-in')!.querySelector('h2')!.textContent).toContain('photo_detail.made_from.used_in:1');
    expect(group('used-in')!.querySelectorAll('button')).toHaveLength(1);
  });

  it('renders nothing for a photo without either', async () => {
    const { root } = await render({ made_from: [], used_in: [] });
    expect(root.querySelector('section')).toBeNull();
  });
});
