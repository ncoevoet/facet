import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpContext, HttpParams } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import type { AddonList, McpAccess, McpAccessUpdate, McpTokenCreate, McpTokenCreated, McpTokenList, McpTokenRevoked } from '../api/types';
import { thumbnailUrl, imageUrl, faceThumbnailUrl, personThumbnailUrl } from '../../shared/pipes/thumbnail-url.pipe';
import { SavedFile, attachmentName } from '../../shared/utils/download';

@Injectable({ providedIn: 'root' })
export class ApiService {
  private http = inject(HttpClient);
  private baseUrl = '/api';

  get<T>(path: string, params?: Record<string, string | number | boolean>, context?: HttpContext): Observable<T> {
    let httpParams = new HttpParams();
    if (params) {
      for (const [key, value] of Object.entries(params)) {
        // Empty type is an explicit All photos choice, distinct from the
        // server default used when the key is absent.
        if ((value !== '' || key === 'type') && value !== undefined && value !== null) {
          httpParams = httpParams.set(key, String(value));
        }
      }
    }
    return this.http.get<T>(`${this.baseUrl}${path}`, { params: httpParams, context });
  }

  post<T>(path: string, body?: unknown): Observable<T> {
    return this.http.post<T>(`${this.baseUrl}${path}`, body);
  }

  put<T>(path: string, body?: unknown): Observable<T> {
    return this.http.put<T>(`${this.baseUrl}${path}`, body);
  }

  delete<T>(path: string, body?: unknown): Observable<T> {
    return body
      ? this.http.request<T>('DELETE', `${this.baseUrl}${path}`, { body })
      : this.http.delete<T>(`${this.baseUrl}${path}`);
  }

  /** The caller's agent access tokens (metadata only, never the secret). */
  listMcpTokens(context?: HttpContext): Observable<McpTokenList> {
    return this.get<McpTokenList>('/mcp/tokens', undefined, context);
  }

  /** The installed add-ons, and the folders the server does not accept as one. */
  listAddons(context?: HttpContext): Observable<AddonList> {
    return this.get<AddonList>('/addons', undefined, context);
  }

  /** Mint an agent access token; the response carries the plaintext exactly once. */
  createMcpToken(body: McpTokenCreate): Observable<McpTokenCreated> {
    return this.post<McpTokenCreated>('/mcp/tokens', body);
  }

  revokeMcpToken(id: number): Observable<McpTokenRevoked> {
    return this.delete<McpTokenRevoked>(`/mcp/tokens/${id}`);
  }

  /** Whether assistants may use this account, and whether this session may switch it. */
  getMcpAccess(context?: HttpContext): Observable<McpAccess> {
    return this.get<McpAccess>('/mcp/access', undefined, context);
  }

  setMcpAccess(enabled: boolean): Observable<McpAccess> {
    const body: McpAccessUpdate = { enabled };
    return this.put<McpAccess>('/mcp/access', body);
  }

  /** Get raw response (e.g., for binary thumbnails) */
  getRaw(url: string, context?: HttpContext): Observable<Blob> {
    return this.http.get(url, { responseType: 'blob', context });
  }

  /** Get a file to save, under the name the server gives it: a RAW or a converted copy is not named like its photo. */
  getFile(url: string, context?: HttpContext): Observable<SavedFile> {
    return this.http.get(url, { responseType: 'blob', observe: 'response', context }).pipe(
      map(response => ({ blob: response.body!, name: attachmentName(response.headers.get('Content-Disposition')) })),
    );
  }

  /** Build thumbnail URL */
  thumbnailUrl(path: string, size?: number, revision?: string | null): string {
    return thumbnailUrl(path, size, revision);
  }

  /** Build face thumbnail URL */
  faceThumbnailUrl(faceId: number): string {
    return faceThumbnailUrl(faceId);
  }

  /** Build person thumbnail URL */
  personThumbnailUrl(personId: number): string {
    return personThumbnailUrl(personId);
  }

  /** Build full image URL */
  imageUrl(path: string, revision?: string | null, raw = false): string {
    return imageUrl(path, false, revision, null, raw);
  }

  /** Build a download URL with an optional rendition profile. */
  downloadUrl(path: string, type = 'original', profile = ''): string {
    const params = new URLSearchParams({ path, type });
    if (profile) params.set('profile', profile);
    return `/api/download?${params}`;
  }
}
