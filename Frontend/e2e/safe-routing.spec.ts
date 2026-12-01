import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const session = {
  access_token: "routing-test-token",
  expires_at: Math.floor(Date.now() / 1000) + 3600,
  user: {
    id: "routing-user",
    email: "person@example.com",
    created_at: "2026-01-01T00:00:00Z",
    user_metadata: { full_name: "Route User", city: "Lahore" },
    app_metadata: {},
  },
};
const account = {
  user_id: "routing-user",
  email: "person@example.com",
  full_name: "Route User",
  city: "Lahore",
  phone: "+923001234567",
  role: "citizen",
  status: "approved",
  revision: 1,
  verification_status: "unsubmitted",
  decision_reason: null,
  reviewed_at: null,
  can_review_accounts: false,
  is_admin: false,
};
function routePayload(ttl = 15000) {
  const now = Date.now();
  return {
    status: "SAFE_ROUTE_FOUND",
    message: "Route avoids currently reported hazard zones.",
    safe_route: {
      type: "LineString",
      coordinates: [
        [74.3, 31.5],
        [74.3, 31.515],
        [74.32, 31.515],
        [74.32, 31.5],
      ],
    },
    hazards: {
      type: "MultiPolygon",
      coordinates: [
        [
          [
            [74.305, 31.497],
            [74.315, 31.497],
            [74.315, 31.504],
            [74.305, 31.504],
            [74.305, 31.497],
          ],
        ],
      ],
    },
    distance_m: 5200,
    snapped_origin: [74.3, 31.5],
    snapped_destination: [74.32, 31.5],
    checked_at: new Date(now).toISOString(),
    expires_at: new Date(now + ttl).toISOString(),
    hazard_version: 1,
    graph_version: 1,
    network: "Central Lahore pilot",
    source: "OpenStreetMap",
  };
}
async function setup(page: Page, approved = true) {
  await page.addInitScript((value) => {
    localStorage.setItem("resq_session", JSON.stringify(value));
    localStorage.setItem("theme", "light");
  }, session);
  await page.route("**/accounts/me", (route) =>
    route.fulfill({ json: { ...account, status: approved ? "approved" : "pending" } }),
  );
  await page.route("**/verify/feed**", (route) => route.fulfill({ json: [] }));
  await page.route("**/verify/shelters**", (route) => route.fulfill({ json: [] }));
  await page.route("**/routing/coverage", (route) =>
    route.fulfill({
      json: {
        areas: [
          {
            name: "Central Lahore pilot",
            bounds: [74.28, 31.49, 74.36, 31.56],
            source: "OpenStreetMap",
            imported_at: "2026-11-21T10:00:00Z",
          },
        ],
      },
    }),
  );
  await page.route("**/*.tile.openstreetmap.org/**", (route) => route.abort());
  await page.routeWebSocket("**/verify/stream", (ws) =>
    ws.send(JSON.stringify({ type: "connected" })),
  );
}
async function fillRoute(page: Page) {
  await page.getByLabel("Starting point — Latitude", { exact: true }).fill("31.5");
  await page.getByLabel("Starting point — Longitude", { exact: true }).fill("74.3");
  await page.getByLabel("Destination — Latitude", { exact: true }).fill("31.5");
  await page.getByLabel("Destination — Longitude", { exact: true }).fill("74.32");
}
async function accessible(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(
    results.violations.map((v) => ({ id: v.id, nodes: v.nodes.map((n) => n.target) })),
  ).toEqual([]);
}

test("routing draws a checked green road geometry with bearer auth", async ({ page }) => {
  await setup(page);
  await page.route("**/routing/safe-route", async (route) => {
    expect(route.request().headers()["authorization"]).toBe("Bearer routing-test-token");
    expect(route.request().postDataJSON()).toEqual({
      origin: { latitude: 31.5, longitude: 74.3 },
      destination: { latitude: 31.5, longitude: 74.32 },
    });
    await route.fulfill({ json: routePayload() });
  });
  await page.goto("/dashboard/route");
  await fillRoute(page);
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(page.locator(".safe-route-line")).toHaveCount(1);
  await expect(page.locator(".safe-route-line")).toHaveAttribute("stroke", "#087f43");
  await expect(page.locator(".route-result")).toContainText("5.2 km");
  await accessible(page);
  await page.screenshot({ path: "test-results/safe-route-desktop.png", fullPage: true });
  await page.getByRole("button", { name: "Clear route", exact: true }).click();
  await expect(page.locator(".safe-route-line")).toHaveCount(0);
});

test("a safe-route link from a shelter fills both ends and checks the route at once", async ({
  page,
}) => {
  await setup(page);
  let requests = 0;
  await page.route("**/routing/safe-route", async (route) => {
    requests += 1;
    expect(route.request().postDataJSON()).toEqual({
      origin: { latitude: 31.5, longitude: 74.3 },
      destination: { latitude: 31.5, longitude: 74.32 },
    });
    await route.fulfill({ json: routePayload() });
  });
  await page.goto("/dashboard/route?from=31.5,74.3&to=31.5,74.32");
  await expect(page.getByLabel("Destination — Longitude", { exact: true })).toHaveValue("74.32");
  await expect(page.locator(".safe-route-line")).toHaveCount(1);
  await expect(page.locator(".route-result")).toContainText("5.2 km");
  expect(requests).toBe(1);
});

