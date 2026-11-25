import { test, expect, type WebSocketRoute } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const incident = {
  id: "db5346b5-c488-454b-a98d-6ba5f87bc614",
  title: "Bridge closed in Lahore",
  titleUr: "لاہور میں پل بند",
  description: "A verified local road closure.",
  location: "Lahore",
  locationUr: "لاہور",
  category: "floods",
  severity: "high",
  trustScore: 80,
  verified: true,
  status: "verified",
  source: "community",
  createdAt: new Date().toISOString(),
  latitude: 31.55,
  longitude: 74.34,
};
const session = {
  access_token: "fixture-access-token",
  expires_at: Math.floor(Date.now() / 1000) + 3600,
  user: {
    id: "citizen-1",
    email: "person@example.com",
    created_at: "2026-01-01T00:00:00Z",
    user_metadata: { full_name: "Test Citizen" },
    app_metadata: {},
  },
};
const account = {
  user_id: "citizen-1",
  email: "person@example.com",
  full_name: "Test Citizen",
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
const question = {
  id: "40b6cf9a-3264-4eac-8f1f-5ddcf9588df4",
  kind: "question",
  crisis_id: null,
  parent_id: null,
  title: "Where is safe water?",
  body: "Please share verified drinking water points.",
  authority: "citizen",
  official_verified: false,
  created_at: new Date().toISOString(),
  answers: [
    {
      id: "82d0f83f-c539-4478-afcf-f7a3c9435c55",
      kind: "answer",
      crisis_id: null,
      parent_id: "40b6cf9a-3264-4eac-8f1f-5ddcf9588df4",
      title: null,
      body: "Use the station water point.",
      authority: "volunteer",
      official_verified: true,
      created_at: new Date().toISOString(),
    },
  ],
};

test("public Q&A distinguishes official answers and preserves the safety guide on Urdu mobile", async ({
  page,
}) => {
  await page.route("**/api/v1/qa/questions", (route) => route.fulfill({ json: [question] }));
  await page.route("**/verify/feed**", (route) => route.fulfill({ json: [] }));
  await page.goto("/qa");
  await expect(page.getByText("Where is safe water?")).toBeVisible();
  await expect(page.getByText("Official Verified Answer")).toBeVisible();
  await expect(
    page.getByText("Sign in with an approved ResQ account to post questions or answers."),
  ).toBeVisible();
  await page.screenshot({ path: "test-results/community-qa-desktop.png", fullPage: true });
  await page.getByRole("button", { name: "Safety guide", exact: true }).click();
  await expect(page.locator(".faq-item")).toHaveCount(5);
  await page.getByRole("button", { name: "Community Q&A" }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('button[lang="ur"]').click();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
  const audit = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(audit.violations.map((item) => item.id)).toEqual([]);
});

test("approved citizen joins a real incident room and receives chat and moderation events", async ({
  page,
}) => {
  await page.addInitScript(
    (value) => localStorage.setItem("resq_session", JSON.stringify(value)),
    session,
  );
  await page.route("**/accounts/me", (route) => route.fulfill({ json: account }));
  await page.route("**/verify/feed**", (route) => route.fulfill({ json: [incident] }));
  await page.route("**/verify/shelters**", (route) => route.fulfill({ json: [] }));
  await page.route("**/routing/coverage", (route) => route.fulfill({ json: { areas: [] } }));
  await page.routeWebSocket("**/verify/stream", (ws) =>
    ws.send(JSON.stringify({ type: "connected" })),
  );
  await page.routeWebSocket("**/ws/alerts", (ws) => ws.send(JSON.stringify({ type: "connected" })));
  let room: WebSocketRoute | undefined;
  let authenticated = false;
  await page.routeWebSocket("**/ws/chat/*", (ws) => {
    room = ws;
    ws.onMessage((raw) => {
      const frame = JSON.parse(String(raw));
      if (frame.type === "auth") {
        authenticated = frame.token === session.access_token;
        ws.send(JSON.stringify({ type: "history", messages: [] }));
      } else if (frame.type === "send") {
        ws.send(
          JSON.stringify({
            type: "message",
            message: {
              id: "82d0f83f-c539-4478-afcf-f7a3c9435c55",
              kind: "chat",
              crisis_id: incident.id,
              parent_id: null,
              title: null,
              body: frame.body,
              authority: "citizen",
              official_verified: false,
              created_at: new Date().toISOString(),
            },
          }),
        );
      }
    });
  });
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Incident community chat" })).toBeVisible();
  await expect.poll(() => authenticated).toBeTruthy();
  await page.getByLabel("Write a message").fill("Is the bridge passable?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Is the bridge passable?")).toBeVisible();
  await page.screenshot({ path: "test-results/community-chat-desktop.png", fullPage: true });
  room?.send(JSON.stringify({ type: "hidden", id: "82d0f83f-c539-4478-afcf-f7a3c9435c55" }));
  await expect(page.getByText("Is the bridge passable?")).toHaveCount(0);
});
