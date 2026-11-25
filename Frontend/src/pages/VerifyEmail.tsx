import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Loader2, Mail } from "lucide-react";
import AppShell from "@/components/layout/AppShell";
import PageIntro from "@/components/layout/PageIntro";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";

export default function VerifyEmail() {
  const { verifyEmail, resendVerification } = useAuth();
  const { t, isUrdu } = useTranslation();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    const code = String(new FormData(event.currentTarget).get("code") || "");
    setBusy(true);
    setError("");
    try {
      const result = await verifyEmail(email, code);
      if (result.success) navigate("/account-approval", { replace: true });
      else setError(isUrdu ? t("requestFailed") : result.error || t("requestFailed"));
    } finally {
      setBusy(false);
    }
  };
  const resend = async () => {
    if (busy) return;
    setBusy(true);
    setError("");
    setSent(false);
    try {
      const result = await resendVerification(email);
      if (result.success) setSent(true);
      else setError(isUrdu ? t("requestFailed") : result.error || t("requestFailed"));
    } finally {
      setBusy(false);
    }
  };
  return (
    <AppShell>
      <PageIntro
        eyebrow={t("communityLabel")}
        title={t("verifyCode")}
        description={t("emailCodeNote")}
        icon={Mail}
      />
      <section className="panel email-verification-card">
        <form className="account-form" onSubmit={(event) => void submit(event)} aria-busy={busy}>
          <fieldset disabled={busy}>
            <label htmlFor="verify-email">
              {t("email")}
              <input
                id="verify-email"
                name="email"
                type="email"
                dir="ltr"
                autoComplete="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                maxLength={254}
                required
              />
            </label>
            <label htmlFor="email-code">
              {t("emailCode")}
              <input
                id="email-code"
                name="code"
                inputMode="numeric"
                autoComplete="one-time-code"
                dir="ltr"
                pattern="[0-9]{6,10}"
                minLength={6}
                maxLength={10}
                required
              />
            </label>
          </fieldset>
          {error && (
            <p role="alert" className="form-error">
              {error}
            </p>
          )}
          {sent && (
            <p role="status" className="notice success">
              {t("verificationEmailSent")}
            </p>
          )}
          <button className="action primary" type="submit" disabled={busy}>
            {busy && <Loader2 size={18} className="animate-spin" />}
            {t("verifyCode")}
          </button>
        </form>
        <button
          className="action secondary"
          disabled={busy || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)}
          onClick={() => void resend()}
        >
          {t("resendCode")}
        </button>
        <Link to="/signin" className="text-action">
          {t("signIn")}
        </Link>
      </section>
    </AppShell>
  );
}
