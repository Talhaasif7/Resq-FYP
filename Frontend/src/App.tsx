import { lazy, Suspense } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "@/contexts/AuthContext";
import { LanguageProvider, useTranslation } from "@/contexts/LanguageContext";
import { MotionProvider } from "@/contexts/MotionContext";
import ErrorBoundary from "@/components/layout/ErrorBoundary";
import ProtectedRoute from "@/components/layout/ProtectedRoute";
import Landing from "@/pages/Landing";

const Dashboard = lazy(() => import("@/pages/Dashboard"));
const SignIn = lazy(() => import("@/pages/SignIn"));
const SignUp = lazy(() => import("@/pages/SignUp"));
const ForgotPassword = lazy(() => import("@/pages/ForgotPassword"));
const ResetPassword = lazy(() => import("@/pages/ResetPassword"));
const AuthCallback = lazy(() => import("@/pages/AuthCallback"));
const AccountApproval = lazy(() => import("@/pages/AccountApproval"));
const AccountReview = lazy(() => import("@/pages/AccountReview"));
const VerifyEmail = lazy(() => import("@/pages/VerifyEmail"));
const Verification = lazy(() => import("@/pages/Verification"));
const Profile = lazy(() => import("@/pages/Profile"));
const Shelters = lazy(() => import("@/pages/Shelters"));
const AdminShelters = lazy(() => import("@/pages/AdminShelters"));
const ResponderSOS = lazy(() => import("@/pages/ResponderSOS"));
const QA = lazy(() => import("@/pages/QA"));
const NotFound = lazy(() => import("@/pages/NotFound"));
const queryClient = new QueryClient({
  defaultOptions: {
    queries: { refetchOnWindowFocus: true, gcTime: 300000 },
    mutations: { retry: false },
  },
});
function RouteLoading() {
  const { t } = useTranslation();
  return (
    <div className="empty-state" role="status">
      <div className="shimmer h-20 w-64 rounded-xl" />
      <p>{t("connecting")}</p>
    </div>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <LanguageProvider>
        <MotionProvider>
          <AuthProvider>
            <BrowserRouter>
              <ErrorBoundary>
                <Suspense fallback={<RouteLoading />}>
                  <Routes>
                    <Route path="/" element={<Landing />} />
                    <Route path="/dashboard" element={<Dashboard />} />
                    <Route path="/dashboard/map" element={<Dashboard section="map" />} />
                    <Route path="/dashboard/route" element={<Dashboard section="route" />} />
                    <Route path="/dashboard/report" element={<Dashboard section="report" />} />
                    <Route path="/signin" element={<SignIn />} />
                    <Route path="/signup" element={<SignUp />} />
                    <Route path="/forgot-password" element={<ForgotPassword />} />
                    <Route path="/reset-password" element={<ResetPassword />} />
                    <Route path="/auth/callback" element={<AuthCallback />} />
                    <Route path="/verify-email" element={<VerifyEmail />} />
                    <Route
                      path="/account-approval"
                      element={
                        <ProtectedRoute allowUnapproved>
                          <AccountApproval />
                        </ProtectedRoute>
                      }
                    />
                    <Route
                      path="/account-review"
                      element={
                        <ProtectedRoute requireReviewer>
                          <AccountReview />
                        </ProtectedRoute>
                      }
                    />
                    <Route
                      path="/verification"
                      element={
                        <ProtectedRoute requireRole="volunteer">
                          <Verification />
                        </ProtectedRoute>
                      }
                    />
                    <Route
                      path="/profile"
                      element={
                        <ProtectedRoute>
                          <Profile />
                        </ProtectedRoute>
                      }
                    />
                    <Route path="/shelters" element={<Shelters />} />
                    <Route
                      path="/responders/sos"
                      element={
                        <ProtectedRoute requireRole="volunteer" requireVerified>
                          <ResponderSOS />
                        </ProtectedRoute>
                      }
                    />
                    <Route
                      path="/admin/shelters"
                      element={
                        <ProtectedRoute requireAdmin>
                          <AdminShelters />
                        </ProtectedRoute>
                      }
                    />
                    <Route path="/qa" element={<QA />} />
                    <Route path="*" element={<NotFound />} />
                  </Routes>
                </Suspense>
              </ErrorBoundary>
            </BrowserRouter>
          </AuthProvider>
        </MotionProvider>
      </LanguageProvider>
    </QueryClientProvider>
  );
}
