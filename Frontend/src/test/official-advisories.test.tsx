import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LanguageProvider } from "@/contexts/LanguageContext";
import OfficialAdvisories from "@/components/organisms/OfficialAdvisories";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({ api: vi.fn() }));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  localStorage.clear();
});

it("shows a newly fetched PMD advisory without a page reload or verified hazard label", async () => {
  let advisories: object[] = [];
  vi.mocked(api).mockImplementation(async () => advisories as never);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <LanguageProvider>
        <OfficialAdvisories />
      </LanguageProvider>
    </QueryClientProvider>,
  );

  expect(await screen.findByText("No current official advisories")).toBeInTheDocument();
  advisories = [
    {
      id: "6a46da28-0827-4e91-9d09-61f2480f3028",
      agency: "PMD",
      title: "Rain warning for Lahore",
      description: "Heavy rain may affect parts of Lahore.",
      area: "Lahore and surrounding districts",
      issued_at: "2026-11-22T08:00:00Z",
      expires_at: "2026-11-22T16:00:00Z",
      source_url: "https://cap-sources.s3.amazonaws.com/pk-pmd-en/alert-1.xml",
    },
  ];
  await client.invalidateQueries({ queryKey: ["official-advisories"] });

  expect(await screen.findByText("Rain warning for Lahore")).toBeInTheDocument();
  expect(screen.getByText("New official advisory received")).toBeInTheDocument();
  expect(screen.getByText("Awaiting local review")).toBeInTheDocument();
  expect(screen.queryByText("Verified")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Read source notice" })).toHaveAttribute(
    "href",
    "https://cap-sources.s3.amazonaws.com/pk-pmd-en/alert-1.xml",
  );
});

it("shows scraped NDMA alerts with their severity, advice and source label", async () => {
  vi.mocked(api).mockResolvedValue([
    {
      id: "2b9f1c3e-6a1d-4f3e-9c2a-1d4e5f6a7b8c",
      agency: "NDMA",
      source_label: "NDMA · ndma.gov.pk",
      hazard: "Rain",
      agency_severity: "Severe",
      impact: "Flooding in low-lying areas.",
      advice: "Avoid travel near streams.",
      document: false,
      title: "Rainfall Alert Punjab",
      description: "Rain with thunderstorm expected in upper Punjab.",
      area: "Punjab",
      issued_at: "2026-11-24T04:00:00Z",
      expires_at: "2026-11-27T18:59:00Z",
      source_url: "https://ndma.gov.pk/alerts",
    },
  ] as never);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <LanguageProvider>
        <OfficialAdvisories />
      </LanguageProvider>
    </QueryClientProvider>,
  );
  expect(await screen.findByText("Rainfall Alert Punjab")).toBeInTheDocument();
  expect(screen.getByText("NDMA · ndma.gov.pk")).toBeInTheDocument();
  expect(screen.getByText("Severe · Rain")).toBeInTheDocument();
  expect(screen.getByText("Avoid travel near streams.")).toBeInTheDocument();
  expect(screen.getByText("Awaiting local review")).toBeInTheDocument();
});
