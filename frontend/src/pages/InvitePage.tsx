import { useEffect, useState, type FormEvent } from "react";
import type { Navigate } from "../App";
import { useAuth } from "../auth/AuthContext";
import { PublicTopBar } from "../components/Brand";
import {
  ApiError,
  acceptInvitation,
  acceptInvitationNewUser,
  errorMessage,
  fieldError,
  validateInvitation,
} from "../lib/api";
import type { InvitationPreview } from "../types/api";

type Load =
  | { state: "loading" }
  | { state: "invalid" }
  | { state: "error"; message: string }
  | { state: "ready"; preview: InvitationPreview };

const roleLabel = { RESIDENT: "Resident", STAFF: "Staff", MANAGER: "Manager", ORGANIZATION_ADMIN: "Co-admin", OWNER: "Owner" } as const;

const unavailableCopy: Record<string, { title: string; detail: string }> = {
  EXPIRED: {
    title: "This invitation has expired",
    detail: "Ask the organization manager to send you a new invitation link.",
  },
  REVOKED: {
    title: "This invitation was withdrawn",
    detail: "The manager cancelled it. Ask them for a new invitation if you still need access.",
  },
  ACCEPTED: {
    title: "This invitation was already used",
    detail: "If that was you, sign in to Harbour to open the workspace.",
  },
};

function Frame({ children, navigate }: { children: React.ReactNode; navigate: Navigate }) {
  return (
    <main className="auth-page invite-page">
      <header className="auth-header">
        <PublicTopBar navigate={navigate} className="invite-topbar" />
      </header>
      <section className="invite-card" aria-live="polite">
        {children}
      </section>
    </main>
  );
}

