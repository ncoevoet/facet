import { actualPixelsScale, maximumScale, panToPoint, pointAt } from './zoom-math';

describe('zoom math', () => {
  const large = { width: 9000, height: 6000 };
  const box = { width: 1500, height: 1000 };

  it('allows 400% of the actual pixels, and never less than 5x', () => {
    expect(maximumScale(large, box, 1)).toBeCloseTo(24, 9);
    expect(maximumScale(large, box, 2)).toBeCloseTo(12, 9);
    expect(maximumScale(large, box, 2)).toBeCloseTo(4 * actualPixelsScale(large, box, 2)!, 9);
    expect(maximumScale({ width: 800, height: 600 }, box, 1)).toBe(5);
    expect(maximumScale(null, box, 1)).toBe(5);
    expect(maximumScale(large, { width: 0, height: 0 }, 1)).toBe(5);
  });

  it('puts actual pixels where one image pixel covers one screen pixel', () => {
    expect(actualPixelsScale(large, box, 1)).toBeCloseTo(6, 9);
    expect(actualPixelsScale(large, box, 1.5)).toBeCloseTo(4, 9);
    expect(actualPixelsScale({ width: 1000, height: 4000 }, box, 1)).toBeCloseTo(4, 9);
    expect(actualPixelsScale(null, box, 1)).toBeNull();
  });

  it('keeps the image point under the cursor still', () => {
    const point = pointAt(200, 1.5, -20);
    const pan = panToPoint(point, 200, 6);
    expect(6 * (point + pan)).toBeCloseTo(200, 9);
    expect(pointAt(200, 6, pan)).toBeCloseTo(point, 9);
  });
});
