import type { components } from '../api/schema';

export type OrganizationEntry = components['schemas']['OrganizationEntry'];
export type OrganizationHistory = components['schemas']['OrganizationHistory'];
export type OrganizationRevert = components['schemas']['OrganizationRevert'];

/** The `organization_history.*` text for a restore the server refused; any other failure is `error`. */
export const REVERT_ERROR_BY_STATUS: Record<number, 'conflict' | 'unavailable'> = { 409: 'conflict', 404: 'unavailable' };
