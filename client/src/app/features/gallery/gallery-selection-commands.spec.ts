import { I18N } from '../../core/i18n/keys';
import { MAX_REFRESH_PATHS } from '../../core/services/photo-actions.service';
import type { GalleryActionsSheetData } from './gallery-actions-sheet.component';
import { selectionCommands } from './gallery-selection-commands';

describe('selectionCommands', () => {
  const kinds = (data: Partial<GalleryActionsSheetData>) => selectionCommands({
    count: 2, isEdition: true, showAlbums: true, albums: [], downloadProfiles: [], canCompare: true, trashAvailable: true, ...data,
  }).map(command => command.action.kind);

  it('is empty without a selection', () => {
    expect(kinds({ count: 0 })).toEqual([]);
  });

  it('leaves out what cannot run: writes in read-only mode, comparing, a second download', () => {
    expect(kinds({ isEdition: false })).toEqual(['compare', 'invert', 'download', 'copy']);
    expect(kinds({ isEdition: false, canCompare: false, downloading: true })).toEqual(['invert', 'copy']);
  });

  it('gives every line of edition mode its action, in order', () => {
    const { selection } = I18N.gallery;
    const lines = selectionCommands({
      count: 2, isEdition: true, showAlbums: true, albums: [], downloadProfiles: ['Print'], canCompare: true, trashAvailable: true,
    });
    expect(lines.map(({ labelKey, action }) => [labelKey, action])).toEqual([
      [I18N.review.keep, { kind: 'review', decision: 'kept' }],
      [selection.reject, { kind: 'reject' }],
      [selection.favorite, { kind: 'favorite' }],
      [I18N.review.reset, { kind: 'review', decision: 'undecided' }],
      [selection.rate, { kind: 'rate', rating: 1 }],
      [selection.rate, { kind: 'rate', rating: 2 }],
      [selection.rate, { kind: 'rate', rating: 3 }],
      [selection.rate, { kind: 'rate', rating: 4 }],
      [selection.rate, { kind: 'rate', rating: 5 }],
      [selection.clear_rating, { kind: 'rate', rating: 0 }],
      [selection.compare, { kind: 'compare' }],
      [selection.invert, { kind: 'invert' }],
      [selection.mark_panorama, { kind: 'mark-panorama', sequenceKind: 'panorama' }],
      [selection.mark_hdr_panorama, { kind: 'mark-panorama', sequenceKind: 'hdr_panorama' }],
      [selection.mark_bracket, { kind: 'mark-panorama', sequenceKind: 'bracket' }],
      [I18N.capture_date.title, { kind: 'capture-date' }],
      [I18N.photo_detail.gps.batch_title, { kind: 'gps' }],
      [selection.download, { kind: 'download', type: 'original' }],
      [selection.download, { kind: 'download', type: 'darktable', profile: 'Print' }],
      [selection.download, { kind: 'download', type: 'raw' }],
      [selection.copy_filenames, { kind: 'copy' }],
      [I18N.export.action, { kind: 'export' }],
      [I18N.cull.action, { kind: 'cull' }],
      [I18N.photo_refresh.title, { kind: 'refresh' }],
      [I18N.photo_detail.remove_catalog.action, { kind: 'remove-catalog' }],
      [I18N.cull.delete_action, { kind: 'delete' }],
    ]);
  });

  it('needs an explicit selection to remove, delete or refresh, and a bounded one to refresh', () => {
    const explicit = ['remove-catalog', 'delete', 'refresh'] as const;
    expect(kinds({})).toEqual(expect.arrayContaining([...explicit]));
    expect(kinds({ viewScoped: true }).filter(kind => (explicit as readonly string[]).includes(kind))).toEqual([]);
    expect(kinds({ trashAvailable: false })).not.toContain('delete');
    expect(kinds({ count: MAX_REFRESH_PATHS + 1 })).not.toContain('refresh');
  });

  it('names the stars and the download profile next to the action', () => {
    const lines = selectionCommands({
      count: 1, isEdition: true, showAlbums: false, albums: [], downloadProfiles: ['Print'], canCompare: false, trashAvailable: false,
    });
    expect(lines.filter(line => line.labelKey === I18N.gallery.selection.rate).map(line => line.detail)).toEqual(['1★', '2★', '3★', '4★', '5★']);
    expect(lines.filter(line => line.action.kind === 'download').map(line => line.detail)).toEqual([undefined, 'Print', 'RAW']);
  });
});
