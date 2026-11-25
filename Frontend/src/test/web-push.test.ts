import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.fn();
vi.mock("@/lib/api", () => ({ api: (...args: unknown[]) => api(...args) }));

const serverKey =
  "BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuBkr3qBUYIHBQFLXYp5Nksh8U";
const subscriptionJson = {
  endpoint: "https://fcm.googleapis.com/fcm/send/browser-subscription",
  expirationTime: null,
  keys: { p256dh: "p256dh-key", auth: "auth-secret" },
};

function installBrowser(existingKey?: Uint8Array) {
  const unsubscribe = vi.fn(async () => true);
  const existing = existingKey
    ? {
        options: { applicationServerKey: existingKey.buffer },
        toJSON: () => subscriptionJson,
        unsubscribe,
      }
    : null;
  const subscribe = vi.fn(async () => ({ toJSON: () => subscriptionJson, unsubscribe }));
  const registration = {
    pushManager: { getSubscription: vi.fn(async () => existing), subscribe },
    showNotification: vi.fn(),
  };
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: {
      register: vi.fn(async () => registration),
      ready: Promise.resolve(registration),
      getRegistration: vi.fn(async () => registration),
    },
  });
  vi.stubGlobal("Notification", {
    requestPermission: vi.fn(async () => "granted"),
    permission: "granted",
  });
  vi.stubGlobal("isSecureContext", true);
  return { subscribe, unsubscribe };
}

describe("standard Web Push device alerts", () => {
  beforeEach(() => {
    vi.resetModules();
    api.mockReset();
  });
  afterEach(() => vi.unstubAllGlobals());

  it("decodes the base64url VAPID key into the 65-byte P-256 point", async () => {
    const { decodeVapidKey } = await import("@/lib/emergency-notifications");
    const key = decodeVapidKey(serverKey);
    expect(key).toHaveLength(65);
    expect(key[0]).toBe(4);
  });

  it("subscribes with the server key and registers only the endpoint and keys", async () => {
    const { subscribe } = installBrowser();
    api.mockImplementation(async (path: string) =>
      path === "/notifications/config" ? { available: true, vapid_key: serverKey } : undefined,
    );
    const { enableDeviceAlerts } = await import("@/lib/emergency-notifications");
    await expect(enableDeviceAlerts("ur", true, "user-1")).resolves.toBe(true);
    expect(subscribe).toHaveBeenCalledWith(
      expect.objectContaining({
        userVisibleOnly: true,
        applicationServerKey: expect.any(Uint8Array),
      }),
    );
    const [, , options] = api.mock.calls.find(([path]) => path === "/notifications/device")!;
    expect(JSON.parse(options.body)).toEqual({
      subscription: { endpoint: subscriptionJson.endpoint, keys: subscriptionJson.keys },
      language: "ur",
    });
  });

  it("replaces a subscription created with a rotated server key", async () => {
    const { subscribe, unsubscribe } = installBrowser(new Uint8Array(65).fill(9));
    api.mockImplementation(async (path: string) =>
      path === "/notifications/config" ? { available: true, vapid_key: serverKey } : undefined,
    );
    const { enableDeviceAlerts } = await import("@/lib/emergency-notifications");
    await enableDeviceAlerts("en", true, "user-1");
    expect(unsubscribe).toHaveBeenCalled();
    expect(subscribe).toHaveBeenCalled();
  });

  it("falls back to local alerts when the server has no VAPID keys", async () => {
    const { subscribe } = installBrowser();
    api.mockResolvedValue({ available: false, vapid_key: null });
    const { enableDeviceAlerts } = await import("@/lib/emergency-notifications");
    await expect(enableDeviceAlerts("en", true, "user-1")).resolves.toBe(false);
    expect(subscribe).not.toHaveBeenCalled();
  });
});
