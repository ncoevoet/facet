import { CountSuffixPipe } from './count-suffix.pipe';

describe('CountSuffixPipe', () => {
  it('shows a count, also zero, and leaves out an unknown one', () => {
    const pipe = new CountSuffixPipe();
    expect(pipe.transform(12)).toBe(' (12)');
    expect(pipe.transform(0)).toBe(' (0)');
    expect(pipe.transform(null)).toBe('');
  });
});
