import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { Check, CloudOff, Loader2, MapPin, ShieldCheck, X } from "lucide-react";
import AppShell from "@/components/layout/AppShell";
import PageIntro from "@/components/layout/PageIntro";
import StateCard from "@/components/layout/StateCard";
import ShelterReviewQueue from "@/components/shelters/ShelterReviewQueue";
import Reveal from "@/components/motion/Reveal";
import { useTranslation } from "@/contexts/LanguageContext";
import { useAuth } from "@/contexts/AuthContext";
import { api } from "@/lib/api";
import { crisisSchema, reviewCrisisSchema } from "@/lib/contracts";
import ReportEvidence from "@/components/incidents/ReportEvidence";

/** Routing avoidance radius offered to reviewers, and the default per category. */
const RADIUS_CHOICES = [50, 150, 300, 500, 1000, 2000, 5000];
const DEFAULT_RADIUS: Record<string, number> = {
  floods: 500,
  earthquakes: 1000,
  security: 300,
  fire: 200,
  protest: 300,
  roadblock: 150,
  landslide: 300,
  smog: 50,
  heatwave: 50,
  other: 300,
};

export default function Verification() {
  const { t, isUrdu } = useTranslation();
  const { user } = useAuth();
  const verified = user?.isAdmin || user?.verificationStatus === "verified";
  const client = useQueryClient();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const queue = useQuery({
    queryKey: ["review", user?.id],
    queryFn: ({ signal }) => api("/verify/review", z.array(reviewCrisisSchema), { signal }),
    enabled: verified,
    retry: false,
    refetchInterval: 30000,
  });
  const [radius, setRadius] = useState<Record<string, number>>({});
  const vote = async (report_id: string, action: "upvote" | "downvote") => {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      await api("/verify/vote", crisisSchema, {
        method: "POST",
        body: JSON.stringify({
          report_id,
          action,
          ...(action === "upvote" && radius[report_id]
            ? { hazard_radius_m: radius[report_id] }
            : {}),
        }),
      });
      await Promise.all([
        client.invalidateQueries({ queryKey: ["review"] }),
        client.invalidateQueries({ queryKey: ["crises"] }),
      ]);
    } catch (error: unknown) {
      setError(
        isUrdu ? t("requestFailed") : error instanceof Error ? error.message : t("requestFailed"),
      );
    } finally {
      setBusy(false);
      pending.current = false;
    }
  };
  return (
    <AppShell>
      <PageIntro
        eyebrow={t("volunteer")}
        title={t("verificationTitle")}
        description={t("moderationSubtitle")}
        icon={ShieldCheck}
      />
      {!verified ? (
        <StateCard icon={ShieldCheck} title={t("unverified")} description={t("verificationNote")} />
      ) : (
        <section className="review-workspace">
          <div className="section-heading">
            <span className="section-icon">
              <ShieldCheck size={19} />
            </span>
            <h2>{t("reviewQueue")}</h2>
            <span className="subtle-badge">
              {queue.isPending || queue.isError ? "\u2014" : queue.data?.length || 0}
            </span>
          </div>
          <p className="directory-note">
            <ShieldCheck size={22} />
            {t("reviewNote")}
          </p>
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          {queue.isPending ? (
            <div className="panel shimmer h-48" role="status" aria-label={t("connecting")} />
          ) : queue.isError ? (
            <StateCard icon={CloudOff} title={t("feedError")}>
              <button className="action secondary" onClick={() => void queue.refetch()}>
                {t("retry")}
              </button>
            </StateCard>
          ) : queue.data?.length ? (
            <div className="review-grid">
              {queue.data.map((report, index) => (
                <Reveal
                  as="article"
                  className="panel review-card"
                  key={report.id}
                  delay={Math.min(index, 5) * 60}
                >
                  <div className="review-card-top">
                    <span className="card-emblem">
                      <ShieldCheck size={23} />
                    </span>
                    <span className={`status-badge ${report.severity}`}>{t(report.severity)}</span>
                  </div>
                  <p className="eyebrow">{t("independentReview")}</p>
                  <h3 dir="auto">{isUrdu ? report.titleUr : report.title}</h3>
                  <p className="shelter-address">
                    <MapPin size={15} />
                    {isUrdu ? report.locationUr : report.location}
                  </p>
                  <div className="review-observation">
                    <span>{t("reviewDescription")}</span>
                    <p dir="auto">{report.description}</p>
                  </div>
                  <div className="review-score">
                    <span>{t("trustPercentage")}</span>
                    <strong>
                      {report.trustScore}
                      <small>/100</small>
                    </strong>
                  </div>
                  <div className="review-score">
                    <span>{t("reporterTrust")}</span>
                    <strong>
                      {report.reporterTrustScore}
                      <small>/100</small>
                    </strong>
                  </div>
                  {report.similarReports.length > 0 && (
                    <div className="review-observation">
                      <span>{t("similarReports")}</span>
                      <ul>
                        {report.similarReports.map((match) => (
                          <li key={match.id} dir="auto">
                            {match.title} ·{" "}
                            {t("similarityDetail")
                              .replace("{p}", String(Math.round(match.similarity * 100)))
                              .replace("{km}", match.distanceKm.toFixed(1))}{" "}
                            · {t(match.status === "verified" ? "verified" : "pending")}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <ReportEvidence reportId={report.id} />
                  <label htmlFor={`radius-${report.id}`}>
                    {t("affectedArea")}
                    <select
                      id={`radius-${report.id}`}
                      value={radius[report.id] ?? DEFAULT_RADIUS[report.category]}
                      onChange={(event) =>
                        setRadius((current) => ({
                          ...current,
                          [report.id]: Number(event.target.value),
                        }))
                      }
                    >
                      {RADIUS_CHOICES.map((metres) => (
                        <option key={metres} value={metres}>
                          {metres >= 1000 ? `${metres / 1000} km` : `${metres} m`}
                        </option>
                      ))}
                    </select>
                  </label>
                  <small className="field-note">{t("affectedAreaNote")}</small>
                  <div className="review-actions">
                    <button
                      className="action primary"
                      disabled={busy}
                      onClick={() => void vote(report.id, "upvote")}
                    >
                      {busy ? <Loader2 size={17} className="animate-spin" /> : <Check size={17} />}
                      {t("approve")}
                    </button>
                    <button
                      className="action review-reject"
                      disabled={busy}
                      onClick={() => void vote(report.id, "downvote")}
                    >
                      <X size={17} />
                      {t("reject")}
                    </button>
                  </div>
                </Reveal>
              ))}
            </div>
          ) : (
            <StateCard
              icon={ShieldCheck}
              title={t("noReview")}
              description={t("allReviewedNote")}
            />
          )}
        </section>
      )}
      {verified && <ShelterReviewQueue />}
    </AppShell>
  );
}
