import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { Clock3, CloudOff, ExternalLink, Radio, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import AlertVoice from "./AlertVoice";
import { useTranslation } from "@/contexts/LanguageContext";

const advisorySchema = z.object({
  id: z.string().uuid(),
  agency: z.enum(["PMD", "NDMA", "PDMA"]),
  source_label: z.string().default("PMD · Alert Hub"),
  hazard: z.string().nullable().default(null),
  agency_severity: z.string().nullable().default(null),
  impact: z.string().nullable().default(null),
  advice: z.string().nullable().default(null),
  document: z.boolean().default(false),
  title: z.string(),
  description: z.string(),
  area: z.string(),
  issued_at: z.string().datetime({ offset: true }),
  expires_at: z.string().datetime({ offset: true }),
  source_url: z.string().url(),
});

export default function OfficialAdvisories() {
  const { t, language } = useTranslation();
  const [newAdvisory, setNewAdvisory] = useState(false);
  const seen = useRef<Set<string> | null>(null);
  const query = useQuery({
    queryKey: ["official-advisories"],
    queryFn: ({ signal }) =>
      api("/api/v1/official-advisories", z.array(advisorySchema), { signal }),
    retry: 1,
    staleTime: 10_000,
    refetchInterval: 30_000,
  });

  useEffect(() => {
    if (!query.data) return;
    const current = new Set(query.data.map((item) => item.id));
    if (seen.current && query.data.some((item) => !seen.current?.has(item.id))) {
      setNewAdvisory(true);
    }
    seen.current = current;
  }, [query.data]);

  useEffect(() => {
    if (!newAdvisory) return;
    const timer = window.setTimeout(() => setNewAdvisory(false), 8000);
    return () => window.clearTimeout(timer);
  }, [newAdvisory]);

  const formatTime = (value: string) =>
    new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: "Asia/Karachi",
    }).format(new Date(value));

  return (
    <section className="panel source-advisories" aria-labelledby="source-advisories-heading">
      <div className="panel-heading">
        <span className="section-icon">
          <Radio size={19} />
        </span>
        <h2 id="source-advisories-heading">{t("sourceAdvisories")}</h2>
        <span className="subtle-badge">{t("sourceCheckInterval")}</span>
        <button
          type="button"
          className="icon-action"
          aria-label={t("refresh")}
          disabled={query.isFetching}
          onClick={() => void query.refetch()}
        >
          <RefreshCw size={16} className={query.isFetching ? "animate-spin" : ""} />
        </button>
      </div>
      <p className="field-note">{t("sourceAdvisoryNote")}</p>
      {newAdvisory && (
        <p className="source-advisory-new" role="status">
          {t("sourceNew")}
        </p>
      )}
      {query.isPending ? (
        <div
          className="source-advisory-skeleton shimmer"
          role="status"
          aria-label={t("connecting")}
        />
      ) : query.isError ? (
        <div className="source-advisory-empty" role="status">
          <CloudOff size={20} />
          <span>{t("sourceUnavailable")}</span>
          <button type="button" className="text-action" onClick={() => void query.refetch()}>
            {t("retry")}
          </button>
        </div>
      ) : query.data.length === 0 ? (
        <p className="source-advisory-empty" role="status">
          {t("sourceNoCurrent")}
        </p>
      ) : (
        <div className="source-advisory-list">
          {query.data.map((item) => (
            <article className="source-advisory-card" key={item.id}>
              <div className="source-advisory-meta">
                <span className="status-badge">{item.source_label}</span>
                {item.agency_severity && (
                  <span
                    className={`status-badge ${/extreme|severe/i.test(item.agency_severity) ? "critical" : "warning"}`}
                  >
                    {item.agency_severity}
                    {item.hazard ? ` · ${item.hazard}` : ""}
                  </span>
                )}
                <span>{t("sourcePendingReview")}</span>
              </div>
              <h3 dir="auto">{item.title}</h3>
              <p dir="auto" className="source-advisory-area">
                {item.area}
              </p>
              <p dir="auto" className="source-advisory-description">
                {item.description}
              </p>
              {item.advice && (
                <p dir="auto" className="source-advisory-description">
                  <strong>{t("sourceAdvice")}: </strong>
                  {item.advice}
                </p>
              )}
              <div className="source-advisory-times">
                <Clock3 size={15} aria-hidden="true" />
                <span>
                  {t("sourceValidUntil")}:{" "}
                  <time dateTime={item.expires_at}>{formatTime(item.expires_at)}</time>
                </span>
              </div>
              <AlertVoice
                kind="advisory"
                id={item.id}
                compact
                fallback={{ en: `${item.title}. ${item.area}. ${item.description}`, ur: "" }}
              />
              <a
                className="text-action"
                href={item.source_url}
                target="_blank"
                rel="noopener noreferrer"
              >
                {t(item.document ? "sourceOpenDocument" : "sourceOpen")}{" "}
                <ExternalLink size={15} aria-hidden="true" />
              </a>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
