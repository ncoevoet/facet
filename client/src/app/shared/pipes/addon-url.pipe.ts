import { Pipe, PipeTransform } from '@angular/core';

/** `addon.page | addonUrl: locale() : photo.path`: the add-on's page, told the viewer's language and the photo, when there is one. */
@Pipe({ name: 'addonUrl', standalone: true })
export class AddonUrlPipe implements PipeTransform {
  transform(page: string, language: string, path?: string): string {
    const photo = path === undefined ? '' : `path=${encodeURIComponent(path)}&`;
    return `${page}?${photo}lang=${encodeURIComponent(language)}`;
  }
}
