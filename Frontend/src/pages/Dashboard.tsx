import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import {
  AlertTriangle,
  CheckCheck,
  ChevronRight,
  ClipboardPlus,
  CloudOff,
  Layers,
  LayoutDashboard,
  LocateFixed,
  MapPin,
  Radio,
  RefreshCw,
  Route,
  Search,
  ShieldCheck,
  SlidersHorizontal,
} from "lucide-react";
import AppShell from "@/components/layout/AppShell";
import PageIntro from "@/components/layout/PageIntro";
import ErrorBoundary from "@/components/layout/ErrorBoundary";
import CommunityReporting from "@/components/incidents/CommunityReporting";
import AITrustPanel from "@/components/incidents/AITrustPanel";
import VoicePlayback from "@/components/alerts/VoicePlayback";
import AlertVoice from "@/components/alerts/AlertVoice";
import IncidentLifecycle from "@/components/incidents/IncidentLifecycle";
import TrustStats from "@/components/alerts/TrustStats";
import { CATEGORIES } from "@/lib/contracts";
import { incidentFallback } from "@/lib/alert-voice";
import CommunityChat from "@/components/community/CommunityChat";
import OfficialAdvisories from "@/components/alerts/OfficialAdvisories";
import MapPreview from "@/components/map/MapPreview";
import SafeRoutePlanner, { type RoutePick } from "@/components/map/SafeRoutePlanner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useTranslation } from "@/contexts/LanguageContext";
import { useCrisisFeed } from "@/hooks/use-crisis-feed";
import { demoCrises } from "@/data/demo";
import { api } from "@/lib/api";
import {
  shelterSchema,
  type Category,
  type Crisis,
  type Verification,
  type RouteView,
  type RouteCoordinate,
} from "@/lib/contracts";

const InteractiveMap = lazy(() => import("@/components/map/InteractiveMap"));
const categories = ["all", ...CATEGORIES] as const;
const priority = { critical: 0, high: 1, moderate: 2 };
type DashboardSection = "overview" | "map" | "route" | "report";

