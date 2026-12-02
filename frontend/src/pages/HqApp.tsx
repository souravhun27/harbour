/**
 * Harbour HQ (v2): its own door at /hq, its own session, two-step sign-in.
 *
 * HQ runs the app and sells plans; it sees workspace metadata only (privacy
 * wall). The session is stored apart from workspace sign-ins, and the HQ
 * console opens only for a session the server marked as HQ (password plus an
 * authenticator-app code).
 */
import { useState, type FormEvent } from "react";
import { Home, LogOut, ShieldCheck } from "lucide-react";
import { PublicTopBar } from "../components/Brand";
import type { Navigate } from "../App";
import { AuthProvider, HQ_TOKEN_KEY, useAuth } from "../auth/AuthContext";
import { errorMessage, hqCodeStep, hqPasswordStep } from "../lib/api";
import type { HQPasswordStepResult } from "../types/joining";
import { PlatformConsole } from "./PlatformConsole";

export function HqApp({ pathname, navigate }: { pathname: string; navigate: Navigate }) {
  return (
    <AuthProvider storageKey={HQ_TOKEN_KEY}>
      <HqRoutes pathname={pathname} navigate={navigate} />
    </AuthProvider>
  );
}

function HqRoutes({ pathname, navigate }: { pathname: string; navigate: Navigate }) {
  const { status, user, signOut, retryHydration } = useAuth();
  if (status === "loading") {
    return <main className="page-state" aria-live="polite"><h1>Opening Harbour HQ</h1><p>Checking this tab’s session…</p></main>;
  }
  if (status === "unavailable") {
    return (
      <main className="page-state">
        <h1>We couldn’t verify your session</h1>
        <button className="button button-primary" onClick={retryHydration}>Try again</button>
      </main>
    );
  }
  if (status !== "authenticated" || !user?.hq_session) {
    return <HqSignIn navigate={navigate} />;
  }
  return (
    <div className="hq-shell">
      <header className="hq-header">
        <span className="hq-brand"><ShieldCheck size={18} aria-hidden="true" /> Harbour HQ</span>
        <span className="hq-wall">Privacy wall on: plans and counts only</span>
        <span className="hq-user">{user.email}</span>
        <button type="button" className="button button-quiet" onClick={() => navigate("/")}>
          <Home size={14} aria-hidden="true" /> Harbour home
        </button>
        <button
          type="button"
          className="button button-quiet"
          onClick={() => { void signOut().then(() => navigate("/hq", true)); }}
        >
          <LogOut size={14} aria-hidden="true" /> Sign out
        </button>
      </header>
      <main className="hq-content">
        <PlatformConsole pathname={pathname === "/hq/" ? "/hq" : pathname} navigate={navigate} />
      </main>
    </div>
  );
}

function HqSignIn({ navigate }: { navigate: Navigate }) {
  const { adoptToken } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<HQPasswordStepResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function passwordStep(event: FormEvent) {
    event.preventDefault();
    if (!email.trim() || !password) {
      setError("Enter your email and password.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await hqPasswordStep(email.trim(), password);
      setPassword("");
      if (result.access_token) {
        // Two-step is switched off on this server (local demo setting).
        await adoptToken(result.access_token);
        navigate("/hq", true);
        return;
      }
      setStep(result);
    } catch (reason) {
      setError(errorMessage(reason, "Those details didn’t work."));
    } finally {
      setBusy(false);
    }
  }

  async function codeStep(event: FormEvent) {
    event.preventDefault();
    if (!step) return;
    setBusy(true);
    setError("");
    try {
      const result = await hqCodeStep(step.challenge, code);
      await adoptToken(result.access_token);
      navigate("/hq", true);
    } catch (reason) {
      const message = errorMessage(reason, "That code didn’t work.");
      setError(message);
      if (/expired|start again/i.test(message)) setStep(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page hq-door">
      <PublicTopBar navigate={navigate} />
      <section className="auth-layout" id="auth-content">
        <div className="auth-intro">
          <p className="section-overline">HARBOUR HQ</p>
          <h1>Staff only.</h1>
          <p>This door is for the Harbour team. Workspace owners, managers, staff and residents sign in on the main page.</p>
        </div>
        <div className="auth-card">
          {!step ? (
            <>
              <h2>Sign in to HQ</h2>
              <p className="auth-card-subtitle">Step 1 of 2: your password.</p>
              {error && <p className="form-alert" role="alert">{error}</p>}
              <form onSubmit={(event) => void passwordStep(event)} noValidate>
                <div className="form-field">
                  <label htmlFor="hq-email">Email address</label>
                  <input id="hq-email" type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} />
                </div>
                <div className="form-field">
                  <label htmlFor="hq-password">Password</label>
                  <input id="hq-password" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} />
                </div>
                <button className="button button-primary auth-submit" type="submit" disabled={busy}>
                  {busy ? "Checking…" : "Continue →"}
                </button>
              </form>
            </>
          ) : (
            <>
              <h2>{step.setup_required ? "Set up two-step sign-in" : "Enter your code"}</h2>
              <p className="auth-card-subtitle">Step 2 of 2: the 6-digit code from your authenticator app.</p>
              {step.setup_required && (
                <div className="hq-setup">
                  <p>
                    First time here: open an authenticator app on your phone (Google Authenticator, Microsoft
                    Authenticator, 1Password…), add an account, and scan this code.
                  </p>
                  {step.qr_svg && <img className="hq-qr" src={step.qr_svg} alt="QR code for your authenticator app" width={176} height={176} />}
                  <p>Can’t scan? Type this key instead:</p>
                  <code className="hq-secret">{step.secret?.replace(/(.{4})/g, "$1 ").trim()}</code>
                </div>
              )}
              {error && <p className="form-alert" role="alert">{error}</p>}
              <form onSubmit={(event) => void codeStep(event)} noValidate>
                <div className="form-field">
                  <label htmlFor="hq-code">6-digit code</label>
                  <input
                    id="hq-code"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={7}
                    value={code}
                    onChange={(event) => setCode(event.target.value)}
                    autoFocus
                  />
                </div>
                <button className="button button-primary auth-submit" type="submit" disabled={busy || code.replace(/\D/g, "").length !== 6}>
                  {busy ? "Checking…" : step.setup_required ? "Turn on and sign in" : "Sign in"}
                </button>
              </form>
              <p className="auth-switch">
                <button type="button" className="phase-nine-text-button" onClick={() => { setStep(null); setCode(""); setError(""); }}>
                  Start again
                </button>
              </p>
            </>
          )}
        </div>
      </section>
    </main>
  );
}
