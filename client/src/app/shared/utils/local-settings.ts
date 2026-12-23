/** Use browser storage when available and keep refused writes in this tab. */
const temporaryValues = new Map<string, string | null>();

/** Credentials that need to stay synchronized with other tabs require a successful write. */
export function setPersistentLocalItem(key: string, value: string): void {
  localStorage.setItem(key, value);
  temporaryValues.delete(key);
}

export const localSettings = {
  getItem(key: string): string | null {
    if (temporaryValues.has(key)) return temporaryValues.get(key) ?? null;
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  },

  setItem(key: string, value: string): void {
    try {
      setPersistentLocalItem(key, value);
    } catch {
      temporaryValues.set(key, value);
    }
  },

  removeItem(key: string): void {
    try {
      localStorage.removeItem(key);
      temporaryValues.delete(key);
    } catch {
      temporaryValues.set(key, null);
    }
  },

  acceptStorageEvent(event: StorageEvent): boolean {
    try {
      if (event.storageArea && event.storageArea !== localStorage) return false;
    } catch {
      return false;
    }
    if (event.key === null) temporaryValues.clear();
    else temporaryValues.delete(event.key);
    return true;
  },
};