export default function Dashboard({ section = "overview" }: { section?: DashboardSection }) {
  const { t, isUrdu, language } = useTranslation();
  const [params, setParams] = useSearchParams();
  const demo = params.get("demo") === "true";
  const feed = useCrisisFeed();
  const client = useQueryClient();
  const [category, setCategory] = useState<Category | "all">("all");
  const [search, setSearch] = useState("");
  const [mapLoaded, setMapLoaded] = useState(section === "map" || section === "route");
  const [selected, setSelected] = useState<Crisis>();
  const [details, setDetails] = useState<Crisis>();
  const [analysis, setAnalysis] = useState<Verification>();
  const [safeRoute, setSafeRoute] = useState<RouteView>();
  // "Safe route here" links: /dashboard/route?from=lat,lng&to=lat,lng
  const routeLink = useMemo(() => {
    const point = (value: string | null) => {
      const [latitude, longitude, extra] = (value ?? "").split(",").map(Number);
      return value && extra === undefined && Number.isFinite(latitude) && Number.isFinite(longitude)
        ? { latitude: latitude as number, longitude: longitude as number }
        : undefined;
    };
    const destination = point(params.get("to"));
    return destination ? { origin: point(params.get("from")), destination } : undefined;
    // read once when the page opens
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const [routePick, setRoutePick] = useState<RoutePick>(null);
  const [routeCoverage, setRouteCoverage] = useState<[number, number, number, number]>();
  const [pickedRoutePoint, setPickedRoutePoint] = useState<{
    point: Exclude<RoutePick, null>;
    coordinate: RouteCoordinate;
  }>();
  const shelters = useQuery({
    queryKey: ["shelters"],
    queryFn: ({ signal }) => api("/verify/shelters", z.array(shelterSchema), { signal }),
    staleTime: 60000,
    retry: 1,
    enabled: section === "overview" || section === "route",
  });
  useEffect(() => {
    if (section === "map" || section === "route") setMapLoaded(true);
  }, [section]);
  useEffect(() => {
    if (section === "route") return;
    setSafeRoute(undefined);
    setRouteCoverage(undefined);
    setRoutePick(null);
    setPickedRoutePoint(undefined);
  }, [section]);
  const crises = useMemo(() => (demo ? demoCrises : feed.data || []), [demo, feed.data]);
  const filtered = useMemo(
    () =>
      crises
        .filter(
          (item) =>
            (category === "all" || item.category === category) &&
            `${item.title} ${item.titleUr} ${item.location} ${item.locationUr}`
              .toLocaleLowerCase()
              .includes(search.trim().toLocaleLowerCase()),
        )
        .sort(
          (a, b) =>
            priority[a.severity] - priority[b.severity] ||
            Date.parse(b.createdAt) - Date.parse(a.createdAt),
        ),
    [crises, category, search],
  );
  const status = demo ? "demo" : feed.connection;
  const date = new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", {
    dateStyle: "medium",
    timeZone: "Asia/Karachi",
  }).format(new Date());
  const changeDemo = () => {
    setParams(demo ? {} : { demo: "true" });
    setSelected(undefined);
    setDetails(undefined);
  };
  const metrics = [
    { icon: Radio, label: t("activeCrises"), value: crises.length, tone: "emerald" },
    {
      icon: AlertTriangle,
      label: t("critical"),
      value: crises.filter((item) => item.severity === "critical").length,
      tone: "red",
    },
    {
      icon: CheckCheck,
      label: t("verifiedReports"),
      value: crises.filter((item) => item.verified).length,
      tone: "blue",
    },
    {
      icon: MapPin,
      label: t("sheltersOpen"),
      value: demo
        ? "—"
        : shelters.data
          ? shelters.data.filter((item) => item.occupancy < item.capacity).length
          : "—",
      tone: "amber",
    },
  ];
  const sectionItems = [
    {
      id: "overview",
      path: "/dashboard",
      icon: LayoutDashboard,
      label: t("dashboard"),
      note: t("overviewSectionNote"),
    },
    {
      id: "map",
      path: "/dashboard/map",
      icon: Layers,
      label: t("safetyMap"),
      note: t("mapSectionNote"),
    },
    {
      id: "route",
      path: "/dashboard/route",
      icon: Route,
      label: t("safeRoutes"),
      note: t("routeSectionNote"),
    },
    {
      id: "report",
      path: "/dashboard/report",
      icon: ClipboardPlus,
      label: t("communityReporting"),
      note: t("reportSectionNote"),
    },
  ] as const;
  const sectionPage = sectionItems.find((item) => item.id === section) ?? sectionItems[0];
  const quickAction =
    section === "overview"
      ? sectionItems[3]
      : section === "map"
        ? sectionItems[2]
        : sectionItems[0];
  const sectionHref = (path: string) => `${path}${demo ? "?demo=true" : ""}`;
  return (
    <AppShell>
      <PageIntro
        eyebrow={
          <>
            {t("nationwide")} <span aria-hidden="true">/</span> {date}
          </>
        }
        title={section === "overview" ? t("overviewTitle") : sectionPage.label}
        description={section === "overview" ? t("overviewSubtitle") : sectionPage.note}
        icon={sectionPage.icon}
        action={
          <Link className="action primary" to={sectionHref(quickAction.path)}>
            <quickAction.icon size={18} />
            {quickAction.label}
          </Link>
        }
      >
        <div
          className={`connection-strip ${demo ? "sample-strip" : feed.isError || status === "offline" ? "disconnected" : ""}`}
          role="status"
        >
          <span className="connection-label">
            {status === "offline" ? (
              <CloudOff size={16} />
            ) : (
              <span className={`connection-dot ${status === "live" ? "connected" : ""}`} />
            )}
            {t(status)}
          </span>
          <span className="connection-description">
            {demo
              ? t("demoNotice")
              : feed.isError || status === "offline"
                ? feed.data?.length
                  ? t("offlineSaved").replace(
                      "{time}",
                      new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", {
                        dateStyle: "medium",
                        timeStyle: "short",
                        timeZone: "Asia/Karachi",
                      }).format(feed.dataUpdatedAt),
                    )
                  : t("feedError")
                : `${t("lastUpdated")}: ${feed.dataUpdatedAt ? new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", { timeStyle: "short", timeZone: "Asia/Karachi" }).format(feed.dataUpdatedAt) : "—"}`}
          </span>
          <button className="text-action" onClick={changeDemo}>
            {demo ? t("exitDemo") : t("showDemo")}
          </button>
        </div>
      </PageIntro>
      <nav className="dashboard-sections" aria-label={t("dashboardSections")}>
        {sectionItems.map(({ id, path, icon: Icon, label, note }) => (
          <Link
            key={id}
            to={sectionHref(path)}
            className={`dashboard-section ${section === id ? "active" : ""}`}
            aria-current={section === id ? "page" : undefined}
          >
            <span className="dashboard-section-icon">
              <Icon size={21} />
            </span>
            <span className="dashboard-section-copy">
              <strong>{label}</strong>
              <small>{note}</small>
            </span>
            <ChevronRight size={17} className="dashboard-section-arrow rtl:rotate-180" />
          </Link>
        ))}
      </nav>
      {section === "overview" && (
        <div className="metrics-grid" aria-label={t("quickStats")}>
          {metrics.map(({ icon: Icon, label, value, tone }) => (
            <div className={`metric metric-${tone}`} key={label}>
              <div className="metric-top">
                <span className={`metric-icon ${tone}`}>
                  <Icon size={20} />
                </span>
                <span className="metric-label">{label}</span>
              </div>
              <div className="metric-value-row">
                <strong className="stat-number">{!demo && feed.isPending ? "—" : value}</strong>
                <span className={`metric-signal ${tone}`} aria-hidden="true">
                  <Icon size={44} strokeWidth={1} />
                </span>
              </div>
            </div>
          ))}
        </div>
      )}
      {!demo && section !== "report" && <OfficialAdvisories />}
      {section !== "report" && (
        <p className="field-note">{demo ? t("demoNotice") : t("feedScope")}</p>
      )}
      {!demo && crises.some((crisis) => crisis.source === "demo") && (
        <p className="notice warning" role="status">
          {t("liveSimulationNotice")}
        </p>
      )}
      {section !== "report" && (
        <div className="situation-grid single">
          {(section === "map" || section === "route") && (
            <section className="panel map-panel">
              <div className="panel-heading">
                <span className="section-icon">
                  <Layers size={19} />
                </span>
                <h2>{t("safetyMap")}</h2>
                <span className="subtle-badge">{t("pakistan")}</span>
              </div>
              <ErrorBoundary
                fallback={
                  <div className="empty-state">
                    <p>{t("mapUnavailable")}</p>
                  </div>
                }
              >
                <Suspense
                  fallback={
                    <div className="map-skeleton shimmer" role="status">
                      {t("mapLoading")}
                    </div>
                  }
                >
                  {mapLoaded || (!demo && crises.some((crisis) => crisis.source === "demo")) ? (
                    <InteractiveMap
                      safeRoute={safeRoute}
                      coverageBounds={routeCoverage}
                      shelters={section === "route" && !demo ? shelters.data : undefined}
                      picking={routePick}
                      onPick={(coordinate) => {
                        if (routePick) setPickedRoutePoint({ point: routePick, coordinate });
                        setRoutePick(null);
                      }}
                      crises={filtered}
                      selected={selected}
                      onSelect={(crisis) => {
                        setSelected(crisis);
                        setDetails(crisis);
                      }}
                    />
                  ) : (
                    <div className="map-preview-container">
                      <MapPreview crises={demo ? filtered : []} />
                      <button className="action map-load-button" onClick={() => setMapLoaded(true)}>
                        <LocateFixed size={17} />
                        {t("loadMap")}
                      </button>
                    </div>
                  )}
                </Suspense>
              </ErrorBoundary>
              <div className="map-footer">
                <div className="map-legend">
                  <span>
                    <i className="legend-marker critical" />
                    {t("critical")}
                  </span>
                  <span>
                    <i className="legend-marker high" />
                    {t("high")}
                  </span>
                  <span>
                    <i className="legend-marker moderate" />
                    {t("moderate")}
                  </span>
                </div>
                <p>{t("mapHint")}</p>
              </div>
              {section === "route" && (
                <SafeRoutePlanner
                  initial={routeLink}
                  onCoverage={setRouteCoverage}
                  onRoute={setSafeRoute}
                  onPick={setRoutePick}
                  onLoadMap={() => setMapLoaded(true)}
                  picked={pickedRoutePoint}
                  reportEpoch={feed.dataUpdatedAt}
                  readOnly={demo}
                />
              )}
            </section>
          )}
          {section === "overview" && (
            <section className="panel feed-panel" aria-labelledby="feed-heading">
              <div className="panel-heading">
                <span className="section-icon">
                  <Radio size={19} />
                </span>
                <h2 id="feed-heading">{t("liveFeed")}</h2>
                <span className="count-badge">{filtered.length}</span>
                <button
                  className="icon-action"
                  aria-label={t("refresh")}
                  disabled={feed.isFetching || demo}
                  onClick={() => void feed.refetch()}
                >
                  <RefreshCw size={16} className={feed.isFetching ? "animate-spin" : ""} />
                </button>
              </div>
              <div className="feed-search">
                <Search size={17} />
                <input
                  aria-label={t("search")}
                  placeholder={t("search")}
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>
              <div className="category-filters" role="group" aria-label={t("category")}>
                {categories.map((item) => (
                  <button
                    key={item}
                    aria-pressed={category === item}
                    onClick={() => setCategory(item)}
                  >
                    {t(item)}
                  </button>
                ))}
              </div>
              <div className="feed-list" aria-busy={!demo && feed.isPending}>
                {!demo && feed.isPending ? (
                  <div className="feed-skeletons" role="status" aria-label={t("connecting")}>
                    {[0, 1, 2].map((i) => (
                      <div className="feed-skeleton shimmer" key={i} />
                    ))}
                  </div>
                ) : filtered.length ? (
                  filtered.map((crisis) => (
                    <button
                      className={`incident-row ${crisis.severity} ${selected?.id === crisis.id ? "selected" : ""}`}
                      key={crisis.id}
                      onClick={() => {
                        setSelected(crisis);
                        setDetails(crisis);
                      }}
                    >
                      <div className="incident-meta">
                        <span className={`status-badge ${crisis.severity}`}>
                          {t(crisis.severity)}
                        </span>
                        <span>
                          {crisis.source === "demo"
                            ? t("sample")
                            : new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", {
                                month: "short",
                                day: "numeric",
                                timeZone: "Asia/Karachi",
                              }).format(new Date(crisis.createdAt))}
                        </span>
                      </div>
                      <h3>{isUrdu ? crisis.titleUr : crisis.title}</h3>
                      <p>
                        <MapPin size={13} />
                        {isUrdu ? crisis.locationUr : crisis.location}
                      </p>
                      <div className="incident-bottom">
                        <span>
                          <ShieldCheck size={14} />
                          {crisis.source === "demo" ? t("sample") : t("verified")}
                        </span>
                        <span className="incident-score">
                          {crisis.trustScore}
                          <small>/100</small>
                          <ChevronRight size={15} className="rtl:rotate-180" />
                        </span>
                      </div>
                    </button>
                  ))
                ) : (
                  <div className="empty-state">
                    <ShieldCheck size={32} strokeWidth={1.3} />
                    <h3>{search || category !== "all" ? t("noResults") : t("noAlerts")}</h3>
                    <p>{t("noAlertsNote")}</p>
                    {search || category !== "all" ? (
                      <button
                        className="text-action"
                        onClick={() => {
                          setCategory("all");
                          setSearch("");
                        }}
                      >
                        {t("resetFilters")}
                      </button>
                    ) : feed.isError ? (
                      <button className="action secondary" onClick={() => void feed.refetch()}>
                        {t("retry")}
                      </button>
                    ) : null}
                  </div>
                )}
              </div>
            </section>
          )}
        </div>
      )}
      {section === "overview" && (
        <>
          <CommunityChat crises={crises} selected={selected} readOnly={demo} />
          <VoicePlayback crisis={selected || crises[0]} />
          <section className="panel" aria-labelledby="trust-stats-heading">
            <h2 id="trust-stats-heading" className="sr-only">
              {t("aiTrustScore")}
            </h2>
            <TrustStats />
          </section>
        </>
      )}
      {section === "route" && (
        <div className="route-notice">
          <SlidersHorizontal size={18} />
          <strong>{t("safeRoutes")}</strong>
          <span>{t("routeNotice")}</span>
        </div>
      )}
      {section === "report" && (
        <>
          <div className="tools-heading">
            <div>
              <p className="eyebrow">{t("platformLabel")}</p>
              <h2>{t("operationalTools")}</h2>
            </div>
            <p>{t("toolsSubtitle")}</p>
          </div>
          <div className="tools-grid">
            <CommunityReporting
              readOnly={demo}
              onVerification={(result) => {
                setAnalysis(result);
                void client.invalidateQueries({ queryKey: ["review"] });
              }}
            />
            <div className="tools-sidebar">
              <AITrustPanel result={analysis} />
            </div>
          </div>
        </>
      )}
      <Dialog
        open={!!details}
        onOpenChange={(open) => {
          if (!open) setDetails(undefined);
        }}
      >
        <DialogContent dir={isUrdu ? "rtl" : "ltr"}>
          {details && (
            <>
              <DialogHeader>
                <span className={`status-badge ${details.severity}`}>{t(details.severity)}</span>
                <DialogTitle>{isUrdu ? details.titleUr : details.title}</DialogTitle>
                <DialogDescription>
                  {isUrdu ? details.locationUr : details.location}
                </DialogDescription>
              </DialogHeader>
              <p dir="auto">
                {isUrdu && details.descriptionUr ? details.descriptionUr : details.description}
              </p>
              <AlertVoice kind="incident" id={details.id} fallback={incidentFallback(details)} />
              <IncidentLifecycle crisis={details} />
              <p className="field-note">{t("analysisNote")}</p>
              <span className="subtle-badge">
                {details.source === "demo" ? t("sample") : t("verified")}
              </span>
              <Link
                className="action secondary"
                to={sectionHref("/dashboard/map")}
                onClick={() => {
                  setMapLoaded(true);
                  setDetails(undefined);
                }}
              >
                {t("safetyMap")}
              </Link>
            </>
          )}
        </DialogContent>
      </Dialog>
    </AppShell>
  );
}
