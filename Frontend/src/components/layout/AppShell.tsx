import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import {
  Activity,
  Building2,
  CircleHelp,
  Home,
  LayoutDashboard,
  LogIn,
  Shield,
  Siren,
  UserRound,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import ThemeToggle from "@/components/ThemeToggle";
import Brand from "./Brand";
import SiteFooter from "./SiteFooter";
export { default as Brand } from "./Brand";
import EmergencyHelp from "@/components/organisms/EmergencyHelp";

export function LanguageToggle() {
  const { language, setLanguage } = useTranslation();
  return (
    <div className="language-switch" role="group" aria-label="Language / زبان">
      <button
        type="button"
        lang="en"
        aria-pressed={language === "en"}
        onClick={() => setLanguage("en")}
      >
        EN
      </button>
      <button
        type="button"
        lang="ur"
        aria-pressed={language === "ur"}
        onClick={() => setLanguage("ur")}
      >
        اردو
      </button>
    </div>
  );
}

export default function AppShell({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const [helpOpen, setHelpOpen] = useState(false);
  const location = useLocation();
  useEffect(() => {
    const target = location.hash ? document.getElementById(location.hash.slice(1)) : undefined;
    if (target) target.scrollIntoView();
    else window.scrollTo(0, 0);
  }, [location.pathname, location.hash]);
  const links = [
    { to: "/dashboard", icon: LayoutDashboard, label: t("dashboard") },
    { to: "/shelters", icon: Home, label: t("shelters") },
    { to: "/qa", icon: CircleHelp, label: t("communityQuestions") },
    {
      to: user ? "/profile" : "/signin",
      icon: user ? UserRound : LogIn,
      label: user ? t("profile") : t("signIn"),
    },
  ];
  if (user?.canReviewAccounts)
    links.splice(3, 0, { to: "/account-review", icon: Shield, label: t("accountReview") });
  if (user?.isAdmin || (user?.role === "volunteer" && user.verificationStatus === "verified"))
    links.splice(links.length - 1, 0, { to: "/responders/sos", icon: Siren, label: t("sosQueue") });
  if (user?.isAdmin)
    links.splice(links.length - 1, 0, {
      to: "/admin/shelters",
      icon: Building2,
      label: t("manageShelters"),
    });
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        {t("skip")}
      </a>
      <aside className="navigation-rail">
        <Brand />
        <div className="rail-label">{t("command")}</div>
        <nav aria-label={t("dashboard")}>
          {links.map(({ to, icon: Icon, label }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/dashboard"}
              className={({ isActive }) => `rail-link ${isActive ? "active" : ""}`}
            >
              <Icon size={19} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="rail-bottom">
          <div className="rail-note">
            <Shield size={24} />
            <strong>{t("communityFirst")}</strong>
            <p>{t("footerNote")}</p>
          </div>
          <button className="emergency-button" onClick={() => setHelpOpen(true)}>
            <Siren size={19} />
            {t("sosEmergency")}
          </button>
        </div>
      </aside>
      <div className="workspace">
        <header className="workspace-header">
          <div className="header-location">
            <Activity size={18} />
            <span>{t("command")}</span>
            <span className="header-divider" />
            <span className="country-label">{t("pakistan")}</span>
          </div>
          <div className="header-actions">
            <LanguageToggle />
            <ThemeToggle />
            <button
              className="mobile-emergency icon-action"
              onClick={() => setHelpOpen(true)}
              aria-label={t("sosEmergency")}
            >
              <Siren size={20} />
            </button>
            {user && (
              <Link to="/profile" className="account-avatar" aria-label={t("profile")}>
                {Array.from(user.name)[0]}
              </Link>
            )}
          </div>
        </header>
        <main id="main-content" className="workspace-main" tabIndex={-1}>
          <EmergencyAlerts
            controls={location.pathname === "/dashboard"}
            sampleMode={new URLSearchParams(location.search).get("demo") === "true"}
          />
          <div className="route-content" key={location.pathname}>
            {user &&
              user.accountStatus !== "approved" &&
              location.pathname !== "/account-approval" && (
                <p className="notice warning approval-banner">
                  <Shield size={18} />
                  <span>{t("approvalRequired")}</span>
                  <Link to="/account-approval" className="text-action">
                    {t("completeApproval")}
                  </Link>
                </p>
              )}
            {children}
          </div>
        </main>
        <SiteFooter className="workspace-footer" />
      </div>
      <EmergencyHelp
        open={helpOpen}
        onOpenChange={setHelpOpen}
        sampleMode={new URLSearchParams(location.search).get("demo") === "true"}
      />
    </div>
  );
}
import EmergencyAlerts from "@/components/organisms/EmergencyAlerts";
