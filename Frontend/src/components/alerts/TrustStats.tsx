import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";

const statsSchema = z.object({
  days: z.number(),
  submitted: z.number(),
  verified: z.number(),
  rejected: z.number(),
  awaiting_review: z.number(),
  flagged_by_ai: z.number(),
  ai_agreement: z.number().nullable(),
  average_score_verified: z.number().nullable(),
  average_score_rejected: z.number().nullable(),
  median_review_minutes: z.number().nullable(),
  active_now: z.number(),
});

/** FR-14: real verification statistics (last 30 days), not invented accuracy figures. */
export default function TrustStats() {
  const { t, isUrdu } = useTranslation();
  const query = useQuery({
    queryKey: ["trust-stats"],
    queryFn: ({ signal }) =>
      api("/verify/stats?days=30", statsSchema, { signal, authenticate: false }),
    staleTime: 60_000,
    retry: 1,
  });
  if (!query.data) return null;
  const data = query.data;
  const number = new Intl.NumberFormat(isUrdu ? "ur-PK" : "en-PK", { maximumFractionDigits: 1 });
  const items: [string, string][] = [
    [t("statsSubmitted"), number.format(data.submitted)],
    [t("statsVerified"), number.format(data.verified)],
    [t("statsRejected"), number.format(data.rejected)],
    [t("statsAwaiting"), number.format(data.awaiting_review)],
    [t("statsActive"), number.format(data.active_now)],
    [
      t("statsAgreement"),
      data.ai_agreement === null ? "—" : `${number.format(data.ai_agreement * 100)}%`,
    ],
    [
      t("statsMedianReview"),
      data.median_review_minutes === null
        ? "—"
        : `${number.format(data.median_review_minutes)} ${t("minutesShort")}`,
    ],
  ];
  return (
    <div className="trust-stats">
      <p className="eyebrow">{t("statsTitle")}</p>
      <dl>
        {items.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <p className="field-note">{t("statsNote")}</p>
    </div>
  );
}
