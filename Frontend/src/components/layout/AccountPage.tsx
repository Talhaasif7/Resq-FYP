import { useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  ArrowUpRight,
  AudioLines,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  LogIn,
  Mail,
  ShieldCheck,
  UserRoundPlus,
} from "lucide-react";
import { Brand, LanguageToggle } from "./AppShell";
import ThemeToggle from "@/components/layout/ThemeToggle";
import OrbitArtwork from "./OrbitArtwork";
import SiteFooter from "./SiteFooter";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import GoogleButton from "@/components/auth/GoogleButton";
import { safeReturnPath } from "@/lib/auth-navigation";
import { googleErrorKeys } from "@/lib/google-auth";

type Mode = "signin" | "signup" | "forgot" | "reset";
export default function AccountPage({ mode }: { mode: Mode }) {
  const { t, isUrdu } = useTranslation();
  const auth = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [busy, setBusy] = useState(false);
  const [googleBusy, setGoogleBusy] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef(false);
  const state: unknown = location.state;
  const returnTo = safeReturnPath(
    state && typeof state === "object" && "from" in state ? state.from : undefined,
  );
  const startGoogle = async () => {
    if (pending.current) return;
    pending.current = true;
    setGoogleBusy(true);
    setError("");
    const result = await auth.signInWithGoogle(returnTo);
    if (!result.success) {
      setError(t(googleErrorKeys[result.googleIssue || "failed"]));
      pending.current = false;
      setGoogleBusy(false);
    }
  };
  const title =
    mode === "signup" ? t("signUp") : mode === "signin" ? t("signIn") : t("resetPassword");
  const storyTitle = t(
    mode === "signin"
      ? "welcome"
      : mode === "signup"
        ? "join"
        : mode === "forgot"
          ? "recoverTitle"
          : "resetStoryTitle",
  );
  const storyNote = t(
    mode === "signin"
      ? "accountNote"
      : mode === "signup"
        ? "signUpNote"
        : mode === "forgot"
          ? "recoverStory"
          : "resetStoryNote",
  );
  const formNote = t(
    mode === "signin"
      ? "signInNote"
      : mode === "signup"
        ? "signUpNote"
        : mode === "forgot"
          ? "forgotNote"
          : "resetNote",
  );
  const ModeIcon =
    mode === "signin"
      ? LogIn
      : mode === "signup"
        ? UserRoundPlus
        : mode === "forgot"
          ? Mail
          : KeyRound;
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    const data = new FormData(event.currentTarget);
    const email = String(data.get("email") || "");
    const password = String(data.get("password") || "");
    try {
      const result =
        mode === "signin"
          ? await auth.signIn(email, password)
          : mode === "signup"
            ? await auth.signUp({
                name: String(data.get("name") || ""),
                email,
                password,
                city: String(data.get("city") || ""),
                role: data.get("role") === "volunteer" ? "volunteer" : "citizen",
                phone: String(data.get("phone") || ""),
              })
            : mode === "forgot"
              ? await auth.forgotPassword(email)
              : await auth.resetPassword(password);
      if (result.success) {
        if (mode === "signin") {
          navigate(result.requiresApproval ? "/account-approval" : returnTo, { replace: true });
        } else if (mode === "reset") navigate("/signin", { replace: true });
        else setSuccess(true);
      } else setError(isUrdu ? t("requestFailed") : result.error || t("requestFailed"));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };
  return (
    <div className="account-page">
      <a className="skip-link" href="#main-content">
        {t("skip")}
      </a>
      <header className="account-header">
        <Brand compact />
        <Link to="/dashboard" className="account-back">
          {t("openDashboard")}
          <ArrowUpRight size={16} />
        </Link>
        <div className="header-actions">
          <LanguageToggle />
          <ThemeToggle />
        </div>
      </header>
      <main id="main-content" className="account-layout route-content" key={mode}>
        <section className="account-story">
          <p className="eyebrow">{t("communityLabel")}</p>
          <h1>{storyTitle}</h1>
          <p>{storyNote}</p>
          <div className="auth-illustration" aria-hidden="true">
            <OrbitArtwork icon={ShieldCheck} className="account-artwork" />
            <span className="auth-language-chip">
              <AudioLines size={17} />
              <span lang="en">English</span> / <span lang="ur">{t("languageUr")}</span>
            </span>
          </div>
          <div className="account-story-foot">
            <ShieldCheck size={18} />
            <span>{t("communityFirst")}</span>
          </div>
        </section>
        <section className="panel account-card">
          <div className="account-card-top">
            <span className="card-emblem">
              <ModeIcon size={24} strokeWidth={1.6} />
            </span>
            <span className="account-kicker">ResQ / {t("profile")}</span>
          </div>
          <h2>{success ? t("checkEmail") : title}</h2>
          {success ? (
            <div className="account-success">
              <span className="success-emblem" aria-hidden="true">
                <Mail size={31} />
              </span>
              <p className="page-subtitle" role="status">
                {t(mode === "signup" ? "signupVerifyNote" : "checkEmailNote")}
              </p>
              {mode === "signup" && (
                <Link className="action primary" to="/verify-email">
                  {t("verifyEmailCode")}
                </Link>
              )}
              <Link className="text-action" to="/signin">
                {t("signIn")}
              </Link>
            </div>
          ) : (
            <>
              <p className="account-form-caption">{formNote}</p>
              {error && (
                <p className="form-error" role="alert">
                  {error}
                </p>
              )}
              {(mode === "signin" || mode === "signup") && (
                <div className="google-auth">
                  <GoogleButton
                    busy={googleBusy}
                    disabled={busy}
                    onClick={() => void startGoogle()}
                  />
                  <p className="google-auth-note">{t("googleIdentityNote")}</p>
                  <div className="auth-divider">
                    <span>{t("orWithEmail")}</span>
                  </div>
                </div>
              )}
              <form
                className="account-form"
                aria-busy={busy}
                onSubmit={(event) => void submit(event)}
              >
                <fieldset disabled={busy || googleBusy}>
                  {mode === "signup" && (
                    <label htmlFor="account-name">
                      {t("name")}
                      <input
                        id="account-name"
                        name="name"
                        autoComplete="name"
                        minLength={2}
                        maxLength={100}
                        required
                      />
                    </label>
                  )}
                  {mode !== "reset" && (
                    <label htmlFor="account-email">
                      {t("email")}
                      <input
                        id="account-email"
                        type="email"
                        name="email"
                        autoComplete="email"
                        maxLength={254}
                        dir="ltr"
                        required
                      />
                    </label>
                  )}
                  {mode !== "forgot" && (
                    <>
                      <div className="account-field">
                        <label htmlFor="account-password">{t("password")}</label>
                        <div className="password-input">
                          <input
                            id="account-password"
                            type={showPassword ? "text" : "password"}
                            name="password"
                            autoComplete={mode === "signin" ? "current-password" : "new-password"}
                            minLength={mode === "signin" ? 1 : 8}
                            maxLength={128}
                            required
                            aria-describedby={mode !== "signin" ? "password-hint" : undefined}
                          />
                          <button
                            type="button"
                            className="password-toggle"
                            onClick={() => setShowPassword((value) => !value)}
                            aria-label={t(showPassword ? "hidePassword" : "showPassword")}
                          >
                            {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                          </button>
                        </div>
                      </div>
                      {mode !== "signin" && (
                        <p className="field-note" id="password-hint">
                          {t("passwordHint")}
                        </p>
                      )}
                    </>
                  )}
                  {mode === "signup" && (
                    <>
                      <label htmlFor="account-city">
                        {t("city")}
                        <input
                          id="account-city"
                          name="city"
                          autoComplete="address-level2"
                          minLength={2}
                          maxLength={100}
                          required
                        />
                      </label>
                      <label htmlFor="account-role">
                        {t("role")}
                        <select id="account-role" name="role">
                          <option value="citizen">{t("citizen")}</option>
                          <option value="volunteer">{t("volunteer")}</option>
                        </select>
                      </label>
                      <label htmlFor="account-phone">
                        {t("phone")}
                        <input
                          id="account-phone"
                          name="phone"
                          type="tel"
                          dir="ltr"
                          autoComplete="tel"
                          pattern="\+923[0-9]{9}"
                          placeholder="+923001234567"
                          maxLength={13}
                          required
                        />
                      </label>
                      <p className="field-note">{t("phoneFormat")}</p>
                    </>
                  )}
                </fieldset>
                <button className="action primary" type="submit" disabled={busy || googleBusy}>
                  {busy && <Loader2 className="animate-spin" size={18} />}
                  {busy ? t("submitting") : mode === "forgot" ? t("sendReset") : title}
                  {!busy && <ArrowUpRight size={19} />}
                </button>
              </form>
            </>
          )}
          <div className="account-links">
            {mode === "signin" ? (
              <>
                <Link to="/signup">{t("signUp")}</Link>
                <Link to="/forgot-password">{t("forgot")}</Link>
                <Link to="/verify-email">{t("verifyEmailCode")}</Link>
              </>
            ) : (
              <Link to="/signin">{t("signIn")}</Link>
            )}
            <Link to="/dashboard">{t("dashboard")}</Link>
          </div>
        </section>
      </main>
      <SiteFooter className="marketing-footer" />
    </div>
  );
}
