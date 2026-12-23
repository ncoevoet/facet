import { mayGainHdr, needsOriginal } from './photo-preview';

describe('needsOriginal', () => {
  const wide = { path: '/a.jpg', image_width: 6000, image_height: 4000 };
  const tall = { path: '/a.jpg', image_width: 4000, image_height: 6000 };
  const unknown = { path: '/a.jpg', image_width: null, image_height: null };

  it.each([
    ['a wide photo in a wide box', wide, { width: 2400, height: 1600, dpr: 1 }, true],
    ['a wide photo the height keeps small', wide, { width: 2400, height: 1200, dpr: 1 }, false],
    ['exactly the pixels of the preview', wide, { width: 1920, height: 1280, dpr: 1 }, false],
    ['a dense screen', wide, { width: 1000, height: 700, dpr: 2 }, true],
    ['a tall photo in a square box', tall, { width: 2400, height: 2400, dpr: 1 }, true],
    ['a tall photo the height keeps small', tall, { width: 2400, height: 1800, dpr: 1 }, false],
    ['a tall photo the width keeps small', tall, { width: 1200, height: 2400, dpr: 1 }, false],
    ['unknown dimensions in a large box', unknown, { width: 2400, height: 1600, dpr: 1 }, true],
    ['unknown dimensions in a small box', unknown, { width: 900, height: 600, dpr: 1 }, false],
    ['a box that is not laid out', wide, { width: 0, height: 0, dpr: 2 }, false],
    ['a format that can be animated', { ...wide, path: '/a.GIF' }, { width: 900, height: 600, dpr: 1 }, true],
  ])('%s', (_name, photo, box, expected) => {
    expect(needsOriginal(photo, box)).toBe(expected);
  });
});

describe('mayGainHdr', () => {
  afterEach(() => vi.restoreAllMocks());

  it('is true for a JPEG on an HDR screen only', () => {
    expect(mayGainHdr('/a.jpg')).toBe(false);
    vi.spyOn(window, 'matchMedia').mockImplementation(query => ({ matches: query === '(dynamic-range: high)' }) as MediaQueryList);
    expect(['/a.jpg', '/a.JPEG', '/a.heic', '/a.cr3', '/jpg'].map(mayGainHdr)).toEqual([true, true, false, false, false]);
  });
});
