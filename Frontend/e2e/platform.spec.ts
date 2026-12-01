import { test, expect, type Page, type WebSocketRoute } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const report = {
  id: "b78c02aa-2e34-40d3-aa88-017539720888",
  title: "Flood water near the Swat bridge",
  titleUr: "سوات کے پل کے قریب سیلابی پانی",
  description: "Water has reached the bridge approach. Independent volunteer review completed.",
  location: "Swat, KPK",
  locationUr: "سوات، خیبر پختونخوا",
  category: "floods",
  severity: "critical",
  trustScore: 82,
  verified: true,
  createdAt: "2026-11-19T10:00:00Z",
  latitude: 34.77,
  longitude: 72.36,
  source: "community",
  status: "verified",
};
const secondReport = {
  ...report,
  id: "a28c02aa-2e34-40d3-aa88-017539720999",
  title: "Road closure in Lahore",
  titleUr: "لاہور میں سڑک بند",
  category: "security",
  severity: "moderate",
  location: "Lahore",
  locationUr: "لاہور",
};
const session = {
  access_token: "test-bearer-token",
  expires_at: Math.floor(Date.now() / 1000) + 3600,
  user: {
    id: "citizen-1",
    email: "person@example.com",
    created_at: "2026-01-01T00:00:00Z",
    user_metadata: { full_name: "Test Citizen", city: "Lahore", role: "citizen" },
    app_metadata: {},
  },
};
const approvedAccount = {
  user_id: "citizen-1",
  email: "person@example.com",
  full_name: "",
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

async function accountStatus(page: Page, overrides: Partial<typeof approvedAccount> = {}) {
  await page.route("**/accounts/me", (route) =>
    route.fulfill({ json: { ...approvedAccount, ...overrides } }),
  );
}

async function setup(page: Page, signedIn = false) {
  await page.addInitScript(
    ({ signedIn, session }) => {
      localStorage.setItem("theme", "light");
      if (signedIn) localStorage.setItem("resq_session", JSON.stringify(session));
    },
    { signedIn, session },
  );
  await page.route("**/verify/feed**", (route) => route.fulfill({ json: [report, secondReport] }));
  await page.route("**/verify/shelters**", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/shelters/review", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/shelters/mine", (route) => route.fulfill({ json: [] }));
  await page.route("**/routing/coverage", (route) => route.fulfill({ json: { areas: [] } }));
  // Keep the suite hermetic: no request may reach a real API.
  await page.route("**/api/v1/official-advisories", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/admin/official-feeds/pending", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.route("**/auth/me", (route) => route.fulfill({ json: session.user }));
  await accountStatus(page);
  await page.routeWebSocket("**/verify/stream", (ws) => {
    ws.send(JSON.stringify({ type: "connected" }));
  });
}
async function noOverflow(page: Page) {
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBeTruthy();
}
async function accessible(page: Page) {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(
    result.violations.map((v) => ({
      id: v.id,
      impact: v.impact,
      nodes: v.nodes.map((n) => ({ target: n.target, summary: n.failureSummary })),
    })),
  ).toEqual([]);
}

async function mobileUrduCheck(page: Page) {
  await page.setViewportSize({ width: 320, height: 800 });
  await noOverflow(page);
  await page.locator('button[lang="ur"]').click();
  await page.locator(".header-actions > button").first().click();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await noOverflow(page);
  await accessible(page);
}

test("approval: email signup retains Phase 1 fields and requires email verification", async ({
  page,
}) => {
  await setup(page);
  await page.route("**/auth/signup", async (route) => {
    expect(route.request().postDataJSON()).toEqual({
      name: "New Citizen",
      email: "new@example.com",
      password: "safe-password-123",
      city: "Lahore",
      role: "citizen",
      phone: "+923001234567",
    });
    await route.fulfill({
      status: 201,
      json: { message: "Verify your email", requires_verification: true },
    });
  });
  await page.goto("/signup");
  await page.getByLabel("Full name", { exact: true }).fill("New Citizen");
  await page.getByLabel("Email address", { exact: true }).fill("new@example.com");
  await page.getByLabel("Password", { exact: true }).fill("safe-password-123");
  await page.getByLabel("City", { exact: true }).fill("Lahore");
  await page.getByLabel("Pakistani mobile number", { exact: true }).fill("+923001234567");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("stays restricted until approved");
  expect(await page.evaluate(() => localStorage.getItem("resq_session"))).toBeNull();
  await expect(page.getByRole("link", { name: "Verify email / resend code" })).toBeVisible();
});

test("approval: email login opens pending status and blocks protected routes and reporting", async ({
  page,
}) => {
  await setup(page);
  await accountStatus(page, { status: "pending" });
  await page.route("**/auth/login", (route) => route.fulfill({ json: { session } }));
  await page.goto("/signin");
  await page.getByLabel("Email address", { exact: true }).fill("person@example.com");
  await page.getByLabel("Password", { exact: true }).fill("safe-password-123");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/account-approval$/);
  await expect(
    page.getByRole("heading", { name: "Your application is awaiting review" }),
  ).toBeVisible();
  await page.goto("/profile");
  await expect(page).toHaveURL(/account-approval$/);
  await page.goto("/dashboard/report");
  await expect(page.getByLabel("Incident title", { exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Submit for review", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Emergency help", exact: true }).first().click();
  await expect(
    page.getByRole("link", { name: "Call Rescue 1122 (Punjab)", exact: true }),
  ).toHaveAttribute("href", "tel:1122");
  await expect(page.getByRole("button", { name: "Record my emergency location" })).toHaveCount(0);
});

test("approval: account application is bilingual, private and moves to pending", async ({
  page,
}) => {
  test.setTimeout(60000);
  await setup(page, true);
  let submitted = false;
  await page.route("**/accounts/me", (route) =>
    route.fulfill({
      json: {
        ...approvedAccount,
        status: submitted ? "pending" : "unsubmitted",
        revision: submitted ? 1 : 0,
      },
    }),
  );
  await page.route("**/accounts/application", async (route) => {
    expect(route.request().postDataJSON()).toEqual({
      full_name: "Test Citizen",
      city: "Lahore",
      phone: "+923001234567",
      role: "citizen",
    });
    expect(route.request().headers()["authorization"]).toBe("Bearer test-bearer-token");
    submitted = true;
    await route.fulfill({ status: 201, json: { ...approvedAccount, status: "pending" } });
  });
  await page.goto("/account-approval");
  await expect(page.getByLabel("Full name", { exact: true })).toHaveValue("Test Citizen");
  await accessible(page);
  await page.screenshot({ path: "test-results/account-approval-desktop.png", fullPage: true });
  await mobileUrduCheck(page);
  await page.screenshot({ path: "test-results/account-application-urdu.png", fullPage: true });
  await page.locator('button[lang="en"]').click();
  await page.getByLabel("Pakistani mobile number", { exact: true }).fill("+923001234567");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Submit for approval", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Your application is awaiting review" }),
  ).toBeVisible();
  await mobileUrduCheck(page);
  await page.screenshot({ path: "test-results/account-approval-urdu.png", fullPage: true });
});

test("approval: rejected applicant corrects details and sees approval without a new sign-in", async ({
  page,
}) => {
  await setup(page, true);
  let status = "rejected";
  await page.route("**/accounts/me", (route) =>
    route.fulfill({
      json: {
        ...approvedAccount,
        status,
        revision: status === "rejected" ? 1 : 2,
        decision_reason: status === "rejected" ? "Please confirm your contact number" : null,
      },
    }),
  );
  await page.route("**/accounts/application", (route) => {
    status = "pending";
    return route.fulfill({ status: 201, json: { ...approvedAccount, status, revision: 2 } });
  });
  await page.goto("/account-approval");
  await expect(page.getByText("Please confirm your contact number", { exact: true })).toBeVisible();
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Submit for approval", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Your application is awaiting review" }),
  ).toBeVisible();
  status = "approved";
  await page.getByRole("button", { name: "Refresh status", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Your ResQ account is approved" })).toBeVisible();
  await page.goto("/dashboard/report");
  await expect(page.getByLabel("Incident title", { exact: true })).toBeEnabled();
});

