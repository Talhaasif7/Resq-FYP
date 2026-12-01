import { Link, useSearchParams } from "react-router-dom";
import { ArrowUpRight, BookOpen, Layers, Plus, ShieldCheck } from "lucide-react";
import AppShell from "@/components/layout/AppShell";
import PageIntro from "@/components/layout/PageIntro";
import Reveal from "@/components/motion/Reveal";
import { useTranslation } from "@/contexts/LanguageContext";
import CommunityQuestions from "@/components/community/CommunityQuestions";

export default function QA() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "guide" ? "guide" : "questions";
  return (
    <AppShell>
      <PageIntro
        eyebrow={t(tab === "guide" ? "community" : "communityQuestions")}
        title={t(tab === "guide" ? "guideTitle" : "communityHubTitle")}
        description={t(tab === "guide" ? "guideSubtitle" : "communityHubSubtitle")}
        icon={BookOpen}
        action={
          <Link to="/dashboard" className="action primary">
            {t("openDashboard")}
            <ArrowUpRight size={18} />
          </Link>
        }
      />
      <div className="community-tabs" role="group" aria-label={t("community")}>
        <button type="button" aria-pressed={tab === "questions"} onClick={() => setParams({})}>
          {t("communityQuestions")}
        </button>
        <button
          type="button"
          aria-pressed={tab === "guide"}
          onClick={() => setParams({ tab: "guide" })}
        >
          {t("safetyGuide")}
        </button>
      </div>
      {tab === "questions" ? (
        <CommunityQuestions />
      ) : (
        <div className="guide-layout">
          <section className="faq-list" aria-label={t("community")}>
            {([1, 2, 3, 4, 5] as const).map((n) => (
              <Reveal key={n} delay={(n - 1) * 50}>
                <details className="faq-item">
                  <summary>
                    <span className="faq-number" aria-hidden="true">
                      0{n}
                    </span>
                    <span>{t(`faq${n}`)}</span>
                    <Plus size={19} className="faq-plus" aria-hidden="true" />
                  </summary>
                  <div className="faq-answer">
                    <p>{t(`answer${n}`)}</p>
                  </div>
                </details>
              </Reveal>
            ))}
          </section>
          <Reveal className="guide-aside">
            <aside>
              <span className="card-emblem">
                <ShieldCheck size={27} strokeWidth={1.5} />
              </span>
              <p className="eyebrow">{t("platformLabel")}</p>
              <h2>{t("guideCompanionTitle")}</h2>
              <p>{t("guideCompanionNote")}</p>
              <Link to="/shelters" className="guide-action">
                <Layers size={18} />
                {t("shelters")}
                <ArrowUpRight size={17} />
              </Link>
              <p className="guide-footer-note">{t("footerNote")}</p>
            </aside>
          </Reveal>
        </div>
      )}
    </AppShell>
  );
}
