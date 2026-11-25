import { z } from "zod";
import { sessionSchema } from "./contracts";
import { storage } from "./storage";

export const API_URL = (
  import.meta.env.VITE_API_URL || (import.meta.env.PROD ? "/" : "http://localhost:8000")
).replace(/\/$/, "");
export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function readSession() {
  try {
    const result = sessionSchema.safeParse(JSON.parse(storage.get("resq_session") || "null"));
    if (!result.success || !result.data.expires_at || result.data.expires_at * 1000 <= Date.now()) {
      storage.remove("resq_session");
      return null;
    }
    return result.data;
  } catch {
    storage.remove("resq_session");
    return null;
  }
}

export async function api<T>(
  path: string,
  schema: z.ZodType<T, unknown>,
  request: RequestInit & { authenticate?: boolean } = {},
): Promise<T> {
  const { authenticate = true, ...options } = request;
  const controller = new AbortController();
  const abort = () => controller.abort();
  options.signal?.addEventListener("abort", abort, { once: true });
  if (options.signal?.aborted) controller.abort();
  const timeout = window.setTimeout(abort, options.body instanceof FormData ? 90000 : 20000);
  const token = authenticate ? readSession()?.access_token : undefined;
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && !(options.body instanceof FormData))
    headers.set("Content-Type", "application/json");
  const usesSessionToken = !!token && !headers.has("Authorization");
  if (usesSessionToken) headers.set("Authorization", `Bearer ${token}`);
  try {
    const response = await fetch(`${API_URL}${path}`, {
      ...options,
      signal: controller.signal,
      headers,
    });
    const body: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      if (response.status === 401 && usesSessionToken)
        window.dispatchEvent(new Event("resq:session-expired"));
      const detail = z.object({ detail: z.string() }).safeParse(body);
      throw new ApiError(
        detail.success ? detail.data.detail : `Request failed (${response.status}).`,
        response.status,
      );
    }
    const result = schema.safeParse(body);
    if (!result.success)
      throw new ApiError("The service returned an invalid response. Please retry.", 502);
    return result.data;
  } catch (error: unknown) {
    if (error instanceof ApiError) throw error;
    if (options.signal?.aborted) throw new DOMException("Aborted", "AbortError");
    throw new ApiError(
      controller.signal.aborted
        ? "The request timed out. Please retry."
        : "Unable to connect. Check your connection and try again.",
      0,
    );
  } finally {
    window.clearTimeout(timeout);
    options.signal?.removeEventListener("abort", abort);
  }
}
