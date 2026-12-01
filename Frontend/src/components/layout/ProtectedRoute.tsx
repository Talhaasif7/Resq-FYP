import React from "react";
import { ShieldCheck } from "lucide-react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";
import { useTranslation } from "@/contexts/LanguageContext";
import AppShell from "@/components/layout/AppShell";
import StateCard from "@/components/layout/StateCard";

interface ProtectedRouteProps {
  children: React.ReactNode;
  requireRole?: "volunteer" | "citizen";
  allowUnapproved?: boolean;
  requireReviewer?: boolean;
  requireAdmin?: boolean;
  /** KYC-verified volunteers and administrators only. */
  requireVerified?: boolean;
}

const ProtectedRoute: React.FC<ProtectedRouteProps> = ({
  children,
  requireRole,
  allowUnapproved = false,
  requireReviewer = false,
  requireAdmin = false,
  requireVerified = false,
}) => {
  const { isAuthenticated, user, isApproved, accountLoading, accountError, refreshAccount } =
    useAuth();
  const { t } = useTranslation();
  const location = useLocation();

  if (!isAuthenticated || !user) {
    return (
      <Navigate
        to="/signin"
        state={{ from: location.pathname + location.search + location.hash }}
        replace
      />
    );
  }

  if (accountLoading)
    return (
      <AppShell>
        <div className="panel shimmer h-48" role="status" aria-label={t("connecting")} />
      </AppShell>
    );
  if (accountError)
    return (
      <AppShell>
        <StateCard icon={ShieldCheck} title={t("approvalUnavailable")}>
          <button
            className="action secondary"
            onClick={() => void refreshAccount().catch(() => undefined)}
          >
            {t("retry")}
          </button>
        </StateCard>
      </AppShell>
    );
  if (!allowUnapproved && !isApproved) return <Navigate to="/account-approval" replace />;
  if (requireReviewer && !user.canReviewAccounts)
    return <Navigate to="/account-approval" replace />;

  if (requireAdmin && !user.isAdmin) return <Navigate to="/dashboard" replace />;
  if (requireVerified && !user.isAdmin && user.verificationStatus !== "verified")
    return <Navigate to="/verification" replace />;

  if (requireRole && user.role !== requireRole && !user.isAdmin) {
    return <Navigate to="/dashboard" replace />;
  }

  return <>{children}</>;
};

export default ProtectedRoute;
