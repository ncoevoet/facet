import type { components } from '../api/schema';

export type OrganizationEntry = components['schemas']['OrganizationEntry'];
export type OrganizationHistory = components['schemas']['OrganizationHistory'];
export type OrganizationRevert = components['schemas']['OrganizationRevert'];
export type OrganizationStep = components['schemas']['OrganizationStep'];

/** The `organization_history.*` text for a restore the server refused, or null for any other failure. */
export function revertRefusal(failure: unknown): 'conflict' | 'too_large' | 'unavailable' | null {
  const { status, error } = (failure ?? {}) as { status?: number; error?: { detail?: unknown } | null };
  if (status === 409) return error?.detail === 'too_large' ? 'too_large' : 'conflict';
  return status === 404 ? 'unavailable' : null;
}
