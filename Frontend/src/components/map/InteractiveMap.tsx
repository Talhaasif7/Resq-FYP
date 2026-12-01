import { useRef, useState } from "react";
import {
  Circle,
  CircleMarker,
  GeoJSON,
  MapContainer,
  Polyline,
  Popup,
  TileLayer,
  Tooltip,
  ZoomControl,
  useMap,
  useMapEvents,
} from "react-leaflet";
import { useEffect } from "react";
import { useTranslation } from "@/contexts/LanguageContext";
import type { Crisis, RouteCoordinate, RouteView, Shelter } from "@/lib/contracts";
import type { RoutePick } from "./SafeRoutePlanner";
import "leaflet/dist/leaflet.css";

function MapSelection({ selected, crises }: { selected?: Crisis; crises: Crisis[] }) {
  const map = useMap();
  const fitted = useRef(false);
  useEffect(() => {
    if (
      !selected &&
      !fitted.current &&
      crises.length &&
      crises.every((crisis) => crisis.source === "demo")
    ) {
      fitted.current = true;
      map.fitBounds(
        crises.map((crisis) => [crisis.latitude, crisis.longitude] as [number, number]),
        {
          padding: [30, 30],
          maxZoom: 13,
          animate: !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
        },
      );
    }
  }, [crises, map, selected]);
  useEffect(() => {
    if (selected)
      map.flyTo([selected.latitude, selected.longitude], 9, {
        animate: !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
        duration: 0.5,
      });
  }, [map, selected]);
  return null;
}
function RoutingLayer({
  route,
  picking,
  onPick,
  coverageBounds,
}: {
  route?: RouteView;
  picking?: RoutePick;
  onPick?: (coordinate: RouteCoordinate) => void;
  coverageBounds?: [number, number, number, number];
}) {
  const { t, isUrdu } = useTranslation();
  const map = useMapEvents({
    click: (event) => {
      if (picking) onPick?.({ latitude: event.latlng.lat, longitude: event.latlng.lng });
    },
  });
  const lastGeometry = useRef("");
  useEffect(() => {
    if (coverageBounds) {
      const [west, south, east, north] = coverageBounds;
      map.fitBounds(
        [
          [south, west],
          [north, east],
        ],
        {
          padding: [20, 20],
          animate: !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
        },
      );
    }
  }, [map, coverageBounds]);
  useEffect(() => {
    if (!route) return;
    // Fit both lines so the blocked usual route and its detour are visible together.
    const coordinates = [
      ...(route.safe?.safe_route.coordinates ?? []),
      ...(route.direct?.blocked ? route.direct.route.coordinates : []),
    ];
    if (!coordinates.length) return;
    const signature = JSON.stringify(coordinates);
    if (signature !== lastGeometry.current) {
      lastGeometry.current = signature;
      map.fitBounds(
        coordinates.map(([lon, lat]) => [lat, lon] as [number, number]),
        {
          padding: [30, 30],
          maxZoom: 16,
          animate: !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
        },
      );
    }
  }, [map, route]);
  useEffect(() => {
    if (picking)
      map.getContainer().scrollIntoView({
        block: "center",
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
      });
  }, [map, picking]);
  if (!route) return null;
  const blocked = route.direct?.blocked ? route.direct : undefined;
  const blockedPositions = blocked?.route.coordinates.map(
    ([lon, lat]) => [lat, lon] as [number, number],
  );
  const safe = route.safe;
  const positions =
    safe?.safe_route.coordinates.map(([lon, lat]) => [lat, lon] as [number, number]) ??
    blockedPositions ??
    [];
  if (!positions.length) return null;
  return (
    <>
      {blocked && blockedPositions && (
        <>
          <Polyline
            positions={blockedPositions}
            pathOptions={{
              color: "#b42335",
              weight: 5,
              opacity: 0.9,
              dashArray: "10 8",
              className: "blocked-route-line",
            }}
          >
            <Tooltip sticky>{t("usualRouteBlockedMap")}</Tooltip>
          </Polyline>
          {blocked.blockers.map((item) => (
            <CircleMarker
              key={item.id}
              center={[item.latitude, item.longitude]}
              radius={9}
              pathOptions={{ color: "#ffffff", weight: 3, fillColor: "#b42335", fillOpacity: 1 }}
            >
              <Tooltip>{isUrdu ? item.title_ur : item.title}</Tooltip>
            </CircleMarker>
          ))}
        </>
      )}
      {safe && (
        <GeoJSON
          key={`${safe.hazard_version}-${safe.checked_at}`}
          data={safe.hazards}
          style={{ color: "#b42335", fillColor: "#b42335", fillOpacity: 0.16, weight: 2 }}
        >
          <Tooltip>{t("hazardZones")}</Tooltip>
        </GeoJSON>
      )}
      {safe && (
        <Polyline
          positions={positions}
          interactive={false}
          pathOptions={{ color: "#ffffff", weight: 9, opacity: 0.95 }}
        />
      )}
      {safe && (
        <Polyline
          positions={positions}
          pathOptions={{ color: "#087f43", weight: 5, opacity: 1, className: "safe-route-line" }}
        >
          <Tooltip permanent direction="top">
            {t("mapCheckedRoute")}
          </Tooltip>
        </Polyline>
      )}
      <CircleMarker
        center={positions[0]!}
        radius={7}
        pathOptions={{ color: "#ffffff", weight: 3, fillColor: "#087f43", fillOpacity: 1 }}
      >
        <Tooltip>{t("routeOrigin")}</Tooltip>
      </CircleMarker>
      <CircleMarker
        center={positions[positions.length - 1]!}
        radius={7}
        pathOptions={{ color: "#ffffff", weight: 3, fillColor: "#292334", fillOpacity: 1 }}
      >
        <Tooltip>{t("routeDestination")}</Tooltip>
      </CircleMarker>
    </>
  );
}
function PopupContent({ crisis }: { crisis: Crisis }) {
  const map = useMap();
  const { t, isUrdu } = useTranslation();
  return (
    <div dir={isUrdu ? "rtl" : "ltr"}>
      <strong>{isUrdu ? crisis.titleUr : crisis.title}</strong>
      <p>{isUrdu ? crisis.locationUr : crisis.location}</p>
      <span>
        {t(crisis.severity)} · {crisis.source === "demo" ? t("sample") : t("verified")}
      </span>
      <button className="text-action w-full" onClick={() => map.closePopup()}>
        {t("close")}
      </button>
    </div>
  );
}
export default function InteractiveMap({
  crises = [],
  selected,
  onSelect,
  safeRoute,
  picking,
  onPick,
  coverageBounds,
  shelters = [],
}: {
  shelters?: Shelter[];
  crises?: Crisis[];
  selected?: Crisis;
  onSelect?: (crisis: Crisis) => void;
  safeRoute?: RouteView;
  picking?: RoutePick;
  onPick?: (coordinate: RouteCoordinate) => void;
  coverageBounds?: [number, number, number, number];
}) {
  const { t, language, isUrdu } = useTranslation();
  const [tileError, setTileError] = useState(false);
  return (
    <div className="situation-map" dir="ltr" role="region" aria-label={t("safetyMap")}>
      <MapContainer
        center={[30.8, 69.5]}
        zoom={5}
        zoomControl={false}
        scrollWheelZoom={false}
        style={{ height: "100%", width: "100%" }}
      >
        <ZoomControl key={language} zoomInTitle={t("zoomIn")} zoomOutTitle={t("zoomOut")} />
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          eventHandlers={{
            tileerror: () => setTileError(true),
            tileload: () => setTileError(false),
          }}
        />
        {crises
          .filter((crisis) => crisis.hazardRadiusM)
          .map((crisis) => (
            <Circle
              key={`area-${crisis.id}`}
              center={[crisis.latitude, crisis.longitude]}
              radius={crisis.hazardRadiusM!}
              interactive={false}
              pathOptions={{
                color: "#b42335",
                weight: 1,
                fillOpacity: 0.08,
                dashArray: "4 4",
                className: "crisis-area",
              }}
            />
          ))}
        {crises.map((crisis) => (
          <CircleMarker
            key={crisis.id}
            center={[crisis.latitude, crisis.longitude]}
            radius={crisis.id === selected?.id ? 12 : 8}
            pathOptions={{
              color: "#ffffff",
              weight: 3,
              fillColor:
                crisis.severity === "critical"
                  ? "#b42335"
                  : crisis.severity === "high"
                    ? "#9a5700"
                    : "#16637b",
              fillOpacity: 1,
            }}
            eventHandlers={{
              click: () => {
                if (!picking) onSelect?.(crisis);
              },
            }}
          >
            <Popup closeButton={false}>
              <PopupContent crisis={crisis} />
            </Popup>
          </CircleMarker>
        ))}
        {shelters.map((shelter) => (
          <CircleMarker
            key={`shelter-${shelter.id}`}
            center={[shelter.latitude, shelter.longitude]}
            radius={7}
            interactive={!picking}
            pathOptions={{
              color: "#ffffff",
              weight: 2,
              fillColor: "#087f43",
              fillOpacity: 1,
              className: "shelter-marker",
            }}
          >
            <Tooltip>
              {t("shelter")}: {isUrdu ? shelter.nameUr : shelter.name}
            </Tooltip>
          </CircleMarker>
        ))}
        <MapSelection selected={selected} crises={crises} />
        <RoutingLayer
          route={safeRoute}
          picking={picking}
          onPick={onPick}
          coverageBounds={coverageBounds}
        />
      </MapContainer>
      {picking && (
        <p className="route-pick-prompt" role="status">
          {t(picking === "origin" ? "pickRouteOrigin" : "pickRouteDestination")}
        </p>
      )}
      {tileError && (
        <p role="status" className="map-error">
          {t("mapUnavailable")}
        </p>
      )}
    </div>
  );
}
