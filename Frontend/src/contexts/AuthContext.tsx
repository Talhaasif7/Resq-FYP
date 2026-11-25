import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { api, readSession, ApiError } from "@/lib/api";
import { accountSchema, sessionSchema, type Account, type Session } from "@/lib/contracts";
import { storage } from "@/lib/storage";
import { forgetLocation } from "@/lib/geolocation";
import {
  beginGoogleSignIn,
  finishGoogleSignIn,
  googleIssue,
  type GoogleAuthIssue,
} from "@/lib/google-auth";

export interface User {
  id: string;
  name: string;
  email: string;
  phone: string;
  city: string;
  role: "volunteer" | "citizen";
  verificationStatus: "pending" | "verified" | "rejected" | "unsubmitted";
  avatar?: string;
  joinedAt: string;
  reportsSubmitted: number;
  trustScore: number;
  accountStatus: Account["status"];
  canReviewAccounts: boolean;
  isAdmin: boolean;
}
interface AuthResponse {
  success: boolean;
  error?: string;
  requiresVerification?: boolean;
  googleIssue?: GoogleAuthIssue;
  returnTo?: string;
  requiresApproval?: boolean;
}
interface AuthContextType {
  user: User | null;
  isAuthenticated: boolean;
  isApproved: boolean;
  account: Account | undefined;
  accountLoading: boolean;
  accountError: boolean;
  refreshAccount: () => Promise<void>;
  signIn: (email: string, password: string) => Promise<AuthResponse>;
  signInWithGoogle: (returnTo?: string) => Promise<AuthResponse>;
  completeGoogleSignIn: (callbackUrl: string) => Promise<AuthResponse>;
  signUp: (
    data: Pick<User, "name" | "email" | "city" | "role"> & { password?: string; phone: string },
  ) => Promise<AuthResponse>;
  signOut: () => void;
  forgotPassword: (email: string) => Promise<AuthResponse>;
  resetPassword: (password: string) => Promise<AuthResponse>;
  resendVerification: (email: string) => Promise<AuthResponse>;
  verifyEmail: (email: string, code: string) => Promise<AuthResponse>;
}
const AuthContext = createContext<AuthContextType | undefined>(undefined);
const messageSchema = z.object({ message: z.string() });
function mapUser(session: Session | null, account?: Account): User | null {
  if (!session) return null;
  const { user } = session;
  const meta = user.user_metadata;
  return {
    id: user.id,
    name:
      account?.full_name ||
      (typeof meta.full_name === "string"
        ? meta.full_name
        : typeof meta.name === "string"
          ? meta.name
          : "ResQ user"),
    email: user.email || "",
    phone: account?.phone || (typeof meta.phone === "string" ? meta.phone : ""),
    city: account?.city || (typeof meta.city === "string" ? meta.city : ""),
    role:
      account && account.status !== "unsubmitted"
        ? account.role
        : meta.role === "volunteer"
          ? "volunteer"
          : "citizen",
    verificationStatus: account?.verification_status || "unsubmitted",
    joinedAt: user.created_at,
    reportsSubmitted: 0,
    trustScore: 0,
    accountStatus: account?.status || "unsubmitted",
    canReviewAccounts: account?.can_review_accounts || false,
    isAdmin: account?.is_admin || false,
  };
}
export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(readSession);
  const client = useQueryClient();
  const accountQuery = useQuery({
    queryKey: ["account", session?.user.id],
    queryFn: ({ signal }) => api("/accounts/me", accountSchema, { signal }),
    enabled: !!session,
    retry: false,
    refetchInterval: 30000,
  });
  const { refetch: refetchAccount } = accountQuery;
  const refreshAccount = useCallback(async () => {
    await refetchAccount({ throwOnError: true });
  }, [refetchAccount]);
  const clear = useCallback(() => {
    setSession(null);
    storage.remove("resq_session");
    storage.remove("resq_user");
    forgetLocation();
    client.removeQueries({ queryKey: ["review"] });
    client.removeQueries({ queryKey: ["my-sos"] });
    client.removeQueries({ queryKey: ["responder-sos"] });
    client.removeQueries({ queryKey: ["reputation"] });
    client.removeQueries({ queryKey: ["account"] });
    client.removeQueries({ queryKey: ["account-review"] });
    client.removeQueries({ queryKey: ["safe-route"] });
  }, [client]);
  useEffect(() => {
    window.addEventListener("resq:session-expired", clear);
    const sync = (event: StorageEvent) => {
      if (event.key === "resq_session") {
        setSession(readSession());
        client.removeQueries({ queryKey: ["review"] });
        client.removeQueries({ queryKey: ["account"] });
        client.removeQueries({ queryKey: ["account-review"] });
      }
    };
    window.addEventListener("storage", sync);
    const remaining = (session?.expires_at || 0) * 1000 - Date.now();
    const timer = session
      ? setTimeout(clear, Math.max(0, Math.min(remaining, 2147483647)))
      : undefined;
    return () => {
      clearTimeout(timer);
      window.removeEventListener("resq:session-expired", clear);
      window.removeEventListener("storage", sync);
    };
  }, [clear, client, session]);
  const request = useCallback(async (path: string, body: object): Promise<AuthResponse> => {
    try {
      await api(path, messageSchema, { method: "POST", body: JSON.stringify(body) });
      return { success: true };
    } catch (error: unknown) {
      return { success: false, error: error instanceof Error ? error.message : "Request failed." };
    }
  }, []);
  const acceptSession = useCallback(
    async (incoming: Session) => {
      const next = {
        ...incoming,
        expires_at:
          incoming.expires_at || Math.floor(Date.now() / 1000) + (incoming.expires_in || 3600),
      };
      if (next.expires_at * 1000 <= Date.now())
        throw new ApiError("This sign-in has expired. Please try again.", 401);
      client.removeQueries({ queryKey: ["review"] });
      client.removeQueries({ queryKey: ["account-review"] });
      const account = await api("/accounts/me", accountSchema, {
        authenticate: false,
        headers: { Authorization: `Bearer ${next.access_token}` },
      });
      client.setQueryData(["account", next.user.id], account);
      storage.set("resq_session", JSON.stringify(next));
      setSession(next);
      return account;
    },
    [client],
  );
  const signIn = useCallback(
    async (email: string, password: string): Promise<AuthResponse> => {
      try {
        const response = await api("/auth/login", z.object({ session: sessionSchema }), {
          method: "POST",
          authenticate: false,
          body: JSON.stringify({ email, password }),
        });
        const account = await acceptSession(response.session);
        return { success: true, requiresApproval: account.status !== "approved" };
      } catch (error: unknown) {
        return {
          success: false,
          error: error instanceof Error ? error.message : "Sign in failed.",
          requiresVerification: error instanceof ApiError && error.status === 403,
        };
      }
    },
    [acceptSession],
  );
  const signInWithGoogle = useCallback(async (returnTo = "/dashboard"): Promise<AuthResponse> => {
    try {
      const url = await beginGoogleSignIn(returnTo);
      window.location.assign(url);
      return { success: true };
    } catch (error: unknown) {
      return { success: false, googleIssue: googleIssue(error) };
    }
  }, []);
  const completeGoogleSignIn = useCallback(
    async (url: string): Promise<AuthResponse> => {
      try {
        const result = await finishGoogleSignIn(url);
        const account = await acceptSession(result.session);
        return {
          success: true,
          returnTo: account.status === "approved" ? result.returnTo : "/account-approval",
        };
      } catch (error: unknown) {
        return { success: false, googleIssue: googleIssue(error) };
      }
    },
    [acceptSession],
  );
  const signOut = useCallback(() => {
    void api("/auth/logout", messageSchema, { method: "POST" }).catch(() => undefined);
    clear();
  }, [clear]);
  const signUp = useCallback(
    async (
      data: Pick<User, "name" | "email" | "city" | "role"> & { password?: string; phone: string },
    ) => {
      const result = await request("/auth/signup", data);
      return { ...result, requiresVerification: result.success };
    },
    [request],
  );
  const forgotPassword = useCallback(
    (email: string) => request("/auth/forgot-password", { email }),
    [request],
  );
  const resendVerification = useCallback(
    (email: string) => request("/auth/resend-verification", { email }),
    [request],
  );
  const resetPassword = useCallback(
    async (password: string): Promise<AuthResponse> => {
      const hash = new URLSearchParams(window.location.hash.slice(1));
      const token = hash.get("access_token");
      if (!token || hash.get("type") !== "recovery")
        return { success: false, error: "Open a valid password recovery link from your email." };
      try {
        await api("/auth/reset-password", messageSchema, {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
          body: JSON.stringify({ new_password: password }),
        });
        window.history.replaceState(null, "", window.location.pathname);
        clear();
        return { success: true };
      } catch (error: unknown) {
        return { success: false, error: error instanceof Error ? error.message : "Reset failed." };
      }
    },
    [clear],
  );
  const verifyEmail = useCallback(
    async (email: string, code: string): Promise<AuthResponse> => {
      try {
        const response = await api("/auth/verify-email", z.object({ session: sessionSchema }), {
          method: "POST",
          authenticate: false,
          body: JSON.stringify({ email, code }),
        });
        await acceptSession(response.session);
        return { success: true };
      } catch (error: unknown) {
        return {
          success: false,
          error: error instanceof Error ? error.message : "Verification failed.",
        };
      }
    },
    [acceptSession],
  );
  const user = useMemo(() => mapUser(session, accountQuery.data), [session, accountQuery.data]);
  const value = useMemo(
    () => ({
      user,
      isAuthenticated: !!user,
      isApproved: !!session && accountQuery.isSuccess && accountQuery.data.status === "approved",
      account: accountQuery.data,
      accountLoading: !!session && accountQuery.isPending,
      accountError: accountQuery.isError,
      refreshAccount,
      signIn,
      signInWithGoogle,
      completeGoogleSignIn,
      signUp,
      signOut,
      forgotPassword,
      resetPassword,
      resendVerification,
      verifyEmail,
    }),
    [
      user,
      signIn,
      signInWithGoogle,
      completeGoogleSignIn,
      signUp,
      signOut,
      forgotPassword,
      resetPassword,
      resendVerification,
      verifyEmail,
      accountQuery.data,
      accountQuery.isSuccess,
      accountQuery.isPending,
      accountQuery.isError,
      session,
      refreshAccount,
    ],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth requires AuthProvider");
  return context;
}
