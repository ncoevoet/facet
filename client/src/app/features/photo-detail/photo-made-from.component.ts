import { ChangeDetectionStrategy, Component, computed, output } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import type { MadeFromResponse } from '../../core/api/types';
import { I18N } from '../../core/i18n/keys';
import { ThumbnailUrlPipe } from '../../shared/pipes/thumbnail-url.pipe';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';
import { PhotoPanelReader } from './photo-panel-reader';

/** The photos a photo was made from, and the photos made from it. Read as soon as the photo shows; renders nothing without either. */
@Component({
  selector: 'app-photo-made-from',
  imports: [MatIconModule, ThumbnailUrlPipe, TranslatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'block min-w-0' },
  template: `
    @for (group of groups(); track group.id) {
      <section [attr.data-made-from]="group.id" class="pt-1" [attr.aria-labelledby]="'photo-' + group.id + '-title'">
        <h2 [id]="'photo-' + group.id + '-title'" class="m-0 mb-2 flex items-center gap-2 text-sm font-medium">
          <mat-icon aria-hidden="true" class="!text-base !w-4 !h-4 !leading-4 opacity-70">{{ group.icon }}</mat-icon>
          {{ group.title | translate:{ count: group.photos.length } }}
        </h2>
        <div class="grid grid-cols-[repeat(auto-fill,minmax(4rem,1fr))] gap-2 lg:grid-cols-5">
          @for (photo of group.photos; track photo.path) {
            <button type="button" class="rounded-lg overflow-hidden aspect-square w-full min-w-0 cursor-pointer hover:opacity-80 transition-opacity"
                    [attr.aria-label]="I18N.photo_detail.set.member_position | translate:{ position: $index + 1, count: group.photos.length }"
                    (click)="opened.emit(photo.path)">
              <img [src]="photo.path | thumbnailUrl:96:photo.preview_revision" alt="" loading="lazy" class="w-full h-full object-cover" />
            </button>
          }
        </div>
      </section>
    }
  `,
})
export class PhotoMadeFromComponent extends PhotoPanelReader<MadeFromResponse> {
  protected readonly endpoint = '/photo/made_from';
  protected readonly I18N = I18N;
  readonly opened = output<string>();
  protected readonly groups = computed(() => {
    const { made_from: sources = [], used_in: made = [] } = this.data() ?? {};
    const text = I18N.photo_detail.made_from;
    return [
      { id: 'sources', icon: 'collections', title: sources.length === 1 ? text.sources : text.sources_plural, photos: sources },
      { id: 'used-in', icon: 'merge', title: made.length === 1 ? text.used_in : text.used_in_plural, photos: made },
    ].filter(group => group.photos.length);
  });

  constructor() {
    super();
    this.readEagerly();
  }
}
