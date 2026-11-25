import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Clock, Loader2, MapPin, Navigation, Phone, Siren } from "lucide-react";
import { z } from "zod";
import AppShell from "@/components/layout/AppShell";
import PageIntro from "@/components/layout/PageIntro";
import StateCard from "@/components/layout/StateCard";
import Reveal from "@/components/motion/Reveal";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import { responderSosSchema, sosSignalSchema, type ResponderSOS } from "@/lib/contracts";
import { directionsUrl } from "@/lib/geolocation";

const QUEUE = "/api/v1/responders/sos";

function SignalCard({ item, onChange }: { item: ResponderSOS; onChange: () => Promise<void> }) {
  const { t, isUrdu, language } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const act = async (action: "acknowledge" | "resolve") => {
    setBusy(true);
    setError(false);
    try {
      await api(`${QUEUE}/${item.id}/${action}`, sosSignalSchema, { method: "POST" });
      await onChange();
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  };
  const time = new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", {
    timeStyle: "short",
    dateStyle: "medium",
    timeZone: "Asia/Karachi",
  });
  const active = item.status === "active";
  return (
    <Reveal as="article" className="panel review-card">
      <div className="review-card-top">
        <span className="card-emblem">
          <Siren size={23} />
        </span>
        <span className={`status-badge ${active ? "critical" : "warning"}`}>
          {active ? t("sosStatusActive") : t("sosStatusAcknowledged")}
        </span>
      </div>
      <h3 dir="auto">{item.requester_name}</h3>
      <p className="shelter-address">
        <MapPin size={15} />
        {item.requester_city || "—"} · {item.latitude.toFixed(5)}, {item.longitude.toFixed(5)}
      </p>
      <p className="field-note">
        <Clock size={14} aria-hidden="true" /> {time.format(new Date(item.created_at))}
        {item.accuracy_m !== null &&
          ` · ${t("accuracyMeters").replace("{m}", String(Math.round(item.accuracy_m)))}`}
      </p>
      {item.location_source === "last_known" && (
        <span className="status-badge warning">{t("lastKnownBadge")}</span>
      )}
      {item.acknowledged_by && (
        <p className="field-note">{t("respondingBy").replace("{name}", item.acknowledged_by)}</p>
      )}
      <div className="button-row">
        <a
          className="action secondary"
          href={directionsUrl(item)}
          target="_blank"
          rel="noopener noreferrer"
        >
          <Navigation size={16} />
          {t("getDirections")}
        </a>
        {item.requester_phone && (
          <a
            className="action secondary"
            href={`tel:${item.requester_phone.replace(/[^+\d]/g, "")}`}
          >
            <Phone size={16} />
            {t("callPerson")}
          </a>
        )}
      </div>
      <div className="review-actions">
        {active && (
          <button
            className="action primary"
            disabled={busy}
            onClick={() => void act("acknowledge")}
          >
            {busy ? <Loader2 size={16} className="animate-spin" /> : <Siren size={16} />}
            {t("acknowledgeSos")}
          </button>
        )}
        <button className="action secondary" disabled={busy} onClick={() => void act("resolve")}>
          <CheckCircle2 size={16} />
          {t("resolveSos")}
        </button>
      </div>
      {error && (
        <p role="alert" className="form-error">
          {isUrdu ? t("requestFailed") : t("requestFailed")}
        </p>
      )}
    </Reveal>
  );
}

export default function ResponderSOSPage() {
  const { t } = useTranslation();
  const client = useQueryClient();
  const seen = useRef<Set<string>>();
  const queue = useQuery({
    queryKey: ["responder-sos"],
    queryFn: ({ signal }) => api(QUEUE, z.array(responderSosSchema), { signal }),
    refetchInterval: 10000,
    refetchIntervalInBackground: true,
    retry: 1,
    gcTime: 0,
  });
  // Alert on signals that arrive while the queue is open (closed-app delivery uses Web Push).
  useEffect(() => {
    if (!queue.data) return;
    const ids = new Set(queue.data.map((item) => item.id));
    const previous = seen.current;
    if (previous) {
      const first = queue.data.find((item) => item.status === "active" && !previous.has(item.id));
      if (first && "Notification" in window && Notification.permission === "granted") {
        try {
          new Notification(t("newSosAlert"), {
            body: first.requester_city || "",
            tag: `sos-${first.id}`,
          });
        } catch {
          /* some mobile browsers only allow service-worker notifications */
        }
      }
    }
    seen.current = ids;
  }, [queue.data, t]);
  return (
    <AppShell>
      <PageIntro
        eyebrow={t("communityLabel")}
        title={t("respondersTitle")}
        description={t("respondersSubtitle")}
        icon={Siren}
      />
      <a className="action danger" href="tel:1122">
        <Phone size={18} />
        {t("callRescue")}
      </a>
      {queue.isPending ? (
        <div className="panel shimmer h-48" role="status" aria-label={t("connecting")} />
      ) : queue.isError ? (
        <StateCard icon={Siren} title={t("requestFailed")}>
          <button className="action secondary" onClick={() => void queue.refetch()}>
            {t("retry")}
          </button>
        </StateCard>
      ) : queue.data.length ? (
        <div className="review-grid" aria-live="polite">
          {queue.data.map((item) => (
            <SignalCard
              key={item.id}
              item={item}
              onChange={() => client.invalidateQueries({ queryKey: ["responder-sos"] })}
            />
          ))}
        </div>
      ) : (
        <StateCard icon={CheckCircle2} title={t("noOpenSos")} />
      )}
    </AppShell>
  );
}
