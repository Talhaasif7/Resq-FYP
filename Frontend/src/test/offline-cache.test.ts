import { afterEach, expect, it } from "vitest";
import { z } from "zod";
import { readSnapshot, saveSnapshot, SNAPSHOT_MAX_AGE_MS } from "@/lib/offline-cache";

const schema = z.array(z.object({ id: z.string() }));

afterEach(() => localStorage.clear());

it("returns saved public data with its save time", () => {
  saveSnapshot("feed", [{ id: "a" }]);
  const snapshot = readSnapshot("feed", schema);
  expect(snapshot?.data).toEqual([{ id: "a" }]);
  expect(Math.abs(Date.now() - (snapshot?.savedAt ?? 0))).toBeLessThan(1000);
});

it("ignores snapshots older than seven days or from the future", () => {
  saveSnapshot("shelters", [{ id: "a" }]);
  expect(readSnapshot("shelters", schema, Date.now() + SNAPSHOT_MAX_AGE_MS + 1)).toBeUndefined();
  expect(readSnapshot("shelters", schema, Date.now() - 60000)).toBeUndefined();
});

it("rejects saved data that no longer matches the contract", () => {
  localStorage.setItem(
    "resq:offline:feed",
    JSON.stringify({ data: [{ id: 42 }], savedAt: Date.now() }),
  );
  expect(readSnapshot("feed", schema)).toBeUndefined();
  localStorage.setItem("resq:offline:feed", "{not json");
  expect(readSnapshot("feed", schema)).toBeUndefined();
});
