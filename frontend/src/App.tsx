import { Suspense, lazy, useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { ThemeProvider } from "./theme/ThemeContext";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { RegisterPage } from "./pages/RegisterPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
import { QRScanPage } from "./pages/QRScanPage";
import { InvitePage } from "./pages/InvitePage";
import { WORKSPACE_KEY, safeReturnTo } from "./lib/doors";
import { JoinPage, TrackPage, WorkspaceDoorPage, WorkspaceLoginPage } from "./pages/PublicDoors";


// The signed-in workspace and Harbour HQ load only after sign-in, so the
// landing and sign-in pages open quickly.
const AppShell = lazy(() => import("./components/AppShell").then((m) => ({ default: m.AppShell })));
const HqApp = lazy(() => import("./pages/HqApp").then((m) => ({ default: m.HqApp })));

export type Navigate = (path: string, replace?: boolean) => void;

function currentLocation(): string {
  return window.location.pathname + window.location.search;
}

function usePathname(): [string, Navigate] {
  // Track the query too: pages such as /app/org-admin?section=… change only
  // the query, and must still re-render when it does.
  const [location, setLocation] = useState(currentLocation);

  useEffect(() => {
    const updatePath = () => setLocation(currentLocation());
    window.addEventListener("popstate", updatePath);
    return () => window.removeEventListener("popstate", updatePath);
  }, []);

  const navigate = useCallback<Navigate>((path, replace = false) => {
    if (replace) {
      window.history.replaceState({}, "", path);
    } else {
      window.history.pushState({}, "", path);
    }
    setLocation(currentLocation());
    window.scrollTo({ top: 0, behavior: "auto" });
  }, []);

  const pathname = location.split("?")[0] ?? "/";
  return [pathname, navigate];
}

function AppRoutes() {
  const [pathname, navigate] = usePathname();
  const { status, user, retryHydration } = useAuth();
  const isGuestRoute =
    pathname === "/login" ||
    pathname === "/register" ||
    pathname === "/forgot-password" ||
    pathname === "/reset-password";
  const isProtectedRoute = pathname === "/app" || pathname.startsWith("/app/");
  const qrToken = /^\/qr\/([A-Za-z0-9_-]{43})$/.exec(pathname)?.[1] ?? null;
  const isQrRoute = qrToken !== null;

  const workspaceSlug = /^\/w\/([a-z0-9-]{1,80})\/?$/i.exec(pathname)?.[1]?.toLowerCase() ?? null;

  useEffect(() => {
    if (status === "authenticated" && isGuestRoute) {
      const returnTo = new URLSearchParams(window.location.search).get("returnTo");
      navigate(safeReturnTo(returnTo) ?? "/app", true);
    } else if (status === "authenticated" && workspaceSlug) {
      // Already signed in: open that workspace if this account belongs to it.
      window.sessionStorage.setItem(WORKSPACE_KEY, workspaceSlug);
      navigate("/app", true);
    } else if (status === "anonymous" && isProtectedRoute) {
      navigate("/login", true);
    }
  }, [isGuestRoute, isProtectedRoute, navigate, pathname, status, workspaceSlug]);

  const inviteToken = /^\/(?:invite|invitations\/accept|invite\/accept)\/([A-Za-z0-9_-]{20,128})$/.exec(pathname)?.[1] ?? null;

  if (inviteToken) {
    return <InvitePage token={inviteToken} navigate={navigate} />;
  }

  // v2 doors. Harbour HQ has its own door and its own session.
  if (pathname === "/hq" || pathname.startsWith("/hq/")) {
    return (
      <Suspense fallback={<PageState title="Opening Harbour HQ" detail="Loading…" />}>
        <HqApp pathname={pathname} navigate={navigate} />
      </Suspense>
    );
  }
  if (pathname === "/work") return <WorkspaceDoorPage navigate={navigate} />;
  if (workspaceSlug && status !== "authenticated") {
    return <WorkspaceLoginPage slug={workspaceSlug} navigate={navigate} />;
  }
  const joinMatch = /^\/join(?:\/([A-Za-z0-9-]{4,20}))?\/?$/.exec(pathname);
  if (joinMatch) return <JoinPage key={joinMatch[1] ?? ""} code={joinMatch[1] ?? null} navigate={navigate} />;
  const trackMatch = /^\/track(?:\/([A-Za-z0-9-]{4,20}))?\/?$/.exec(pathname);
  if (trackMatch) return <TrackPage key={trackMatch[1] ?? ""} ticket={trackMatch[1] ?? null} navigate={navigate} />;

  // Room/asset QR codes open a public complaint form: no sign-in needed.
  if (isQrRoute && qrToken) {
    return <QRScanPage token={qrToken} navigate={navigate} />;
  }

  if (isProtectedRoute) {
    if (status === "loading") {
      return <PageState title="Opening your workspace" detail="Checking your session…" />;
    }
    if (status === "unavailable") {
      return (
        <PageState
          title="We couldn’t verify your session"
          detail="Your saved sign-in is still on this tab. Check your connection and try again."
          action={
            <button className="button button-primary" onClick={retryHydration}>
              Try again
            </button>
          }
        />
      );
    }
    if (status === "anonymous") {
      return <PageState title="Taking you to sign in" detail="Your workspace is protected." />;
    }
    if (user) {
      return (
        <Suspense fallback={<PageState title="Opening your workspace" detail="Loading…" />}>
          <AppShell user={user} pathname={pathname} navigate={navigate} />
        </Suspense>
      );
    }
  }

  if (isGuestRoute && status === "loading") {
    return <PageState title="Getting Harbour ready" detail="Checking this tab’s session…" />;
  }

  if (pathname === "/login") {
    return <LoginPage navigate={navigate} />;
  }
  if (pathname === "/register") {
    return <RegisterPage navigate={navigate} />;
  }
  if (pathname === "/forgot-password") {
    return <ForgotPasswordPage navigate={navigate} />;
  }
  if (pathname === "/reset-password") {
    return <ResetPasswordPage navigate={navigate} />;
  }

  return <LandingPage navigate={navigate} />;
}

function PageState({
  title,
  detail,
  action,
}: {
  title: string;
  detail: string;
  action?: ReactNode;
}) {
  return (
    <main className="page-state" aria-live="polite">
      <div className="state-mark" aria-hidden="true">
        <span />
        <span />
        <span />
      </div>
      <h1>{title}</h1>
      <p>{detail}</p>
      {action}
    </main>
  );
}

function App() {
  return (
    <ErrorBoundary>
      <ThemeProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </ThemeProvider>
    </ErrorBoundary>
  );
}

export default App;
