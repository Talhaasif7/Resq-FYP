import { useEffect } from "react";
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMap } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { useTranslation } from "@/contexts/LanguageContext";
import type { Shelter } from "@/lib/contracts";

type Point = { latitude: number; longitude: number };

function FitAll({ points }: { points: Point[] }) {
  const map = useMap();
  useEffect(() => {
    if (!points.length) return;
    map.fitBounds(
      points.map((point) => [point.latitude, point.longitude] as [number, number]),
      { padding: [30, 30], maxZoom: 15 },
    );
  }, [map, points]);
  return null;
}

/** You (blue) and the nearby shelters (green), so the nearest is obvious at a glance. */
export default function ShelterMap({ you, shelters }: { you: Point; shelters: Shelter[] }) {
  const { t, isUrdu } = useTranslation();
  return (
    <div className="shelter-map" role="region" aria-label={t("sheltersNearMe")}>
      <MapContainer center={[you.latitude, you.longitude]} zoom={13} scrollWheelZoom={false}>
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <FitAll points={[you, ...shelters]} />
        <CircleMarker
          center={[you.latitude, you.longitude]}
          radius={8}
          pathOptions={{ color: "#ffffff", weight: 3, fillColor: "#1d4ed8", fillOpacity: 1 }}
        >
          <Tooltip permanent direction="top">
            {t("youAreHere")}
          </Tooltip>
        </CircleMarker>
        {shelters.map((shelter) => (
          <CircleMarker
            key={shelter.id}
            center={[shelter.latitude, shelter.longitude]}
            radius={9}
            pathOptions={{ color: "#ffffff", weight: 3, fillColor: "#087f43", fillOpacity: 1 }}
          >
            <Tooltip>{isUrdu ? shelter.nameUr : shelter.name}</Tooltip>
          </CircleMarker>
        ))}
      </MapContainer>
    </div>
  );
}
