import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowUpRight,
  CalendarDays,
  ClipboardPlus,
  LogOut,
  Award,
  Mail,
  MapPin,
  Radio,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import AppShell from "@/components/layout/AppShell";
import PageIntro from "@/components/layout/PageIntro";
import Reveal from "@/components/motion/Reveal";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import { reputationSchema, type Reputation } from "@/lib/contracts";

const badgeKey = {
  new: "badgeNew",
  bronze: "badgeBronze",
  silver: "badgeSilver",
  gold: "badgeGold",
} as const satisfies Record<Reputation["badge"], string>;

function ReputationPanel({ volunteer }: { volunteer: boolean }) {
  const { t, isUrdu } = useTranslation();
  const query = useQuery({
    queryKey: ["reputation"],
    queryFn: ({ signal }) => api("/verify/reputation", reputationSchema, { signal }),
    staleTime: 30000,
    retry: 1,
  });
  const number = new Intl.NumberFormat(isUrdu ? "ur-PK" : "en-PK");
  if (query.isPending)
    return <div className="panel shimmer h-48" role="status" aria-label={t("connecting")} />;
  if (query.isError || !query.data) return null;
  const data = query.data;
  const stats = [
    [t("reportsSubmitted"), data.reportsSubmitted],
    [t("reportsVerified"), data.reportsVerified],
    [t("reportsRejected"), data.reportsRejected],
    ...(volunteer ? [[t("reviewsCompleted"), data.reviewsCompleted] as const] : []),
  ] as const;
  return (
    <Reveal as="section" className="panel profile-details" delay={90}>
      <div className="section-heading">
        <span className="section-icon">
          <Award size={19} />
        </span>
        <h2>{t("reputationTitle")}</h2>
      </div>
      <div className="review-score">
        <span>{t("reporterTrust")}</span>
        <strong>
          {number.format(data.trustScore)}
          <small>/100</small>
        </strong>
      </div>
      <progress
        className="capacity-bar"
        value={data.trustScore}
        max={100}
        aria-label={t("reporterTrust")}
      />
      <p className="field-note">{t("reputationNote")}</p>
      <dl>
        {stats.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{number.format(value)}</dd>
          </div>
        ))}
        {volunteer && (
          <div>
            <dt>{t("volunteerBadge")}</dt>
            <dd>
              <span
                className={`status-badge ${data.badge === "gold" ? "success" : data.badge === "new" ? "" : "warning"}`}
              >
                {t(badgeKey[data.badge])}
              </span>
              {data.nextBadgeAt !== null && (
                <small className="field-note">
                  {" "}
                  {t("nextBadge").replace(
                    "{n}",
                    number.format(data.nextBadgeAt - data.reviewsCompleted),
                  )}
                </small>
              )}
            </dd>
          </div>
        )}
      </dl>
    </Reveal>
  );
}

export default function Profile() {
  const { user, signOut } = useAuth();
  const { t, language } = useTranslation();
  const navigate = useNavigate();
  if (!user) return null;
  const joined = Date.parse(user.joinedAt);
  const facts = [
    { label: t("email"), value: user.email, icon: Mail },
    { label: t("city"), value: user.city || "\u2014", icon: MapPin },
    {
      label: t("status"),
      value:
        user.role === "volunteer"
          ? t(user.verificationStatus === "verified" ? "verified" : user.verificationStatus)
          : t("citizen"),
      icon: ShieldCheck,
    },
    {
      label: t("memberSince"),
      value: Number.isFinite(joined)
        ? new Intl.DateTimeFormat(language === "ur" ? "ur-PK" : "en-PK", {
            dateStyle: "medium",
            timeZone: "Asia/Karachi",
          }).format(joined)
        : "\u2014",
      icon: CalendarDays,
    },
  ];
  return (
    <AppShell>
      <PageIntro
        eyebrow={
          <>
            ResQ <span aria-hidden="true">/</span> {t("profile")}
          </>
        }
        title={t("profile")}
        description={t("profileSubtitle")}
        icon={UserRound}
      />
      <div className="profile-layout">
        <Reveal as="section" className="panel profile-identity">
          <div className="profile-avatar" aria-hidden="true">
            <span className="avatar-orbit" />
            {Array.from(user.name.trim())[0] || "R"}
          </div>
          <h2>{user.name}</h2>
          <span className="status-badge profile-role">{t(user.role)}</span>
          <p className="profile-email" dir="auto">
            {user.email}
          </p>
          <div className="profile-trust-note">
            <ShieldCheck size={21} />
            <p>{t("accountNote")}</p>
          </div>
          <button
            className="action secondary"
            onClick={() => {
              signOut();
              navigate("/", { replace: true });
            }}
          >
            <LogOut size={17} />
            {t("signOut")}
          </button>
        </Reveal>
        <div className="profile-main">
          <Reveal as="section" className="panel profile-details" delay={70}>
            <div className="section-heading">
              <span className="section-icon">
                <UserRound size={19} />
              </span>
              <h2>{t("accountDetails")}</h2>
            </div>
            <dl>
              {facts.map(({ label, value, icon: Icon }) => (
                <div key={label}>
                  <dt>
                    <Icon size={16} aria-hidden="true" />
                    {label}
                  </dt>
                  <dd dir="auto">{value}</dd>
                </div>
              ))}
            </dl>
          </Reveal>
          {user.accountStatus === "approved" && (
            <ReputationPanel volunteer={user.role === "volunteer"} />
          )}
          <Reveal as="section" className="panel profile-contribute" delay={120}>
            <p className="eyebrow">{t("communityLabel")}</p>
            <h2>{t("accountActions")}</h2>
            <p>{t("accountActionsNote")}</p>
            <div className="profile-action-grid">
              <Link to="/dashboard#report-incident">
                <span className="card-emblem">
                  <ClipboardPlus size={22} />
                </span>
                <strong>{t("reportButton")}</strong>
                <ArrowUpRight size={19} />
              </Link>
              <Link to="/dashboard">
                <span className="card-emblem">
                  <Radio size={22} />
                </span>
                <strong>{t("liveFeed")}</strong>
                <ArrowUpRight size={19} />
              </Link>
            </div>
            <Link to="/account-approval" className="text-action">
              {t("accountApproval")}
            </Link>
            {user.canReviewAccounts && (
              <Link to="/account-review" className="action primary">
                <ShieldCheck size={17} />
                {t("accountReview")}
              </Link>
            )}
            {user.role === "volunteer" && (
              <Link to="/verification" className="action primary">
                <ShieldCheck size={17} />
                {t("verificationTitle")}
                <ArrowUpRight size={17} />
              </Link>
            )}
          </Reveal>
        </div>
      </div>
    </AppShell>
  );
}
