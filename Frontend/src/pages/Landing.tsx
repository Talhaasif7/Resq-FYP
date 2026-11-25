import { Link } from "react-router-dom";
import {
  ArrowDown,
  ArrowUpRight,
  ArrowRight,
  AudioLines,
  ClipboardPlus,
  Layers,
  MapPin,
  Radio,
  Shield,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { Brand, LanguageToggle } from "@/components/layout/AppShell";
import ThemeToggle from "@/components/ThemeToggle";
import SiteFooter from "@/components/layout/SiteFooter";
import Reveal from "@/components/motion/Reveal";
import SignalScene from "@/components/organisms/SignalScene";
import MapPreview from "@/components/organisms/MapPreview";
import { useTranslation } from "@/contexts/LanguageContext";

export default function Landing() {
  const { t } = useTranslation();
  return (
    <div className="landing">
      <a className="skip-link" href="#main-content">
        {t("skip")}
      </a>
      <header className="landing-header">
        <Brand compact />
        <nav aria-label={t("platformLabel")}>
          <a href="#how-it-works">{t("howWorks")}</a>
          <Link to="/shelters">{t("shelters")}</Link>
          <Link to="/qa?tab=guide">{t("community")}</Link>
        </nav>
        <div className="header-actions">
          <LanguageToggle />
          <ThemeToggle />
          <Link className="action header-signin" to="/signin">
            {t("signIn")}
            <ArrowUpRight size={16} />
          </Link>
        </div>
      </header>
      <main id="main-content">
        <section className="hero">
          <div className="hero-copy">
            <div className="hero-eyebrow hero-enter">
              <Sparkles size={14} />
              {t("heroBadge")}
            </div>
            <h1 className="hero-enter">
              <span>{t("heroLead")}</span>
              <span className="hero-highlight">
                {t("heroEmphasis")}
                <svg viewBox="0 0 520 25" preserveAspectRatio="none" aria-hidden="true">
                  <path d="M4 18Q225 -6 515 12" />
                </svg>
              </span>
            </h1>
            <p className="hero-enter">{t("homeSubtitle")}</p>
            <div className="hero-actions hero-enter">
              <Link className="action primary" to="/dashboard">
                {t("openDashboard")}
                <span className="button-arrow">
                  <ArrowUpRight size={20} />
                </span>
              </Link>
              <a className="hero-text-link" href="#how-it-works">
                {t("howWorks")}
                <ArrowRight size={17} />
              </a>
            </div>
            <div className="hero-trust hero-enter">
              <div className="trust-symbols" aria-hidden="true">
                <span>
                  <MapPin size={16} />
                </span>
                <span>
                  <ShieldCheck size={17} />
                </span>
                <span>
                  <AudioLines size={17} />
                </span>
              </div>
              <div>
                <strong>{t("communityFirst")}</strong>
                <span>
                  {t("pakistan")}
                  <span aria-hidden="true"> / </span>
                  <span lang="en">English</span>
                  <span aria-hidden="true"> / </span>
                  <span lang="ur">{t("languageUr")}</span>
                </span>
              </div>
            </div>
          </div>
          <SignalScene />
          <div className="hero-bottom">
            <a href="#how-it-works" className="scroll-cue">
              <span>
                <ArrowDown size={16} />
              </span>
              {t("scrollExplore")}
            </a>
            <p className="hero-sample-note">{t("demoNotice")}</p>
          </div>
        </section>
        <div className="principles-strip">
          <p>{t("builtForPeople")}</p>
          <div>
            <span>
              <Radio size={19} />
              {t("liveFeed")}
            </span>
            <span>
              <ShieldCheck size={19} />
              {t("aiTrustScore")}
            </span>
            <span>
              <AudioLines size={19} />
              <span lang="en">English</span> / <span lang="ur">{t("languageUr")}</span>
            </span>
          </div>
        </div>
        <section className="features-section" id="how-it-works">
          <Reveal className="features-intro">
            <div>
              <p className="eyebrow">
                <span />
                {t("discoverPlatform")}
              </p>
              <h2>{t("onePlace")}</h2>
            </div>
            <p className="features-subtitle">{t("capabilityNote")}</p>
          </Reveal>
          <div className="feature-grid">
            <Reveal className="feature-card feature-map">
              <article>
                <div className="feature-meta">
                  <span className="feature-icon">
                    <Layers size={23} />
                  </span>
                  <span className="feature-number" aria-hidden="true">
                    01
                  </span>
                </div>
                <h3>{t("feature1")}</h3>
                <p>{t("feature1Note")}</p>
                <div className="feature-map-illustration" aria-hidden="true">
                  <MapPreview />
                  <div className="mini-map-label">
                    <MapPin size={15} />
                    {t("pakistan")}
                  </div>
                  <div className="mini-map-pin">
                    <Radio size={22} />
                  </div>
                </div>
                <Link to="/dashboard" className="feature-link">
                  {t("safetyMap")}
                  <ArrowUpRight size={19} />
                </Link>
              </article>
            </Reveal>
            <Reveal className="feature-card feature-report" delay={80}>
              <article>
                <div className="feature-meta">
                  <span className="feature-icon">
                    <ClipboardPlus size={23} />
                  </span>
                  <span className="feature-number" aria-hidden="true">
                    02
                  </span>
                </div>
                <h3>{t("feature2")}</h3>
                <p>{t("feature2Note")}</p>
                <div className="report-illustration" aria-hidden="true">
                  <span>
                    <ClipboardPlus size={28} />
                  </span>
                  <i />
                  <i />
                  <span>
                    <ShieldCheck size={28} />
                  </span>
                </div>
                <Link to="/dashboard#report-incident" className="feature-link">
                  {t("reportButton")}
                  <ArrowUpRight size={19} />
                </Link>
              </article>
            </Reveal>
            <Reveal className="feature-card feature-voice" delay={120}>
              <article>
                <div className="feature-meta">
                  <span className="feature-icon">
                    <AudioLines size={23} />
                  </span>
                  <span className="feature-number" aria-hidden="true">
                    03
                  </span>
                </div>
                <h3>{t("feature3")}</h3>
                <p>{t("feature3Note")}</p>
                <div className="language-illustration" aria-hidden="true">
                  <span lang="en">English</span>
                  <div className="illustration-wave">
                    {Array.from({ length: 19 }, (_, i) => (
                      <i
                        key={i}
                        style={{
                          height: `${12 + ((i * 17) % 37)}px`,
                          animationDelay: `${i * 65}ms`,
                        }}
                      />
                    ))}
                  </div>
                  <span lang="ur">{t("languageUr")}</span>
                </div>
              </article>
            </Reveal>
          </div>
        </section>
        <Reveal className="landing-cta-wrap">
          <section className="landing-cta">
            <div className="cta-orbits" aria-hidden="true">
              <span />
              <span />
              <span />
              <Shield size={130} strokeWidth={1} />
            </div>
            <div>
              <p className="eyebrow">
                <span />
                {t("communityLabel")}
              </p>
              <h2>{t("connectedSignal")}</h2>
              <p>{t("accountNote")}</p>
              <Link to="/signup" className="action primary">
                {t("signUp")}
                <ArrowUpRight size={20} />
              </Link>
            </div>
            <svg className="cta-wordmark" viewBox="0 0 500 200" direction="ltr" aria-hidden="true">
              <text x="0" y="160" fill="currentColor">
                ResQ.
              </text>
            </svg>
          </section>
        </Reveal>
      </main>
      <SiteFooter className="marketing-footer" />
    </div>
  );
}
