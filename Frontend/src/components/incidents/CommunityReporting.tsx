import { CATEGORIES } from "@/lib/contracts";
import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ClipboardPlus, ImagePlus, LocateFixed, Loader2, ShieldCheck, Trash2 } from "lucide-react";
import { useTranslation } from "@/contexts/LanguageContext";
import { useAuth } from "@/contexts/AuthContext";
import { api } from "@/lib/api";
import {
  reportInputSchema,
  reportResponseSchema,
  mediaViewSchema,
  type Crisis,
  type Verification,
} from "@/lib/contracts";
import { locate } from "@/lib/geolocation";
import VoiceMemoRecorder from "./VoiceMemoRecorder";

type Evidence = { id: string; file: File; language?: "en" | "ur" };
const newEvidence = (file: File, language?: "en" | "ur"): Evidence => ({
  id: crypto.randomUUID(),
  file,
  language,
});

interface Props {
  onVerification?: (result: Verification, report: Crisis) => void;
  readOnly?: boolean;
}
export default function CommunityReporting({ onVerification, readOnly = false }: Props) {
  const { t, isUrdu } = useTranslation();
  const { isAuthenticated, isApproved } = useAuth();
  const [busy, setBusy] = useState(false);
  const [locating, setLocating] = useState(false);
  const [bilingual, setBilingual] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);
  const [coordinates, setCoordinates] = useState({ latitude: "", longitude: "" });
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [submittedReportId, setSubmittedReportId] = useState<string | null>(null);
  const [recorderKey, setRecorderKey] = useState(0);
  const [recordingLanguages, setRecordingLanguages] = useState<Set<"en" | "ur">>(() => new Set());
  const uploaded = useRef(new Set<string>());
  const pending = useRef(false);
  const getLocation = async () => {
    setLocating(true);
    setError("");
    try {
      const coords = await locate();
      setCoordinates({
        latitude: coords.latitude.toFixed(6),
        longitude: coords.longitude.toFixed(6),
      });
    } catch {
      setError(t("locationError"));
    } finally {
      setLocating(false);
    }
  };
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (pending.current || readOnly || !isApproved || recordingLanguages.size) return;
    const form = event.currentTarget;
    const result = submittedReportId
      ? null
      : reportInputSchema.safeParse({
          ...Object.fromEntries(new FormData(form)),
          latitude: coordinates.latitude ? Number(coordinates.latitude) : NaN,
          longitude: coordinates.longitude ? Number(coordinates.longitude) : NaN,
        });
    if (result && !result.success) {
      setError(t("invalidReport"));
      return;
    }
    pending.current = true;
    setBusy(true);
    setError("");
    setSuccess(false);
    try {
      let reportId = submittedReportId;
      if (!reportId && result?.success) {
        const response = await api("/verify/report", reportResponseSchema, {
          method: "POST",
          body: JSON.stringify(result.data),
        });
        reportId = response.new_report.id;
        setSubmittedReportId(reportId);
        onVerification?.(response.verification, response.new_report);
      }
      if (!reportId) throw new Error(t("requestFailed"));
      for (const item of evidence) {
        if (uploaded.current.has(item.id)) continue;
        const body = new FormData();
        body.append("file", item.file);
        if (item.language) body.append("language", item.language);
        try {
          await api(`/verify/report/${reportId}/media`, mediaViewSchema, {
            method: "POST",
            body,
          });
          uploaded.current.add(item.id);
        } catch {
          setError(t("evidenceUploadFailed"));
          return;
        }
      }
      setSuccess(true);
      form.reset();
      setCoordinates({ latitude: "", longitude: "" });
      setEvidence([]);
      setSubmittedReportId(null);
      uploaded.current.clear();
      setRecorderKey((key) => key + 1);
      setRecordingLanguages(new Set());
    } catch (error: unknown) {
      setError(
        isUrdu ? t("requestFailed") : error instanceof Error ? error.message : t("requestFailed"),
      );
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };
  return (
    <section className="panel report-panel" id="report-incident" aria-labelledby="report-heading">
      <div className="panel-heading">
        <span className="section-icon">
          <ClipboardPlus size={19} />
        </span>
        <h2 id="report-heading">{t("communityReporting")}</h2>
      </div>
      <form onSubmit={(event) => void submit(event)} className="report-form">
        <fieldset disabled={busy || !isApproved || readOnly || !!submittedReportId}>
          <label htmlFor="incident-title">
            {t("title")}
            <input
              id="incident-title"
              name="title"
              minLength={5}
              maxLength={160}
              placeholder={t("titlePlaceholder")}
              required
            />
          </label>
          <div className="form-grid">
            <label htmlFor="category">
              {t("category")}
              <select id="category" name="category" defaultValue="floods">
                {CATEGORIES.map((item) => (
                  <option key={item} value={item}>
                    {t(item)}
                  </option>
                ))}
              </select>
            </label>
            <label htmlFor="severity">
              {t("severity")}
              <select id="severity" name="severity" defaultValue="moderate">
                <option value="moderate">{t("moderate")}</option>
                <option value="high">{t("high")}</option>
                <option value="critical">{t("critical")}</option>
              </select>
            </label>
          </div>
          <label htmlFor="incident-location">
            {t("location")}
            <input
              id="incident-location"
              name="location"
              minLength={2}
              maxLength={200}
              placeholder={t("enterLocation")}
              required
            />
          </label>
          <div className="form-grid">
            <label htmlFor="latitude">
              {t("latitude")}
              <input
                id="latitude"
                type="number"
                step="any"
                min="23"
                max="37.5"
                dir="ltr"
                value={coordinates.latitude}
                onChange={(e) => setCoordinates((p) => ({ ...p, latitude: e.target.value }))}
                required
              />
            </label>
            <label htmlFor="longitude">
              {t("longitude")}
              <input
                id="longitude"
                type="number"
                step="any"
                min="60"
                max="78"
                dir="ltr"
                value={coordinates.longitude}
                onChange={(e) => setCoordinates((p) => ({ ...p, longitude: e.target.value }))}
                required
              />
            </label>
          </div>
          <button
            className="text-action"
            type="button"
            onClick={() => void getLocation()}
            disabled={locating}
          >
            {locating ? <Loader2 size={16} className="animate-spin" /> : <LocateFixed size={16} />}
            {locating ? t("locating") : t("useLocation")}
          </button>
          <label htmlFor="description">
            {t("description")}
            <textarea
              id="description"
              name="description"
              minLength={20}
              maxLength={5000}
              rows={3}
              placeholder={t("enterDescription")}
              required
            />
          </label>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={bilingual}
              onChange={(e) => setBilingual(e.target.checked)}
            />
            {t("addUrdu")}
          </label>
          {bilingual && (
            <label htmlFor="description-ur" lang="ur">
              اردو تفصیل
              <textarea
                id="description-ur"
                name="description_ur"
                lang="ur"
                dir="rtl"
                maxLength={5000}
                rows={3}
                required
              />
            </label>
          )}
          <div className="report-evidence" aria-label={t("reportEvidence")}>
            <strong>{t("reportEvidence")}</strong>
            <p className="field-note">{t("evidenceNote")}</p>
            <label htmlFor="report-media">
              <ImagePlus size={17} />
              {t("selectMedia")}
              <input
                id="report-media"
                type="file"
                accept="image/jpeg,image/png,image/webp,video/webm,video/mp4"
                multiple
                onChange={(event) => {
                  const files = Array.from(event.target.files || []).slice(0, 2);
                  if (
                    Array.from(event.target.files || []).length > 2 ||
                    files.some(
                      (file) =>
                        ![
                          "image/jpeg",
                          "image/png",
                          "image/webp",
                          "video/webm",
                          "video/mp4",
                        ].includes(file.type) ||
                        file.size > (file.type.startsWith("video/") ? 20_000_000 : 10_000_000),
                    )
                  ) {
                    setError(t("mediaTooLarge"));
                    event.target.value = "";
                    return;
                  }
                  setError("");
                  setEvidence((current) => [
                    ...current.filter((item) => item.language),
                    ...files.map((file) => newEvidence(file)),
                  ]);
                }}
              />
            </label>
            {evidence
              .filter((item) => !item.language)
              .map((item) => (
                <div className="evidence-file" key={item.id}>
                  <span>{item.file.name}</span>
                  <button
                    type="button"
                    className="icon-action"
                    aria-label={t("removeRecording")}
                    onClick={() =>
                      setEvidence((current) => current.filter((entry) => entry.id !== item.id))
                    }
                  >
                    <Trash2 size={16} />
                  </button>
                </div>
              ))}
            {(["en", "ur"] as const).map((language) => (
              <VoiceMemoRecorder
                key={`${language}-${recorderKey}`}
                language={language}
                disabled={
                  busy ||
                  !isApproved ||
                  readOnly ||
                  !!submittedReportId ||
                  (recordingLanguages.size > 0 && !recordingLanguages.has(language))
                }
                file={evidence.find((item) => item.language === language)?.file}
                onChange={(file) =>
                  setEvidence((current) => [
                    ...current.filter((item) => item.language !== language),
                    ...(file ? [newEvidence(file, language)] : []),
                  ])
                }
                onRecordingChange={(active) =>
                  setRecordingLanguages((current) => {
                    const next = new Set(current);
                    if (active) next.add(language);
                    else next.delete(language);
                    return next;
                  })
                }
              />
            ))}
          </div>
        </fieldset>
        <p className="field-note">
          <ShieldCheck size={17} />
          {t("reportNote")}
        </p>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        {success && (
          <p className="notice success" role="status">
            {t("reportSuccess")}
          </p>
        )}
        {readOnly ? (
          <p className="notice warning">{t("sampleActions")}</p>
        ) : isAuthenticated && !isApproved ? (
          <Link to="/account-approval" className="action primary">
            {t("completeApproval")}
          </Link>
        ) : isAuthenticated ? (
          <button
            className="action primary w-full"
            disabled={busy || recordingLanguages.size > 0}
            type="submit"
          >
            {busy ? <Loader2 size={18} className="animate-spin" /> : <ClipboardPlus size={18} />}
            {busy ? t("submitting") : submittedReportId ? t("retryEvidence") : t("submitReport")}
          </button>
        ) : (
          <Link
            to="/signin"
            state={{ from: "/dashboard/report#report-incident" }}
            className="action primary"
          >
            {t("signInReport")}
          </Link>
        )}
      </form>
    </section>
  );
}
