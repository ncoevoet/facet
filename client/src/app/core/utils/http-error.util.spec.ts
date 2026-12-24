import { HttpErrorResponse } from '@angular/common/http';
import { extractErrorDetail, isLibraryBusyError, metadataRepair, unrestorableDate } from './http-error.util';

describe('extractErrorDetail', () => {
  it('returns a string detail field', () => {
    const error = new HttpErrorResponse({ error: { detail: 'target_dir is not an allowed export location' } });
    expect(extractErrorDetail(error)).toBe('target_dir is not an allowed export location');
  });

  it('falls back to a string message field when detail is absent', () => {
    const error = new HttpErrorResponse({ error: { message: 'something went wrong' } });
    expect(extractErrorDetail(error)).toBe('something went wrong');
  });

  it('prefers detail over message when both are present', () => {
    const error = new HttpErrorResponse({ error: { detail: 'the detail', message: 'the message' } });
    expect(extractErrorDetail(error)).toBe('the detail');
  });

  it('ignores a non-string detail (FastAPI validation error list)', () => {
    const error = new HttpErrorResponse({ error: { detail: [{ loc: ['body', 'target_dir'], msg: 'field required' }] } });
    expect(extractErrorDetail(error)).toBeUndefined();
  });

  it('ignores an object detail', () => {
    const error = new HttpErrorResponse({ error: { detail: { nested: true } } });
    expect(extractErrorDetail(error)).toBeUndefined();
  });

  it('returns undefined when there is no error body', () => {
    expect(extractErrorDetail(new HttpErrorResponse({}))).toBeUndefined();
  });

  it('returns undefined for a plain Error with no .error property', () => {
    expect(extractErrorDetail(new Error('boom'))).toBeUndefined();
  });

  it('returns undefined for null/undefined input', () => {
    expect(extractErrorDetail(null)).toBeUndefined();
    expect(extractErrorDetail(undefined)).toBeUndefined();
  });

  it('caps a pathological detail length', () => {
    const long = 'x'.repeat(1000);
    const error = new HttpErrorResponse({ error: { detail: long } });
    const result = extractErrorDetail(error);
    expect(result!.length).toBeLessThan(400);
    expect(result!.endsWith('…')).toBe(true);
  });
});

describe('unrestorableDate', () => {
  it('returns the refusal with its date and photo', () => {
    const refusal = { detail: 'English server message', code: 'unrestorable_date', value: 'circa 1950', source_name: 'scan.jpg' };
    expect(unrestorableDate(new HttpErrorResponse({ status: 409, error: refusal }))).toEqual(refusal);
  });

  it('returns undefined for any other failure', () => {
    expect(unrestorableDate(new HttpErrorResponse({ status: 409, error: { detail: 'Preview again' } }))).toBeUndefined();
    expect(unrestorableDate(new HttpErrorResponse({ status: 502, error: '<html>Bad gateway</html>' }))).toBeUndefined();
    expect(unrestorableDate(new HttpErrorResponse({}))).toBeUndefined();
    expect(unrestorableDate(new Error('boom'))).toBeUndefined();
    expect(unrestorableDate(null)).toBeUndefined();
  });
});

describe('metadataRepair', () => {
  it('returns the refusal with its photo, and no other refusal', () => {
    const repair = { detail: 'English server message', code: 'metadata_repair', source_name: 'scan.jpg' };
    const date = { ...repair, code: 'unrestorable_date', value: 'circa 1950' };
    expect(metadataRepair(new HttpErrorResponse({ status: 409, error: repair }))).toEqual(repair);
    expect(unrestorableDate(new HttpErrorResponse({ status: 409, error: repair }))).toBeUndefined();
    expect(metadataRepair(new HttpErrorResponse({ status: 409, error: date }))).toBeUndefined();
    expect(metadataRepair(null)).toBeUndefined();
  });
});

describe('isLibraryBusyError', () => {
  it('matches the server 503 library_busy', () => {
    const error = new HttpErrorResponse({ status: 503, error: { detail: 'library_busy' } });
    expect(isLibraryBusyError(error)).toBe(true);
  });

  it('does not match another 503, or library_busy under another status', () => {
    expect(isLibraryBusyError(new HttpErrorResponse({ status: 503, error: { detail: 'Service unavailable' } }))).toBe(false);
    expect(isLibraryBusyError(new HttpErrorResponse({ status: 503 }))).toBe(false);
    expect(isLibraryBusyError(new HttpErrorResponse({ status: 500, error: { detail: 'library_busy' } }))).toBe(false);
    expect(isLibraryBusyError(null)).toBe(false);
  });
});
