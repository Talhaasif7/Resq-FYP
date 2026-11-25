import { test, expect, type Page, type WebSocketRoute } from "@playwright/test";

const alert = {
  id: "aa8987d4-53eb-4f31-923f-c84045654619",
  title: "Verified road closure in Lahore",
  titleUr: "لاہور میں سڑک کی بندش کی تصدیق",
  description: "Independent review confirmed the road closure.",
  location: "Lahore",
  locationUr: "لاہور",
  category: "security",
  severity: "critical",
  trustScore: 82,
  verified: true,
  status: "verified",
  createdAt: new Date().toISOString(),
  latitude: 31.52,
  longitude: 74.35,
  source: "community",
};
function event(id = "emergency-event-001") {
  return { type: "alert_published", event_id: id, published_at: new Date().toISOString(), alert };
}
async function setup(page: Page) {
  await page.addInitScript(() => {
    const notes: unknown[] = [];
    const spoken: { text: string; lang: string }[] = [];
    Object.assign(window, { testNotifications: notes, testSpeech: spoken });
    Object.defineProperty(window, "SpeechSynthesisUtterance", {
      configurable: true,
      value: class {
        text: string;
        lang = "";
        voice: unknown;
        constructor(text: string) {
          this.text = text;
        }
      },
    });
    Object.defineProperty(window, "Notification", {
      configurable: true,
      value: class {
        static permission = "default";
        static async requestPermission() {
          this.permission = "granted";
          return "granted";
        }
        constructor(title: string) {
          notes.push(title);
        }
      },
    });
    const registration = {
      showNotification: async (title: string) => {
        notes.push(title);
      },
    };
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: { register: async () => registration, ready: Promise.resolve(registration) },
    });
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: {
        getVoices: () => [
          { lang: "en-PK", name: "English test" },
          { lang: "ur-PK", name: "Urdu test" },
        ],
        speak: (speech: { text: string; lang: string }) =>
          spoken.push({ text: speech.text, lang: speech.lang }),
        cancel: () => {},
        resume: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
      },
    });
    localStorage.setItem("theme", "light");
  });
  await page.route("**/verify/feed**", (route) => route.fulfill({ json: [] }));
  await page.route("**/verify/shelters**", (route) => route.fulfill({ json: [] }));
  await page.route("**/routing/coverage", (route) => route.fulfill({ json: { areas: [] } }));
  await page.route("**/notifications/config", (route) =>
    route.fulfill({ json: { available: false, vapid_key: null } }),
  );
  await page.route("**/*.tile.openstreetmap.org/**", (route) => route.abort());
  await page.routeWebSocket("**/verify/stream", (ws) =>
    ws.send(JSON.stringify({ type: "connected" })),
  );
}

test("critical broadcasts instantly refresh the map/feed, toast, notification and English audio", async ({
  page,
}) => {
  await setup(page);
  let socket: WebSocketRoute | undefined;
  await page.routeWebSocket("**/ws/alerts", (ws) => {
    socket = ws;
    ws.send(JSON.stringify({ type: "connected" }));
  });
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Enable device notifications", exact: true }).click();
  await expect(page.getByText(/Browser notifications are enabled/)).toBeVisible();
  await page.getByRole("button", { name: "Enable critical voice alerts", exact: true }).click();
  // Keep reconciliation consistent with the committed broadcast.
  await page.route("**/verify/feed**", (route) => route.fulfill({ json: [alert] }));
  const started = Date.now();
  socket!.send(JSON.stringify(event()));
  await expect(page.locator(".emergency-toast")).toContainText(alert.title, { timeout: 3000 });
  expect(Date.now() - started).toBeLessThan(3000);
  await expect(page.locator(".incident-row")).toContainText(alert.title);
  await page.locator('.dashboard-section[href="/dashboard/map"]').click();
  await expect(page.locator(".leaflet-container")).toBeVisible();
  await expect(page.locator(".leaflet-overlay-pane svg path").first()).toBeAttached();
  await expect
    .poll(() =>
      page.evaluate(
        () =>
          (window as unknown as { testSpeech: { text: string; lang: string }[] }).testSpeech.filter(
            (item) => item.text.includes("Verified road closure"),
          ).length,
      ),
    )
    .toBe(1);
  await expect
    .poll(() =>
      page.evaluate(
        () => (window as unknown as { testNotifications: unknown[] }).testNotifications.length,
      ),
    )
    .toBe(1);
  socket!.send(JSON.stringify(event()));
  await page.waitForTimeout(100);
  expect(
    await page.evaluate(
      () => (window as unknown as { testNotifications: unknown[] }).testNotifications.length,
    ),
  ).toBe(1);
});

test("Urdu critical audio uses an Urdu voice and does not read malformed or stale frames", async ({
  page,
}) => {
  await setup(page);
  let socket: WebSocketRoute | undefined;
  await page.routeWebSocket("**/ws/alerts", (ws) => {
    socket = ws;
    ws.send(JSON.stringify({ type: "connected" }));
  });
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "اردو", exact: true }).click();
  socket!.send("{broken");
  socket!.send(JSON.stringify({ ...event("old-event-001"), published_at: "2000-01-01T00:00:00Z" }));
  await expect(page.locator(".emergency-toast")).toHaveCount(0);
  socket!.send(JSON.stringify(event("urdu-emergency-001")));
  await expect(page.locator(".emergency-toast")).toContainText(alert.titleUr);
  await expect
    .poll(() =>
      page.evaluate(() =>
        (window as unknown as { testSpeech: { lang: string }[] }).testSpeech.some(
          (item) => item.lang === "ur-PK",
        ),
      ),
    )
    .toBe(true);
});

test("socket reconnects and answers heartbeat pings", async ({ page }) => {
  await setup(page);
  let connections = 0;
  let pongs = 0;
  let socket: WebSocketRoute | undefined;
  await page.routeWebSocket("**/ws/alerts", (ws) => {
    connections++;
    socket = ws;
    ws.onMessage((message) => {
      if (message === "pong") pongs++;
    });
    ws.send(JSON.stringify({ type: "connected" }));
  });
  await page.goto("/dashboard");
  await expect.poll(() => connections).toBeGreaterThanOrEqual(1);
  await expect.poll(() => pongs).toBeGreaterThanOrEqual(1);
  const beforePing = pongs;
  socket!.send(JSON.stringify({ type: "ping" }));
  await expect.poll(() => pongs).toBeGreaterThan(beforePing);
  const before = connections;
  socket!.close();
  await expect.poll(() => connections, { timeout: 6000 }).toBeGreaterThan(before);
  socket!.send(JSON.stringify(event("reconnected-event-001")));
  await expect(page.locator(".emergency-toast")).toBeVisible();
});
