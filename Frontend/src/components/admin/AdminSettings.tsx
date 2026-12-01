import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Save, SlidersHorizontal } from "lucide-react";
import { z } from "zod";
import Reveal from "@/components/motion/Reveal";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";

const settingsSchema = z.object({
  suspicious_threshold: z.number().int().min(10).max(90),
  updated_at: z.string().nullable(),
  updated_by: z.string().nullable(),
});

/** FR-06: administrators tune the score below which reports are flagged SUSPICIOUS. */
export default function AdminSettings() {
  const { t } = useTranslation();
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<"" | "saved" | "failed">("");
  const query = useQuery({
    queryKey: ["admin-settings"],
    queryFn: ({ signal }) => api("/api/v1/admin/settings", settingsSchema, { signal }),
    retry: false,
  });
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = Number(new FormData(event.currentTarget).get("threshold"));
    setBusy(true);
    setStatus("");
    try {
      const saved = await api("/api/v1/admin/settings", settingsSchema, {
        method: "POST",
        body: JSON.stringify({ suspicious_threshold: value }),
      });
      client.setQueryData(["admin-settings"], saved);
      setStatus("saved");
    } catch {
      setStatus("failed");
    } finally {
      setBusy(false);
    }
  };
  if (!query.data) return null;
  return (
    <Reveal as="section" className="panel">
      <div className="section-heading">
        <span className="section-icon">
          <SlidersHorizontal size={19} />
        </span>
        <h2>{t("platformSettings")}</h2>
      </div>
      <form className="account-form" onSubmit={(event) => void submit(event)} aria-busy={busy}>
        <label htmlFor="suspicious-threshold">
          {t("suspiciousThreshold")}
          <input
            id="suspicious-threshold"
            name="threshold"
            type="number"
            min={10}
            max={90}
            step={1}
            required
            dir="ltr"
            defaultValue={query.data.suspicious_threshold}
            aria-describedby="suspicious-threshold-note"
          />
        </label>
        <p className="field-note" id="suspicious-threshold-note">
          {t("suspiciousThresholdNote")}
        </p>
        <div className="button-row">
          <button className="action primary" type="submit" disabled={busy}>
            {busy ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
            {t("saveSettings")}
          </button>
        </div>
        {status && (
          <p className={status === "saved" ? "notice" : "form-error"} role="status">
            {t(status === "saved" ? "settingsSaved" : "requestFailed")}
          </p>
        )}
      </form>
    </Reveal>
  );
}
