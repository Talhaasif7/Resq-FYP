import { useRef, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Download, Loader2, ShieldCheck, X } from "lucide-react";
import { z } from "zod";
import AppShell from "@/components/layout/AppShell";
import PageIntro from "@/components/layout/PageIntro";
import StateCard from "@/components/layout/StateCard";
import Reveal from "@/components/motion/Reveal";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import { accountReviewSchema, accountSchema, type AccountReview as Review } from "@/lib/contracts";
import OfficialFeedReview from "@/components/organisms/OfficialFeedReview";
import AdminSettings from "@/components/organisms/AdminSettings";

function ReviewCard({
  item,
  isAdmin,
  onDecision,
}: {
  item: Review;
  isAdmin: boolean;
  onDecision: () => Promise<void>;
}) {
  const { t, isUrdu } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef(false);
  const formId = `review-${item.user_id}`;
  const decide = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (pending.current) return;
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    if (!(submitter instanceof HTMLButtonElement)) return;
    const data = new FormData(event.currentTarget);
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      await api(`/accounts/${item.user_id}/decision`, accountSchema, {
        method: "POST",
        body: JSON.stringify({
          decision: submitter.value,
          revision: item.revision,
          reason: String(data.get("reason") || ""),
          grant_reviewer: submitter.value === "approved" && data.get("grant_reviewer") === "on",
        }),
      });
      await onDecision();
    } catch (error: unknown) {
      setError(
        isUrdu ? t("requestFailed") : error instanceof Error ? error.message : t("requestFailed"),
      );
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };
  const download = async () => {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      const document = await api(
        `/accounts/${item.user_id}/document`,
        z.object({
          media_type: z.enum(["application/pdf", "image/jpeg", "image/png"]),
          data: z.string(),
        }),
      );
      const binary = Uint8Array.from(atob(document.data), (character) => character.charCodeAt(0));
      const url = URL.createObjectURL(new Blob([binary], { type: document.media_type }));
      const anchor = window.document.createElement("a");
      anchor.href = url;
      anchor.download = `resq-identity.${document.media_type === "application/pdf" ? "pdf" : document.media_type === "image/png" ? "png" : "jpg"}`;
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      setError(t("requestFailed"));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };
  return (
    <Reveal as="article" className="panel account-review-card">
      <span className="status-badge">{t(item.application.role)}</span>
      <h2 dir="auto">{item.application.full_name}</h2>
      <dl className="application-facts">
        <div>
          <dt>{t("email")}</dt>
          <dd dir="ltr">{item.email}</dd>
        </div>
        <div>
          <dt>{t("city")}</dt>
          <dd dir="auto">{item.application.city}</dd>
        </div>
        <div>
          <dt>{t("phone")}</dt>
          <dd dir="ltr">{item.application.phone}</dd>
        </div>
        {isAdmin && item.application.role === "volunteer" && (
          <>
            <div>
              <dt>{t("cnic")}</dt>
              <dd dir="ltr">{item.application.cnic}</dd>
            </div>
            <div>
              <dt>{t("coverageArea")}</dt>
              <dd dir="auto">{item.application.coverage_area}</dd>
            </div>
            <div>
              <dt>{t("volunteerReason")}</dt>
              <dd dir="auto">{item.application.reason}</dd>
            </div>
          </>
        )}
      </dl>
      {isAdmin && item.application.role === "volunteer" && (
        <button className="action secondary" disabled={busy} onClick={() => void download()}>
          <Download size={17} />
          {t("downloadIdentity")}
        </button>
      )}
      <form className="account-form" onSubmit={(event) => void decide(event)} aria-busy={busy}>
        <fieldset disabled={busy}>
          <label htmlFor={formId}>
            {t("reviewDecisionReason")}
            <textarea
              id={formId}
              name="reason"
              rows={3}
              minLength={10}
              maxLength={1000}
              required
              aria-describedby={`${formId}-note`}
            />
          </label>
          <p className="field-note" id={`${formId}-note`}>
            {t("reviewReasonNote")}
          </p>
          {isAdmin && (
            <label className="checkbox-label">
              <input type="checkbox" name="grant_reviewer" />
              {t("grantAccountReviewer")}
            </label>
          )}
        </fieldset>
        {error && (
          <p role="alert" className="form-error">
            {error}
          </p>
        )}
        <div className="review-actions">
          <button className="action primary" disabled={busy} value="approved" type="submit">
            {busy ? <Loader2 size={17} className="animate-spin" /> : <Check size={17} />}
            {t("approveAccount")}
          </button>
          <button className="action review-reject" disabled={busy} value="rejected" type="submit">
            <X size={17} />
            {t("rejectAccount")}
          </button>
        </div>
      </form>
    </Reveal>
  );
}

export default function AccountReview() {
  const { user } = useAuth();
  const { t } = useTranslation();
  const client = useQueryClient();
  const queue = useQuery({
    queryKey: ["account-review", user?.id],
    queryFn: ({ signal }) => api("/accounts/review", z.array(accountReviewSchema), { signal }),
    enabled: !!user?.canReviewAccounts,
    retry: false,
    refetchInterval: 30000,
    gcTime: 0,
  });
  return (
    <AppShell>
      <PageIntro
        eyebrow={t("communityLabel")}
        title={t("accountReview")}
        description={t("accountReviewSubtitle")}
        icon={ShieldCheck}
        action={
          user?.isAdmin ? (
            <a className="action primary" href="#official-feeds">
              {t("officialReview")}
            </a>
          ) : undefined
        }
      />
      {queue.isPending ? (
        <div className="panel shimmer h-48" role="status" aria-label={t("connecting")} />
      ) : queue.isError ? (
        <StateCard icon={ShieldCheck} title={t("approvalUnavailable")}>
          <button className="action secondary" onClick={() => void queue.refetch()}>
            {t("retry")}
          </button>
        </StateCard>
      ) : queue.data?.length ? (
        <div className="account-review-grid">
          {queue.data.map((item) => (
            <ReviewCard
              key={`${item.user_id}-${item.revision}`}
              item={item}
              isAdmin={!!user?.isAdmin}
              onDecision={async () => {
                await client.invalidateQueries({ queryKey: ["account-review"] });
              }}
            />
          ))}
        </div>
      ) : (
        <StateCard icon={ShieldCheck} title={t("noAccountReview")} />
      )}
      {user?.isAdmin && <AdminSettings />}
      {user?.isAdmin && <OfficialFeedReview />}
    </AppShell>
  );
}
