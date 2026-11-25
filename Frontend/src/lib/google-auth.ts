import { z } from "zod";
import { api, ApiError } from "./api";
import { sessionSchema } from "./contracts";
import { safeReturnPath } from "./auth-navigation";

export const GOOGLE_FLOW_KEY = "resq_google_oauth";
const FLOW_TTL = 10 * 60 * 1000;
const pendingSchema = z.object({
  verifier: z.string().regex(/^[A-Za-z0-9_-]{43,128}$/),
  state: z.string().regex(/^[A-Za-z0-9_-]{43}$/),
  returnTo: z.string(),
  createdAt: z.number().int(),
});
export const googleErrorKeys = {
  storage: "googleStorageError",
  unavailable: "googleUnavailable",
  cancelled: "googleCancelled",
  expired: "googleExpired",
  failed: "googleFailed",
} as const;
export type GoogleAuthIssue = keyof typeof googleErrorKeys;
export class GoogleAuthError extends Error {
  constructor(public readonly issue: GoogleAuthIssue) {
    super("Google sign-in could not be completed.");
    this.name = "GoogleAuthError";
  }
}

function base64url(bytes: Uint8Array): string {
  return btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}
function forgetPending() {
  try {
    sessionStorage.removeItem(GOOGLE_FLOW_KEY);
  } catch {
    /* no persistent transaction */
  }
}
export function googleIssue(error: unknown): GoogleAuthIssue {
  if (error instanceof GoogleAuthError) return error.issue;
  return error instanceof ApiError && error.status === 503 ? "unavailable" : "failed";
}

export async function beginGoogleSignIn(returnTo: unknown): Promise<string> {
  if (!window.crypto?.subtle) throw new GoogleAuthError("unavailable");
  const verifier = base64url(crypto.getRandomValues(new Uint8Array(48)));
  const state = base64url(crypto.getRandomValues(new Uint8Array(32)));
  const challenge = base64url(
    new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier))),
  );
  const pending = { verifier, state, returnTo: safeReturnPath(returnTo), createdAt: Date.now() };
  const encoded = JSON.stringify(pending);
  try {
    sessionStorage.setItem(GOOGLE_FLOW_KEY, encoded);
    if (sessionStorage.getItem(GOOGLE_FLOW_KEY) !== encoded) throw new Error("Storage unavailable");
  } catch {
    throw new GoogleAuthError("storage");
  }
  try {
    const redirectUri = `${window.location.origin}/auth/callback`;
    const response = await api("/auth/google/start", z.object({ url: z.url() }), {
      method: "POST",
      authenticate: false,
      body: JSON.stringify({ redirect_uri: redirectUri, code_challenge: challenge, state }),
    });
    const target = new URL(response.url);
    const callback = new URL(redirectUri);
    callback.searchParams.set("state", state);
    const secure =
      target.protocol === "https:" ||
      (target.protocol === "http:" && ["localhost", "127.0.0.1"].includes(target.hostname));
    if (
      !secure ||
      target.username ||
      target.password ||
      !target.pathname.endsWith("/auth/v1/authorize") ||
      target.searchParams.get("provider") !== "google" ||
      target.searchParams.get("redirect_to") !== callback.href ||
      target.searchParams.get("code_challenge") !== challenge ||
      target.searchParams.get("code_challenge_method") !== "s256"
    ) {
      throw new GoogleAuthError("failed");
    }
    return target.href;
  } catch (error) {
    forgetPending();
    throw error;
  }
}

export async function finishGoogleSignIn(callbackUrl: string) {
  let saved: unknown;
  try {
    saved = JSON.parse(sessionStorage.getItem(GOOGLE_FLOW_KEY) || "null");
  } catch {
    throw new GoogleAuthError("expired");
  } finally {
    forgetPending();
  }
  const pending = pendingSchema.safeParse(saved);
  const callback = new URL(callbackUrl);
  if (
    !pending.success ||
    callback.searchParams.get("state") !== pending.data.state ||
    Date.now() - pending.data.createdAt > FLOW_TTL ||
    pending.data.createdAt > Date.now()
  ) {
    throw new GoogleAuthError("expired");
  }
  if (
    callback.searchParams.has("error") ||
    new URLSearchParams(callback.hash.slice(1)).has("error")
  ) {
    throw new GoogleAuthError("cancelled");
  }
  const code = callback.searchParams.get("code");
  if (!code || code.length > 2048) throw new GoogleAuthError("expired");
  const result = await api("/auth/google/exchange", z.object({ session: sessionSchema }), {
    method: "POST",
    authenticate: false,
    body: JSON.stringify({ auth_code: code, code_verifier: pending.data.verifier }),
  });
  return { session: result.session, returnTo: safeReturnPath(pending.data.returnTo) };
}
