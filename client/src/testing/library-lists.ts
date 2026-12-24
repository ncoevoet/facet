/** Without a folder the lists a fake gallery store shows are the library ones: the same signals. */
export function showLibraryLists(store: object): void {
  const lists = store as Record<string, unknown>;
  for (const [shown, library] of [['shownTypes', 'types'], ['shownCameras', 'cameras'], ['shownLenses', 'lenses'],
    ['shownTags', 'tags'], ['shownAlbumTags', 'albumTags'], ['shownPersons', 'persons'], ['knownPersons', 'persons'], ['shownPatterns', 'patterns'],
    ['shownColorTemps', 'colorTemps'], ['shownHueBuckets', 'hueBuckets']]) lists[shown] = lists[library];
}
