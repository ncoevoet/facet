import type { TooltipMode } from './gallery-filters.util';
import { isTooltipPlaceAvailable, nextTooltipPlace, TooltipRoom, tooltipRoom } from './tooltip-place.util';

/** The places the shortcut walks through, from `start` until it is back there. */
function walk(start: TooltipMode, room: TooltipRoom): TooltipMode[] {
  const places: TooltipMode[] = [];
  let place = start;
  do {
    place = nextTooltipPlace(place, room);
    places.push(place);
  } while (place !== start && places.length < 9);
  return places;
}

describe('tooltip places', () => {
  it('has room for the bubble with a pointer that hovers, and for the panel in a wide window', () => {
    expect(tooltipRoom({ desktop: true, wide: false, canHover: true })).toEqual({ hover: true, panel: false });
    expect(tooltipRoom({ desktop: true, wide: true, canHover: false })).toEqual({ hover: false, panel: true });
    expect(tooltipRoom({ desktop: false, wide: false, canHover: true })).toEqual({ hover: false, panel: false });
  });

  it('walks hover, click, panel and off where all of them work', () => {
    expect(walk('hover', { hover: true, panel: true })).toEqual(['click', 'panel', 'off', 'hover']);
  });

  it('never reaches the panel where the window is too narrow for it', () => {
    expect(walk('hover', { hover: true, panel: false })).toEqual(['click', 'off', 'hover']);
  });

  it('never reaches hover on a touch screen', () => {
    expect(walk('click', { hover: false, panel: true })).toEqual(['panel', 'off', 'click']);
    expect(walk('click', { hover: false, panel: false })).toEqual(['off', 'click']);
  });

  it('leaves a place the window no longer shows', () => {
    expect(nextTooltipPlace('panel', { hover: true, panel: false })).toBe('off');
    expect(nextTooltipPlace('hover', { hover: false, panel: false })).toBe('click');
  });

  it('makes click and off available everywhere', () => {
    const nothing = { hover: false, panel: false };
    expect((['hover', 'click', 'panel', 'off'] as const).filter(place => isTooltipPlaceAvailable(place, nothing))).toEqual(['click', 'off']);
  });
});
