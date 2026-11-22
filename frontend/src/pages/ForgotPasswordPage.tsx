import { useState, type FormEvent } from "react";
import type { Navigate } from "../App";
import { Brand } from "../components/Brand";
import { RouteLink } from "../components/RouteLink";
import { errorMessage, fieldError, requestPasswordReset } from "../lib/api";

export function ForgotPasswordPage({ navigate }: { navigate: Navigate }) {
  const [email, setEmail] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState("");
  const [emailError, setEmailError] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSubmitting) return;
    setError("");
    const invalidEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())
      ? ""
      : "Enter a valid email address.";
    setEmailError(invalidEmail);
    if (invalidEmail) return;

    setIsSubmitting(true);
    try {
      await requestPasswordReset(email);
      setSubmitted(true);
    } catch (reason) {
      setError(errorMessage(reason, "We couldn’t process your password reset request. Please try again."));
      setEmailError(fieldError(reason, "email") ?? "");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="auth-page">
      <a className="skip-link" href="#auth-content">Skip to password recovery</a>
      <div className="auth-side-note"><Brand navigate={navigate} /></div>
      <section className="auth-layout" id="auth-content">
        <div className="auth-intro">
          <p className="section-overline">ACCOUNT RECOVERY</p>
          <h1>Reset your<br /><em>password.</em></h1>
          <p>We’ll send secure recovery instructions to your email address.</p>
        </div>

        <div className="auth-card">
          <span className="auth-card-mark" aria-hidden="true"><span /></span>
          <h2>Password Recovery</h2>
          <p className="auth-card-subtitle">Enter your registered work email.</p>

          {submitted ? (
            <div className="auth-recovery-success">
              <p className="notice-banner" role="status">
                If that email address is registered, password reset instructions have been sent. Please check your inbox and spam folder.
              </p>
              <p className="auth-switch" style={{ marginTop: "1.5rem" }}>
                Remember your password?{" "}
                <RouteLink to="/login" navigate={navigate}>Back to sign in</RouteLink>
              </p>
            </div>
          ) : (
            <>
              {error && <p className="form-alert" role="alert">{error}</p>}
              <form onSubmit={handleSubmit} noValidate>
                <div className="form-field">
                  <label htmlFor="recovery-email">Email address</label>
                  <input
                    id="recovery-email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    autoCapitalize="none"
                    spellCheck={false}
                    required
                    value={email}
                    aria-invalid={Boolean(emailError)}
                    aria-describedby={emailError ? "recovery-email-error" : undefined}
                    onChange={(event) => {
                      setEmail(event.target.value);
                      if (emailError) setEmailError("");
                    }}
                  />
                  {emailError && <span className="field-error" id="recovery-email-error">{emailError}</span>}
                </div>
                <button className="button button-primary auth-submit" type="submit" disabled={isSubmitting}>
                  {isSubmitting ? (
                    <><span className="button-spinner" aria-hidden="true" /> Sending instructions…</>
                  ) : (
                    <>Send instructions <span aria-hidden="true">→</span></>
                  )}
                </button>
              </form>
              <p className="auth-switch">
                Remember your password?{" "}
                <RouteLink to="/login" navigate={navigate}>Back to sign in</RouteLink>
              </p>
            </>
          )}
        </div>
      </section>
      <footer className="auth-footer"><span>Harbour</span><span>Spaces, running smoothly.</span></footer>
    </main>
  );
}
