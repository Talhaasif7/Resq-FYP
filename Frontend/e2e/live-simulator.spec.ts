import { test, expect } from "@playwright/test";

test("startup simulation appears on the real dashboard and map automatically", async ({
  page,
  request,
}) => {
  const response = await request.get("http://127.0.0.1:8000/api/v1/mock/agency-feed");
  expect(response.ok()).toBeTruthy();
  const generated = await response.json();
  expect(generated.simulation).toBe(true);
  expect(generated.events).toHaveLength(3);
  await page.route("**/*.tile.openstreetmap.org/**", (route) => route.abort());
  await page.goto("/dashboard");
  await expect(page.getByText(/Live simulation: sample alerts update automatically/)).toBeVisible({
    timeout: 25000,
  });
  await expect(
    page.locator(".incident-row").filter({ hasText: "Simulation:" }).first(),
  ).toBeVisible();
  await page.locator('.dashboard-section[href="/dashboard/map"]').click();
  await expect(page.locator(".leaflet-container")).toBeVisible();
  await expect(page.locator(".leaflet-overlay-pane svg path").first()).toBeAttached();
  await page.screenshot({ path: "test-results/live-simulation-dashboard.png", fullPage: true });
  await page.locator('.dashboard-section[href="/dashboard"]').click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "اردو", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.getByText(/^براہِ راست مشق:/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.screenshot({ path: "test-results/live-simulation-urdu.png", fullPage: true });
});
