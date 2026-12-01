import { useEffect, useRef, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  LocateFixed,
  Loader2,
  MapPin,
  OctagonAlert,
  Route,
  ShieldCheck,
  Volume2,
  X,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import { api, ApiError } from "@/lib/api";
import { locate } from "@/lib/geolocation";
import { cancelSpeechFor, speakFor } from "@/lib/speech";
import {
  safeRouteInputSchema,
  safeRouteResponseSchema,
  routingCoverageSchema,
  type DirectRoute,
  type RouteCoordinate,
  type RouteView,
  type SafeRouteFound,
} from "@/lib/contracts";

export type RoutePick = "origin" | "destination" | null;
const routeVoice = Symbol("route-voice");
/** Typical city driving speed used only to give a rough time estimate. */
const ESTIMATE_KMH = 25;
export default function SafeRoutePlanner({
  onRoute,
  onPick,
  onLoadMap,
  onCoverage,
  picked,
  reportEpoch,
  readOnly = false,
  initial,
}: {
  onRoute: (route: RouteView | undefined) => void;
  onPick: (point: RoutePick) => void;
  onLoadMap: () => void;
  onCoverage: (bounds: [number, number, number, number]) => void;
  picked?: { point: Exclude<RoutePick, null>; coordinate: RouteCoordinate };
  reportEpoch: number;
  readOnly?: boolean;
  /** Start/end from a link (e.g. "Safe route here" on a shelter); calculated straight away. */
  initial?: { origin?: RouteCoordinate; destination?: RouteCoordinate };
}) {
  const { t, isUrdu, language } = useTranslation();
  const { user, isApproved } = useAuth();
  const client = useQueryClient();
  const text = (point?: RouteCoordinate) =>
    point
      ? { latitude: String(point.latitude), longitude: String(point.longitude) }
      : { latitude: "", longitude: "" };
  const [origin, setOrigin] = useState(() => text(initial?.origin));
  const [destination, setDestination] = useState(() => text(initial?.destination));
  const [request, setRequest] = useState<{
    origin: RouteCoordinate;
    destination: RouteCoordinate;
  }>();
  // A link with both ends ("Safe route here") is checked as soon as the account is known to be
  // approved; with only a destination the person adds a start point (or uses their location).
  const linked = useRef(false);
  useEffect(() => {
    if (linked.current || !isApproved || readOnly || !initial?.origin) return;
    linked.current = true;
    const parsed = safeRouteInputSchema.safeParse(initial);
    if (!parsed.success) return;
    onLoadMap();
    setRequest(parsed.data);
  }, [initial, isApproved, readOnly, onLoadMap]);
  const coverage = useQuery({
    queryKey: ["routing-coverage"],
    queryFn: ({ signal }) =>
      api("/routing/coverage", routingCoverageSchema, { signal, authenticate: false }),
    staleTime: 60000,
    retry: false,
  });
  const [error, setError] = useState("");
  const [locating, setLocating] = useState(false);
  const [, setClock] = useState(0);
  const route = useQuery({
    queryKey: ["safe-route", user?.id, request],
    queryFn: ({ signal }) =>
      api("/routing/safe-route", safeRouteResponseSchema, {
        method: "POST",
        body: JSON.stringify(request),
        signal,
      }),
    enabled: !!request && isApproved && !readOnly,
    retry: false,
    gcTime: 0,
    staleTime: 0,
    refetchInterval: 10000,
  });
  const success = route.data?.status === "SAFE_ROUTE_FOUND" ? route.data : undefined;
  const current =
    success &&
    !route.isError &&
    !route.isFetching &&
    isApproved &&
    !readOnly &&
    Date.parse(success.expires_at) > Date.now()
      ? success
      : undefined;
  const noRoute = !!request && !route.isFetching && route.data?.status === "NO_SAFE_ROUTE_FOUND";
  // The ordinary route travels with whichever answer is current, so a blocked
  // route is still shown (and explained) when no safe alternative exists.
  const direct: DirectRoute | undefined =
    (current?.direct ??
      (noRoute && route.data?.status === "NO_SAFE_ROUTE_FOUND" ? route.data.direct : null)) ||
    undefined;
  const view = current || direct ? { safe: current, direct } : undefined;
  const viewKey = view ? `${current?.checked_at ?? ""}|${direct?.distance_m ?? ""}` : "";
  useEffect(() => {
    onRoute(view);
    // viewKey identifies the content; the object itself is rebuilt each render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewKey, onRoute]);
  const number = (value: number) =>
    new Intl.NumberFormat(isUrdu ? "ur-PK" : "en-PK", { maximumFractionDigits: 1 }).format(value);
  const minutes = (metres: number) =>
    number(Math.max(1, Math.round((metres / 1000 / ESTIMATE_KMH) * 60)));
  const blockerName = (item: DirectRoute["blockers"][number]) => {
    const title = isUrdu ? item.title_ur : item.title;
    const place = isUrdu ? item.location_ur : item.location;
    return place ? `${title} (${place})` : title;
  };
  // FR-08: spoken guidance in the selected language when a new route is checked.
  const [voiceNote, setVoiceNote] = useState("");
  const spokenFor = useRef<object>();
  const speakRoute = (found: SafeRouteFound | undefined) => {
    const voice =
      "speechSynthesis" in window
        ? window.speechSynthesis
            .getVoices()
            .find((item) => item.lang.toLowerCase().startsWith(language))
        : undefined;
    if (!voice) {
      setVoiceNote(t("voiceUnavailable"));
      return;
    }
    const blockedText =
      direct?.blocked && direct.blockers[0]
        ? t("routeBlockedVoice").replace("{crisis}", blockerName(direct.blockers[0])) + " "
        : "";
    const text = found
      ? blockedText +
        t("routeVoice")
          .replace(
            "{km}",
            new Intl.NumberFormat(isUrdu ? "ur-PK" : "en-PK", { maximumFractionDigits: 1 }).format(
              found.distance_m / 1000,
            ),
          )
          .replace("{n}", String(found.hazards.coordinates.length))
      : blockedText + t("noSafeRoute");
    const speech = new SpeechSynthesisUtterance(text);
    speech.voice = voice;
    speech.lang = voice.lang;
    speech.rate = 0.95;
    try {
      speakFor(routeVoice, speech);
      setVoiceNote("");
    } catch {
      setVoiceNote(t("voiceFailed"));
    }
  };
  useEffect(() => {
    if (!request || spokenFor.current === request || (!current && !noRoute)) return;
    spokenFor.current = request;
    speakRoute(current);
    // speakRoute reads the latest language through t on each new request
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current, noRoute, request]);
  useEffect(() => () => cancelSpeechFor(routeVoice), []);
  useEffect(() => {
    if (!success) return;
    const timer = setTimeout(
      () => setClock((clock) => clock + 1),
      Math.max(0, Date.parse(success.expires_at) - Date.now()) + 5,
    );
    return () => clearTimeout(timer);
  }, [success]);
  useEffect(() => {
    if (!picked) return;
    const update = {
      latitude: picked.coordinate.latitude.toFixed(6),
      longitude: picked.coordinate.longitude.toFixed(6),
    };
    if (picked.point === "origin") setOrigin(update);
    else setDestination(update);
    setRequest(undefined);
    setError("");
  }, [picked]);
  useEffect(() => {
    if (reportEpoch) void client.invalidateQueries({ queryKey: ["safe-route"] });
  }, [client, reportEpoch]);
  const update = (point: Exclude<RoutePick, null>, field: keyof RouteCoordinate, value: string) => {
    const setter = point === "origin" ? setOrigin : setDestination;
    setter((current) => ({ ...current, [field]: value }));
    setRequest(undefined);
    setError("");
  };
  const location = async () => {
    setLocating(true);
    setError("");
    setRequest(undefined);
    try {
      const coordinate = await locate();
      setOrigin({
        latitude: coordinate.latitude.toFixed(6),
        longitude: coordinate.longitude.toFixed(6),
      });
    } catch {
      setError(t("locationError"));
    } finally {
      setLocating(false);
    }
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!isApproved || readOnly) return;
    const parsed = safeRouteInputSchema.safeParse({
      origin: { latitude: Number(origin.latitude), longitude: Number(origin.longitude) },
      destination: {
        latitude: Number(destination.latitude),
        longitude: Number(destination.longitude),
      },
    });
    if (
      !parsed.success ||
      !origin.latitude ||
      !origin.longitude ||
      !destination.latitude ||
      !destination.longitude
    ) {
      setError(t("invalidRoute"));
      return;
    }
    setError("");
    onPick(null);
    onLoadMap();
    if (JSON.stringify(request) === JSON.stringify(parsed.data)) void route.refetch();
    else setRequest(parsed.data);
  };
  return (
    <section className="safe-route-planner" aria-labelledby="safe-route-heading">
      <div className="panel-heading">
        <span className="section-icon">
          <Route size={19} />
        </span>
        <h3 id="safe-route-heading">{t("safeRouting")}</h3>
      </div>
      <p className="route-note">{t("safeRoutingNote")}</p>
      {!!coverage.data?.areas.length && (
        <div className="routing-coverage">
          <strong>{t("routingCoverage")}</strong>
          {coverage.data.areas.map((area) => (
            <button
              type="button"
              key={area.name}
              className="text-action"
              onClick={() => {
                onLoadMap();
                onCoverage(area.bounds);
              }}
            >
              {area.name}
              <MapPin size={15} />
            </button>
          ))}
        </div>
      )}
      <form className="report-form" onSubmit={submit} aria-busy={route.isFetching}>
        <fieldset disabled={!isApproved || readOnly || locating}>
          <div className="route-endpoint-grid">
            {(["origin", "destination"] as const).map((point) => (
              <div className="route-endpoint" key={point}>
                <strong>{t(point === "origin" ? "routeOrigin" : "routeDestination")}</strong>
                <div className="form-grid">
                  {(["latitude", "longitude"] as const).map((field) => (
                    <label key={field} htmlFor={`route-${point}-${field}`}>
                      {t(field)}
                      <input
                        id={`route-${point}-${field}`}
                        aria-label={`${t(point === "origin" ? "routeOrigin" : "routeDestination")} — ${t(field)}`}
                        type="number"
                        dir="ltr"
                        step="any"
                        min={field === "latitude" ? 23 : 60}
                        max={field === "latitude" ? 37.5 : 78}
                        value={(point === "origin" ? origin : destination)[field]}
                        onChange={(event) => update(point, field, event.target.value)}
                        required
                      />
                    </label>
                  ))}
                </div>
                <button
                  type="button"
                  className="text-action"
                  onClick={() => {
                    onLoadMap();
                    onPick(point);
                  }}
                >
                  <MapPin size={16} />
                  {t(point === "origin" ? "pickRouteOrigin" : "pickRouteDestination")}
                </button>
              </div>
            ))}
          </div>
          <button
            type="button"
            className="text-action"
            disabled={locating}
            onClick={() => void location()}
          >
            {locating ? <Loader2 size={16} className="animate-spin" /> : <LocateFixed size={16} />}
            {t("routeUseLocation")}
          </button>
        </fieldset>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        {route.isError && (
          <p className="form-error" role="alert">
            {route.error instanceof ApiError && route.error.status === 422
              ? t("invalidRoute")
              : isUrdu
                ? t("routeUnavailable")
                : route.error.message}
          </p>
        )}
        {request && success && !current && !route.isFetching && !route.isError && (
          <p className="notice warning" role="status">
            {t("routeExpired")}
          </p>
        )}
        {request &&
          !route.isFetching &&
          !route.isError &&
          route.data?.status === "NO_SAFE_ROUTE_FOUND" && (
            <p className="notice warning" role="status">
              {t("noSafeRoute")}
            </p>
          )}
        {direct && (current || noRoute) && (
          <div className="route-comparison" role="status" aria-live="polite">
            {direct.blocked ? (
              <>
                <p className="notice warning">{t("routeBlockedNotice")}</p>
                <div className="route-option blocked">
                  <OctagonAlert size={18} aria-hidden="true" />
                  <div>
                    <strong>
                      {t("usualRoute")}{" "}
                      <span className="status-badge critical">{t("blocked")}</span>
                    </strong>
                    <p>
                      {number(direct.distance_m / 1000)} {t("kilometres")} · ≈{" "}
                      {minutes(direct.distance_m)} {t("minutesShort")}
                    </p>
                    <small>
                      {t("routePassesThrough")}:{" "}
                      {direct.blockers.slice(0, 3).map(blockerName).join("، ")}
                    </small>
                  </div>
                </div>
                {current && (
                  <div className="route-option safe">
                    <ShieldCheck size={18} aria-hidden="true" />
                    <div>
                      <strong>
                        {t("safeAlternative")}{" "}
                        <span className="status-badge success">{t("clear")}</span>
                      </strong>
                      <p>
                        {number(current.distance_m / 1000)} {t("kilometres")} · ≈{" "}
                        {minutes(current.distance_m)} {t("minutesShort")}
                        {current.distance_m - direct.distance_m > 50 &&
                          ` · ${t("routeLonger").replace("{km}", number((current.distance_m - direct.distance_m) / 1000))}`}
                      </p>
                    </div>
                  </div>
                )}
              </>
            ) : (
              <p className="notice">{t("noCrisisOnRoute")}</p>
            )}
            <small className="field-note">{t("routeEstimateNote")}</small>
          </div>
        )}
        {current && (
          <div className="route-result" role="status">
            <ShieldCheck size={19} />
            <div>
              <strong>{t("routeChecked")}</strong>
              <p>
                {new Intl.NumberFormat(language === "ur" ? "ur-PK" : "en-PK", {
                  maximumFractionDigits: 2,
                }).format(current.distance_m / 1000)}{" "}
                {t("kilometres")} · {current.network}
              </p>
              <small>{t("routeRefreshNote")}</small>
              {voiceNote && <small role="status">{voiceNote}</small>}
            </div>
            <button
              type="button"
              className="icon-action"
              aria-label={t("readRouteAloud")}
              onClick={() => speakRoute(current)}
            >
              <Volume2 size={17} />
            </button>
            <button
              type="button"
              className="icon-action"
              aria-label={t("clearRoute")}
              onClick={() => setRequest(undefined)}
            >
              <X size={17} />
            </button>
          </div>
        )}
        {readOnly ? (
          <p className="notice warning">{t("sampleActions")}</p>
        ) : !user ? (
          <Link
            to="/signin"
            className="action primary"
            state={{ from: "/dashboard/route#safe-route-heading" }}
          >
            {t("signIn")}
          </Link>
        ) : !isApproved ? (
          <Link to="/account-approval" className="action primary">
            {t("completeApproval")}
          </Link>
        ) : (
          <button className="action primary" type="submit" disabled={route.isFetching || locating}>
            {route.isFetching ? (
              <Loader2 size={18} className="animate-spin" />
            ) : (
              <Route size={18} />
            )}
            {t(route.isFetching ? "calculatingRoute" : "findSafeRoute")}
          </button>
        )}
      </form>
    </section>
  );
}
