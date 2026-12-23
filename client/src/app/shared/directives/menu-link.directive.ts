import { Directive, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MENU_NAVIGATION } from '../../core/services/app-update.service';

/** A main menu link: a `routerLink` whose change of page a waiting app update may use to reload. */
@Directive({
  selector: 'a[appMenuLink]',
  hostDirectives: [{ directive: RouterLink, inputs: ['routerLink: appMenuLink'] }],
})
export class MenuLinkDirective {
  constructor() {
    inject(RouterLink).info = MENU_NAVIGATION;
  }
}