export function InvitePage({ token, navigate }: { token: string; navigate: Navigate }) {
  const { status, user, signIn, signOut, getAccessToken, invalidateSession } = useAuth();
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    const controller = new AbortController();
    setLoad({ state: "loading" });
    validateInvitation(token, controller.signal)
      .then((preview) => setLoad({ state: "ready", preview }))
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        if (reason instanceof ApiError && (reason.status === 404 || reason.status === 422)) {
          setLoad({ state: "invalid" });
        } else {
          setLoad({
            state: "error",
            message: errorMessage(reason, "Harbour couldn’t check this invitation."),
          });
        }
      });
    return () => controller.abort();
  }, [token, attempt]);

  function enter(organizationId: number) {
    navigate(`/app?organization_id=${organizationId}`, true);
  }

  async function joinAsCurrentUser() {
    const accessToken = getAccessToken();
    if (!accessToken) {
      invalidateSession();
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await acceptInvitation(token, accessToken);
      enter(result.organization_id);
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
      } else {
        setError(errorMessage(reason, "Harbour couldn’t accept this invitation."));
      }
    } finally {
      setBusy(false);
    }
  }

  async function createAccount(event: FormEvent<HTMLFormElement>, email: string) {
    event.preventDefault();
    const nextErrors: Record<string, string> = {};
    if (!fullName.trim()) nextErrors.full_name = "Enter your full name.";
    if (password.length < 12 || password.length > 128) {
      nextErrors.password = "Use 12–128 characters.";
    }
    setFieldErrors(nextErrors);
    if (Object.keys(nextErrors).length) return;
    setBusy(true);
    setError("");
    try {
      const result = await acceptInvitationNewUser({
        token,
        full_name: fullName.trim(),
        password,
      });
      await signIn(email, password);
      enter(result.organization_id);
    } catch (reason: unknown) {
      setFieldErrors({
        full_name: fieldError(reason, "full_name") ?? "",
        password: fieldError(reason, "password") ?? "",
      });
      setError(errorMessage(reason, "Harbour couldn’t create your account."));
    } finally {
      setBusy(false);
    }
  }

  async function signInAndJoin(event: FormEvent<HTMLFormElement>, email: string) {
    event.preventDefault();
    if (!password) {
      setFieldErrors({ password: "Enter your password." });
      return;
    }
    setBusy(true);
    setError("");
    setFieldErrors({});
    try {
      await signIn(email, password);
      setPassword("");
    } catch (reason: unknown) {
      setError(errorMessage(reason, "Harbour couldn’t sign you in."));
    } finally {
      setBusy(false);
    }
  }

  if (load.state === "loading" || status === "loading") {
    return (
      <Frame navigate={navigate}>
        <h1>Checking your invitation</h1>
        <p>One moment…</p>
      </Frame>
    );
  }
  if (load.state === "invalid") {
    return (
      <Frame navigate={navigate}>
        <h1>This invitation link isn’t valid</h1>
        <p>
          Check that you copied the whole link. If it was working before, it may have been replaced by a newer
          invite, or the workspace was reset. Ask the person who invited you to send a fresh link.
        </p>
        <div className="invite-actions">
          <button className="button button-primary" onClick={() => navigate("/login")}>Go to sign in</button>
          <button className="button button-quiet" onClick={() => navigate("/")}>Back to home</button>
        </div>
      </Frame>
    );
  }
  if (load.state === "error") {
    return (
      <Frame navigate={navigate}>
        <h1>We couldn’t check this invitation</h1>
        <p role="alert">{load.message}</p>
        <button className="button button-primary" onClick={() => setAttempt((n) => n + 1)}>Try again</button>
      </Frame>
    );
  }

  const { preview } = load;
  const unavailable = unavailableCopy[preview.status];
  if (preview.status !== "PENDING" || !preview.email) {
    return (
      <Frame navigate={navigate}>
        <h1>{unavailable?.title ?? "This invitation is unavailable"}</h1>
        <p>{unavailable?.detail ?? "Ask the manager for a new invitation."}</p>
        <button className="button button-primary" onClick={() => navigate(user ? "/app" : "/login")}>
          {user ? "Open Harbour" : "Go to sign in"}
        </button>
      </Frame>
    );
  }

  const email = preview.email;
  const role = preview.role ? roleLabel[preview.role] : "member";
  const summary = (
    <>
      <p className="invite-eyebrow">You’re invited</p>
      <h1>Join {preview.organization_name}</h1>
      <dl className="invite-facts">
        <div><dt>Role</dt><dd>{role}</dd></div>
        <div><dt>Invited email</dt><dd>{email}</dd></div>
      </dl>
    </>
  );
  const alert = error ? <p className="form-alert" role="alert">{error}</p> : null;

  if (status === "authenticated" && user) {
    if (user.email.toLowerCase() === email.toLowerCase()) {
      return (
        <Frame navigate={navigate}>
          {summary}
          {alert}
          <button className="button button-primary" disabled={busy} onClick={() => void joinAsCurrentUser()}>
            {busy ? "Joining…" : `Join as ${role}`}
          </button>
        </Frame>
      );
    }
    return (
      <Frame navigate={navigate}>
        {summary}
        <p className="form-alert" role="alert">
          You’re signed in as {user.email}, but this invitation is for {email}. Sign out to continue with the invited address.
        </p>
        <button className="button button-primary" onClick={() => void signOut()}>Sign out</button>
      </Frame>
    );
  }

  if (preview.account_exists) {
    return (
      <Frame navigate={navigate}>
        {summary}
        <p>Sign in to your existing Harbour account to accept.</p>
        {alert}
        <form onSubmit={(event) => void signInAndJoin(event, email)} noValidate>
          <div className="form-field">
            <label htmlFor="invite-email">Email</label>
            <input id="invite-email" value={email} readOnly />
          </div>
          <div className="form-field">
            <label htmlFor="invite-password">Password</label>
            <input
              id="invite-password"
              type="password"
              autoComplete="current-password"
              value={password}
              aria-invalid={Boolean(fieldErrors.password)}
              onChange={(event) => setPassword(event.target.value)}
            />
            {fieldErrors.password && <span className="field-error">{fieldErrors.password}</span>}
          </div>
          <button className="button button-primary" type="submit" disabled={busy}>
            {busy ? "Signing in…" : "Sign in to continue"}
          </button>
        </form>
      </Frame>
    );
  }

  return (
    <Frame navigate={navigate}>
      {summary}
      <p>Create your Harbour account to accept.</p>
      {alert}
      <form onSubmit={(event) => void createAccount(event, email)} noValidate>
        <div className="form-field">
          <label htmlFor="invite-name">Your full name</label>
          <input
            id="invite-name"
            autoComplete="name"
            value={fullName}
            aria-invalid={Boolean(fieldErrors.full_name)}
            onChange={(event) => setFullName(event.target.value)}
          />
          {fieldErrors.full_name && <span className="field-error">{fieldErrors.full_name}</span>}
        </div>
        <div className="form-field">
          <label htmlFor="invite-email">Email</label>
          <input id="invite-email" value={email} readOnly />
        </div>
        <div className="form-field">
          <label htmlFor="invite-new-password">Password</label>
          <input
            id="invite-new-password"
            type="password"
            autoComplete="new-password"
            minLength={12}
            maxLength={128}
            value={password}
            aria-invalid={Boolean(fieldErrors.password)}
            onChange={(event) => setPassword(event.target.value)}
          />
          <span className={fieldErrors.password ? "field-error" : "field-hint"}>
            {fieldErrors.password || "Use 12–128 characters."}
          </span>
        </div>
        <button className="button button-primary" type="submit" disabled={busy}>
          {busy ? "Creating account…" : "Create account and join"}
        </button>
      </form>
    </Frame>
  );
}
