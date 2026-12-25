import { panelLimits, panelsSideBySide } from './panel-layout.util';

it('puts the panels side by side only in a wide window with a pointer that hovers', () => {
  expect([panelsSideBySide(true, true), panelsSideBySide(true, false), panelsSideBySide(false, true)]).toEqual([true, false, false]);
});

describe('panelLimits', () => {
  const both = { filters: true, details: true };

  it.each([
    // room, stored filters, widest filters, widest details
    [1280, 480, 480, 320],
    [1600, 480, 480, 560],
    [1040, 480, 280, 280],
    [1280, 320, 480, 480],
    [1100, 480, 340, 280],
    [900, 480, 280, 280],
  ])('in %ipx with the filters at %ipx, the filters may take %ipx and the details %ipx', (room, stored, filters, details) => {
    expect(panelLimits(room, both, stored)).toEqual({ filters, details });
  });

  it('gives a panel that is alone everything the grid does not need', () => {
    expect(panelLimits(1000, { filters: false, details: true }, 480)).toEqual({ filters: 280, details: 520 });
    expect(panelLimits(1000, { filters: true, details: false }, 320)).toEqual({ filters: 480, details: 280 });
  });

  it('takes nothing away before the row has been measured', () => {
    expect(panelLimits(0, both, 480)).toEqual({ filters: 480, details: 560 });
  });
});
