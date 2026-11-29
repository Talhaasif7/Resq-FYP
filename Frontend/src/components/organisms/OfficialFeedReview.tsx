import { CATEGORIES } from "@/lib/contracts";
import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { Check, CloudOff, Radio, X } from "lucide-react";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import StateCard from "@/components/layout/StateCard";

const recordSchema = z.object({
  id: z.string().uuid(),
  agency: z.string(),
  source_id: z.string(),
  raw: z.record(z.string(), z.unknown()),
  candidate: z.record(z.string(), z.unknown()).nullable(),
  reasons: z.array(z.string()),
  revision: z.number().int().positive(),
  received_at: z.string(),
  status: z.enum(["PENDING_ADMIN_REVIEW", "PUBLISHED", "DISCARDED"]),
});
const sourceStatusSchema = z.object({
  enabled: z.boolean(),
  sources: z.record(z.string(), z.string()),
});
type Record = z.infer<typeof recordSchema>;

const rawText = (record: Record, key: string) => {
  const value = record.candidate?.[key] ?? record.raw[key];
  return typeof value === "string" || typeof value === "number" ? String(value) : "";
};

function FeedCard({ record }: { record: Record }) {
  const { t, isUrdu } = useTranslation();
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sourceUrl = rawText(record, "source_url");
  const officialUrl = /^https:\/\/[a-z0-9.-]+\.gov\.pk(?:\/|$)/i.test(sourceUrl);
  const capUrl = /^https:\/\/cap-sources\.s3\.amazonaws\.com\/pk-pmd-en\/[a-z0-9._-]+\.xml$/i.test(
    sourceUrl,
  );
  const decide = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    if (!(submitter instanceof HTMLButtonElement)) return;
    const action = submitter.value;
    const fields = new FormData(event.currentTarget);
    const reason = String(fields.get("reason") || "").trim();
    setBusy(true);
    setError("");
    try {
      const corrected =
        action === "approve"
          ? {
              event_id:
                rawText(record, "event_id").length <= 160
                  ? rawText(record, "event_id") || undefined
                  : undefined,
              title: String(fields.get("title") || "").trim(),
              description: String(fields.get("description") || "").trim(),
              category: String(fields.get("category") || ""),
              severity: String(fields.get("severity") || ""),
              location: String(fields.get("location") || "").trim(),
              latitude: Number(fields.get("latitude")),
              longitude: Number(fields.get("longitude")),
              timestamp: new Date(String(fields.get("timestamp"))).toISOString(),
              expires_at: new Date(String(fields.get("expires_at"))).toISOString(),
              confirmed: fields.get("confirmed") === "on",
            }
          : undefined;
      if (action === "approve" && !corrected?.confirmed) {
        setError(t("confirmOfficialSource"));
        return;
      }
      await api(`/api/v1/admin/official-feeds/${record.id}/decision`, recordSchema, {
        method: "POST",
        body: JSON.stringify({
          action,
          revision: record.revision,
          reason,
          ...(corrected ? { corrected_event: corrected } : {}),
        }),
      });
      await client.invalidateQueries({ queryKey: ["official-feed-review"] });
    } catch (reason) {
      setError(
        isUrdu ? t("requestFailed") : reason instanceof Error ? reason.message : t("requestFailed"),
      );
    } finally {
      setBusy(false);
    }
  };
  const localTime = (value: string) => {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    const offset = date.getTimezoneOffset() * 60_000;
    return new Date(date.getTime() - offset).toISOString().slice(0, 16);
  };
  return (
    <article className="panel official-review-card">
      <span className="status-badge">{record.agency}</span>
      <h3 dir="auto">{rawText(record, "title") || t("officialIncomplete")}</h3>
      {(officialUrl || capUrl) && (
        <a href={sourceUrl} target="_blank" rel="noopener noreferrer" className="text-action">
          {t(capUrl ? "openCapSource" : "openOfficialSource")}
        </a>
      )}
      <ul>
        {record.reasons.map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
      </ul>
      <p className="field-note">{t("officialReviewNote")}</p>
      <form className="account-form official-review-form" onSubmit={(event) => void decide(event)}>
        <fieldset disabled={busy}>
          <label>
            {t("title")}
            <input
              name="title"
              required
              minLength={5}
              maxLength={160}
              defaultValue={rawText(record, "title")}
            />
          </label>
          <label>
            {t("description")}
            <textarea
              name="description"
              required
              minLength={20}
              maxLength={5000}
              rows={3}
              defaultValue={rawText(record, "description")}
            />
          </label>
          <label>
            {t("location")}
            <input
              name="location"
              required
              minLength={2}
              maxLength={200}
              defaultValue={rawText(record, "location")}
            />
          </label>
          <div className="form-grid">
            <label>
              {t("category")}
              <select name="category" defaultValue={rawText(record, "category") || "floods"}>
                {CATEGORIES.map((item) => (
                  <option key={item} value={item}>
                    {t(item)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("severity")}
              <select name="severity" defaultValue={rawText(record, "severity") || "moderate"}>
                <option value="moderate">{t("moderate")}</option>
                <option value="high">{t("high")}</option>
                <option value="critical">{t("critical")}</option>
              </select>
            </label>
          </div>
          <div className="form-grid">
            <label>
              {t("latitude")}
              <input
                name="latitude"
                type="number"
                step="any"
                min="23"
                max="37.5"
                required
                defaultValue={rawText(record, "latitude")}
              />
            </label>
            <label>
              {t("longitude")}
              <input
                name="longitude"
                type="number"
                step="any"
                min="60"
                max="78"
                required
                defaultValue={rawText(record, "longitude")}
              />
            </label>
          </div>
          <div className="form-grid">
            <label>
              {t("observedAt")}
              <input
                name="timestamp"
                type="datetime-local"
                required
                defaultValue={localTime(rawText(record, "timestamp"))}
              />
            </label>
            <label>
              {t("expiresAt")}
              <input
                name="expires_at"
                type="datetime-local"
                required
                defaultValue={localTime(rawText(record, "expires_at"))}
              />
            </label>
          </div>
          <label className="checkbox-label">
            <input type="checkbox" name="confirmed" />
            {t("confirmOfficialSource")}
          </label>
        </fieldset>
        <label>
          {t("reviewDecisionReason")}
          <textarea name="reason" required minLength={5} maxLength={1000} rows={2} />
        </label>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <div className="review-actions">
          <button className="action primary" type="submit" value="approve" disabled={busy}>
            <Check size={16} />
            {t("publishOfficial")}
          </button>
          <button
            className="action review-reject"
            type="submit"
            value="discard"
            formNoValidate
            disabled={busy}
          >
            <X size={16} />
            {t("discardFeed")}
          </button>
        </div>
      </form>
    </article>
  );
}

export default function OfficialFeedReview() {
  const { t } = useTranslation();
  const sourceStatus = useQuery({
    queryKey: ["official-feed-status"],
    queryFn: ({ signal }) =>
      api("/api/v1/admin/official-feeds/status", sourceStatusSchema, { signal }),
    retry: 1,
    refetchInterval: 30_000,
  });
  const queue = useQuery({
    queryKey: ["official-feed-review"],
    queryFn: ({ signal }) =>
      api("/api/v1/admin/official-feeds/pending", z.array(recordSchema), { signal }),
    retry: 1,
    refetchInterval: 30_000,
  });
  return (
    <section
      id="official-feeds"
      className="official-review-section"
      aria-label={t("officialReview")}
    >
      <div className="section-heading">
        <Radio size={19} />
        <h2>{t("officialReview")}</h2>
      </div>
      {sourceStatus.isSuccess && (
        <div className="feed-source-status" aria-label={t("feedSourceStatus")}>
          {Object.entries(sourceStatus.data.sources).map(([source, state]) => (
            <span className="status-badge" key={source}>
              {source}:{" "}
              {t(
                state === "ok"
                  ? "feedConnected"
                  : state === "ok_no_current_alerts"
                    ? "feedNoCurrent"
                    : "feedUnavailable",
              )}
            </span>
          ))}
        </div>
      )}
      {queue.isPending ? (
        <div className="panel shimmer h-48" role="status" aria-label={t("connecting")} />
      ) : queue.isError ? (
        <StateCard icon={CloudOff} title={t("feedError")}>
          <button className="action secondary" onClick={() => void queue.refetch()}>
            {t("retry")}
          </button>
        </StateCard>
      ) : queue.data.length ? (
        <div className="account-review-grid">
          {queue.data.map((record) => (
            <FeedCard key={record.id} record={record} />
          ))}
        </div>
      ) : (
        <StateCard icon={Radio} title={t("noOfficialReview")} />
      )}
    </section>
  );
}