test("approval: volunteer selection requires real KYC submission and never opens moderation", async ({
  page,
}) => {
  await setup(page, true);
  let submitted = false;
  let reviews = 0;
  await page.route("**/accounts/me", (route) =>
    route.fulfill({
      json: {
        ...approvedAccount,
        role: "volunteer",
        status: submitted ? "pending" : "unsubmitted",
        verification_status: submitted ? "pending" : "unsubmitted",
      },
    }),
  );
  await page.route("**/verify/review", (route) => {
    reviews++;
    return route.fulfill({ json: [] });
  });
  await page.route("**/accounts/application", async (route) => {
    const data = route.request().postDataJSON();
    expect(data.role).toBe("volunteer");
    expect(data.cnic).toBe("3520212345671");
    expect(data.document).toEqual({
      media_type: "application/pdf",
      data: Buffer.from("%PDF-1.7\nPrivate test identity").toString("base64"),
    });
    submitted = true;
    await route.fulfill({
      status: 201,
      json: {
        ...approvedAccount,
        role: "volunteer",
        status: "pending",
        verification_status: "pending",
      },
    });
  });
  await page.goto("/account-approval");
  await page.getByRole("combobox", { name: "Account type", exact: true }).selectOption("volunteer");
  await page.getByLabel("Pakistani mobile number", { exact: true }).fill("+923001234567");
  await page.getByLabel("CNIC number (13 digits)", { exact: true }).fill("3520212345671");
  await page.getByLabel("Volunteer coverage area", { exact: true }).fill("Lahore Cantt");
  await page
    .getByLabel("Why do you want to volunteer?", { exact: true })
    .fill("I want to verify local crisis information independently.");
  await page.getByLabel("Identity document", { exact: true }).setInputFiles({
    name: "identity.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7\nPrivate test identity"),
  });
  await page.getByRole("checkbox").check();
  await accessible(page);
  await page.screenshot({ path: "test-results/volunteer-application.png", fullPage: true });
  await page.getByRole("button", { name: "Submit for approval", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Your application is awaiting review" }),
  ).toBeVisible();
  await page.goto("/verification");
  await expect(page).toHaveURL(/account-approval$/);
  expect(reviews).toBe(0);
});

test("approval: edited local metadata cannot grant account or reviewer access", async ({
  page,
}) => {
  await setup(page, true);
  await accountStatus(page, { status: "pending" });
  await page.addInitScript(
    (value) =>
      localStorage.setItem(
        "resq_session",
        JSON.stringify({
          ...value,
          user: {
            ...value.user,
            app_metadata: {
              role: "admin",
              verification_status: "verified",
              account_status: "approved",
            },
            user_metadata: { ...value.user.user_metadata, can_review_accounts: true },
          },
        }),
      ),
    session,
  );
  await page.goto("/account-review");
  await expect(page).toHaveURL(/account-approval$/);
  await expect(page.getByRole("link", { name: "Review accounts", exact: true })).toHaveCount(0);
  await page.goto("/dashboard/report");
  await expect(page.getByLabel("Incident title", { exact: true })).toBeDisabled();
});

test("approval: unavailable account state fails closed and can be retried", async ({ page }) => {
  await setup(page, true);
  let failed = true;
  await page.route("**/accounts/me", (route) =>
    failed
      ? route.fulfill({ status: 503, json: { detail: "Unavailable" } })
      : route.fulfill({ json: { ...approvedAccount, status: "pending" } }),
  );
  await page.goto("/profile");
  await expect(
    page.getByRole("heading", { name: "Account status could not be checked" }),
  ).toBeVisible();
  await accessible(page);
  failed = false;
  await page.getByRole("button", { name: "Try again", exact: true }).click();
  await expect(page).toHaveURL(/account-approval$/);
});

test("approval: administrator reviews private KYC with a reason and no automatic delegation", async ({
  page,
}) => {
  test.setTimeout(60000);
  await setup(page, true);
  await accountStatus(page, { is_admin: true, can_review_accounts: true });
  const userId = "b78c02aa-2e34-40d3-aa88-017539720888";
  let reviewed = false;
  const item = {
    user_id: userId,
    email: "volunteer@example.com",
    status: "pending",
    revision: 2,
    submitted_at: "2026-11-20T10:00:00Z",
    application: {
      full_name: "New Volunteer",
      role: "volunteer",
      city: "Lahore",
      phone: "+923001234567",
      cnic: "3520212345671",
      coverage_area: "Lahore Cantt",
      reason: "I will verify local crisis reports independently.",
    },
  };
  await page.route("**/accounts/review", (route) =>
    route.fulfill({ json: reviewed ? [] : [item] }),
  );
  await page.route(`**/accounts/${userId}/document`, (route) =>
    route.fulfill({
      json: {
        media_type: "application/pdf",
        data: Buffer.from("%PDF-1.7\nPrivate test identity").toString("base64"),
      },
    }),
  );
  await page.route(`**/accounts/${userId}/decision`, async (route) => {
    expect(route.request().postDataJSON()).toEqual({
      decision: "approved",
      revision: 2,
      reason: "Identity verified in person with original CNIC",
      grant_reviewer: false,
    });
    reviewed = true;
    await route.fulfill({
      json: {
        ...approvedAccount,
        user_id: userId,
        role: "volunteer",
        verification_status: "verified",
      },
    });
  });
  await page.goto("/account-review");
  await expect(page.getByRole("heading", { name: "New Volunteer" })).toBeVisible();
  await expect(page.getByText("3520212345671", { exact: true })).toBeVisible();
  await accessible(page);
  await page.screenshot({ path: "test-results/account-review-desktop.png", fullPage: true });
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download identity document", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("resq-identity.pdf");
  await page
    .getByLabel("Review evidence / decision reason", { exact: true })
    .fill("Identity verified in person with original CNIC");
  await page.getByRole("button", { name: "Approve account", exact: true }).click();
  await expect(page.getByRole("heading", { name: "No accounts awaiting review" })).toBeVisible();
  await mobileUrduCheck(page);
  await page.screenshot({ path: "test-results/account-review-urdu.png", fullPage: true });
});

