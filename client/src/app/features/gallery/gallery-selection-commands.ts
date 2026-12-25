import { I18N } from '../../core/i18n/keys';
import { SEQUENCE_KIND_ICONS } from '../../shared/pipes/sequence-kind.pipe';
import type { GalleryActionsSheetData, SheetAction } from './gallery-actions-sheet.component';
import { refreshBlockedReason } from './gallery-selection-actions';

/** An action on the selection, as a line of the command palette. */
export interface SelectionCommand {
  labelKey: string;
  icon: string;
  action: SheetAction;
  detail?: string;
}

/** The actions of the selection bar and its Actions menu that can run now. Select all, Stack, Add to
 *  album and Edit tags are not among them: they have a key, so the page lists them from the registry. */
export function selectionCommands(data: GalleryActionsSheetData): SelectionCommand[] {
  const lines: SelectionCommand[] = [];
  const add = (labelKey: string, icon: string, action: SheetAction, detail?: string) => {
    lines.push({ labelKey, icon, action, detail });
  };
  const labels = I18N.gallery.selection;
  if (!data.count) return lines;
  if (data.isEdition) {
    add(I18N.review.keep, 'check_circle', { kind: 'review', decision: 'kept' });
    add(labels.reject, 'thumb_down', { kind: 'reject' });
    add(labels.favorite, 'favorite', { kind: 'favorite' });
    add(I18N.review.reset, 'restart_alt', { kind: 'review', decision: 'undecided' });
    for (const rating of [1, 2, 3, 4, 5]) add(labels.rate, 'star', { kind: 'rate', rating }, `${rating}★`);
    add(labels.clear_rating, 'star_outline', { kind: 'rate', rating: 0 });
  }
  if (data.canCompare) add(labels.compare, 'compare', { kind: 'compare' });
  add(labels.invert, 'flip', { kind: 'invert' });
  if (data.isEdition) {
    add(labels.mark_panorama, SEQUENCE_KIND_ICONS['panorama'], { kind: 'mark-panorama', sequenceKind: 'panorama' });
    add(labels.mark_hdr_panorama, SEQUENCE_KIND_ICONS['hdr_panorama'], { kind: 'mark-panorama', sequenceKind: 'hdr_panorama' });
    add(labels.mark_bracket, SEQUENCE_KIND_ICONS['bracket'], { kind: 'mark-panorama', sequenceKind: 'bracket' });
    add(I18N.capture_date.title, 'edit_calendar', { kind: 'capture-date' });
    add(I18N.photo_detail.gps.batch_title, 'location_on', { kind: 'gps' });
  }
  if (!data.downloading) {
    add(labels.download, 'download', { kind: 'download', type: 'original' });
    for (const profile of data.downloadProfiles) add(labels.download, 'photo_filter', { kind: 'download', type: 'darktable', profile }, profile);
    if (data.downloadProfiles.length) add(labels.download, 'raw_on', { kind: 'download', type: 'raw' }, 'RAW');
  }
  add(labels.copy_filenames, 'content_copy', { kind: 'copy' });
  if (data.isEdition) {
    add(I18N.export.action, 'drive_file_move', { kind: 'export' });
    add(I18N.cull.action, 'move_to_inbox', { kind: 'cull' });
    if (!refreshBlockedReason(!!data.viewScoped, data.count)) add(I18N.photo_refresh.title, 'refresh', { kind: 'refresh' });
    if (!data.viewScoped) add(I18N.photo_detail.remove_catalog.action, 'hide_image', { kind: 'remove-catalog' });
    if (!data.viewScoped && data.trashAvailable) add(I18N.cull.delete_action, 'delete', { kind: 'delete' });
  }
  return lines;
}
