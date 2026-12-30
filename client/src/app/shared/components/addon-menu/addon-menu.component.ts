import { ChangeDetectionStrategy, Component, inject, input, viewChild } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { MatMenu, MatMenuModule } from '@angular/material/menu';
import { AddonsService } from '../../../core/services/addons.service';
import { I18nService } from '../../../core/services/i18n.service';
import { AddonUrlPipe } from '../../pipes/addon-url.pipe';

/**
 * The menu behind every "Open in…": one link per add-on with a page of its own, which gets the path of the
 * photo. Offer the trigger only while `AddonsService.pages()` holds one.
 */
@Component({
  selector: 'app-addon-menu',
  exportAs: 'addonMenu',
  imports: [MatMenuModule, MatIconModule, AddonUrlPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <mat-menu>
      @for (addon of addons.pages(); track addon.id) {
        <a mat-menu-item [href]="addon.page | addonUrl: locale() : path()" target="_blank" rel="noopener noreferrer" [attr.data-addon-link]="addon.id">
          <mat-icon>open_in_new</mat-icon>
          <span>{{ addon.name }}</span>
        </a>
      }
    </mat-menu>
  `,
})
export class AddonMenuComponent {
  protected readonly addons = inject(AddonsService);
  protected readonly locale = inject(I18nService).locale;

  readonly path = input.required<string>();
  readonly menu = viewChild.required(MatMenu);
}
