import { describe, it, expect, vi } from "vitest";
import script from "../../public/resq-sw.js?raw";

function harness(visible = false) {
  type WorkerEvent = { data: { json: () => unknown }; waitUntil: (work: Promise<unknown>) => void };
  const listeners: Record<string, (event: WorkerEvent) => void> = {};
  const showNotification = vi.fn(async () => {});
  const scope = {
    addEventListener: (type: string, handler: (event: WorkerEvent) => void) => {
      listeners[type] = handler;
    },
    registration: { showNotification },
    clients: { matchAll: async () => (visible ? [{ visibilityState: "visible" }] : []) },
  };
  new Function("self", script)(scope);
  return {
    showNotification,
    async push(data: unknown) {
      let work: Promise<unknown> = Promise.resolve();
      listeners.push!({
        data: { json: () => data },
        waitUntil: (value) => {
          work = value;
        },
      });
      await work;
    },
  };
}

describe("native service worker Web Push handling", () => {
  it("shows a background notification for a fresh Web Push payload", async () => {
    const worker = harness();
    await worker.push({
      data: {
        title: "مشق کی اطلاع",
        body: "لاہور",
        event_id: "push-event-001",
        published_at: new Date().toISOString(),
      },
    });
    expect(worker.showNotification).toHaveBeenCalledWith(
      "مشق کی اطلاع",
      expect.objectContaining({ tag: "push-event-001", body: "لاہور" }),
    );
  });
  it("keeps a same-origin target path and rejects external URLs", async () => {
    const worker = harness();
    const fresh = new Date().toISOString();
    await worker.push({
      title: "SOS",
      event_id: "sos-1",
      published_at: fresh,
      url: "/responders/sos",
      severity: "critical",
    });
    await worker.push({
      title: "Alert",
      event_id: "e-2",
      published_at: fresh,
      url: "https://evil.example/",
    });
    await worker.push({
      title: "Alert",
      event_id: "e-3",
      published_at: fresh,
      url: "//evil.example/x",
    });
    // Protocol-relative paths would leave the origin even without a dot.
    await worker.push({
      title: "Alert",
      event_id: "e-4",
      published_at: fresh,
      url: "//intranet/x",
    });
    const targets = worker.showNotification.mock.calls.map(
      (call) =>
        (call as unknown as [string, { data: { url: string }; requireInteraction: boolean }])[1],
    );
    expect(targets.map((item) => item.data.url)).toEqual([
      "/responders/sos",
      "/dashboard",
      "/dashboard",
      "/dashboard",
    ]);
    expect(targets[0]?.requireInteraction).toBe(true);
  });
  it("does not duplicate the foreground WebSocket notification", async () => {
    const worker = harness(true);
    await worker.push({
      data: { title: "Alert", event_id: "event-001", published_at: new Date().toISOString() },
    });
    expect(worker.showNotification).not.toHaveBeenCalled();
  });
  it("rejects malformed or stale messages", async () => {
    const worker = harness();
    await worker.push({
      data: { title: "Alert", event_id: "event-001", published_at: "2000-01-01T00:00:00Z" },
    });
    await worker.push({ arbitrary: "payload" });
    expect(worker.showNotification).not.toHaveBeenCalled();
  });
});
