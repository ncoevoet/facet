import { actualPixelsScale, contentRatio, maximumScale, panToPoint, pointAt } from './zoom-math';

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

  it('compares how large Fit draws one picture in two images of it', () => {
    const raw = { width: 6000, height: 4000 };
    const wideBox = { width: 1400, height: 700 }, tallBox = { width: 600, height: 900 };
    // The same picture at another resolution.
    expect(contentRatio(raw, { width: 3000, height: 2000 }, wideBox)).toBeCloseTo(1, 9);
    // A 16:9 crop, at full size and at half, keeps the full width: 1050 px of the RAW, 1244 of the crop.
    for (const crop of [{ width: 6000, height: 3375 }, { width: 3000, height: 1687.5 }]) {
      expect(contentRatio(crop, raw, wideBox)).toBeCloseTo(3375 / 4000, 9);
      expect(contentRatio(raw, crop, wideBox)).toBeCloseTo(4000 / 3375, 9);
    }
    // A square crop keeps the full height: 400 px of the RAW, 600 of the crop.
    expect(contentRatio({ width: 4000, height: 4000 }, raw, tallBox)).toBeCloseTo(400 / 600, 9);
    expect(contentRatio(null, raw, wideBox)).toBe(1);
    expect(contentRatio(raw, null, wideBox)).toBe(1);
    expect(contentRatio(raw, { width: 4000, height: 4000 }, { width: 0, height: 0 })).toBe(1);
  });

  it('keeps the image point under the cursor still', () => {
    const point = pointAt(200, 1.5, -20);
    const pan = panToPoint(point, 200, 6);
    expect(6 * (point + pan)).toBeCloseTo(200, 9);
    expect(pointAt(200, 6, pan)).toBeCloseTo(point, 9);
  });
});
