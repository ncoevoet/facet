/** One album tag inside the current view, as `GET /api/album_tags/facets` returns it. */
export interface AlbumTagCount {
  tag: string;
  count: number;
}

export interface AlbumTagOption {
  tag: string;
  label: string;
  /** Null for a chosen tag the view's counts do not name (still loading, or no photo left). */
  count: number | null;
}

export interface AlbumTagGroups {
  sets: AlbumTagOption[];
  by: AlbumTagOption[];
}

const PHOTOGRAPHER = /^photographer\[([^\]]+)\]$/;

/** How an album tag reads in a pull-down or filter chip: `lee` for `photographer[lee]`, `opening` for `club/fair/opening`. */
export function albumTagLabel(tag: string): string {
  const m = PHOTOGRAPHER.exec(tag);
  return m ? m[1] : tag.slice(tag.lastIndexOf('/') + 1);
}

/**
 * Split an album's tags into its two filter pull-downs.
 *
 * - **By**: `photographer[<name>]`, labelled with the name. A child under it
 *   (`photographer[kim]/phone`) is a detail of that photographer, not an option.
 * - **Sets**: every other tag that is a leaf, labelled with its last `/` segment.
 *   A tag that is the `/` parent of another one in the view is dropped: it is the
 *   event (`club/fair`), which the album itself already is.
 *
 * A pull-down with a single option says nothing the album does not, so it is left empty,
 * unless it is filtering: a chosen tag always stays listed, so it can be read and cleared.
 */
export function albumTagGroups(tags: readonly AlbumTagCount[], chosen = { album_set: '', photographer: '' }): AlbumTagGroups {
  const names = tags.map(t => t.tag);
  const isParent = (tag: string) => names.some(other => other.startsWith(tag + '/'));
  const by: AlbumTagOption[] = [];
  const sets: AlbumTagOption[] = [];
  for (const t of tags) {
    if (t.tag.startsWith('photographer[')) {
      if (PHOTOGRAPHER.test(t.tag)) by.push({ tag: t.tag, label: albumTagLabel(t.tag), count: t.count });
      continue;
    }
    if (isParent(t.tag)) continue;
    sets.push({ tag: t.tag, label: albumTagLabel(t.tag), count: t.count });
  }
  return { sets: pullDown(sets, chosen.album_set, tags), by: pullDown(by, chosen.photographer, tags) };
}

function pullDown(options: AlbumTagOption[], chosen: string, tags: readonly AlbumTagCount[]): AlbumTagOption[] {
  if (!chosen) return options.length > 1 ? options : [];
  if (options.some(option => option.tag === chosen)) return options;
  return [...options, { tag: chosen, label: albumTagLabel(chosen), count: tags.find(t => t.tag === chosen)?.count ?? null }];
}