test("administrator verifies an incomplete agency advisory before publication", async ({
  page,
}) => {
  await setup(page, true);
  await accountStatus(page, { is_admin: true, can_review_accounts: true });
  await page.route("**/accounts/review", (route) => route.fulfill({ json: [] }));
  const advisoryId = "6f87af42-3a9a-4a19-90ad-28d63f1e87a8";
  let published = false;
  await page.route("**/api/v1/admin/official-feeds/pending", (route) =>
    route.fulfill({
      json: published
        ? []
        : [
            {
              id: advisoryId,
              agency: "NDMA",
              source_id: "ndma-page",
              raw: {
                title: "Flood advisory Lahore",
                description: "Flood risk near Lahore; check the official advisory.",
                source_url: "https://ndma.gov.pk/alerts/flood-lahore",
              },
              candidate: null,
              reasons: ["Missing verified point coordinates"],
              revision: 1,
              received_at: "2026-11-22T08:00:00+00:00",
              status: "PENDING_ADMIN_REVIEW",
            },
          ],
    }),
  );
  await page.route(`**/api/v1/admin/official-feeds/${advisoryId}/decision`, async (route) => {
    const body = route.request().postDataJSON();
    expect(body.action).toBe("approve");
    expect(body.corrected_event.confirmed).toBe(true);
    expect(body.corrected_event.latitude).toBe(31.52);
    expect(body.corrected_event.longitude).toBe(74.35);
    published = true;
    await route.fulfill({
      json: {
        ...body,
        id: advisoryId,
        agency: "NDMA",
        source_id: "ndma-page",
        raw: {},
        candidate: body.corrected_event,
        reasons: [],
        revision: 1,
        received_at: "2026-11-22T08:00:00+00:00",
        status: "PUBLISHED",
      },
    });
  });
  await page.goto("/account-review");
  await expect(page.getByRole("heading", { name: "Official feed review" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Open agency source" })).toHaveAttribute(
    "href",
    "https://ndma.gov.pk/alerts/flood-lahore",
  );
  await page.getByLabel("City or landmark", { exact: true }).fill("Lahore bridge");
  await page.getByLabel("Latitude", { exact: true }).fill("31.52");
  await page.getByLabel("Longitude", { exact: true }).fill("74.35");
  await page.getByLabel("Issued at", { exact: true }).fill("2026-11-22T10:00");
  await page.getByLabel("Valid until", { exact: true }).fill("2026-11-22T12:00");
  await page.getByLabel("I independently verified this advisory").check();
  await page
    .getByLabel("Review evidence / decision reason")
    .fill("Confirmed with issuing authority");
  await accessible(page);
  await page.getByRole("button", { name: "Publish verified advisory", exact: true }).click();
  await expect(page.getByText("No official advisories need review")).toBeVisible();
});

test("approval: authorized existing member can review citizens without KYC or delegation controls", async ({
  page,
}) => {
  await setup(page, true);
  await accountStatus(page, { can_review_accounts: true });
  await page.route("**/accounts/review", (route) =>
    route.fulfill({
      json: [
        {
          user_id: "new-citizen",
          email: "new@example.com",
          status: "pending",
          revision: 1,
          submitted_at: "2026-11-20T10:00:00Z",
          application: {
            full_name: "New Citizen",
            city: "Lahore",
            phone: "+923001234567",
            role: "citizen",
          },
        },
      ],
    }),
  );
  await page.goto("/account-review");
  await expect(page.getByRole("heading", { name: "New Citizen" })).toBeVisible();
  await expect(page.getByRole("checkbox")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Download identity document", exact: true }),
  ).toHaveCount(0);
  await accessible(page);
});

test("approval: email code is checked by the provider and proceeds to ResQ approval", async ({
  page,
}) => {
  test.setTimeout(60000);
  await setup(page);
  await accountStatus(page, { status: "unsubmitted", revision: 0 });
  await page.route("**/auth/verify-email", async (route) => {
    expect(route.request().postDataJSON()).toEqual({ email: "person@example.com", code: "123456" });
    await route.fulfill({ json: { session } });
  });
  await page.goto("/verify-email");
  await accessible(page);
  await mobileUrduCheck(page);
  await page.locator('button[lang="en"]').click();
  await page.getByLabel("Email address", { exact: true }).fill("person@example.com");
  await page.getByLabel("Email verification code", { exact: true }).fill("123456");
  await page.getByRole("button", { name: "Verify email", exact: true }).click();
  await expect(page).toHaveURL(/account-approval$/);
});

test("landing is accessible and leads to the situation room", async ({ page }) => {
  await setup(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("every second");
  await accessible(page);
  await noOverflow(page);
  await page.screenshot({ path: "test-results/landing-desktop.png", fullPage: true });
  await page.getByRole("link", { name: "Open situation room" }).click();
  await expect(page).toHaveURL(/dashboard/);
});

test("animations stay enabled across routes without a motion button or legacy pause preference", async ({
  page,
}) => {
  await setup(page);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.addInitScript(() => localStorage.setItem("resq_motion", "paused"));
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("data-motion", "on");
  await expect
    .poll(() =>
      page
        .locator(".floating-incident")
        .first()
        .evaluate((element) => getComputedStyle(element).animationName),
    )
    .toBe("signal-float");
  await expect(page.getByRole("contentinfo").getByRole("button")).toHaveCount(0);
  await page.getByRole("link", { name: "Open situation room", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("data-motion", "on");
  await expect(page.getByRole("contentinfo").getByRole("button")).toHaveCount(0);
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-motion", "on");
});

test("device reduced-motion changes stop animation and reveal all content", async ({ page }) => {
  await setup(page);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("data-motion", "on");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(page.locator("html")).toHaveAttribute("data-motion", "off");
  await expect(page.getByRole("contentinfo").getByRole("button")).toHaveCount(0);
  await expect
    .poll(() =>
      page
        .locator(".floating-incident")
        .first()
        .evaluate((element) => getComputedStyle(element).animationName),
    )
    .toBe("none");
  await expect
    .poll(() =>
      page
        .locator(".feature-card")
        .first()
        .evaluate((element) => getComputedStyle(element).opacity),
    )
    .toBe("1");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await expect(page.locator("html")).toHaveAttribute("data-motion", "on");
});

test("dashboard keeps report, map and route in separate sections", async ({ page }) => {
  await setup(page, true);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/*.tile.openstreetmap.org/**", (route) => route.abort());
  await page.goto("/dashboard");
  await expect(page.locator(".incident-row")).toHaveCount(2);
  await expect(page.getByLabel("Incident title", { exact: true })).toHaveCount(0);
  await expect(page.locator(".leaflet-container")).toHaveCount(0);
  await page.locator('.dashboard-section[href="/dashboard/map"]').click();
  await expect(page.locator(".leaflet-container")).toBeVisible();
  await expect(page.locator(".alerts-controls")).toHaveCount(0);
  await expect(page.locator('.navigation-rail a[href="/dashboard"]')).not.toHaveClass(/active/);
  await expect(page.getByLabel("Starting point — Latitude", { exact: true })).toHaveCount(0);
  await page.screenshot({ path: "test-results/dashboard-map-mobile.png", fullPage: true });
  await page.locator('.dashboard-section[href="/dashboard/route"]').click();
  await expect(page.getByLabel("Starting point — Latitude", { exact: true })).toBeVisible();
  await expect(page.locator(".leaflet-container")).toBeVisible();
  await page.screenshot({ path: "test-results/dashboard-route-mobile.png", fullPage: true });
  await page.locator('.dashboard-section[href="/dashboard/report"]').click();
  await expect(page.getByLabel("Incident title", { exact: true })).toBeVisible();
  await expect(page.locator(".alerts-controls")).toHaveCount(0);
  await expect(page.locator(".leaflet-container")).toHaveCount(0);
  await expect(page.locator('.dashboard-section[aria-current="page"]')).toHaveAttribute(
    "href",
    "/dashboard/report",
  );
  await noOverflow(page);
  await accessible(page);
  await page.screenshot({ path: "test-results/dashboard-report-mobile.png", fullPage: true });
});

test("dashboard filters, searches, and exposes accessible incident details", async ({ page }) => {
  await setup(page);
  await page.goto("/dashboard");
  await expect(page.locator(".incident-row")).toHaveCount(2);
  await page.getByRole("button", { name: "Security", exact: true }).click();
  await expect(page.locator(".incident-row")).toHaveCount(1);
  await page.getByRole("button", { name: "All alerts", exact: true }).click();
  await page.getByRole("textbox", { name: "Search alerts or locations…" }).fill("no-match");
  await expect(page.getByRole("heading", { name: "No matching results" })).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await page.locator(".incident-row").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.locator(".incident-row").first()).toBeFocused();
  await accessible(page);
  await page.screenshot({ path: "test-results/dashboard-desktop.png", fullPage: true });
});

test("Urdu persists across navigation, dialogs, and reloads on mobile", async ({ page }) => {
  await setup(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/dashboard?demo=true");
  await page.getByRole("button", { name: "اردو", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.locator("html")).toHaveAttribute("lang", "ur");
  await noOverflow(page);
  await accessible(page);
  await page.screenshot({ path: "test-results/dashboard-urdu-mobile.png", fullPage: true });
  await page.getByRole("link", { name: "پناہ گاہ تلاش کریں", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("مدد کے لیے ایک جگہ۔");
  await noOverflow(page);
});

test("dark dashboard meets automated contrast and accessibility checks", async ({ page }) => {
  await setup(page);
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Change colour theme" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await accessible(page);
  await page.screenshot({ path: "test-results/dashboard-dark.png", fullPage: true });
});

test("failed updates show a clear retry state without sample alerts", async ({ page }) => {
  await setup(page);
  await page.route("**/verify/feed**", (route) =>
    route.fulfill({ status: 503, json: { detail: "Unavailable" } }),
  );
  await page.goto("/dashboard");
  await expect(
    page.getByText("Updates unavailable. Displayed information may be out of date."),
  ).toBeVisible();
  await expect(page.locator(".incident-row")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

test("report submits coordinates with bearer auth and preserves a failed draft", async ({
  page,
}) => {
  await setup(page, true);
  let attempts = 0;
  await page.route("**/verify/report", async (route) => {
    expect(route.request().headers()["authorization"]).toBe("Bearer test-bearer-token");
    const body = route.request().postDataJSON();
    expect(body.latitude).toBe(31.52);
    expect(body.category).toBe("floods");
    attempts++;
    if (attempts === 1)
      await route.fulfill({ status: 503, json: { detail: "Please try again shortly." } });
    else
      await route.fulfill({
        status: 201,
        json: {
          new_report: { ...report, verified: false, status: "pending" },
          verification: {
            ai_trust_rating: 65,
            tier: "Needs Review",
            should_broadcast: false,
            mode: "heuristic",
            flags: [],
            recommendation: "Review required.",
            analysis: {
              linguistic: { score: 70 },
              nlp: { score: 60 },
              historical: { score: 50 },
              consistency: { score: 100 },
            },
          },
        },
      });
  });
  await page.goto("/dashboard/report");
  await page.getByLabel("Incident title", { exact: true }).fill("Water is rising at the bridge");
  await page.getByLabel("City or landmark", { exact: true }).fill("Lahore, Punjab");
  await page.getByLabel("Latitude", { exact: true }).fill("31.52");
  await page.getByLabel("Longitude", { exact: true }).fill("74.35");
  await page
    .getByLabel("What is happening?", { exact: true })
    .fill("I observed water rising over the bridge approach at ten this morning.");
  await page.getByRole("button", { name: "Submit for review", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Please try again");
  await expect(page.getByLabel("Incident title", { exact: true })).toHaveValue(
    "Water is rising at the bridge",
  );
  await page.getByRole("button", { name: "Submit for review", exact: true }).click();
  await expect(
    page.getByText("Report received. Awaiting volunteer review.", { exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel("Incident title", { exact: true })).toHaveValue("");
  await expect(page.getByText("Heuristic analysis", { exact: true })).toBeVisible();
});

test("report attaches private evidence and retries upload without duplicating the report", async ({
  page,
}) => {
  await setup(page, true);
  let reportAttempts = 0;
  let mediaAttempts = 0;
  await page.route("**/verify/report", async (route) => {
    reportAttempts++;
    await route.fulfill({
      status: 201,
      json: {
        new_report: { ...report, verified: false, status: "pending" },
        verification: {
          ai_trust_rating: 65,
          tier: "Needs Review",
          should_broadcast: false,
          mode: "heuristic",
          flags: [],
          recommendation: "Review required.",
          analysis: {
            linguistic: { score: 70 },
            nlp: { score: 60 },
            historical: { score: 50 },
            consistency: { score: 100 },
          },
        },
      },
    });
  });
  await page.route(`**/verify/report/${report.id}/media`, async (route) => {
    mediaAttempts++;
    expect(route.request().headers()["authorization"]).toBe("Bearer test-bearer-token");
    expect(route.request().headers()["content-type"]).toContain("multipart/form-data; boundary=");
    expect(route.request().postDataBuffer()?.includes(Buffer.from("site.png"))).toBe(true);
    if (mediaAttempts === 1) {
      await route.fulfill({ status: 503, json: { detail: "Storage unavailable" } });
      return;
    }
    await route.fulfill({
      status: 201,
      json: {
        id: "45ac20af-4db9-4020-956b-7c54527ebf99",
        kind: "image",
        content_type: "image/png",
        size: 13,
        language: null,
        created_at: "2026-11-22T08:00:00+00:00",
      },
    });
  });
  await page.goto("/dashboard/report");
  await page.getByLabel("Incident title", { exact: true }).fill("Water is rising at the bridge");
  await page.getByLabel("City or landmark", { exact: true }).fill("Lahore, Punjab");
  await page.getByLabel("Latitude", { exact: true }).fill("31.52");
  await page.getByLabel("Longitude", { exact: true }).fill("74.35");
  await page
    .getByLabel("What is happening?", { exact: true })
    .fill("I observed water rising over the bridge approach at ten this morning.");
  await page.getByLabel("Add photo or short video").setInputFiles({
    name: "site.png",
    mimeType: "image/png",
    buffer: Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1, 2, 3, 4, 5]),
  });
  await page.getByRole("button", { name: "Submit for review", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(
    "Report saved, but some evidence did not upload",
  );
  await expect(page.getByRole("button", { name: "Retry evidence upload" })).toBeVisible();
  await page.getByRole("button", { name: "Retry evidence upload" }).click();
  await expect(page.getByText("Report received. Awaiting volunteer review.")).toBeVisible();
  expect(reportAttempts).toBe(1);
  expect(mediaAttempts).toBe(2);
});

test("SOS waits for the cancel window, sends device coordinates and acknowledges no dispatch", async ({
  page,
  context,
}) => {
  await setup(page, true);
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 31.52, longitude: 74.35, accuracy: 10 });
  let sent = 0;
  await page.route("**/verify/sos/active", (route) => route.fulfill({ json: null }));
  await page.route("**/verify/sos", async (route) => {
    sent++;
    expect(route.request().postDataJSON()).toEqual({
      latitude: 31.52,
      longitude: 74.35,
      accuracy_m: 10,
      location_source: "gps",
    });
    await route.fulfill({
      status: 202,
      json: {
        id: "signal-1",
        status: "active",
        dispatched: false,
        responders_alerted: 2,
        message: "ok",
      },
    });
  });
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Emergency help", exact: true }).first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await accessible(page);
  await page.getByRole("button", { name: "Send SOS to ResQ responders" }).click();
  await expect(page.getByRole("timer")).toContainText("Sending SOS in");
  await page.getByRole("button", { name: "Cancel SOS" }).click();
  await page.waitForTimeout(1500);
  expect(sent).toBe(0);
  await page.getByRole("button", { name: "Send SOS to ResQ responders" }).click();
  await expect(
    page.getByText(
      "SOS sent. ResQ volunteers and administrators have been alerted. Emergency services have not been dispatched. Contact them directly.",
    ),
  ).toBeVisible({ timeout: 10000 });
  expect(sent).toBe(1);
});

test("shelter sample mode filters capacity and never offers fictional contact numbers", async ({
  page,
}) => {
  await setup(page);
  await page.goto("/shelters?demo=true");
  await expect(page.locator(".shelter-card")).toHaveCount(3);
  await page.getByRole("checkbox", { name: "Space available" }).check();
  await expect(page.locator(".shelter-card")).toHaveCount(2);
  await expect(page.locator('a[href^="tel:"]')).toHaveCount(0);
  await accessible(page);
});

test("expired sessions cannot access protected account routes", async ({ page }) => {
  await setup(page);
  await page.addInitScript(
    (session) =>
      localStorage.setItem("resq_session", JSON.stringify({ ...session, expires_at: 1 })),
    session,
  );
  await page.goto("/profile");
  await expect(page).toHaveURL(/signin/);
  await expect(page.getByRole("heading", { name: "Sign in", exact: true })).toBeVisible();
  await accessible(page);
});

test("password recovery forwards the actual token", async ({ page }) => {
  await setup(page);
  await page.route("**/auth/reset-password", async (route) => {
    expect(route.request().headers()["authorization"]).toBe("Bearer actual-recovery-token");
    expect(route.request().postDataJSON()).toEqual({ new_password: "new-password-123" });
    await route.fulfill({ json: { message: "Password changed" } });
  });
  await page.goto("/reset-password#access_token=actual-recovery-token&type=recovery");
  await page.getByLabel("Password", { exact: true }).fill("new-password-123");
  await page.getByRole("button", { name: "Reset password", exact: true }).click();
  await expect(page).toHaveURL(/\/signin$/);
});

test("small English screens and safety guide remain keyboard-accessible", async ({ page }) => {
  await setup(page);
  await page.setViewportSize({ width: 320, height: 700 });
  await page.goto("/dashboard");
  await noOverflow(page);
  await page.getByRole("link", { name: "Community Q&A", exact: true }).first().click();
  await page.getByRole("button", { name: "Safety guide", exact: true }).click();
  await page.locator("summary").first().focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText(/It summarises automated language/)).toBeVisible();
  await noOverflow(page);
  await accessible(page);
});

test("push invalidations refresh the feed without reloading the page", async ({ page }) => {
  await setup(page);
  let stream: WebSocketRoute | undefined;
  await page.routeWebSocket("**/verify/stream", (ws) => {
    stream = ws;
    ws.send(JSON.stringify({ type: "connected" }));
  });
  await page.goto("/dashboard");
  await expect(page.locator(".incident-row")).toHaveCount(2);
  await page.route("**/verify/feed**", (route) => route.fulfill({ json: [report] }));
  await expect.poll(() => !!stream).toBeTruthy();
  stream?.send(JSON.stringify({ type: "feed_updated" }));
  await expect(page.locator(".incident-row")).toHaveCount(1);
});

test("the map section reports tile failures and localizes zoom controls", async ({ page }) => {
  await setup(page);
  await page.route("**/*.tile.openstreetmap.org/**", (route) => route.abort());
  await page.goto("/dashboard/map");
  await expect(page.locator(".leaflet-container")).toBeVisible();
  await expect(
    page.getByText("Map tiles unavailable. Use the alert list for incident locations."),
  ).toBeVisible();
  await page.getByRole("button", { name: "اردو", exact: true }).click();
  await expect(page.getByRole("button", { name: "نقشہ بڑا کریں", exact: true })).toBeVisible();
  await accessible(page);
});

test("sample mode cannot submit real reports or record an SOS location", async ({ page }) => {
  await setup(page, true);
  await page.goto("/dashboard/report?demo=true");
  await expect(page.getByLabel("Incident title", { exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Submit for review", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Emergency help", exact: true }).first().click();
  await expect(page.getByRole("button", { name: "Record my emergency location" })).toHaveCount(0);
  await expect(
    page.getByRole("link", { name: "Call Rescue 1122 (Punjab)", exact: true }),
  ).toHaveAttribute("href", "tel:1122");
});

for (const route of ["signin", "signup", "forgot-password", "reset-password"] as const) {
  test(`consistent account flow: ${route} supports mobile, Urdu, dark mode and password controls`, async ({
    page,
  }) => {
    test.setTimeout(60000);
    await setup(page);
    await page.goto(`/${route}`);
    await expect(page.locator(".account-card")).toBeVisible();
    await expect(page.getByRole("main")).toHaveCount(1);
    await expect(page.getByRole("contentinfo")).toHaveCount(1);
    await accessible(page);
    await page.screenshot({ path: `test-results/${route}-consistent-desktop.png`, fullPage: true });
    if (route !== "forgot-password") {
      const password = page.getByLabel("Password", { exact: true });
      await password.fill("a-private-example-123");
      await page.getByRole("button", { name: "Show password", exact: true }).click();
      await expect(password).toHaveAttribute("type", "text");
      await expect(password).toHaveValue("a-private-example-123");
      await page.getByRole("button", { name: "Hide password", exact: true }).click();
      await expect(password).toHaveAttribute("type", "password");
    }
    await page.setViewportSize({ width: 320, height: 800 });
    await noOverflow(page);
    await page.getByRole("button", { name: "اردو", exact: true }).click();
    await page.getByRole("button", { name: "رنگوں کی ترتیب بدلیں", exact: true }).click();
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await noOverflow(page);
    await accessible(page);
    await page.screenshot({ path: `test-results/${route}-consistent-urdu.png`, fullPage: true });
  });
}

for (const scenario of [
  { name: "shelters", path: "/shelters?demo=true", signedIn: false },
  { name: "guide", path: "/qa", signedIn: false },
  { name: "profile", path: "/profile", signedIn: true },
  { name: "review", path: "/verification", signedIn: true },
  { name: "not-found", path: "/a-page-that-does-not-exist", signedIn: false },
] as const) {
  test(`consistent workspace: ${scenario.name} has accessible desktop and Urdu mobile views`, async ({
    page,
  }) => {
    test.setTimeout(60000);
    await setup(page, scenario.signedIn);
    if (scenario.name === "review") {
      await accountStatus(page, {
        role: "volunteer",
        verification_status: "verified",
        can_review_accounts: true,
      });
      const volunteerSession = {
        ...session,
        user: {
          ...session.user,
          app_metadata: { role: "volunteer", verification_status: "verified" },
        },
      };
      await page.addInitScript(
        (value) => localStorage.setItem("resq_session", JSON.stringify(value)),
        volunteerSession,
      );
      await page.route("**/verify/review", (route) =>
        route.fulfill({
          json: [{ ...report, verified: false, status: "pending", reporterTrustScore: 60 }],
        }),
      );
    }
    await page.goto(scenario.path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    if (scenario.name === "review") await expect(page.locator(".review-card")).toHaveCount(1);
    if (scenario.name === "guide") {
      await page.getByRole("button", { name: "Safety guide", exact: true }).click();
      await page.locator("summary").first().click();
    }
    await expect(page.getByRole("contentinfo")).toHaveCount(1);
    await accessible(page);
    await page.screenshot({
      path: `test-results/${scenario.name}-consistent-desktop.png`,
      fullPage: true,
    });
    await page.setViewportSize({ width: 320, height: 800 });
    await noOverflow(page);
    await page.getByRole("button", { name: "اردو", exact: true }).click();
    await page.getByRole("button", { name: "رنگوں کی ترتیب بدلیں", exact: true }).click();
    await page.setViewportSize({ width: 390, height: 844 });
    await noOverflow(page);
    await accessible(page);
    await page.screenshot({
      path: `test-results/${scenario.name}-consistent-urdu.png`,
      fullPage: true,
    });
  });
}

test("consistent review workspace distinguishes a failed queue from an empty queue and records a review", async ({
  page,
}) => {
  await setup(page);
  await accountStatus(page, {
    role: "volunteer",
    verification_status: "verified",
    can_review_accounts: true,
  });
  const volunteerSession = {
    ...session,
    user: { ...session.user, app_metadata: { role: "volunteer", verification_status: "verified" } },
  };
  await page.addInitScript(
    (value) => localStorage.setItem("resq_session", JSON.stringify(value)),
    volunteerSession,
  );
  let failed = true;
  let reviewed = false;
  await page.route("**/verify/review", (route) =>
    failed
      ? route.fulfill({ status: 503, json: { detail: "Unavailable" } })
      : route.fulfill({
          json: reviewed
            ? []
            : [{ ...report, verified: false, status: "pending", reporterTrustScore: 60 }],
        }),
  );
  await page.route("**/verify/vote", async (route) => {
    expect(route.request().headers()["authorization"]).toBe("Bearer test-bearer-token");
    expect(route.request().postDataJSON()).toEqual({ report_id: report.id, action: "upvote" });
    reviewed = true;
    await route.fulfill({ json: report });
  });
  await page.goto("/verification");
  await expect(page.getByRole("heading", { name: /Updates unavailable/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "No reports awaiting review" })).toHaveCount(0);
  failed = false;
  await page.getByRole("button", { name: "Try again", exact: true }).click();
  await page.getByRole("button", { name: "Confirm incident", exact: true }).click();
  await expect(page.getByRole("heading", { name: "No reports awaiting review" })).toBeVisible();
});

test("consistent pending-volunteer view never requests the moderation queue", async ({ page }) => {
  await setup(page);
  await accountStatus(page, {
    role: "volunteer",
    status: "pending",
    verification_status: "pending",
  });
  const pendingSession = {
    ...session,
    user: { ...session.user, app_metadata: { role: "volunteer", verification_status: "pending" } },
  };
  await page.addInitScript(
    (value) => localStorage.setItem("resq_session", JSON.stringify(value)),
    pendingSession,
  );
  const requests: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/verify/review")) requests.push(request.url());
  });
  await page.goto("/verification");
  await expect(page).toHaveURL(/account-approval$/);
  await expect(
    page.getByRole("heading", { name: "Your application is awaiting review" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Confirm incident", exact: true })).toHaveCount(0);
  await accessible(page);
  expect(requests).toEqual([]);
});

test("consistent motion works across every route layout without a motion toggle", async ({
  page,
}) => {
  test.setTimeout(60000);
  await setup(page);
  await accountStatus(page, {
    role: "volunteer",
    verification_status: "verified",
    can_review_accounts: true,
  });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const volunteerSession = {
    ...session,
    user: { ...session.user, app_metadata: { role: "volunteer", verification_status: "verified" } },
  };
  await page.addInitScript(
    (value) => localStorage.setItem("resq_session", JSON.stringify(value)),
    volunteerSession,
  );
  await page.route("**/verify/review", (route) => route.fulfill({ json: [] }));
  await page.route("**/accounts/review", (route) => route.fulfill({ json: [] }));
  for (const path of [
    "/dashboard",
    "/shelters?demo=true",
    "/qa",
    "/profile",
    "/verification",
    "/account-approval",
    "/account-review",
    "/verify-email",
    "/signin",
    "/signup",
    "/forgot-password",
    "/reset-password",
    "/missing-page",
  ]) {
    await page.goto(path);
    await expect(page.locator(".route-content")).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-motion", "on");
    await expect
      .poll(() =>
        page
          .locator(".route-content")
          .evaluate((element) => getComputedStyle(element).animationName),
      )
      .toBe("enter-scene");
    await expect
      .poll(() =>
        page
          .locator(".orbit-artwork > span:nth-child(3)")
          .first()
          .evaluate((element) => getComputedStyle(element).animationName),
      )
      .toBe("orbit-turn");
  }
  await expect(page.getByRole("contentinfo").getByRole("button")).toHaveCount(0);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(page.locator("html")).toHaveAttribute("data-motion", "off");
  await expect
    .poll(() =>
      page
        .locator(".orbit-artwork > span:nth-child(3)")
        .first()
        .evaluate((element) => getComputedStyle(element).animationName),
    )
    .toBe("none");
  await page.goto("/qa");
  await expect(page.locator("html")).toHaveAttribute("data-motion", "off");
  await expect
    .poll(() =>
      page.locator(".route-content").evaluate((element) => getComputedStyle(element).animationName),
    )
    .toBe("none");
});

for (const flow of ["signin", "signup"] as const) {
  test(`Google ${flow} completes PKCE once and respects account approval`, async ({ page }) => {
    await setup(page);
    if (flow === "signup")
      await accountStatus(page, { status: "unsubmitted", revision: 0, city: "" });
    let exchangeCount = 0;
    let expectedVerifier = "";
    await page.route("**/auth/google/start", async (route) => {
      const body = route.request().postDataJSON() as {
        redirect_uri: string;
        state: string;
        code_challenge: string;
      };
      expect(body.redirect_uri).toBe("http://127.0.0.1:8080/auth/callback");
      expect(body.state).toMatch(/^[A-Za-z0-9_-]{43}$/);
      expect(body.code_challenge).toMatch(/^[A-Za-z0-9_-]{43}$/);
      const pending = await page.evaluate(
        () =>
          JSON.parse(sessionStorage.getItem("resq_google_oauth") || "null") as {
            verifier: string;
            returnTo: string;
          },
      );
      expectedVerifier = pending.verifier;
      expect(pending.returnTo).toBe(flow === "signin" ? "/profile" : "/dashboard");
      expect(JSON.stringify(body)).not.toContain(expectedVerifier);
      const url = new URL("https://accounts.example.test/auth/v1/authorize");
      url.search = new URLSearchParams({
        provider: "google",
        code_challenge: body.code_challenge,
        code_challenge_method: "s256",
        redirect_to: `${body.redirect_uri}?state=${body.state}`,
      }).toString();
      await route.fulfill({ json: { url: url.href } });
    });
    await page.route("https://accounts.example.test/auth/v1/authorize?**", async (route) => {
      const authorize = new URL(route.request().url());
      const callback = new URL(authorize.searchParams.get("redirect_to") || "");
      callback.searchParams.set("code", "one-time-google-code");
      await route.fulfill({ status: 302, headers: { location: callback.href }, body: "" });
    });
    await page.route("**/auth/google/exchange", async (route) => {
      exchangeCount++;
      expect(route.request().postDataJSON()).toEqual({
        auth_code: "one-time-google-code",
        code_verifier: expectedVerifier,
      });
      await route.fulfill({
        json: {
          session: {
            ...session,
            access_token: "google-access-token",
            refresh_token: "must-not-be-saved",
            provider_token: "must-not-be-saved",
            user: {
              ...session.user,
              email: "person@gmail.com",
              user_metadata: { full_name: "Google Citizen" },
              app_metadata: { provider: "google" },
            },
          },
        },
      });
    });
    await page.goto(flow === "signin" ? "/profile" : "/signup");
    await page.getByRole("button", { name: "Continue with Google", exact: true }).click();
    await expect(page).toHaveURL(flow === "signin" ? /\/profile$/ : /\/account-approval$/);
    expect(exchangeCount).toBe(1);
    const saved = await page.evaluate(() => localStorage.getItem("resq_session"));
    expect(saved).toContain("google-access-token");
    expect(saved).not.toContain("must-not-be-saved");
    expect(await page.evaluate(() => sessionStorage.getItem("resq_google_oauth"))).toBeNull();
    if (flow === "signin")
      await expect(
        page.getByRole("heading", { name: "Google Citizen", exact: true }),
      ).toBeVisible();
    else {
      await expect(
        page.getByRole("heading", { name: "Complete your community application" }),
      ).toBeVisible();
      await expect(page.getByLabel("Full name", { exact: true })).toHaveValue("Google Citizen");
    }
  });
}

test("Google provider unavailability leaves email sign-in usable", async ({ page }) => {
  await setup(page);
  await page.route("**/auth/google/start", (route) =>
    route.fulfill({ status: 503, json: { detail: "Google provider is not enabled" } }),
  );
  await page.goto("/signin");
  await page.getByRole("button", { name: "Continue with Google", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Google sign-in is unavailable");
  await expect(page.getByLabel("Email address", { exact: true })).toBeEnabled();
  await expect(
    page.getByRole("button", { name: "Continue with Google", exact: true }),
  ).toBeEnabled();
  expect(await page.evaluate(() => sessionStorage.getItem("resq_google_oauth"))).toBeNull();
  await accessible(page);
});

test("Google sign-in reports blocked tab storage without starting a provider request", async ({
  page,
}) => {
  await setup(page);
  await page.addInitScript(() => {
    const original = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key === "resq_google_oauth") throw new Error("Blocked");
      original.call(this, key, value);
    };
  });
  let starts = 0;
  await page.route("**/auth/google/start", (route) => {
    starts++;
    return route.fulfill({ status: 500 });
  });
  await page.goto("/signup");
  await page.getByRole("button", { name: "Continue with Google", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Allow browser storage");
  expect(starts).toBe(0);
  await expect(page.getByLabel("Full name", { exact: true })).toBeEnabled();
});

test("Google callback rejects missing state and clears authorization details from the URL", async ({
  page,
}) => {
  await setup(page);
  let exchanges = 0;
  await page.route("**/auth/google/exchange", (route) => {
    exchanges++;
    return route.fulfill({ status: 500 });
  });
  await page.goto("/auth/callback?code=untrusted-code&state=untrusted");
  await expect(page.getByRole("alert")).toContainText("no longer valid");
  await expect(page).toHaveURL(/\/auth\/callback$/);
  expect(exchanges).toBe(0);
  await accessible(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('button[lang="ur"]').click();
  await page.locator(".header-actions > button").click();
  await noOverflow(page);
  await accessible(page);
});

test("Google cancellation keeps an existing session and shows a localized retry view", async ({
  page,
}) => {
  await setup(page, true);
  await page.addInitScript(() =>
    sessionStorage.setItem(
      "resq_google_oauth",
      JSON.stringify({
        verifier: "v".repeat(64),
        state: "s".repeat(43),
        returnTo: "/profile",
        createdAt: Date.now(),
      }),
    ),
  );
  await page.goto(
    `/auth/callback?state=${"s".repeat(43)}#error=access_denied&error_description=private-provider-details`,
  );
  await expect(page.getByRole("alert")).toContainText("was cancelled");
  await expect(page).toHaveURL(/\/auth\/callback$/);
  expect(await page.evaluate(() => localStorage.getItem("resq_session"))).toContain(
    "test-bearer-token",
  );
  await expect(page.getByText("private-provider-details")).toHaveCount(0);
});

const nearbyShelter = {
  id: "5d1c2b6e-8f0a-4b1e-9a51-2a7d3c9e1f00",
  name: "Data Darbar Relief Hall",
  nameUr: "داتا دربار ریلیف ہال",
  city: "Lahore",
  cityUr: "لاہور",
  address: "Circular Road, Lahore",
  latitude: 31.6,
  longitude: 74.3,
  capacity: 200,
  occupancy: 50,
  phone: null,
  updatedAt: new Date().toISOString(),
  facilities: ["Water"],
};

test("shelters near me sorts by distance, offers directions and explains an expanded radius", async ({
  page,
  context,
}) => {
  await setup(page);
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 31.52, longitude: 74.35 });
  await page.route("**/verify/shelters/nearby**", async (route) => {
    const url = new URL(route.request().url());
    expect([url.searchParams.get("lat"), url.searchParams.get("lng")]).toEqual([
      "31.52000",
      "74.35000",
    ]);
    await route.fulfill({
      json: { radiusKm: 50, expanded: true, shelters: [{ ...nearbyShelter, distanceKm: 23.4 }] },
    });
  });
  await page.route("**/*.tile.openstreetmap.org/**", (route) => route.abort());
  await page.goto("/shelters");
  await page.getByRole("button", { name: "Shelters near me" }).click();
  await expect(page.getByText(/No shelters within 20 km\./)).toBeVisible();
  await expect(page.getByText("23.4 km away")).toBeVisible();
  // You and the shelter on one map, and ResQ's hazard-aware route from here to it.
  await expect(page.locator(".shelter-map .leaflet-interactive")).toHaveCount(2);
  await expect(page.getByText("You are here")).toBeVisible();
  await expect(page.getByRole("link", { name: "Safe route here" })).toHaveAttribute(
    "href",
    "/dashboard/route?from=31.520000,74.350000&to=31.6,74.3",
  );
  await expect(page.getByRole("link", { name: "Get directions" })).toHaveAttribute(
    "href",
    "https://www.google.com/maps/dir/?api=1&destination=31.6,74.3",
  );
  await accessible(page);
  await mobileUrduCheck(page);
});

test("saved verified alerts remain readable when the feed cannot be reached", async ({ page }) => {
  await setup(page);
  await page.goto("/dashboard");
  await expect(page.locator(".incident-row")).toHaveCount(2);
  await page.route("**/verify/feed**", (route) =>
    route.fulfill({ status: 503, json: { detail: "Unavailable" } }),
  );
  await page.reload();
  await expect(page.getByText(/No connection\. Showing information saved at/)).toBeVisible();
  await expect(page.locator(".incident-row")).toHaveCount(2);
});

test("verified volunteers see the SOS queue, contact details and can respond", async ({ page }) => {
  await setup(page, true);
  await accountStatus(page, { role: "volunteer", verification_status: "verified" });
  const signal = {
    id: "0f8d7c6b-5a49-4382-9170-6e5d4c3b2a19",
    status: "active",
    latitude: 31.52,
    longitude: 74.35,
    accuracy_m: 12,
    location_source: "gps",
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    acknowledged_at: null,
    requester_name: "Test Citizen",
    requester_phone: "+923001234567",
    requester_city: "Lahore",
    acknowledged_by: null,
  };
  let acknowledged = false;
  await page.route("**/api/v1/responders/sos", (route) =>
    route.fulfill({
      json: [
        acknowledged
          ? { ...signal, status: "acknowledged", acknowledged_by: "Ayesha Responder" }
          : signal,
      ],
    }),
  );
  await page.route("**/api/v1/responders/sos/*/acknowledge", async (route) => {
    acknowledged = true;
    const now = new Date().toISOString();
    await route.fulfill({
      json: { ...signal, status: "acknowledged", acknowledged_at: now, updated_at: now },
    });
  });
  await page.goto("/responders/sos");
  await expect(page.getByRole("heading", { name: "SOS responder queue" })).toBeVisible();
  await expect(page.getByText("Needs a responder")).toBeVisible();
  await expect(page.getByRole("link", { name: "Call person" })).toHaveAttribute(
    "href",
    "tel:+923001234567",
  );
  await accessible(page);
  await page.getByRole("button", { name: "I am responding" }).click();
  await expect(page.getByText("Responding: Ayesha Responder")).toBeVisible();
});

test("citizens cannot open the SOS responder queue", async ({ page }) => {
  await setup(page, true);
  await page.goto("/responders/sos");
  await expect(page).not.toHaveURL(/responders/);
});

test("administrators add a shelter record with Urdu fields", async ({ page }) => {
  await setup(page, true);
  await accountStatus(page, { is_admin: true });
  let records: object[] = [];
  await page.route("**/api/v1/admin/shelters", async (route) => {
    if (route.request().method() === "POST") {
      const body = route.request().postDataJSON();
      expect(body).toEqual({
        name: "Model Town Relief Camp",
        nameUr: "ماڈل ٹاؤن ریلیف کیمپ",
        city: "Lahore",
        cityUr: "لاہور",
        address: "Block C, Model Town",
        latitude: 31.48,
        longitude: 74.32,
        capacity: 150,
        occupancy: 0,
        phone: null,
        facilities: ["Water", "First aid"],
        active: true,
      });
      const record = { ...body, id: nearbyShelter.id, updatedAt: new Date().toISOString() };
      records = [record];
      await route.fulfill({ status: 201, json: record });
    } else {
      await route.fulfill({ json: records });
    }
  });
  await page.goto("/admin/shelters");
  await expect(page.getByText("No shelter records yet.")).toBeVisible();
  await page.getByRole("button", { name: "Add shelter" }).click();
  await page.getByLabel("Name (English)").fill("Model Town Relief Camp");
  await page.getByLabel("Name (Urdu)").fill("ماڈل ٹاؤن ریلیف کیمپ");
  await page.getByLabel("City (English)").fill("Lahore");
  await page.getByLabel("City (Urdu)").fill("لاہور");
  await page.getByLabel("Address").fill("Block C, Model Town");
  await page.getByLabel("Latitude").fill("31.48");
  await page.getByLabel("Longitude").fill("74.32");
  await page.getByLabel("Capacity").fill("150");
  await page.getByLabel("Facilities, comma separated").fill("Water, First aid");
  await accessible(page);
  await page.getByRole("button", { name: "Save shelter" }).click();
  await expect(page.getByText("Shelter saved.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Model Town Relief Camp" })).toBeVisible();
});

const pendingShelter = {
  ...nearbyShelter,
  id: "7e2d3c4b-5a69-4b8e-9f10-3b4c5d6e7f80",
  name: "Gulberg Community Hall",
  nameUr: "گلبرگ کمیونٹی ہال",
  address: "Street 4, Gulberg III",
  latitude: 31.52,
  longitude: 74.35,
  capacity: 80,
  occupancy: 0,
  active: false,
  review: {
    status: "pending",
    submitted_by: "citizen-1",
    submitted_at: new Date().toISOString(),
    reviewed_by: null,
    reviewed_at: null,
    note: null,
  },
};

test("approved members register a shelter that waits for verification", async ({ page }) => {
  await setup(page, true);
  let mine: object[] = [];
  await page.route("**/api/v1/shelters/mine", (route) => route.fulfill({ json: mine }));
  await page.route("**/api/v1/shelters", async (route) => {
    const body = route.request().postDataJSON();
    // Members can never publish directly: a registration carries no "active" flag.
    expect(body).toEqual({
      name: "Gulberg Community Hall",
      nameUr: "گلبرگ کمیونٹی ہال",
      city: "Lahore",
      cityUr: "لاہور",
      address: "Street 4, Gulberg III",
      latitude: 31.52,
      longitude: 74.35,
      capacity: 80,
      occupancy: 0,
      phone: null,
      facilities: ["Water"],
    });
    mine = [pendingShelter];
    await route.fulfill({ status: 201, json: pendingShelter });
  });
  await page.goto("/shelters");
  await page.getByRole("button", { name: "Register a shelter" }).click();
  await page.getByLabel("Name (English)").fill("Gulberg Community Hall");
  await page.getByLabel("Name (Urdu)").fill("گلبرگ کمیونٹی ہال");
  await page.getByLabel("City (English)").fill("Lahore");
  await page.getByLabel("City (Urdu)").fill("لاہور");
  await page.getByLabel("Address").fill("Street 4, Gulberg III");
  await page.getByLabel("Latitude").fill("31.52");
  await page.getByLabel("Longitude").fill("74.35");
  await page.getByLabel("Capacity").fill("80");
  await page.getByLabel("Facilities, comma separated").fill("Water");
  await expect(page.getByLabel("Open and listed publicly")).toHaveCount(0);
  await accessible(page);
  await page.getByRole("button", { name: "Submit for verification" }).click();
  await expect(page.getByText(/The shelter is waiting for verification/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Your shelter registrations" })).toBeVisible();
  await expect(page.locator(".my-shelters")).toContainText("Awaiting verification");
  await noOverflow(page);
});

test("signed-in members who are not approved are asked to finish approval first", async ({
  page,
}) => {
  await setup(page, true);
  await accountStatus(page, { status: "pending" });
  await page.goto("/shelters");
  await expect(page.getByRole("heading", { name: "Register a shelter" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Register a shelter" })).toHaveCount(0);
});

test("verified volunteers verify a registered shelter with a note", async ({ page }) => {
  await setup(page, true);
  await accountStatus(page, { role: "volunteer", verification_status: "verified" });
  await page.addInitScript((value) => localStorage.setItem("resq_session", JSON.stringify(value)), {
    ...session,
    user: { ...session.user, app_metadata: { role: "volunteer", verification_status: "verified" } },
  });
  await page.route("**/verify/review", (route) => route.fulfill({ json: [] }));
  let decided = false;
  await page.route("**/api/v1/shelters/review", (route) =>
    route.fulfill({
      json: decided ? [] : [{ ...pendingShelter, submitted_by_name: "Test Citizen" }],
    }),
  );
  await page.route(`**/api/v1/shelters/${pendingShelter.id}/review`, async (route) => {
    expect(route.request().postDataJSON()).toEqual({
      decision: "verified",
      note: "Called the warden, hall is open",
    });
    decided = true;
    await route.fulfill({
      json: {
        ...pendingShelter,
        active: true,
        review: { ...pendingShelter.review, status: "verified" },
      },
    });
  });
  await page.goto("/verification");
  await expect(page.getByRole("heading", { name: "Shelters to verify" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Gulberg Community Hall" })).toBeVisible();
  await expect(page.getByText("Registered by: Test Citizen")).toBeVisible();
  await page.getByLabel("How did you verify it?").fill("Called the warden, hall is open");
  await accessible(page);
  await page.getByRole("button", { name: "Verify shelter" }).click();
  await expect(page.getByText("No shelters awaiting verification.")).toBeVisible();
});

test("profile shows earned reputation and volunteer badge progress", async ({ page }) => {
  await setup(page, true);
  await accountStatus(page, { role: "volunteer", verification_status: "verified" });
  await page.route("**/verify/reputation", (route) =>
    route.fulfill({
      json: {
        trustScore: 70,
        reportsSubmitted: 3,
        reportsVerified: 2,
        reportsRejected: 0,
        reviewsCompleted: 7,
        badgeLevel: 1,
        badge: "bronze",
        nextBadgeAt: 25,
      },
    }),
  );
  await page.goto("/profile");
  await expect(page.getByRole("heading", { name: "Your reputation" })).toBeVisible();
  await expect(page.getByText("Bronze reviewer")).toBeVisible();
  await expect(page.getByText("18 more reviews to the next badge")).toBeVisible();
  await accessible(page);
});

test("every alert has English and Urdu voice that plays the server audio, with device fallback", async ({
  page,
}) => {
  await setup(page);
  await page.addInitScript(() => {
    const played: string[] = [];
    Object.assign(window, { __played: played });
    HTMLMediaElement.prototype.play = function () {
      played.push(this.src);
      return Promise.resolve();
    };
  });
  const track = (language: "en" | "ur", ready: boolean) => ({
    text:
      language === "en" ? "Flood water near the Swat bridge." : "سوات کے پل کے قریب سیلابی پانی۔",
    audio_url: ready ? `/api/v1/voice/incident/${report.id}/${language}.mp3` : null,
    ready,
  });
  let engine = true;
  await page.route(`**/api/v1/voice/incident/${report.id}`, (route) =>
    route.fulfill({
      json: {
        id: report.id,
        kind: "incident",
        engine: engine ? "ready" : "loading",
        en: track("en", engine),
        ur: track("ur", engine),
      },
    }),
  );
  await page.goto("/dashboard");
  await page.locator(".incident-row").first().click();
  const group = page.getByRole("dialog").getByRole("group", { name: "Listen to this alert" });
  await expect(group.getByRole("button", { name: /Listen: English/ })).toBeVisible();
  await accessible(page);
  await group.getByRole("button", { name: /Listen: اردو/ }).click();
  await expect
    .poll(() => page.evaluate(() => (window as unknown as { __played: string[] }).__played))
    .toEqual([expect.stringMatching(new RegExp(`/api/v1/voice/incident/${report.id}/ur[.]mp3$`))]);
  engine = false;
  await page.reload();
  await page.locator(".incident-row").first().click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: /Listen: English/ })
    .click();
  await expect(
    page.getByRole("dialog").getByRole("button", { name: /Listen: English/ }),
  ).toBeVisible();
});

test("new crisis categories can be filtered and verified crises show how long they stay active", async ({
  page,
}) => {
  await setup(page);
  const fire = {
    ...report,
    id: "f1f1f1f1-0000-4000-8000-000000000001",
    title: "Fire in Anarkali market",
    category: "fire",
    expiresAt: new Date(Date.now() + 6 * 3600 * 1000).toISOString(),
    hazardRadiusM: 200,
  };
  await page.route("**/verify/feed**", (route) => route.fulfill({ json: [report, fire] }));
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Fire", exact: true }).click();
  await expect(page.locator(".incident-row")).toHaveCount(1);
  await page.locator(".incident-row").first().click();
  await expect(page.getByRole("dialog")).toContainText("Active until");
  await expect(page.getByRole("dialog")).toContainText("Affected area: 200 m");
  // Citizens cannot end a crisis.
  await expect(page.getByRole("button", { name: "Mark resolved" })).toHaveCount(0);
});

test("verified volunteers keep a crisis active or mark it resolved", async ({ page }) => {
  await setup(page, true);
  await accountStatus(page, { role: "volunteer", verification_status: "verified" });
  const active = { ...report, expiresAt: new Date(Date.now() + 3600 * 1000).toISOString() };
  await page.route("**/verify/feed**", (route) => route.fulfill({ json: [active] }));
  const calls: { path: string; body: unknown }[] = [];
  await page.route("**/verify/incidents/*/*", async (route) => {
    calls.push({
      path: new URL(route.request().url()).pathname,
      body: route.request().postDataJSON(),
    });
    await route.fulfill({ json: active });
  });
  await page.goto("/dashboard");
  await page.locator(".incident-row").first().click();
  await page.getByRole("button", { name: "Still active (+12 h)" }).click();
  await expect(page.getByText("Kept active for 12 more hours.")).toBeVisible();
  await page.getByRole("button", { name: "Mark resolved" }).click();
  await page.getByLabel("What happened?").fill("Water has receded, road reopened");
  await accessible(page);
  await page.getByRole("button", { name: "Confirm crisis is over" }).click();
  await expect.poll(() => calls.length).toBe(2);
  expect(calls).toEqual([
    { path: `/verify/incidents/${report.id}/extend`, body: { hours: 12 } },
    {
      path: `/verify/incidents/${report.id}/resolve`,
      body: { note: "Water has receded, road reopened" },
    },
  ]);
});

test("reviewers choose the affected area when verifying a report", async ({ page }) => {
  await setup(page, true);
  await accountStatus(page, { role: "volunteer", verification_status: "verified" });
  const pending = {
    ...report,
    verified: false,
    status: "pending",
    category: "roadblock",
    reporterTrustScore: 60,
  };
  await page.route("**/verify/review", (route) => route.fulfill({ json: [pending] }));
  let voted: unknown;
  await page.route("**/verify/vote", async (route) => {
    voted = route.request().postDataJSON();
    await route.fulfill({ json: { ...report, category: "roadblock" } });
  });
  await page.route(`**/verify/${report.id}/media`, (route) => route.fulfill({ json: [] }));
  await page.goto("/verification");
  const area = page.getByLabel("Affected area");
  await expect(area).toHaveValue("150");
  await area.selectOption("1000");
  await page.getByRole("button", { name: "Confirm incident" }).first().click();
  await expect
    .poll(() => voted)
    .toEqual({
      report_id: report.id,
      action: "upvote",
      hazard_radius_m: 1000,
    });
});

test("the AI trust panel shows real verification statistics", async ({ page }) => {
  await setup(page);
  await page.route("**/verify/stats**", (route) =>
    route.fulfill({
      json: {
        days: 30,
        submitted: 42,
        verified: 30,
        rejected: 8,
        awaiting_review: 4,
        flagged_by_ai: 9,
        ai_agreement: 0.87,
        average_score_verified: 71.2,
        average_score_rejected: 33.5,
        median_review_minutes: 14.5,
        active_now: 6,
      },
    }),
  );
  await page.goto("/dashboard");
  const stats = page.locator(".trust-stats");
  await expect(stats).toContainText("Verification in the last 30 days");
  await expect(stats).toContainText("42");
  await expect(stats).toContainText("87%");
  await expect(stats).toContainText("14.5 min");
});

test("nearby-only alerts need location and are remembered", async ({ page, context }) => {
  await setup(page);
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 31.5204, longitude: 74.3587 });
  await page.goto("/dashboard");
  const scope = page.getByLabel("Alerts for");
  await expect(scope).toHaveValue("all");
  await scope.selectOption("near");
  await expect(scope).toHaveValue("near");
  expect(await page.evaluate(() => localStorage.getItem("resq:alert-scope"))).toBe("near");
});
