import { z } from "zod";
import { api } from "./api";
import type { EmergencyEvent } from "@/hooks/useEmergencyWebSockets";

/**
 * Closed-app alerts use the standard Web Push API (VAPID). The browser's own
 * push service delivers them; no Firebase or other third-party SDK is loaded.
 */
const configSchema = z.object({
  available: z.boolean(),
  vapid_key: z.string().nullable(),
});
let registration: ServiceWorkerRegistration | undefined;
let subscription: PushSubscriptionJSON | undefined;
let registeredKey = "";

async function worker() {
  if (!("serviceWorker" in navigator)) return undefined;
  registration = await navigator.serviceWorker.register("/resq-sw.js");
  await navigator.serviceWorker.ready;
  return registration;
}

export function decodeVapidKey(value: string) {
  const base64 = (value + "=".repeat((4 - (value.length % 4)) % 4))
    .replace(/-/g, "+")
    .replace(/_/g, "/");
  return Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
}

function sameKey(current: ArrayBuffer | null | undefined, expected: Uint8Array) {
  if (!current) return false;
  const bytes = new Uint8Array(current);
  return (
    bytes.length === expected.length && bytes.every((value, index) => value === expected[index])
  );
}

function serverSubscription(json: PushSubscriptionJSON) {
  return { endpoint: json.endpoint, keys: { p256dh: json.keys?.p256dh, auth: json.keys?.auth } };
}

export type AlertArea = { latitude: number; longitude: number; radius_km: number } | null;

/**
 * Registers this browser for closed-app alerts. Any signed-in user may register,
 * so applicants also learn their review outcome. `area` limits alerts to a radius
 * around a coarse (about 1 km) location; null means nationwide.
 */
export async function enableDeviceAlerts(
  language: "en" | "ur",
  signedIn: boolean,
  userId?: string,
  area: AlertArea = null,
) {
  if (!("Notification" in window) || !window.isSecureContext) throw new Error("unsupported");
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new Error("permission");
  const serviceWorkerRegistration = await worker();
  const config = await api("/notifications/config", configSchema, { authenticate: false });
  if (
    !config.available ||
    !config.vapid_key ||
    !signedIn ||
    !serviceWorkerRegistration?.pushManager
  )
    return false;
  const applicationServerKey = decodeVapidKey(config.vapid_key);
  let current = await serviceWorkerRegistration.pushManager.getSubscription();
  // A rotated server key makes the old subscription undeliverable.
  if (current && !sameKey(current.options.applicationServerKey, applicationServerKey)) {
    await current.unsubscribe();
    current = null;
  }
  current ??= await serviceWorkerRegistration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey,
  });
  subscription = current.toJSON();
  const key = `${userId}:${language}:${subscription.endpoint}:${JSON.stringify(area)}`;
  if (key !== registeredKey) {
    await api("/notifications/device", z.unknown(), {
      method: "POST",
      body: JSON.stringify({
        subscription: serverSubscription(subscription),
        language,
        ...(area ? { area } : {}),
      }),
    });
    registeredKey = key;
  }
  return true;
}

export async function disableDeviceAlerts(language: "en" | "ur") {
  const current =
    "serviceWorker" in navigator && typeof navigator.serviceWorker.getRegistration === "function"
      ? await (
          registration ?? (await navigator.serviceWorker.getRegistration())
        )?.pushManager?.getSubscription()
      : null;
  const json = subscription ?? current?.toJSON();
  try {
    if (json?.endpoint)
      await api("/notifications/device/remove", z.unknown(), {
        method: "POST",
        body: JSON.stringify({ subscription: serverSubscription(json), language }),
      });
  } catch {
    /* Local unsubscribe still works after session/provider expiry. */
  }
  await current?.unsubscribe();
  subscription = undefined;
  registeredKey = "";
}

export async function showLocalAlert(event: EmergencyEvent, language: "en" | "ur") {
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  const alert = event.alert;
  const title = language === "ur" ? alert.titleUr : alert.title;
  const body = language === "ur" ? alert.locationUr : alert.location;
  const options = { body, tag: event.event_id, data: { event_id: event.event_id } };
  if ("serviceWorker" in navigator) {
    const sw = registration ?? (await worker());
    await sw?.showNotification(title, options);
  } else {
    new Notification(title, options);
  }
}
