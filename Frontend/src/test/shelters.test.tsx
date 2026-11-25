import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { LanguageProvider } from "@/contexts/LanguageContext";
import { MotionProvider } from "@/contexts/MotionContext";
import { useAuth } from "@/contexts/AuthContext";
import Shelters from "@/pages/Shelters";
import { api } from "@/lib/api";
import { locate } from "@/lib/geolocation";

vi.mock("@/contexts/AuthContext", () => ({ useAuth: vi.fn() }));
vi.mock("@/lib/api", async () => ({
  ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")),
  api: vi.fn(),
}));
vi.mock("@/lib/geolocation", async (original) => ({
  ...(await original<typeof import("@/lib/geolocation")>()),
  locate: vi.fn(),
}));

const shelter = (name: string, latitude: number, distanceKm?: number) => ({
  id: name,
  name,
  nameUr: name,
  city: "Lahore",
  cityUr: "لاہور",
  address: "Main Boulevard",
  latitude,
  longitude: 74.3,
  capacity: 100,
  occupancy: 10,
  phone: null,
  updatedAt: new Date().toISOString(),
  facilities: [],
  ...(distanceKm === undefined ? {} : { distanceKm }),
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <LanguageProvider>
        <MotionProvider>
          <MemoryRouter>
            <Shelters />
          </MemoryRouter>
        </MotionProvider>
      </LanguageProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  window.scrollTo = vi.fn() as never;
  vi.mocked(useAuth).mockReturnValue({
    user: null,
    isAuthenticated: false,
    logout: vi.fn(),
  } as unknown as ReturnType<typeof useAuth>);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  localStorage.clear();
});

it("lists nearby shelters by distance with directions and explains an expanded radius", async () => {
  vi.mocked(locate).mockResolvedValue({
    latitude: 31.5,
    longitude: 74.3,
  } as GeolocationCoordinates);
  vi.mocked(api).mockImplementation(async (path: string) =>
    path.startsWith("/verify/shelters/nearby")
      ? ({
          radiusKm: 50,
          expanded: true,
          shelters: [shelter("Nearest Camp", 31.8, 32.4), shelter("Further Hall", 31.9, 44)],
        } as never)
      : ([shelter("Directory Camp", 31.6)] as never),
  );
  renderPage();
  expect(await screen.findByText("Directory Camp")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Shelters near me" }));

  expect(await screen.findByText(/No shelters within 20 km\..*within 50 km/)).toBeInTheDocument();
  expect(vi.mocked(api).mock.lastCall?.[0]).toBe(
    "/verify/shelters/nearby?lat=31.50000&lng=74.30000",
  );
  const names = screen.getAllByRole("heading", { level: 3 }).map((item) => item.textContent);
  expect(names).toEqual(["Nearest Camp", "Further Hall"]);
  expect(screen.getByText("32.4 km away")).toBeInTheDocument();
  expect(screen.getAllByRole("link", { name: "Get directions" })[0]).toHaveAttribute(
    "href",
    "https://www.google.com/maps/dir/?api=1&destination=31.8,74.3",
  );

  fireEvent.click(screen.getByRole("button", { name: "Show all shelters" }));
  expect(await screen.findByText("Directory Camp")).toBeInTheDocument();
});

it("falls back to searching by city name when location is unavailable", async () => {
  vi.mocked(locate).mockRejectedValue(new Error("denied"));
  vi.mocked(api).mockResolvedValue([shelter("Directory Camp", 31.6)] as never);
  renderPage();
  await screen.findByText("Directory Camp");

  fireEvent.click(screen.getByRole("button", { name: "Shelters near me" }));

  expect(await screen.findByText(/Type your city name/)).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: "Search alerts or locations…" })).toHaveFocus();
});