test("a link with only a destination waits for a starting point", async ({ page }) => {
  await setup(page);
  let requests = 0;
  await page.route("**/routing/safe-route", (route) => {
    requests += 1;
    return route.fulfill({ json: routePayload() });
  });
  await page.goto("/dashboard/route?to=31.5,74.32");
  await expect(page.getByLabel("Destination — Latitude", { exact: true })).toHaveValue("31.5");
  await expect(page.getByLabel("Starting point — Latitude", { exact: true })).toHaveValue("");
  expect(requests).toBe(0);
});

test("routing shows the exact no-safe-route fallback and removes the old green line", async ({
  page,
}) => {
  await setup(page);
  let blocked = false;
  await page.route("**/routing/safe-route", (route) =>
    route.fulfill({
      json: blocked
        ? {
            status: "NO_SAFE_ROUTE_FOUND",
            message: "No safe alternative route found. Please stay in place and await updates.",
            safe_route: null,
          }
        : routePayload(),
    }),
  );
  await page.goto("/dashboard/route");
  await fillRoute(page);
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(page.locator(".safe-route-line")).toHaveCount(1);
  blocked = true;
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(
    page.getByText("No safe alternative route found. Please stay in place and await updates.", {
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.locator(".safe-route-line")).toHaveCount(0);
});

test("leaving route planning clears the checked line from the map section", async ({ page }) => {
  await setup(page);
  await page.route("**/routing/safe-route", (route) => route.fulfill({ json: routePayload() }));
  await page.goto("/dashboard/route");
  await fillRoute(page);
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(page.locator(".safe-route-line")).toHaveCount(1);
  await page.locator('.dashboard-section[href="/dashboard/map"]').click();
  await expect(page.locator(".leaflet-container")).toBeVisible();
  await expect(page.locator(".safe-route-line")).toHaveCount(0);
});

test("routing errors never retain a previous safe geometry", async ({ page }) => {
  await setup(page);
  let failed = false;
  await page.route("**/routing/safe-route", (route) =>
    failed
      ? route.fulfill({
          status: 503,
          json: { detail: "Road routing is not available in this area yet." },
        })
      : route.fulfill({ json: routePayload() }),
  );
  await page.goto("/dashboard/route");
  await fillRoute(page);
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(page.locator(".safe-route-line")).toHaveCount(1);
  failed = true;
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Road routing is not available");
  await expect(page.locator(".safe-route-line")).toHaveCount(0);
});

test("expired routing geometry is removed until a fresh hazard check", async ({ page }) => {
  await setup(page);
  await page.route("**/routing/safe-route", (route) => route.fulfill({ json: routePayload(2000) }));
  await page.goto("/dashboard/route");
  await fillRoute(page);
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(page.locator(".safe-route-line")).toHaveCount(1);
  await expect(page.locator(".safe-route-line")).toHaveCount(0, { timeout: 6000 });
  await expect(page.getByText(/This route needs a fresh hazard check/)).toBeVisible();
});

test("routing is keyboard accessible and responsive in Urdu dark mode", async ({ page }) => {
  test.setTimeout(60000);
  await setup(page);
  await page.route("**/routing/safe-route", (route) => route.fulfill({ json: routePayload() }));
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto("/dashboard/route");
  await fillRoute(page);
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(page.locator(".safe-route-line")).toHaveCount(1);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
  await page.locator('button[lang="ur"]').click();
  await page.locator(".header-actions > button").first().click();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await accessible(page);
  await page.screenshot({ path: "test-results/safe-route-urdu.png", fullPage: true });
});

test("routing supports GPS and map selection with visible coverage", async ({ page, context }) => {
  await setup(page);
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 31.52, longitude: 74.35 });
  await page.goto("/dashboard/route");
  await page
    .getByRole("button", { name: "Use my location as starting point", exact: true })
    .click();
  await expect(page.getByLabel("Starting point — Latitude", { exact: true })).toHaveValue(
    "31.520000",
  );
  await page.getByRole("button", { name: "Central Lahore pilot", exact: true }).click();
  await page.getByRole("button", { name: "Choose destination on map", exact: true }).click();
  await page.locator(".leaflet-container").click({ position: { x: 150, y: 150 } });
  await expect(page.getByLabel("Destination — Latitude", { exact: true })).not.toHaveValue("");
});

test("pending accounts and sample views cannot request real routes", async ({ page }) => {
  await setup(page, false);
  let calls = 0;
  await page.route("**/routing/safe-route", (route) => {
    calls++;
    return route.fulfill({ json: routePayload() });
  });
  await page.goto("/dashboard/route");
  await expect(page.getByLabel("Starting point — Latitude", { exact: true })).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Find a hazard-aware route", exact: true }),
  ).toHaveCount(0);
  await page.goto("/dashboard/route?demo=true");
  await expect(page.getByLabel("Starting point — Latitude", { exact: true })).toBeDisabled();
  expect(calls).toBe(0);
});

