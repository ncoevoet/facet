import { Directive, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MENU_NAVIGATION } from '../../core/services/app-update.service';

/** Marks every `routerLink` of the template that imports it, the app shell's: a waiting app update
 *  may use the change of page they make to reload. */
// eslint-disable-next-line @angular-eslint/directive-selector -- it adds to the existing routerLink
@Directive({ selector: 'a[routerLink]' })
export class ShellLinkDirective {
  constructor() {
    inject(RouterLink).info = MENU_NAVIGATION;
  }
}
