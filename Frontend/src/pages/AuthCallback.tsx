import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Loader2, ShieldCheck } from "lucide-react";
import { Brand, LanguageToggle } from "@/components/layout/AppShell";
import OrbitArtwork from "@/components/layout/OrbitArtwork";
import SiteFooter from "@/components/layout/SiteFooter";
import ThemeToggle from "@/components/layout/ThemeToggle";
import GoogleButton, { GoogleMark } from "@/components/auth/GoogleButton";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import { googleErrorKeys, type GoogleAuthIssue } from "@/lib/google-auth";

export default function AuthCallback() {
  const { completeGoogleSignIn, signInWithGoogle } = useAuth();
  const { t } = useTranslation();
  const navigate = useNavigate();
  const initialUrl = useRef(window.location.href);
  const completion = useRef<ReturnType<typeof completeGoogleSignIn> | null>(null);
  const [issue, setIssue] = useState<GoogleAuthIssue>();
  const [retrying, setRetrying] = useState(false);

  useEffect(() => {
    // Capture once and scrub codes immediately. Reuse the same exchange promise
    // across StrictMode's effect replay: an OAuth code is single-use.
    window.history.replaceState(window.history.state, "", window.location.pathname);
    completion.current ??= completeGoogleSignIn(initialUrl.current);
    let active = true;
    void completion.current.then((result) => {
      if (!active) return;
      if (result.success) navigate(result.returnTo || "/dashboard", { replace: true });
      else setIssue(result.googleIssue || "failed");
    });
    return () => {
      active = false;
    };
  }, [completeGoogleSignIn, navigate]);

  const retry = async () => {
    if (retrying) return;
    setRetrying(true);
    const result = await signInWithGoogle();
    if (!result.success) {
      setIssue(result.googleIssue || "failed");
      setRetrying(false);
    }
  };

  return (
    <div className="account-page">
      <a className="skip-link" href="#main-content">
        {t("skip")}
      </a>
      <header className="account-header">
        <Brand compact />
        <div className="header-actions">
          <LanguageToggle />
          <ThemeToggle />
        </div>
      </header>
      <main id="main-content" className="oauth-callback-layout route-content">
        <section className="panel oauth-callback-card">
          <OrbitArtwork icon={ShieldCheck} className="callback-artwork" />
          <span className="callback-google-mark">
            <GoogleMark />
          </span>
          <h1>{t(issue ? "googleRetryTitle" : "googleCompletingTitle")}</h1>
          {issue ? (
            <>
              <p role="alert">{t(googleErrorKeys[issue])}</p>
              <GoogleButton busy={retrying} onClick={() => void retry()} />
              <Link to="/signin" className="text-action">
                {t("useEmailSignIn")}
              </Link>
            </>
          ) : (
            <div role="status">
              <Loader2 size={24} className="animate-spin" aria-hidden="true" />
              <p>{t("googleCompletingNote")}</p>
            </div>
          )}
        </section>
      </main>
      <SiteFooter className="marketing-footer" />
    </div>
  );
}
