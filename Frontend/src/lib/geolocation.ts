import { storage } from "./storage";

const LAST_KNOWN_KEY = "resq:last-location";
/** An SOS may fall back to a saved fix no older than this. */
export const LAST_KNOWN_MAX_AGE_MS = 6 * 60 * 60 * 1000;

export type SavedLocation = {
  latitude: number;
  longitude: number;
  accuracy: number;
  savedAt: number;
};

/** Opens the device's maps app, which routes from the user's current location. */
export function directionsUrl(place: { latitude: number; longitude: number }) {
  return `https://www.google.com/maps/dir/?api=1&destination=${place.latitude},${place.longitude}`;
}

export function locate(): Promise<GeolocationCoordinates> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("Geolocation unavailable"));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => {
        rememberLocation(position.coords);
        resolve(position.coords);
      },
      reject,
      {
        enableHighAccuracy: true,
        timeout: 12000,
        maximumAge: 30000,
      },
    );
  });
}

export function rememberLocation(
  coords: Pick<GeolocationCoordinates, "latitude" | "longitude" | "accuracy">,
) {
  const saved: SavedLocation = {
    latitude: coords.latitude,
    longitude: coords.longitude,
    accuracy: coords.accuracy,
    savedAt: Date.now(),
  };
  storage.set(LAST_KNOWN_KEY, JSON.stringify(saved));
}

/** The most recent saved fix, if recent enough for an emergency fallback. */
export function lastKnownLocation(
  now = Date.now(),
  maxAge = LAST_KNOWN_MAX_AGE_MS,
): SavedLocation | undefined {
  try {
    const saved = JSON.parse(storage.get(LAST_KNOWN_KEY) || "null") as SavedLocation | null;
    if (
      saved &&
      Number.isFinite(saved.latitude) &&
      Number.isFinite(saved.longitude) &&
      now - saved.savedAt >= 0 &&
      now - saved.savedAt <= maxAge
    )
      return saved;
  } catch {
    /* corrupt value: treat as absent */
  }
  return undefined;
}

export function forgetLocation() {
  storage.remove(LAST_KNOWN_KEY);
}
