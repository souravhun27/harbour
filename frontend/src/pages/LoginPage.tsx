import { useState, type FormEvent } from "react";
import type { Navigate } from "../App";
import { WORKSPACE_KEY, safeReturnTo } from "../lib/doors";
import { useAuth } from "../auth/AuthContext";
import { Brand } from "../components/Brand";
import { RouteLink } from "../components/RouteLink";
import { InviteLinkEntry } from "../components/InviteLinkEntry";
import { errorMessage, fieldError } from "../lib/api";
import type { WorkspacePage } from "../types/joining";


const DOORS: Record<string, { overline: string; subtitle: string }> = {
  owner: { overline: "WORKSPACE OWNERS", subtitle: "Sign in to run your organization." },
  team: { overline: "MANAGERS & STAFF", subtitle: "Sign in with the email your invitation was sent to." },
  member: { overline: "RESIDENTS & MEMBERS", subtitle: "Sign in to report problems, book spaces and read notices." },
};

export function LoginPage({ navigate, workspace }: { navigate: Navigate; workspace?: WorkspacePage }) {
  const { signIn, signOut } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [emailError, setEmailError] = useState("");
  const [passwordError, setPasswordError] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSubmitting) return;
    setError("");
    const invalidEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())
      ? ""
      : "Enter a valid email address.";
    const invalidPassword = password ? "" : "Enter your password.";
    setEmailError(invalidEmail);
    setPasswordError(invalidPassword);
    if (invalidEmail || invalidPassword) return;

    setIsSubmitting(true);
    try {
      const profile = await signIn(email, password);
      if (workspace) {
        const member = profile.memberships.some(
          (m) => m.organization_slug === workspace.slug && m.status === "ACTIVE",
        );
        if (!member) {
          await signOut();
          setError(
            `This account isn’t part of ${workspace.name}. Ask your manager for an invitation, or use a join code.`,
          );
          return;
        }
        window.sessionStorage.setItem(WORKSPACE_KEY, workspace.slug);
        window.sessionStorage.removeItem("harbour.pick-workspace");
      }
      const returnTo = new URLSearchParams(window.location.search).get("returnTo");
      navigate(safeReturnTo(returnTo) ?? "/app", true);
    } catch (reason) {
      setError(errorMessage(reason, "We couldn’t sign you in. Please try again."));
      setEmailError(fieldError(reason, "email") ?? "");
      setPasswordError(fieldError(reason, "password") ?? "");
    } finally {
      setIsSubmitting(false);
    }
  }

  const query = new URLSearchParams(window.location.search);
  const door = DOORS[query.get("door") ?? ""];
  const notice = query.get("registered")
    ? "Your workspace is ready. Sign in with the account you just created."
    : query.get("reset") === "success"
      ? "Your password has been successfully reset. Sign in with your new password."
      : query.get("logout") === "local"
        ? "You’re signed out on this tab. Harbour couldn’t confirm the sign-out request with the API."
        : "";

  return (
    <main className="auth-page">
      <a className="skip-link" href="#auth-content">Skip to sign in</a>
      <div className="auth-side-note"><Brand navigate={navigate} /></div>
      <section className="auth-layout" id="auth-content">
        <div className="auth-intro">
          <p className="section-overline">{workspace ? "YOUR WORKSPACE" : door?.overline ?? "WELCOME BACK"}</p>
          {workspace ? (
            <h1>{workspace.name}<br /><em>on Harbour.</em></h1>
          ) : (
            <h1>Your work,<br /><em>in one place.</em></h1>
          )}
          <p>{workspace ? "Bookmark this page: it always opens your workspace." : "Sign in to pick up where your team left off."}</p>
          <div className="auth-illustration" aria-hidden="true">
            <div className="auth-illustration-window">
              <span className="illustration-topline" />
              <span className="illustration-card"><i /><i /><i /></span>
              <span className="illustration-side"><i /><i /><i /><i /></span>
              <span className="illustration-bottom"><i /><i /></span>
            </div>
            <span className="illustration-orbit orbit-one" />
            <span className="illustration-orbit orbit-two" />
          </div>
        </div>

        <div className="auth-card">
          <span className="auth-card-mark" aria-hidden="true"><span /></span>
          <h2>{workspace ? `Sign in to ${workspace.name}` : "Sign in to Harbour"}</h2>
          <p className="auth-card-subtitle">{door?.subtitle ?? "Use your work email and password."}</p>
          {notice && <p className="notice-banner" role="status">{notice}</p>}
          {error && <p className="form-alert" role="alert">{error}</p>}
          <form onSubmit={handleSubmit} noValidate>
            <div className="form-field">
              <label htmlFor="login-email">Email address</label>
              <input
                id="login-email"
                name="email"
                type="email"
                autoComplete="email"
                autoCapitalize="none"
                spellCheck={false}
                required
                value={email}
                aria-invalid={Boolean(emailError)}
                aria-describedby={emailError ? "login-email-error" : undefined}
                onChange={(event) => {
                  setEmail(event.target.value);
                  if (emailError) setEmailError("");
                }}
              />
              {emailError && <span className="field-error" id="login-email-error">{emailError}</span>}
            </div>
            <div className="form-field">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
                <label htmlFor="login-password">Password</label>
                <RouteLink to="/forgot-password" navigate={navigate} style={{ fontSize: "0.85rem" }}>
                  Forgot password?
                </RouteLink>
              </div>
              <div className="password-input">
                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  aria-invalid={Boolean(passwordError)}
                  aria-describedby={passwordError ? "login-password-error" : undefined}
                  onChange={(event) => {
                    setPassword(event.target.value);
                    if (passwordError) setPasswordError("");
                  }}
                />
                <button
                  type="button"
                  className="reveal-password"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword((visible) => !visible)}
                >
                  {showPassword ? "Hide" : "Show"}
                </button>
              </div>
              {passwordError && <span className="field-error" id="login-password-error">{passwordError}</span>}
            </div>
            <button className="button button-primary auth-submit" type="submit" disabled={isSubmitting}>
              {isSubmitting ? <><span className="button-spinner" aria-hidden="true" /> Signing in…</> : <>Sign in <span aria-hidden="true">→</span></>}
            </button>
          </form>
          <p className="auth-switch">
            Have a join code from your building?{" "}
            <RouteLink to="/join" navigate={navigate}>Join with a code</RouteLink>
          </p>
          {!workspace && (
            <p className="auth-switch">
              Setting up a new property?{" "}
              <RouteLink to="/register" navigate={navigate}>Create a workspace</RouteLink>
            </p>
          )}
          <InviteLinkEntry navigate={navigate} />
          <p className="auth-scope-note">New property? Create a workspace and you’ll be its Owner. Joining an existing one? Use the invitation link you were sent.</p>
        </div>
      </section>
      <footer className="auth-footer"><span>Harbour</span><span>Spaces, running smoothly.</span></footer>
    </main>
  );
}
