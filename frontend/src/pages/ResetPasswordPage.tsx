import { useState, type FormEvent } from "react";
import type { Navigate } from "../App";
import { Brand } from "../components/Brand";
import { RouteLink } from "../components/RouteLink";
import { errorMessage, fieldError, resetPassword } from "../lib/api";

export function ResetPasswordPage({ navigate }: { navigate: Navigate }) {
  const query = new URLSearchParams(window.location.search);
  const token = query.get("token") ?? "";

  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [passwordError, setPasswordError] = useState("");
  const [confirmError, setConfirmError] = useState("");

  if (!token) {
    return (
      <main className="auth-page">
        <div className="auth-side-note"><Brand navigate={navigate} /></div>
        <section className="auth-layout">
          <div className="auth-card">
            <h2>Invalid Reset Link</h2>
            <p className="auth-card-subtitle">
              This password reset link is missing a valid security token.
            </p>
            <p className="auth-switch" style={{ marginTop: "1.5rem" }}>
              <RouteLink to="/forgot-password" navigate={navigate}>Request a new reset link</RouteLink>
            </p>
          </div>
        </section>
      </main>
    );
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSubmitting) return;
    setError("");
    setPasswordError("");
    setConfirmError("");

    let hasError = false;
    if (password.length < 12) {
      setPasswordError("Password must be at least 12 characters long.");
      hasError = true;
    }
    if (password !== confirmPassword) {
      setConfirmError("Passwords do not match.");
      hasError = true;
    }
    if (hasError) return;

    setIsSubmitting(true);
    try {
      await resetPassword(token, password);
      navigate("/login?reset=success", true);
    } catch (reason) {
      setError(errorMessage(reason, "Unable to reset password. The link may have expired."));
      setPasswordError(fieldError(reason, "password") ?? "");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="auth-page">
      <a className="skip-link" href="#auth-content">Skip to reset password</a>
      <div className="auth-side-note"><Brand navigate={navigate} /></div>
      <section className="auth-layout" id="auth-content">
        <div className="auth-intro">
          <p className="section-overline">SECURITY</p>
          <h1>Set a new<br /><em>password.</em></h1>
          <p>Choose a strong password containing at least 12 characters.</p>
        </div>

        <div className="auth-card">
          <span className="auth-card-mark" aria-hidden="true"><span /></span>
          <h2>Set New Password</h2>
          <p className="auth-card-subtitle">Enter your new credentials below.</p>
          {error && <p className="form-alert" role="alert">{error}</p>}
          <form onSubmit={handleSubmit} noValidate>
            <div className="form-field">
              <label htmlFor="reset-password">New password</label>
              <div className="password-input">
                <input
                  id="reset-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  required
                  value={password}
                  aria-invalid={Boolean(passwordError)}
                  aria-describedby={passwordError ? "reset-password-error" : undefined}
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
              {passwordError && <span className="field-error" id="reset-password-error">{passwordError}</span>}
            </div>

            <div className="form-field">
              <label htmlFor="reset-confirm-password">Confirm new password</label>
              <div className="password-input">
                <input
                  id="reset-confirm-password"
                  name="confirm-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  required
                  value={confirmPassword}
                  aria-invalid={Boolean(confirmError)}
                  aria-describedby={confirmError ? "reset-confirm-error" : undefined}
                  onChange={(event) => {
                    setConfirmPassword(event.target.value);
                    if (confirmError) setConfirmError("");
                  }}
                />
              </div>
              {confirmError && <span className="field-error" id="reset-confirm-error">{confirmError}</span>}
            </div>

            <button className="button button-primary auth-submit" type="submit" disabled={isSubmitting}>
              {isSubmitting ? (
                <><span className="button-spinner" aria-hidden="true" /> Updating password…</>
              ) : (
                <>Update password <span aria-hidden="true">→</span></>
              )}
            </button>
          </form>
          <p className="auth-switch">
            Remembered your credentials?{" "}
            <RouteLink to="/login" navigate={navigate}>Back to sign in</RouteLink>
          </p>
        </div>
      </section>
      <footer className="auth-footer"><span>Harbour</span><span>Spaces, running smoothly.</span></footer>
    </main>
  );
}
