import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Home, Loader2, MapPin, Navigation, X } from "lucide-react";
import { z } from "zod";
import StateCard from "@/components/layout/StateCard";
import Reveal from "@/components/motion/Reveal";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import { shelterSubmissionSchema, type ShelterSubmission } from "@/lib/contracts";
import { directionsUrl } from "@/lib/geolocation";

function ReviewCard({ item, onDone }: { item: ShelterSubmission; onDone: () => Promise<void> }) {
  const { t, isUrdu } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const decide = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    if (!(submitter instanceof HTMLButtonElement)) return;
    const note = String(new FormData(event.currentTarget).get("note") || "").trim();
    setBusy(true);
    setError("");
    try {
      await api(`/api/v1/shelters/${item.id}/review`, shelterSubmissionSchema, {
        method: "POST",
        body: JSON.stringify({ decision: submitter.value, note }),
      });
      await onDone();
    } catch (failure: unknown) {
      setError(
        isUrdu
          ? t("requestFailed")
          : failure instanceof Error
            ? failure.message
            : t("requestFailed"),
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <Reveal as="article" className="panel review-card">
      <div className="review-card-top">
        <span className="card-emblem">
          <Home size={22} />
        </span>
        <span className="status-badge warning">{t("shelterPending")}</span>
      </div>
      <h3 dir="auto">{isUrdu ? item.nameUr : item.name}</h3>
      <p className="shelter-address">
        <MapPin size={15} />
        {isUrdu ? item.cityUr : item.city} · {item.address}
      </p>
      <p className="field-note">
        {t("capacity")}: {item.capacity} · {t("occupancy")}: {item.occupancy}
        {item.facilities.length ? ` · ${item.facilities.join(", ")}` : ""}
      </p>
      {item.submitted_by_name && (
        <p className="field-note">
          {t("registeredBy")}: {item.submitted_by_name}
        </p>
      )}
      <a
        className="text-action"
        href={directionsUrl(item)}
        target="_blank"
        rel="noopener noreferrer"
      >
        <Navigation size={15} /> {t("checkLocationOnMap")}
      </a>
      <form className="account-form" onSubmit={(event) => void decide(event)} aria-busy={busy}>
        <label htmlFor={`shelter-note-${item.id}`}>
          {t("shelterDecisionNote")}
          <input
            id={`shelter-note-${item.id}`}
            name="note"
            minLength={5}
            maxLength={500}
            required
            placeholder={t("verificationNoteHint")}
          />
        </label>
        {error && (
          <p role="alert" className="form-error">
            {error}
          </p>
        )}
        <div className="review-actions">
          <button className="action primary" type="submit" value="verified" disabled={busy}>
            {busy ? <Loader2 size={16} className="animate-spin" /> : <Check size={16} />}
            {t("verifyShelter")}
          </button>
          <button className="action review-reject" type="submit" value="rejected" disabled={busy}>
            <X size={16} />
            {t("rejectShelter")}
          </button>
        </div>
      </form>
    </Reveal>
  );
}

/** Shelters registered by members, waiting for a KYC-verified volunteer or administrator. */
export default function ShelterReviewQueue() {
  const { t } = useTranslation();
  const client = useQueryClient();
  const queue = useQuery({
    queryKey: ["shelter-review"],
    queryFn: ({ signal }) =>
      api("/api/v1/shelters/review", z.array(shelterSubmissionSchema), { signal }),
    retry: false,
    refetchInterval: 30000,
  });
  const refresh = async () => {
    await Promise.all([
      client.invalidateQueries({ queryKey: ["shelter-review"] }),
      client.invalidateQueries({ queryKey: ["shelters"] }),
    ]);
  };
  return (
    <section className="review-workspace" aria-labelledby="shelter-review-heading">
      <div className="section-heading">
        <span className="section-icon">
          <Home size={19} />
        </span>
        <h2 id="shelter-review-heading">{t("shelterReviewTitle")}</h2>
        {queue.data && <span className="subtle-badge">{queue.data.length}</span>}
      </div>
      <p className="field-note">{t("shelterReviewNote")}</p>
      {queue.isPending ? (
        <div className="panel shimmer h-32" role="status" aria-label={t("connecting")} />
      ) : queue.isError ? (
        <StateCard icon={Home} title={t("requestFailed")}>
          <button className="action secondary" onClick={() => void queue.refetch()}>
            {t("retry")}
          </button>
        </StateCard>
      ) : queue.data.length ? (
        <div className="review-grid">
          {queue.data.map((item) => (
            <ReviewCard key={item.id} item={item} onDone={refresh} />
          ))}
        </div>
      ) : (
        <StateCard icon={Check} title={t("noSheltersToVerify")} />
      )}
    </section>
  );
}
