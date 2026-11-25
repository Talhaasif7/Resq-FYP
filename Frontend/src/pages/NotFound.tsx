import { Link } from "react-router-dom";
import { ArrowUpRight, Compass } from "lucide-react";
import AppShell from "@/components/layout/AppShell";
import OrbitArtwork from "@/components/layout/OrbitArtwork";
import { useTranslation } from "@/contexts/LanguageContext";

export default function NotFound() {
  const { t } = useTranslation();
  return (
    <AppShell>
      <section className="not-found">
        <OrbitArtwork icon={Compass} className="not-found-artwork" />
        <div className="not-found-content">
          <span className="error-code" aria-hidden="true">
            404
          </span>
          <p className="eyebrow">ResQ / 404</p>
          <h1>{t("pageNotFound")}</h1>
          <p>{t("notFoundNote")}</p>
          <div className="not-found-actions">
            <Link className="action primary" to="/">
              {t("backHome")}
              <ArrowUpRight size={18} />
            </Link>
            <Link className="action secondary" to="/dashboard">
              {t("openDashboard")}
              <ArrowUpRight size={18} />
            </Link>
          </div>
        </div>
      </section>
    </AppShell>
  );
}
