import { abortImage } from './abort-image';

describe('abortImage', () => {
  it('clears the source and both handlers', () => {
    const image = new Image();
    image.onload = image.onerror = () => {};
    image.src = 'data:image/gif;base64,R0lGODlhAQABAAAAACw=';
    abortImage(image);
    expect(image.getAttribute('src')).toBe('');
    expect(image.onload).toBeNull();
    expect(image.onerror).toBeNull();
  });
});
