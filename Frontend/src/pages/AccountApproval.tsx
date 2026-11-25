import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Check, Clock3, Loader2, LogOut, ShieldCheck } from "lucide-react";
import AppShell from "@/components/layout/AppShell";
import PageIntro from "@/components/layout/PageIntro";
import StateCard from "@/components/layout/StateCard";
import Reveal from "@/components/motion/Reveal";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import { accountSchema } from "@/lib/contracts";

function readDocument(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () =>
      typeof reader.result === "string"
        ? resolve(reader.result.split(",")[1] || "")
        : reject(new Error("Invalid document"));
    reader.onerror = () => reject(new Error("Unable to read document"));
    reader.readAsDataURL(file);
  });
}

export default function AccountApproval() {
  const { user, account, refreshAccount, signOut } = useAuth();
  const { t, isUrdu } = useTranslation();
  const [role, setRole] = useState(user?.role || "citizen");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const status = account?.status || "unsubmitted";
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const file = data.get("document");
      if (
        role === "volunteer" &&
        (!(file instanceof File) ||
          !file.size ||
          file.size > 2 * 1024 * 1024 ||
          !["application/pdf", "image/jpeg", "image/png"].includes(file.type))
      ) {
        setError(t("documentInvalid"));
        return;
      }
      const body = {
        full_name: String(data.get("full_name") || "").trim(),
        city: String(data.get("city") || "").trim(),
        phone: String(data.get("phone") || "").trim(),
        role,
        ...(role === "volunteer" && file instanceof File
          ? {
              cnic: String(data.get("cnic") || ""),
              coverage_area: String(data.get("coverage_area") || "").trim(),
              reason: String(data.get("reason") || "").trim(),
              document: { media_type: file.type, data: await readDocument(file) },
            }
          : {}),
      };
      await api("/accounts/application", accountSchema, {
        method: "POST",
        body: JSON.stringify(body),
      });
      await refreshAccount();
    } catch (error: unknown) {
      setError(
        isUrdu ? t("requestFailed") : error instanceof Error ? error.message : t("requestFailed"),
      );
    } finally {
      setBusy(false);
    }
  };
  const refresh = async () => {
    setBusy(true);
    setError("");
    try {
      await refreshAccount();
    } catch {
      setError(t("requestFailed"));
    } finally {
      setBusy(false);
    }
  };
  return (
    <AppShell>
      <PageIntro
        eyebrow={t("communityLabel")}
        title={t("accountApproval")}
        description={t("approvalSubtitle")}
        icon={ShieldCheck}
      />
      <div className="approval-layout">
        <Reveal as="section" className="panel approval-progress">
          <span className="card-emblem">
            <ShieldCheck size={28} />
          </span>
          <h2>{t("communityFirst")}</h2>
          <ol className="approval-steps">
            {[
              { label: t("identityVerified"), done: true },
              { label: t("communityApplication"), done: status !== "unsubmitted" },
              { label: t("communityApproval"), done: status === "approved" },
            ].map((step, index) => (
              <li key={step.label} data-done={step.done}>
                <span aria-hidden="true">{step.done ? <Check size={18} /> : index + 1}</span>
                {step.label}
              </li>
            ))}
          </ol>
          <p>{t("applicationNote")}</p>
          <Link className="action secondary" to="/dashboard">
            {t("liveFeed")}
          </Link>
          <button className="text-action" onClick={signOut}>
            <LogOut size={16} />
            {t("signOut")}
          </button>
        </Reveal>
        <Reveal as="section" className="panel approval-main" delay={80}>
          {error && (
            <p role="alert" className="form-error">
              {error}
            </p>
          )}
          {status === "pending" ? (
            <StateCard
              icon={Clock3}
              title={t("approvalPending")}
              description={t("approvalPendingNote")}
            >
              <span className="status-badge">{t("pending")}</span>
              <button className="action secondary" disabled={busy} onClick={() => void refresh()}>
                {busy && <Loader2 className="animate-spin" size={17} />}
                {t("refreshStatus")}
              </button>
            </StateCard>
          ) : status === "approved" ? (
            <StateCard
              icon={ShieldCheck}
              title={t("approvalApproved")}
              description={t("approvalApprovedNote")}
            >
              <Link
                className="action primary"
                to={
                  user?.role === "volunteer" || user?.isAdmin
                    ? "/verification"
                    : "/dashboard#report-incident"
                }
              >
                {t(
                  user?.role === "volunteer" || user?.isAdmin
                    ? "verificationTitle"
                    : "reportButton",
                )}
              </Link>
              {user?.canReviewAccounts && (
                <Link className="action secondary" to="/account-review">
                  {t("accountReview")}
                </Link>
              )}
            </StateCard>
          ) : (
            <>
              {status === "rejected" && (
                <div className="notice warning" role="status">
                  <strong>{t("approvalRejected")}</strong>
                  <p dir="auto">{account?.decision_reason}</p>
                </div>
              )}
              <h2>{t("applicationTitle")}</h2>
              <p className="page-subtitle">{t("applicationNote")}</p>
              <form
                className="account-form approval-form"
                onSubmit={(event) => void submit(event)}
                aria-busy={busy}
              >
                <fieldset disabled={busy}>
                  <label htmlFor="application-name">
                    {t("name")}
                    <input
                      id="application-name"
                      name="full_name"
                      defaultValue={account?.full_name || user?.name}
                      autoComplete="name"
                      minLength={2}
                      maxLength={100}
                      required
                    />
                  </label>
                  <label htmlFor="application-email">
                    {t("email")}
                    <input
                      id="application-email"
                      value={user?.email || ""}
                      dir="ltr"
                      readOnly
                      type="email"
                    />
                  </label>
                  <div className="form-grid">
                    <label htmlFor="application-city">
                      {t("city")}
                      <input
                        id="application-city"
                        name="city"
                        defaultValue={account?.city || user?.city}
                        autoComplete="address-level2"
                        minLength={2}
                        maxLength={100}
                        required
                      />
                    </label>
                    <label htmlFor="application-role">
                      {t("role")}
                      <select
                        id="application-role"
                        value={role}
                        onChange={(event) =>
                          setRole(event.target.value === "volunteer" ? "volunteer" : "citizen")
                        }
                      >
                        <option value="citizen">{t("citizen")}</option>
                        <option value="volunteer">{t("volunteer")}</option>
                      </select>
                    </label>
                  </div>
                  <label htmlFor="application-phone">
                    {t("phone")}
                    <input
                      id="application-phone"
                      name="phone"
                      type="tel"
                      dir="ltr"
                      autoComplete="tel"
                      pattern="\+923[0-9]{9}"
                      placeholder="+923001234567"
                      maxLength={13}
                      defaultValue={account?.phone || user?.phone}
                      required
                      aria-describedby="phone-format"
                    />
                  </label>
                  <p className="field-note" id="phone-format">
                    {t("phoneFormat")}
                  </p>
                  {role === "volunteer" && (
                    <div className="kyc-fields">
                      <label htmlFor="application-cnic">
                        {t("cnic")}
                        <input
                          id="application-cnic"
                          name="cnic"
                          inputMode="numeric"
                          dir="ltr"
                          pattern="[0-9]{13}"
                          maxLength={13}
                          autoComplete="off"
                          required
                        />
                      </label>
                      <label htmlFor="application-area">
                        {t("coverageArea")}
                        <input
                          id="application-area"
                          name="coverage_area"
                          minLength={2}
                          maxLength={100}
                          required
                        />
                      </label>
                      <label htmlFor="application-reason">
                        {t("volunteerReason")}
                        <textarea
                          id="application-reason"
                          name="reason"
                          rows={3}
                          minLength={20}
                          maxLength={1000}
                          required
                        />
                      </label>
                      <label htmlFor="application-document">
                        {t("identityDocument")}
                        <input
                          id="application-document"
                          name="document"
                          type="file"
                          accept=".pdf,.jpg,.jpeg,.png"
                          aria-describedby="document-note"
                          required
                        />
                      </label>
                      <p className="field-note" id="document-note">
                        {t("identityDocumentNote")}
                      </p>
                    </div>
                  )}
                  <label className="checkbox-label">
                    <input type="checkbox" required />
                    {t("applicationConsent")}
                  </label>
                </fieldset>
                <button className="action primary" disabled={busy} type="submit">
                  {busy ? (
                    <Loader2 size={18} className="animate-spin" />
                  ) : (
                    <ShieldCheck size={18} />
                  )}
                  {t(busy ? "submitting" : "submitApplication")}
                </button>
              </form>
            </>
          )}
        </Reveal>
      </div>
    </AppShell>
  );
}
