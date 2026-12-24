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
