import { Pipe, PipeTransform } from '@angular/core';
import { AddonPermission } from '../../core/api/types';
import { I18N } from '../../core/i18n/keys';

/** What each permission lets an add-on do. Typed by the server's list, so a new permission without a text does not compile. */
const PERMISSION_LABELS: Record<AddonPermission, string> = {
  'photos.read': I18N.addons.permission.photos_read,
  'gps.write': I18N.addons.permission.gps_write,
  'dates.write': I18N.addons.permission.dates_write,
  'ratings.write': I18N.addons.permission.ratings_write,
  'tags.write': I18N.addons.permission.tags_write,
  'annotations.write': I18N.addons.permission.annotations_write,
  'made_from.write': I18N.addons.permission.made_from_write,
  'captions.write': I18N.addons.permission.captions_write,
  'albums.write': I18N.addons.permission.albums_write,
  'sets.write': I18N.addons.permission.sets_write,
};

/** `permission | addonPermissionLabel | translate`. */
@Pipe({ name: 'addonPermissionLabel', standalone: true })
export class AddonPermissionLabelPipe implements PipeTransform {
  transform(permission: AddonPermission): string {
    return PERMISSION_LABELS[permission];
  }
}
