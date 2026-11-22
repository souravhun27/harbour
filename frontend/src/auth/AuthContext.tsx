import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  getCurrentUser,
  login as requestLogin,
  logout as requestLogout,
} from "../lib/api";
import type { UserProfile } from "../types/api";

const DEFAULT_TOKEN_KEY = "harbour.access-token";
/** v2: Harbour HQ keeps its session apart from workspace sign-ins. */
export const HQ_TOKEN_KEY = "harbour.hq-token";
/** Set by a fresh sign-in so the app can offer the workspace picker once. */
export const PICK_WORKSPACE_KEY = "harbour.pick-workspace";

type AuthStatus = "loading" | "authenticated" | "anonymous" | "unavailable";

interface AuthContextValue {
  status: AuthStatus;
  user: UserProfile | null;
  getAccessToken: () => string | null;
  invalidateSession: () => void;
  signIn: (email: string, password: string) => Promise<UserProfile>;
  /** Store an access token obtained elsewhere (e.g. the HQ two-step sign-in). */
  adoptToken: (accessToken: string) => Promise<UserProfile>;
  signOut: () => Promise<void>;
  retryHydration: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({
  children,
  storageKey = DEFAULT_TOKEN_KEY,
}: {
  children: ReactNode;
  storageKey?: string;
}) {
  const TOKEN_KEY = storageKey;
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<UserProfile | null>(null);
  const [hydrationAttempt, setHydrationAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    const token = window.sessionStorage.getItem(TOKEN_KEY);
    if (!token) {
      setUser(null);
      setStatus("anonymous");
      return () => {
        active = false;
      };
    }

    setStatus("loading");
    getCurrentUser(token)
      .then((profile) => {
        if (!active) return;
        setUser(profile);
        setStatus("authenticated");
      })
      .catch((error: unknown) => {
        if (!active) return;
        if (
          typeof error === "object" &&
          error !== null &&
          "status" in error &&
          error.status === 401
        ) {
          window.sessionStorage.removeItem(TOKEN_KEY);
          setUser(null);
          setStatus("anonymous");
          return;
        }
        setStatus("unavailable");
      });

    return () => {
      active = false;
    };
  }, [hydrationAttempt, TOKEN_KEY]);

  const adoptToken = useCallback(async (accessToken: string) => {
    const profile = await getCurrentUser(accessToken);
    window.sessionStorage.setItem(TOKEN_KEY, accessToken);
    setUser(profile);
    setStatus("authenticated");
    return profile;
  }, [TOKEN_KEY]);

  const signIn = useCallback(async (email: string, password: string) => {
    const response = await requestLogin({ email, password });
    window.sessionStorage.setItem(PICK_WORKSPACE_KEY, "1");
    return adoptToken(response.access_token);
  }, [adoptToken]);

  const signOut = useCallback(async () => {
    const token = window.sessionStorage.getItem(TOKEN_KEY);
    try {
      if (token) {
        await requestLogout(token);
      }
    } finally {
      window.sessionStorage.removeItem(TOKEN_KEY);
      setUser(null);
      setStatus("anonymous");
    }
  }, [TOKEN_KEY]);

  const retryHydration = useCallback(() => {
    setHydrationAttempt((attempt) => attempt + 1);
  }, []);

  const getAccessToken = useCallback(
    () => window.sessionStorage.getItem(TOKEN_KEY),
    [TOKEN_KEY],
  );

  const invalidateSession = useCallback(() => {
    window.sessionStorage.removeItem(TOKEN_KEY);
    setUser(null);
    setStatus("anonymous");
  }, [TOKEN_KEY]);

  const value = useMemo(
    () => ({
      status,
      user,
      getAccessToken,
      invalidateSession,
      signIn,
      adoptToken,
      signOut,
      retryHydration,
    }),
    [
      adoptToken,
      status,
      user,
      getAccessToken,
      invalidateSession,
      signIn,
      signOut,
      retryHydration,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