test("a new safe route is spoken once in the selected language and can be replayed", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const spoken: { text: string; lang: string }[] = [];
    Object.assign(window, { __spoken: spoken });
    class Utterance {
      text: string;
      lang = "";
      voice: unknown = null;
      rate = 1;
      constructor(text: string) {
        this.text = text;
      }
    }
    Object.assign(window, { SpeechSynthesisUtterance: Utterance });
    Object.defineProperty(window, "speechSynthesis", {
      value: {
        getVoices: () => [{ lang: "en-PK" }, { lang: "ur-PK" }],
        speak: (item: Utterance) => spoken.push({ text: item.text, lang: item.lang }),
        cancel: () => {},
      },
    });
  });
  await setup(page);
  await page.route("**/routing/safe-route", (route) =>
    route.fulfill({ json: routePayload(60000) }),
  );
  await page.goto("/dashboard/route");
  await fillRoute(page);
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(page.locator(".route-result")).toContainText("5.2 km");
  const spoken = () => page.evaluate(() => (window as unknown as { __spoken: unknown[] }).__spoken);
  await expect.poll(spoken).toEqual([
    {
      text: "Safe route checked. 5.2 kilometres, avoiding 1 reported hazard areas. Follow the green line on the map, and stay alert because road conditions can change.",
      lang: "en-PK",
    },
  ]);
  await page.getByRole("button", { name: "Read route aloud" }).click();
  await expect.poll(async () => (await spoken()).length).toBe(2);
});

test("a crisis on the usual route marks it BLOCKED in red and shows the safe alternative", async ({
  page,
}) => {
  await setup(page);
  const blocked = {
    route: {
      type: "LineString",
      coordinates: [
        [74.3, 31.5],
        [74.31, 31.5],
        [74.32, 31.5],
      ],
    },
    distance_m: 1903,
    blocked: true,
    blockers: [
      {
        id: "b0b0b0b0-0000-4000-8000-000000000001",
        title: "Flood water on Ferozepur Road",
        title_ur: "فیروزپور روڈ پر سیلابی پانی",
        category: "floods",
        severity: "critical",
        location: "Ferozepur Road",
        location_ur: "فیروزپور روڈ",
        radius_m: 500,
        latitude: 31.5,
        longitude: 74.31,
      },
    ],
  };
  let clear = false;
  await page.route("**/routing/safe-route", (route) =>
    route.fulfill({
      json: {
        ...routePayload(60000),
        direct: clear ? { ...blocked, blocked: false, blockers: [], distance_m: 5200 } : blocked,
      },
    }),
  );
  await page.goto("/dashboard/route");
  await fillRoute(page);
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(
    page.getByText("Your route is blocked due to an active crisis. Alternative route suggested."),
  ).toBeVisible();
  await expect(page.locator(".route-comparison")).toContainText("Usual route");
  await expect(page.locator(".route-comparison")).toContainText(
    "Passes through: Flood water on Ferozepur Road (Ferozepur Road)",
  );
  await expect(page.locator(".route-comparison")).toContainText("3.3 km longer");
  await expect(page.locator(".blocked-route-line")).toHaveCount(1);
  await expect(page.locator(".blocked-route-line")).toHaveAttribute("stroke-dasharray", "10 8");
  await expect(page.locator(".safe-route-line")).toHaveCount(1);
  await accessible(page);
  await page.screenshot({ path: "test-results/blocked-route-comparison.png", fullPage: true });

  clear = true;
  await page.getByRole("button", { name: "Clear route", exact: true }).click();
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(page.getByText("No active crises on your route.")).toBeVisible();
  await expect(page.locator(".blocked-route-line")).toHaveCount(0);
});

test("when no safe path exists the blocked usual route is still shown and explained", async ({
  page,
}) => {
  await setup(page);
  await page.route("**/routing/safe-route", (route) =>
    route.fulfill({
      json: {
        status: "NO_SAFE_ROUTE_FOUND",
        message: "No safe alternative route found. Please stay in place and await updates.",
        safe_route: null,
        direct: {
          route: {
            type: "LineString",
            coordinates: [
              [74.3, 31.5],
              [74.32, 31.5],
            ],
          },
          distance_m: 1903,
          blocked: true,
          blockers: [
            {
              id: "b0b0b0b0-0000-4000-8000-000000000002",
              title: "Road closed by protest",
              title_ur: "احتجاج کی وجہ سے سڑک بند",
              category: "security",
              severity: "high",
              location: null,
              location_ur: null,
              radius_m: 500,
              latitude: 31.5,
              longitude: 74.3,
            },
          ],
        },
      },
    }),
  );
  await page.goto("/dashboard/route");
  await fillRoute(page);
  await page.getByRole("button", { name: "Find a hazard-aware route", exact: true }).click();
  await expect(page.locator(".route-comparison")).toContainText(
    "Passes through: Road closed by protest",
  );
  await expect(page.locator(".blocked-route-line")).toHaveCount(1);
  await expect(page.locator(".safe-route-line")).toHaveCount(0);
});
