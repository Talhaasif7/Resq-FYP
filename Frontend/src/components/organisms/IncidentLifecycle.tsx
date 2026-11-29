import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Clock, Loader2, TimerReset } from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import { crisisSchema, type Crisis } from "@/lib/contracts";

/** How long a verified crisis stays active, and moderator controls to end or extend it. */
export default function IncidentLifecycle({
  crisis,
  onChanged,
}: {
  crisis: Crisis;
  onChanged?: () => void;
}) {
  const { t, language } = useTranslation();
  const { user, isApproved } = useAuth();
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [resolving, setResolving] = useState(false);
  const moderator =
    !!user &&
    isApproved &&
    (user.isAdmin || (user.role === "volunteer" && user.verificationStatus === "verified"));
  const canManage =
    moderator && crisis.source !== "demo" && (crisis.source === "community" || user?.isAdmin);
  const format = (value: string) =>
    new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: "Asia/Karachi",
    }).format(new Date(value));
  const act = async (path: "resolve" | "extend", body: object) => {
    setBusy(true);
    setMessage("");
    try {
      await api(`/verify/incidents/${crisis.id}/${path}`, crisisSchema, {
        method: "POST",
        body: JSON.stringify(body),
      });
      setMessage(t(path === "resolve" ? "crisisResolved" : "crisisExtended"));
      setResolving(false);
      await client.invalidateQueries({ queryKey: ["crises"] });
      onChanged?.();
    } catch {
      setMessage(t("requestFailed"));
    } finally {
      setBusy(false);
    }
  };
  const resolve = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const note = String(new FormData(event.currentTarget).get("note") || "").trim();
    void act("resolve", { note });
  };
  return (
    <div className="incident-lifecycle">
      {crisis.expiresAt && (
        <p className="field-note">
          <Clock size={14} aria-hidden="true" /> {t("activeUntil")}: {format(crisis.expiresAt)}
          {crisis.hazardRadiusM ? ` · ${t("affectedArea")}: ${crisis.hazardRadiusM} m` : ""}
        </p>
      )}
      {canManage && (
        <>
          <div className="button-row">
            <button
              type="button"
              className="action secondary"
              disabled={busy}
              onClick={() => void act("extend", { hours: 12 })}
            >
              <TimerReset size={16} />
              {t("stillActive")}
            </button>
            <button
              type="button"
              className="action secondary"
              disabled={busy}
              aria-expanded={resolving}
              onClick={() => setResolving((value) => !value)}
            >
              <CheckCircle2 size={16} />
              {t("markResolved")}
            </button>
          </div>
          {resolving && (
            <form className="account-form" onSubmit={resolve}>
              <label htmlFor={`resolve-${crisis.id}`}>
                {t("resolutionNote")}
                <input
                  id={`resolve-${crisis.id}`}
                  name="note"
                  minLength={5}
                  maxLength={300}
                  required
                  placeholder={t("resolutionNoteHint")}
                />
              </label>
              <button className="action primary" type="submit" disabled={busy}>
                {busy ? <Loader2 size={16} className="animate-spin" /> : <CheckCircle2 size={16} />}
                {t("confirmResolved")}
              </button>
            </form>
          )}
        </>
      )}
      {message && (
        <p className="notice" role="status">
          {message}
        </p>
      )}
    </div>
  );
}
