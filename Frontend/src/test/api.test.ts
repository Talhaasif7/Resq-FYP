import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { z } from "zod";
import { api, ApiError, readSession } from "@/lib/api";
import { storage } from "@/lib/storage";

beforeEach(() => {
  localStorage.clear();
});
afterEach(() => {
  vi.restoreAllMocks();
  storage.remove("resq_session");
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
describe("API trust boundary", () => {
  it("keeps a session usable in memory when persistent storage is blocked", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("Storage blocked");
    });
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("Storage blocked");
    });
    storage.set(
      "resq_session",
      JSON.stringify({
        access_token: "valid-token",
        expires_at: Math.floor(Date.now() / 1000) + 3600,
        user: { id: "citizen", created_at: "2026-01-01" },
      }),
    );
    expect(readSession()?.access_token).toBe("valid-token");
    storage.remove("resq_session");
    expect(readSession()).toBeNull();
  });
  it("rejects malformed successful responses instead of using unchecked data", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(new Response(JSON.stringify({ count: "unexpected" }), { status: 200 })),
    );
    await expect(api("/fixture", z.object({ count: z.number() }))).rejects.toMatchObject({
      status: 502,
    });
  });
  it("returns useful HTTP errors and not raw validation objects", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          new Response(JSON.stringify({ detail: [{ msg: "invalid" }] }), { status: 422 }),
        ),
    );
    await expect(api("/fixture", z.object({}))).rejects.toThrow("Request failed (422).");
  });
  it("expires saved sessions and tolerates corrupt storage", () => {
    storage.set("resq_session", "invalid-json");
    expect(readSession()).toBeNull();
    storage.set(
      "resq_session",
      JSON.stringify({
        access_token: "old",
        expires_at: 1,
        user: { id: "1", created_at: "2026-01-01" },
      }),
    );
    expect(readSession()).toBeNull();
  });
  it("propagates cancellation rather than reporting a network outage", async () => {
    const controller = new AbortController();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(
        (_url: string, options: RequestInit) =>
          new Promise((_resolve, reject) => {
            options.signal?.addEventListener("abort", () =>
              reject(new DOMException("Aborted", "AbortError")),
            );
          }),
      ),
    );
    const promise = api("/fixture", z.object({}), { signal: controller.signal });
    controller.abort();
    await expect(promise).rejects.toMatchObject({ name: "AbortError" });
  });
  it("turns an interrupted connection into an explicit retryable error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(api("/fixture", z.object({}))).rejects.toBeInstanceOf(ApiError);
    await expect(api("/fixture", z.object({}))).rejects.toMatchObject({ status: 0 });
  });
  it("times out a hung request", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(
        (_url: string, options: RequestInit) =>
          new Promise((_resolve, reject) => {
            options.signal?.addEventListener("abort", () =>
              reject(new DOMException("Aborted", "AbortError")),
            );
          }),
      ),
    );
    const assertion = expect(api("/fixture", z.object({}))).rejects.toThrow(
      "The request timed out. Please retry.",
    );
    await vi.advanceTimersByTimeAsync(20000);
    await assertion;
  });
});
