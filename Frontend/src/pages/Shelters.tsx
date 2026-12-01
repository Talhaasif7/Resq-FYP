import { lazy, Suspense, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import {
  ArrowUpRight,
  Home,
  Layers,
  Loader2,
  LocateFixed,
  MapPin,
  Navigation,
  Phone,
  Plus,
  Route as RouteIcon,
  Search,
} from "lucide-react";
import AppShell from "@/components/layout/AppShell";
import PageIntro from "@/components/layout/PageIntro";
import StateCard from "@/components/layout/StateCard";
import Reveal from "@/components/motion/Reveal";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import { directionsUrl, locate } from "@/lib/geolocation";
import {
  nearbySheltersSchema,
  shelterSchema,
  type NearbyShelters,
  type Shelter,
} from "@/lib/contracts";
import { demoShelters } from "@/data/demo";
import { useAuth } from "@/contexts/AuthContext";
import ShelterForm from "@/components/shelters/ShelterForm";
import MyShelters from "@/components/shelters/MyShelters";

// Leaflet loads only when someone asks for nearby shelters.
const ShelterMap = lazy(() => import("@/components/shelters/ShelterMap"));
import { readSnapshot, saveSnapshot } from "@/lib/offline-cache";

type Listed = Shelter & { distanceKm?: number };

export default function Shelters() {
  const { t, isUrdu, language } = useTranslation();
  const [params, setParams] = useSearchParams();
  const demo = params.get("demo") === "true";
  const [search, setSearch] = useState("");
  const [available, setAvailable] = useState(false);
  const [nearby, setNearby] = useState<NearbyShelters>();
  const [locating, setLocating] = useState(false);
  const [nearbyMessage, setNearbyMessage] = useState("");
  const searchInput = useRef<HTMLInputElement>(null);
  const { isAuthenticated, isApproved } = useAuth();
  const client = useQueryClient();
  const [here, setHere] = useState<{ latitude: number; longitude: number }>();
  const [registering, setRegistering] = useState(false);
  const [registered, setRegistered] = useState(false);
  /** Opens ResQ's hazard-aware route planner from here to the shelter. */
  const safeRouteLink = (shelter: { latitude: number; longitude: number }) =>
    here
      ? `/dashboard/route?from=${here.latitude.toFixed(6)},${here.longitude.toFixed(6)}&to=${shelter.latitude},${shelter.longitude}`
      : `/dashboard/route?to=${shelter.latitude},${shelter.longitude}`;
  const snapshot = useMemo(() => readSnapshot("shelters", z.array(shelterSchema)), []);
  const query = useQuery({
    queryKey: ["shelters"],
    queryFn: async ({ signal }) => {
      const data = await api("/verify/shelters", z.array(shelterSchema), { signal });
      saveSnapshot("shelters", data);
      return data;
    },
    initialData: snapshot?.data,
    initialDataUpdatedAt: snapshot?.savedAt,
    staleTime: 60000,
    retry: 1,
    refetchInterval: 60000,
  });
  const shelters: Listed[] = useMemo(
    () => (demo ? demoShelters : nearby ? nearby.shelters : query.data || []),
    [demo, nearby, query.data],
  );
  const filtered = useMemo(
    () =>
      shelters.filter(
        (item) =>
          (!available || item.occupancy < item.capacity) &&
          `${item.name} ${item.nameUr} ${item.city} ${item.cityUr}`
            .toLocaleLowerCase()
            .includes(search.trim().toLocaleLowerCase()),
      ),
    [shelters, search, available],
  );
  const findNearby = async () => {
    setLocating(true);
    setNearbyMessage("");
    try {
      const coords = await locate();
      setHere({ latitude: coords.latitude, longitude: coords.longitude });
      const result = await api(
        `/verify/shelters/nearby?lat=${coords.latitude.toFixed(5)}&lng=${coords.longitude.toFixed(5)}`,
        nearbySheltersSchema,
      );
      setNearby(result);
      setNearbyMessage(
        !result.shelters.length
          ? t("nearbyNone")
          : result.expanded
            ? t("nearbyExpanded").replace("{km}", String(result.radiusKm))
            : t("nearbyWithin20"),
      );
    } catch {
      // Denied permission, no fix, coordinates outside Pakistan or a network error:
      // the documented fallback is an approximate search by city name.
      setNearby(undefined);
      setNearbyMessage(t("locationForShelters"));
      searchInput.current?.focus();
    } finally {
      setLocating(false);
    }
  };
  const loading = !demo && !nearby && query.isPending;
  return (
    <AppShell>
      <PageIntro
        eyebrow={
          <>
            {t("shelters")} <span aria-hidden="true">/</span> {t("pakistan")}
          </>
        }
        title={t("shelterTitle")}
        description={t("shelterSubtitle")}
        icon={Home}
        action={
          <Link to="/dashboard" className="action primary">
            {t("openDashboard")}
            <ArrowUpRight size={18} />
          </Link>
        }
      />
      {demo && (
        <p className="notice warning" role="status">
          {t("demoNotice")}
        </p>
      )}
      {!demo && !nearby && query.isError && (
        <p className="notice warning" role="status">
          {query.data?.length
            ? t("offlineSaved").replace(
                "{time}",
                new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", {
                  dateStyle: "medium",
                  timeStyle: "short",
                  timeZone: "Asia/Karachi",
                }).format(query.dataUpdatedAt),
              )
            : t("feedError")}
        </p>
      )}
      <div className="directory-toolbar">
        <div className="directory-search">
          <Search size={18} />
          <input
            ref={searchInput}
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder={t("search")}
            aria-label={t("search")}
          />
        </div>
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={available}
            onChange={(event) => setAvailable(event.target.checked)}
          />
          {t("open")}
        </label>
        {!demo &&
          (nearby ? (
            <button
              className="action secondary"
              onClick={() => {
                setNearby(undefined);
                setNearbyMessage("");
              }}
            >
              <Layers size={16} />
              {t("showAllShelters")}
            </button>
          ) : (
            <button
              className="action primary"
              disabled={locating}
              onClick={() => void findNearby()}
            >
              {locating ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <LocateFixed size={16} />
              )}
              {locating ? t("locating") : t("sheltersNearMe")}
            </button>
          ))}
        <button
          className="action secondary"
          onClick={() => {
            setNearby(undefined);
            setNearbyMessage("");
            setParams(demo ? {} : { demo: "true" });
          }}
        >
          {demo ? t("exitDemo") : t("showDemo")}
        </button>
      </div>
      {nearbyMessage && (
        <p
          className={`notice ${nearby?.shelters.length && !nearby.expanded ? "" : "warning"}`}
          role="status"
        >
          {nearbyMessage}
        </p>
      )}
      {nearby && here && nearby.shelters.length > 0 && (
        <Suspense fallback={<div className="map-skeleton shimmer" role="status" />}>
          <ShelterMap you={here} shelters={nearby.shelters} />
        </Suspense>
      )}
      {!demo && isAuthenticated && (
        <section className="panel register-shelter" aria-labelledby="register-shelter-heading">
          <div className="section-heading">
            <span className="section-icon">
              <Plus size={19} />
            </span>
            <h2 id="register-shelter-heading">{t("registerShelter")}</h2>
          </div>
          <p className="field-note">{t("registerShelterNote")}</p>
          {registered && (
            <p className="notice" role="status">
              {t("shelterSubmitted")}
            </p>
          )}
          {!isApproved ? (
            <Link className="text-action" to="/account-approval">
              {t("completeApproval")}
            </Link>
          ) : registering ? (
            <ShelterForm
              endpoint="/api/v1/shelters"
              register
              onDone={async () => {
                setRegistering(false);
                setRegistered(true);
                await client.invalidateQueries({ queryKey: ["my-shelters"] });
              }}
            />
          ) : (
            <button
              className="action secondary"
              onClick={() => {
                setRegistering(true);
                setRegistered(false);
              }}
            >
              <Plus size={16} />
              {t("registerShelter")}
            </button>
          )}
          <MyShelters />
        </section>
      )}
      <Reveal className="directory-note">
        <span className="card-emblem">
          <MapPin size={22} />
        </span>
        <div>
          <strong>{t("directoryHint")}</strong>
          <p>{t("shelterNote")}</p>
        </div>
      </Reveal>
      <div className="section-heading">
        <span className="section-icon">
          <Layers size={19} />
        </span>
        <h2>{nearby ? t("sheltersNearMe") : t("directoryRecords")}</h2>
        <span className="subtle-badge">{loading ? "—" : filtered.length}</span>
      </div>
      {loading ? (
        <div className="shelter-grid" role="status" aria-label={t("connecting")}>
          {[0, 1].map((i) => (
            <div className="panel shimmer h-72" key={i} />
          ))}
        </div>
      ) : filtered.length ? (
        <div className="shelter-grid">
          {filtered.map((shelter, index) => {
            const remaining = shelter.capacity - shelter.occupancy;
            const status =
              remaining === 0 ? "full" : remaining / shelter.capacity < 0.15 ? "limited" : "open";
            const stale = !demo && Date.now() - Date.parse(shelter.updatedAt) > 3600000;
            return (
              <Reveal
                as="article"
                className="panel shelter-card"
                key={shelter.id}
                delay={Math.min(index, 5) * 60}
              >
                <div className="shelter-card-top">
                  <span className="card-emblem">
                    <Home size={23} strokeWidth={1.6} />
                  </span>
                  <span
                    className={`status-badge ${status === "full" ? "critical" : status === "limited" || stale ? "warning" : "success"}`}
                  >
                    {stale ? t("unverified") : t(status)}
                  </span>
                </div>
                <h3>{isUrdu ? shelter.nameUr : shelter.name}</h3>
                <p className="shelter-address">
                  <MapPin size={16} />
                  {isUrdu ? shelter.cityUr : shelter.city}
                  {shelter.distanceKm !== undefined && (
                    <span className="subtle-badge">
                      {t("kmAway").replace(
                        "{km}",
                        new Intl.NumberFormat(isUrdu ? "ur-PK" : "en-PK", {
                          maximumFractionDigits: 1,
                        }).format(shelter.distanceKm),
                      )}
                    </span>
                  )}
                </p>
                <p className="field-note" dir="auto">
                  {shelter.address}
                </p>
                <div className="occupancy">
                  <span>{t("occupancy")}</span>
                  <strong>
                    {shelter.occupancy} / {shelter.capacity}
                  </strong>
                </div>
                <progress
                  className="capacity-bar"
                  data-capacity={status}
                  value={shelter.occupancy}
                  max={shelter.capacity}
                  aria-label={t("occupancy")}
                />
                <p className="field-note">
                  {remaining} {t("spaces")}
                </p>
                <div className="button-row">
                  {!demo && (
                    <Link className="action primary" to={safeRouteLink(shelter)}>
                      <RouteIcon size={16} />
                      {t("safeRouteHere")}
                    </Link>
                  )}
                  <a
                    className="action secondary"
                    href={directionsUrl(shelter)}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    <Navigation size={16} />
                    {t("getDirections")}
                  </a>
                  {!demo && shelter.phone && (
                    <a
                      className="action secondary"
                      href={`tel:${shelter.phone.replace(/[^+\d]/g, "")}`}
                    >
                      <Phone size={16} />
                      {t("callShelter")}
                    </a>
                  )}
                </div>
                <p className="shelter-date">
                  {demo
                    ? t("sample")
                    : `${t("lastUpdated")}: ${new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Karachi" }).format(new Date(shelter.updatedAt))}`}
                </p>
              </Reveal>
            );
          })}
        </div>
      ) : (
        <StateCard
          icon={Home}
          title={search || available ? t("noResults") : t("noShelters")}
          description={t("shelterNote")}
        >
          {query.isError && !demo && !nearby && (
            <button className="action secondary" onClick={() => void query.refetch()}>
              {t("retry")}
            </button>
          )}
        </StateCard>
      )}
    </AppShell>
  );
}
