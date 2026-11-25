import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, LocateFixed, Phone, Siren, X } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useTranslation } from "@/contexts/LanguageContext";
import { useAuth } from "@/contexts/AuthContext";
import { api } from "@/lib/api";
import { sosReceiptSchema, sosSignalSchema } from "@/lib/contracts";
import { lastKnownLocation, locate } from "@/lib/geolocation";

/** FR-15: a 5-second window to cancel an accidental SOS tap. */
export const SOS_CANCEL_SECONDS = 5;

export default function EmergencyHelp({
  open,
  onOpenChange,
  sampleMode = false,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sampleMode?: boolean;
}) {
  const { t, isUrdu } = useTranslation();
  const { isAuthenticated, isApproved } = useAuth();
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [countdown, setCountdown] = useState<number>();
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const pending = useRef(false);
  const active = useQuery({
    queryKey: ["my-sos"],
    queryFn: ({ signal }) => api("/verify/sos/active", sosSignalSchema.nullable(), { signal }),
    enabled: open && isAuthenticated && isApproved && !sampleMode,
    // Shows the sender when a responder acknowledges.
    refetchInterval: open ? 15000 : false,
    retry: 1,
  });
  const signal = active.data;
  const failure = (cause: unknown) =>
    setError(
      isUrdu ? t("requestFailed") : cause instanceof Error ? cause.message : t("requestFailed"),
    );

  const send = async () => {
    if (pending.current || sampleMode || !isApproved) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      let body: Record<string, unknown>;
      let fallback = false;
      try {
        const coords = await locate();
        body = {
          latitude: coords.latitude,
          longitude: coords.longitude,
          accuracy_m: Number.isFinite(coords.accuracy) ? Math.min(coords.accuracy, 100000) : null,
          location_source: "gps",
        };
      } catch {
        const saved = lastKnownLocation();
        if (!saved) throw new Error(t("locationError"));
        fallback = true;
        body = {
          latitude: saved.latitude,
          longitude: saved.longitude,
          accuracy_m: Number.isFinite(saved.accuracy) ? Math.min(saved.accuracy, 100000) : null,
          location_source: "last_known",
        };
      }
      await api("/verify/sos", sosReceiptSchema, { method: "POST", body: JSON.stringify(body) });
      setMessage(fallback ? t("sosLastKnown") : t("locationRecorded"));
      await client.invalidateQueries({ queryKey: ["my-sos"] });
    } catch (cause: unknown) {
      failure(cause);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };

  useEffect(() => {
    if (countdown === undefined) return;
    if (countdown === 0) {
      setCountdown(undefined);
      void send();
      return;
    }
    const timer = window.setTimeout(() => setCountdown(countdown - 1), 1000);
    return () => window.clearTimeout(timer);
    // send reads only refs/stable values for this transition
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [countdown]);

  const updateLocation = async () => {
    if (!signal || pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      const coords = await locate();
      await api(`/verify/sos/${signal.id}/location`, sosSignalSchema, {
        method: "POST",
        body: JSON.stringify({
          latitude: coords.latitude,
          longitude: coords.longitude,
          accuracy_m: Number.isFinite(coords.accuracy) ? Math.min(coords.accuracy, 100000) : null,
        }),
      });
      setMessage(t("locationUpdated"));
      await client.invalidateQueries({ queryKey: ["my-sos"] });
    } catch (cause: unknown) {
      failure(cause);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };

  const cancelActive = async () => {
    if (!signal || pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      await api(`/verify/sos/${signal.id}/cancel`, sosSignalSchema, { method: "POST" });
      setMessage(t("sosCancelled"));
      client.setQueryData(["my-sos"], null);
    } catch (cause: unknown) {
      failure(cause);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };

  const close = (value: boolean) => {
    if (busy) return;
    onOpenChange(value);
    if (!value) {
      setCountdown(undefined);
      setMessage("");
      setError("");
    }
  };

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent
        className="emergency-dialog"
        dir={isUrdu ? "rtl" : "ltr"}
        onEscapeKeyDown={(e) => {
          if (busy) e.preventDefault();
        }}
        onInteractOutside={(e) => {
          if (busy) e.preventDefault();
        }}
      >
        <div className={`emergency-symbol${signal ? " sos-pulse" : ""}`}>
          <Siren size={30} />
        </div>
        <DialogHeader>
          <DialogTitle>{t("emergencyTitle")}</DialogTitle>
          <DialogDescription>{t("emergencyNote")}</DialogDescription>
        </DialogHeader>
        <a className="action danger w-full" href="tel:1122">
          <Phone size={18} />
          {t("callRescue")}
        </a>
        {sampleMode ? (
          <p className="notice warning">{t("sampleActions")}</p>
        ) : isAuthenticated && !isApproved ? (
          <Link
            className="action secondary"
            to="/account-approval"
            onClick={() => onOpenChange(false)}
          >
            {t("completeApproval")}
          </Link>
        ) : !isAuthenticated ? (
          <Link className="action primary" to="/signin" onClick={() => onOpenChange(false)}>
            {t("signIn")}
          </Link>
        ) : signal ? (
          <>
            <p className="notice warning" role="status">
              {signal.status === "acknowledged" ? t("sosAcknowledged") : t("sosActive")}
            </p>
            <button
              className="action secondary w-full"
              disabled={busy}
              onClick={() => void updateLocation()}
            >
              {busy ? <Loader2 className="animate-spin" size={18} /> : <LocateFixed size={18} />}
              {t("updateMyLocation")}
            </button>
            <button
              className="action secondary w-full"
              disabled={busy}
              onClick={() => void cancelActive()}
            >
              <X size={18} />
              {t("cancelSos")}
            </button>
          </>
        ) : countdown !== undefined ? (
          <>
            <p className="notice warning" role="timer" aria-live="assertive">
              {t("sosCountdown").replace("{n}", String(countdown))}
            </p>
            <button
              className="action secondary w-full"
              autoFocus
              onClick={() => setCountdown(undefined)}
            >
              <X size={18} />
              {t("cancelSos")}
            </button>
          </>
        ) : (
          <button
            className="action secondary w-full"
            disabled={busy || active.isPending}
            onClick={() => {
              setMessage("");
              setError("");
              setCountdown(SOS_CANCEL_SECONDS);
            }}
          >
            {busy ? <Loader2 className="animate-spin" size={18} /> : <Siren size={18} />}
            {busy ? t("sending") : t("recordLocation")}
          </button>
        )}
        {message && (
          <p className="notice" role="status">
            {message}
          </p>
        )}
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <button className="action secondary" disabled={busy} onClick={() => close(false)}>
          {t("close")}
        </button>
      </DialogContent>
    </Dialog>
  );
}
