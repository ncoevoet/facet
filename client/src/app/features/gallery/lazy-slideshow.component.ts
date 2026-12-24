import { A11yModule } from '@angular/cdk/a11y';
import { ChangeDetectionStrategy, Component, input, output, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { SharedAlbumMediaScope } from '../../shared/utils/shared-album-media';
import { Photo } from '../../shared/models/photo.model';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';
import { isLayerOpen } from '../../shared/utils/keyboard';
import { i18nKeys } from '../../core/i18n/keys';
import { SlideshowComponent } from './slideshow.component';

/** The slideshow, downloaded when one opens rather than with the page that can open it. */
@Component({
  selector: 'app-lazy-slideshow',
  imports: [A11yModule, SlideshowComponent, MatButtonModule, MatIconModule, TranslatePipe],
  host: { '(window:keydown.escape)': 'closeBeforeLoaded()' },
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @defer (on immediate) {
      <app-slideshow
        #slideshow
        [photos]="photos()"
        [hasMore]="hasMore()"
        [loading]="loading()"
        [transitionType]="transitionType()"
        [sharedAlbum]="sharedAlbum()"
        (loadMore)="loadMore.emit()"
        (closed)="closed.emit()" />
    } @loading {
      <div cdkTrapFocus cdkTrapFocusAutoCapture class="fixed inset-0 z-[9999] flex items-start justify-end bg-black p-2 text-white">
        <button mat-icon-button (click)="closed.emit()" [attr.aria-label]="I18N.slideshow.close | translate">
          <mat-icon>close</mat-icon>
        </button>
      </div>
    } @error {
      <div role="alert" cdkTrapFocus cdkTrapFocusAutoCapture class="fixed inset-0 z-[9999] flex flex-col items-center justify-center gap-4 bg-black p-6 text-center text-white">
        <p class="m-0">{{ I18N.errors.action_load_failed | translate }}</p>
        <div class="flex flex-wrap justify-center gap-2">
          <button mat-flat-button (click)="reload()">{{ I18N.pwa.reload | translate }}</button>
          <button mat-stroked-button (click)="closed.emit()">{{ I18N.slideshow.close | translate }}</button>
        </div>
      </div>
    }
  `,
})
export class LazySlideshowComponent {
  protected readonly I18N = i18nKeys();
  readonly photos = input<Photo[]>([]);
  readonly hasMore = input(false);
  readonly loading = input(false);
  readonly transitionType = input('crossfade');
  readonly sharedAlbum = input<SharedAlbumMediaScope | null>(null);
  readonly loadMore = output<void>();
  readonly closed = output<void>();
  /** Found by its template name: naming the class here would put it back in the page's own download. */
  private readonly slideshow = viewChild('slideshow');

  /** Once loaded, the slideshow handles Escape itself. */
  protected closeBeforeLoaded(): void {
    if (!this.slideshow() && !isLayerOpen()) this.closed.emit();
  }

  /** Angular keeps a failed `@defer` download failed for the life of the page: only a reload retries it. */
  protected reload(): void {
    location.reload();
  }
}
