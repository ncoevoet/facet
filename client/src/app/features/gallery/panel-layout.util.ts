/** The gallery's two side panels: the filters and the photo details. */
export type GalleryPanel = 'filters' | 'details';

/** Whether the filters and the photo details are two panels beside the photos, rather than taking turns in the
 *  end drawer: the window is wide enough for the docked details, and the pointer can hover. */
export function panelsSideBySide(wide: boolean, canHover: boolean): boolean {
  return wide && canHover;
}

export const PANEL_DEFAULT_WIDTH_PX = 320;
export const PANEL_MIN_WIDTH_PX = 280;
const FILTERS_MAX_WIDTH_PX = 480;
const DETAILS_MAX_WIDTH_PX = 560;
/** The photos keep at least this much of the row. */
const GRID_MIN_WIDTH_PX = 480;

/**
 * The widest each panel may be in a row of `room` pixels, with the filters asking for `filtersWidth`.
 * The details give way first, down to the minimum, then the filters. A row not measured yet (0) limits nothing.
 */
export function panelLimits(
  room: number, shown: Record<GalleryPanel, boolean>, filtersWidth: number,
): Record<GalleryPanel, number> {
  if (room <= 0) return { filters: FILTERS_MAX_WIDTH_PX, details: DETAILS_MAX_WIDTH_PX };
  const limit = (width: number, max: number) => Math.max(PANEL_MIN_WIDTH_PX, Math.min(width, max));
  const free = room - GRID_MIN_WIDTH_PX;
  const filters = limit(free - (shown.details ? PANEL_MIN_WIDTH_PX : 0), FILTERS_MAX_WIDTH_PX);
  return { filters, details: limit(free - (shown.filters ? limit(filtersWidth, filters) : 0), DETAILS_MAX_WIDTH_PX) };
}
