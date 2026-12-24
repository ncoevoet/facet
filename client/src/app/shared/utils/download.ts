import { Observable, firstValueFrom } from 'rxjs';

/** A fetched file, and the name the server gave it, if any. */
export interface SavedFile { blob: Blob; name: string | null }

/** The file name in a `Content-Disposition` header. */
export function attachmentName(disposition: string | null): string | null {
  const encoded = disposition?.match(/filename\*=utf-8''([^;]+)/i)?.[1];
  if (encoded) {
    try { return decodeURIComponent(encoded); } catch { return null; }
  }
  return disposition?.match(/filename="([^"]+)"/i)?.[1] ?? null;
}

/** Save an in-memory `Blob` as a client-side file download. */
export function downloadBlob(blob: Blob, filename: string): void {
  const blobUrl = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = blobUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(blobUrl);
}

/** Fetch one file and save it under the server's name, else `filename`; rejects, saving nothing, when the fetch fails. */
export async function downloadFile(file$: Observable<SavedFile>, filename: string): Promise<void> {
  const { blob, name } = await firstValueFrom(file$);
  downloadBlob(blob, name ?? filename);
}
