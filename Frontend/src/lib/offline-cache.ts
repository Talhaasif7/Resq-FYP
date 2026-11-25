import type { z } from "zod";
import { storage } from "./storage";

/**
 * Offline snapshots of public data (verified alerts, shelters), so the last
 * known information is still readable when the network is down (Phase 1 scope).
 * Never store private data (reports under review, SOS, identity) here.
 */
const PREFIX = "resq:offline:";
export const SNAPSHOT_MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;

export type Snapshot<T> = { data: T; savedAt: number };

export function saveSnapshot(key: "feed" | "shelters", data: unknown) {
  storage.set(PREFIX + key, JSON.stringify({ data, savedAt: Date.now() }));
}

export function readSnapshot<T>(
  key: "feed" | "shelters",
  schema: z.ZodType<T>,
  now = Date.now(),
): Snapshot<T> | undefined {
  try {
    const raw = JSON.parse(storage.get(PREFIX + key) || "null") as {
      data?: unknown;
      savedAt?: unknown;
    } | null;
    if (!raw || typeof raw.savedAt !== "number") return undefined;
    if (now - raw.savedAt < 0 || now - raw.savedAt > SNAPSHOT_MAX_AGE_MS) return undefined;
    // Saved data is untrusted like any server payload.
    const parsed = schema.safeParse(raw.data);
    return parsed.success ? { data: parsed.data, savedAt: raw.savedAt } : undefined;
  } catch {
    return undefined;
  }
}
