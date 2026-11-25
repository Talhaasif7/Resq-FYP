import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { LanguageProvider } from "@/contexts/LanguageContext";
import { useAuth } from "@/contexts/AuthContext";
import EmergencyHelp from "@/components/organisms/EmergencyHelp";
import { api } from "@/lib/api";
import { locate, rememberLocation } from "@/lib/geolocation";

vi.mock("@/contexts/AuthContext", () => ({ useAuth: vi.fn() }));
vi.mock("@/lib/api", async () => ({
  ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")),
  api: vi.fn(),
}));
vi.mock("@/lib/geolocation", async (original) => ({
  ...(await original<typeof import("@/lib/geolocation")>()),
  locate: vi.fn(),
}));

const receipt = {
  id: "sos-1",
  status: "active",
  dispatched: false,
  responders_alerted: 3,
  message: "ok",
};

function renderDialog() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <LanguageProvider>
        <MemoryRouter>
          <EmergencyHelp open onOpenChange={() => undefined} />
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
}

async function tick(seconds: number) {
  for (let i = 0; i < seconds; i++)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.mocked(useAuth).mockReturnValue({
    isAuthenticated: true,
    isApproved: true,
  } as unknown as ReturnType<typeof useAuth>);
  vi.mocked(api).mockImplementation(async (path: string) =>
    path === "/verify/sos/active" ? (null as never) : (receipt as never),
  );
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.clearAllMocks();
  localStorage.clear();
});

const sosCalls = () => vi.mocked(api).mock.calls.filter(([path]) => path === "/verify/sos");

it("waits five seconds before sending, with a working cancel", async () => {
  vi.mocked(locate).mockResolvedValue({
    latitude: 31.52,
    longitude: 74.35,
    accuracy: 8,
  } as GeolocationCoordinates);
  renderDialog();
  fireEvent.click(await screen.findByRole("button", { name: "Send SOS to ResQ responders" }));
  expect(screen.getByRole("timer")).toHaveTextContent("Sending SOS in 5…");
  await tick(3);
  fireEvent.click(screen.getByRole("button", { name: "Cancel SOS" }));
  await tick(5);
  expect(sosCalls()).toHaveLength(0);

  fireEvent.click(screen.getByRole("button", { name: "Send SOS to ResQ responders" }));
  await tick(6);
  expect(sosCalls()).toHaveLength(1);
  expect(JSON.parse(String(sosCalls()[0]?.[2]?.body))).toEqual({
    latitude: 31.52,
    longitude: 74.35,
    accuracy_m: 8,
    location_source: "gps",
  });
  expect(await screen.findByText(/SOS sent\. ResQ volunteers/)).toBeInTheDocument();
});

it("falls back to the last known location when GPS fails", async () => {
  rememberLocation({ latitude: 31.6, longitude: 74.4, accuracy: 20 });
  vi.mocked(locate).mockRejectedValue(new Error("timeout"));
  renderDialog();
  fireEvent.click(await screen.findByRole("button", { name: "Send SOS to ResQ responders" }));
  await tick(6);
  expect(JSON.parse(String(sosCalls()[0]?.[2]?.body))).toMatchObject({
    latitude: 31.6,
    longitude: 74.4,
    location_source: "last_known",
  });
  expect(await screen.findByText(/SOS sent with your last known location/)).toBeInTheDocument();
});

it("shows an open SOS with update and cancel controls", async () => {
  const now = new Date().toISOString();
  vi.mocked(api).mockImplementation(async (path: string) =>
    path === "/verify/sos/active"
      ? ({
          id: "sos-1",
          status: "acknowledged",
          latitude: 31.5,
          longitude: 74.3,
          accuracy_m: null,
          location_source: "gps",
          created_at: now,
          updated_at: now,
          acknowledged_at: now,
        } as never)
      : ({ id: "sos-1", status: "cancelled" } as never),
  );
  renderDialog();
  expect(await screen.findByText(/acknowledged your SOS/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Update my location" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Cancel SOS" }));
  await tick(1);
  expect(vi.mocked(api).mock.calls.some(([path]) => path === "/verify/sos/sos-1/cancel")).toBe(
    true,
  );
});
