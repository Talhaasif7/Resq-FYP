import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LanguageProvider } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import OfficialFeedReview from "@/components/organisms/OfficialFeedReview";

vi.mock("@/lib/api", () => ({ api: vi.fn() }));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  localStorage.clear();
});

it("shows PMD CAP health and opens its review document without a map point", async () => {
  vi.mocked(api).mockImplementation(async (path) => {
    if (path.endsWith("/status")) {
      return { enabled: true, sources: { "pmd-cap": "ok_no_current_alerts" } } as never;
    }
    return [
      {
        id: "6a46da28-0827-4e91-9d09-61f2480f3028",
        agency: "PMD",
        source_id: "pmd-cap",
        raw: {
          title: "Rain warning for Lahore",
          source_url: "https://cap-sources.s3.amazonaws.com/pk-pmd-en/alert-1.xml",
          location: "Lahore and surrounding districts",
        },
        candidate: null,
        reasons: ["Invalid or missing event fields: latitude, longitude"],
        revision: 1,
        received_at: "2026-11-22T08:00:00Z",
        status: "PENDING_ADMIN_REVIEW",
      },
    ] as never;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <LanguageProvider>
        <OfficialFeedReview />
      </LanguageProvider>
    </QueryClientProvider>,
  );

  expect(await screen.findByText(/No current advisories/)).toBeInTheDocument();
  const link = await screen.findByRole("link", { name: "Open CAP source (Alert Hub)" });
  expect(link).toHaveAttribute(
    "href",
    "https://cap-sources.s3.amazonaws.com/pk-pmd-en/alert-1.xml",
  );
  expect(screen.getByLabelText("Latitude")).toHaveValue(null);
});
