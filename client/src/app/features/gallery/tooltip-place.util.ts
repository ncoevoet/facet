import { I18N } from '../../core/i18n/keys';
import type { TooltipMode } from './gallery-filters.util';

export const TOOLTIP_PLACE_LABELS: Record<TooltipMode, string> = {
  hover: I18N.gallery.tooltip_mode.hover,
  click: I18N.gallery.tooltip_mode.click,
  panel: I18N.gallery.tooltip_mode.panel,
  off: I18N.gallery.tooltip_mode.off,
};

/** What the window and the pointer allow. */
export interface TooltipRoom {
  /** The pointer can hover, and the window is wide enough for the floating bubble. */
  hover: boolean;
  /** The window is wide enough for the docked panel. */
  panel: boolean;
}

export function isTooltipPlaceAvailable(place: TooltipMode, room: TooltipRoom): boolean {
  return (place !== 'hover' || room.hover) && (place !== 'panel' || room.panel);
}

/** The order the shortcut walks. */
const TOOLTIP_CYCLE: readonly TooltipMode[] = ['hover', 'click', 'panel', 'off'];

/** The place after `current`, passing over the ones this window cannot show. */
export function nextTooltipPlace(current: TooltipMode, room: TooltipRoom): TooltipMode {
  const at = TOOLTIP_CYCLE.indexOf(current);
  const following = [...TOOLTIP_CYCLE.slice(at + 1), ...TOOLTIP_CYCLE.slice(0, at + 1)];
  return following.find(place => isTooltipPlaceAvailable(place, room)) ?? 'off';
}
