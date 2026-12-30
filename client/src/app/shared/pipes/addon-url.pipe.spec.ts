import { AddonUrlPipe } from './addon-url.pipe';

describe('AddonUrlPipe', () => {
  const pipe = new AddonUrlPipe();

  it.each([
    '/photos/été 2025/a&b=c#1?.jpg',
    '\\\\server\\share\\100% photo+1.cr3',
  ])('hands %s over unchanged', path => {
    const url = new URL(pipe.transform('http://127.0.0.1:5072/', 'fr', path));

    expect(url.searchParams.get('path')).toBe(path);
    expect(url.searchParams.get('lang')).toBe('fr');
    expect(url.href).not.toContain('+');
    expect(url.origin + url.pathname).toBe('http://127.0.0.1:5072/');
  });

  it('opens the page itself when there is no photo', () => {
    expect(pipe.transform('https://addon.example/app', 'de')).toBe('https://addon.example/app?lang=de');
  });
});
