import { ScanLine, ShieldCheck } from "lucide-react";
import { useTranslation } from "@/contexts/LanguageContext";
import type { Verification } from "@/lib/contracts";
import TrustStats from "@/components/alerts/TrustStats";

export default function AITrustPanel({ result }: { result?: Verification }) {
  const { t } = useTranslation();
  return (
    <section className="panel analysis-panel" aria-labelledby="analysis-heading">
      <div className="panel-heading">
        <span className="section-icon">
          <ScanLine size={19} />
        </span>
        <h2 id="analysis-heading">{t("aiTrustScore")}</h2>
      </div>
      {result ? (
        <>
          <div className="analysis-score">
            <strong className="stat-number">
              {result.ai_trust_rating}
              <small>/100</small>
            </strong>
            <span className="status-badge warning">
              {result.tier === "Flagged" ? t("flagged") : t("needsReview")}
            </span>
          </div>
          <p className="eyebrow">{result.mode === "ml" ? t("ml") : t("heuristic")}</p>
          <div className="analysis-bars">
            {(["linguistic", "nlp", "historical", "consistency"] as const).map((key) => (
              <div key={key}>
                <div className="bar-label">
                  <span>{t(key)}</span>
                  <strong>
                    {result.analysis[key].assessed
                      ? `${Math.round(result.analysis[key].score)}%`
                      : "—"}
                  </strong>
                </div>
                {result.analysis[key].assessed && (
                  <meter min={0} max={100} value={result.analysis[key].score} aria-label={t(key)} />
                )}
              </div>
            ))}
          </div>
        </>
      ) : (
        <div className="analysis-empty">
          <span className="analysis-orbit">
            <ShieldCheck size={38} strokeWidth={1.3} />
          </span>
          <h3>{t("waitingAnalysis")}</h3>
          <p>{t("waitingAnalysisNote")}</p>
        </div>
      )}
      <TrustStats />
      <p className="field-note">{t("analysisNote")}</p>
    </section>
  );
}
