import { useId } from "react";
import { useTranslation } from "@/contexts/LanguageContext";
import { neighbourPaths, pakistanPaths, projectMapPoint } from "@/data/mapGeography";
import type { Crisis } from "@/lib/contracts";

const cities = [
  { key: "islamabad", latitude: 33.69, longitude: 73.05, dx: 12, dy: 10, anchor: "start" },
  { key: "peshawar", latitude: 34.01, longitude: 71.52, dx: -10, dy: -10, anchor: "end" },
  { key: "lahore", latitude: 31.52, longitude: 74.35, dx: 12, dy: 5, anchor: "start" },
  { key: "karachi", latitude: 24.86, longitude: 67.01, dx: -10, dy: 17, anchor: "end" },
  { key: "quetta", latitude: 30.18, longitude: 66.97, dx: -12, dy: -10, anchor: "end" },
] as const;

export default function MapPreview({ crises = [] }: { crises?: Crisis[] }) {
  const { t } = useTranslation();
  const id = useId().replace(/:/g, "");
  return (
    <div className="map-preview" aria-label={t("mapSketch")} role="img">
      <svg viewBox="0 0 700 400" fill="none" aria-hidden="true">
        <defs>
          <pattern id={`${id}-grid`} width="32" height="32" patternUnits="userSpaceOnUse">
            <path d="M32 0H0V32" stroke="var(--map-grid)" strokeWidth=".6" />
          </pattern>
          <linearGradient
            id={`${id}-land`}
            x1="200"
            y1="340"
            x2="460"
            y2="50"
            gradientUnits="userSpaceOnUse"
          >
            <stop stopColor="var(--map-land-start)" />
            <stop offset="1" stopColor="var(--map-land-end)" />
          </linearGradient>
          <radialGradient id={`${id}-light`}>
            <stop stopColor="var(--map-glow)" stopOpacity=".16" />
            <stop offset="1" stopColor="var(--map-glow)" stopOpacity="0" />
          </radialGradient>
        </defs>
        <rect width="700" height="400" fill={`url(#${id}-grid)`} />
        <ellipse cx="360" cy="185" rx="290" ry="230" fill={`url(#${id}-light)`} />
        <g className="map-neighbours">
          {neighbourPaths.map((path, index) => (
            <path key={index} d={path} />
          ))}
        </g>
        <g className="map-radar" opacity=".45">
          <circle cx="365" cy="195" r="105" />
          <circle cx="365" cy="195" r="180" />
          <circle cx="365" cy="195" r="255" />
        </g>
        {pakistanPaths.map((path, index) => (
          <path
            key={index}
            d={path}
            fill={`url(#${id}-land)`}
            stroke="var(--map-outline)"
            strokeWidth="1.5"
          />
        ))}
        <path className="map-river" d="M420 110Q401 144 410 170T387 227Q358 249 347 282T310 335" />
        <g className="map-city-labels" direction="ltr">
          {cities.map((city) => {
            const [x, y] = projectMapPoint(city.longitude, city.latitude);
            return (
              <g key={city.key}>
                <circle cx={x} cy={y} r="2.5" fill="var(--map-label)" />
                <text x={x + city.dx} y={y + city.dy} textAnchor={city.anchor}>
                  {t(city.key)}
                </text>
              </g>
            );
          })}
        </g>
        {crises.map((crisis) => {
          const [x, y] = projectMapPoint(crisis.longitude, crisis.latitude);
          return (
            <g key={crisis.id} className={`map-incident-marker ${crisis.severity}`}>
              <circle
                className="map-signal-ring"
                cx={x}
                cy={y}
                r="17"
                fill="currentColor"
                opacity=".13"
              />
              <circle cx={x} cy={y} r="10" stroke="currentColor" strokeWidth=".7" opacity=".6" />
              <circle
                cx={x}
                cy={y}
                r="5"
                fill="currentColor"
                stroke="var(--map-marker-border)"
                strokeWidth="2.5"
              />
            </g>
          );
        })}
        <g className="map-coordinate-labels" direction="ltr">
          <text x="20" y="28">
            37° N
          </text>
          <text x="20" y="380">
            24° N
          </text>
          <text x="628" y="380">
            77° E
          </text>
          <path d="M656 32V62M650 38L656 32L662 38" stroke="currentColor" strokeWidth="1.2" />
          <text x="652" y="24">
            N
          </text>
        </g>
      </svg>
      <span className="map-preview-caption">{t("mapSketch")}</span>
    </div>
  );
}
