// Preferences and sessions must also work when browser storage is unavailable.
const fallback = new Map<string, string>();
export const storage = {
  get(key: string): string | null {
    if (fallback.has(key)) return fallback.get(key) ?? null;
    try {
      return localStorage.getItem(key);
    } catch {
      return fallback.get(key) ?? null;
    }
  },
  set(key: string, value: string): void {
    try {
      localStorage.setItem(key, value);
      fallback.delete(key);
    } catch {
      fallback.set(key, value);
    }
  },
  remove(key: string): void {
    fallback.delete(key);
    try {
      localStorage.removeItem(key);
    } catch {
      /* no persistent state */
    }
  },
};
