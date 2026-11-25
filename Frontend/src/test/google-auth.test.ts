import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { beginGoogleSignIn, finishGoogleSignIn, GOOGLE_FLOW_KEY } from "@/lib/google-auth";
import { safeReturnPath } from "@/lib/auth-navigation";
import { storage } from "@/lib/storage";

const { webcrypto } = await vi.importActual<{ webcrypto: Crypto }>("node:crypto");

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  vi.stubGlobal("crypto", webcrypto);
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  storage.remove("resq_session");
});

const pending = {
  verifier: "v".repeat(64),
  state: "s".repeat(43),
  returnTo: "/profile",
  createdAt: 0,
};
function savePending(changes = {}) {
  sessionStorage.setItem(
    GOOGLE_FLOW_KEY,
    JSON.stringify({ ...pending, createdAt: Date.now(), ...changes }),
  );
}
function callback(query = "") {
  return `${window.location.origin}/auth/callback?state=${pending.state}&code=single-code${query}`;
}

it("starts Google with a random S256 challenge and tab-scoped verifier, without an existing bearer token", async () => {
  storage.set(
    "resq_session",
    JSON.stringify({
      access_token: "old-session",
      expires_at: Math.floor(Date.now() / 1000) + 3600,
      user: { id: "old", created_at: "2026-01-01" },
    }),
  );
  const fetch = vi.fn().mockImplementation(async (_url: string, init: RequestInit) => {
    const body = JSON.parse(String(init.body)) as {
      state: string;
      redirect_uri: string;
      code_challenge: string;
    };
    expect(new Headers(init.headers).has("Authorization")).toBe(false);
    const record = JSON.parse(sessionStorage.getItem(GOOGLE_FLOW_KEY) || "null") as typeof pending;
    expect(record.verifier.length).toBe(64);
    const digest = await webcrypto.subtle.digest(
      "SHA-256",
      new TextEncoder().encode(record.verifier),
    );
    const encodedDigest = btoa(String.fromCharCode(...new Uint8Array(digest)))
      .replace(/\+/g, "-")
      .replace(/\//g, "_")
      .replace(/=+$/, "");
    expect(body.code_challenge).toBe(encodedDigest);
    expect(String(init.body)).not.toContain(record.verifier);
    const url = new URL("https://accounts.example.test/auth/v1/authorize");
    url.search = new URLSearchParams({
      provider: "google",
      code_challenge: body.code_challenge,
      code_challenge_method: "s256",
      redirect_to: `${body.redirect_uri}?state=${body.state}`,
    }).toString();
    return new Response(JSON.stringify({ url: url.href }));
  });
  vi.stubGlobal("fetch", fetch);
  expect(await beginGoogleSignIn("/profile")).toContain("/auth/v1/authorize?");
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("does not initiate Google when tab storage is unavailable", async () => {
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("Blocked");
  });
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  await expect(beginGoogleSignIn("/profile")).rejects.toMatchObject({ issue: "storage" });
  expect(fetch).not.toHaveBeenCalled();
});

it("rejects missing, mismatched and expired callback transactions before exchange", async () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  await expect(finishGoogleSignIn(callback())).rejects.toMatchObject({ issue: "expired" });
  savePending({ state: "z".repeat(43) });
  await expect(finishGoogleSignIn(callback())).rejects.toMatchObject({ issue: "expired" });
  savePending({ createdAt: Date.now() - 11 * 60 * 1000 });
  await expect(finishGoogleSignIn(callback())).rejects.toMatchObject({ issue: "expired" });
  expect(fetch).not.toHaveBeenCalled();
  expect(sessionStorage.getItem(GOOGLE_FLOW_KEY)).toBeNull();
});

it("handles provider cancellation and clears the transaction without exchanging a code", async () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  savePending();
  await expect(finishGoogleSignIn(callback("&error=access_denied"))).rejects.toMatchObject({
    issue: "cancelled",
  });
  expect(fetch).not.toHaveBeenCalled();
  expect(sessionStorage.getItem(GOOGLE_FLOW_KEY)).toBeNull();
});

it("consumes a successful code once and strips provider and refresh tokens", async () => {
  savePending();
  const fetch = vi.fn().mockResolvedValue(
    new Response(
      JSON.stringify({
        session: {
          access_token: "resq-token",
          expires_in: 3600,
          refresh_token: "private",
          provider_token: "private-google",
          user: { id: "google-user", created_at: "2026-01-01" },
        },
      }),
    ),
  );
  vi.stubGlobal("fetch", fetch);
  const result = await finishGoogleSignIn(callback());
  expect(result.returnTo).toBe("/profile");
  expect(JSON.stringify(result.session)).not.toContain("private");
  expect(JSON.parse(String(fetch.mock.calls[0]?.[1].body))).toEqual({
    auth_code: "single-code",
    code_verifier: pending.verifier,
  });
  await expect(finishGoogleSignIn(callback())).rejects.toMatchObject({ issue: "expired" });
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("rejects an unsafe authorize URL and clears the saved verifier", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(new Response(JSON.stringify({ url: "javascript:alert(1)" }))),
  );
  await expect(beginGoogleSignIn("/profile")).rejects.toMatchObject({ issue: "failed" });
  expect(sessionStorage.getItem(GOOGLE_FLOW_KEY)).toBeNull();
});

it("allows internal return paths and rejects redirects outside the application", () => {
  expect(safeReturnPath("/profile?tab=account#details")).toBe("/profile?tab=account#details");
  for (const path of [
    "https://evil.example",
    "//evil.example",
    "/\\evil.example",
    "/signin",
    "/auth/callback",
  ])
    expect(safeReturnPath(path)).toBe("/dashboard");
});
