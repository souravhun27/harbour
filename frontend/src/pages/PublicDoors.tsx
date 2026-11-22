/**
 * Harbour v2 public pages behind the "Who are you?" doors:
 *   /work              find your workspace (managers and staff)
 *   /w/:slug           your workspace's own sign-in page (bookmark it)
 *   /join, /join/:code resident join code → join request
 *   /track, /track/:t  follow a QR report by its ticket number
 */
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import type { Navigate } from "../App";
import { useAuth } from "../auth/AuthContext";
import { Brand } from "../components/Brand";
import { RouteLink } from "../components/RouteLink";
import {
  ApiError,
  errorMessage,
  getWorkspacePage,
  joinAsNewPerson,
  joinWithCode,
  previewJoinCode,
  trackTicket,
} from "../lib/api";
import type { JoinCodePreview, JoinRequestInfo, TicketStatus, WorkspacePage } from "../types/joining";
import { LoginPage } from "./LoginPage";

function DoorLayout({
  navigate,
  overline,
  title,
  intro,
  children,
}: {
  navigate: Navigate;
  overline: string;
  title: ReactNode;
  intro: string;
  children: ReactNode;
}) {
  return (
    <main className="auth-page door-page">
      <div className="auth-side-note"><Brand navigate={navigate} /></div>
      <section className="auth-layout" id="auth-content">
        <div className="auth-intro">
          <p className="section-overline">{overline}</p>
          <h1>{title}</h1>
          <p>{intro}</p>
          <p className="door-back">
            <RouteLink to="/#get-started" navigate={navigate}>← Back to “Who are you?”</RouteLink>
          </p>
        </div>
        <div className="auth-card">{children}</div>
      </section>
      <footer className="auth-footer"><span>Harbour</span><span>Spaces, running smoothly.</span></footer>
    </main>
  );
}

/** Accepts "sunrise-heights", "harbour.app/w/sunrise-heights" or a full link. */
export function slugFromInput(raw: string): string {
  const text = raw.trim();
  const match = /\/w\/([a-z0-9-]+)/i.exec(text);
  const slug = (match?.[1] ?? text).toLowerCase();
  return slug.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80);
}

// ------------------------------------------------------------------ /work
export function WorkspaceDoorPage({ navigate }: { navigate: Navigate }) {
  const [value, setValue] = useState("");
  const [error, setError] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const slug = slugFromInput(value);
    if (!slug) {
      setError("Enter your workspace link or name.");
      return;
    }
    navigate(`/w/${slug}`);
  }

  return (
    <DoorLayout
      navigate={navigate}
      overline="MANAGERS & STAFF"
      title={<>Open your<br /><em>workspace.</em></>}
      intro="Your workspace has its own sign-in page. Your manager or the owner can tell you its link."
    >
      <h2>Find your workspace</h2>
      <p className="auth-card-subtitle">Paste the link, or type the workspace name as it appears in it.</p>
      {error && <p className="form-alert" role="alert">{error}</p>}
      <form onSubmit={submit} noValidate>
        <div className="form-field">
          <label htmlFor="workspace-input">Workspace link or name</label>
          <input
            id="workspace-input"
            placeholder="e.g. sunrise-heights"
            autoCapitalize="none"
            spellCheck={false}
            value={value}
            onChange={(event) => { setValue(event.target.value); setError(""); }}
          />
        </div>
        <button className="button button-primary auth-submit" type="submit">Continue →</button>
      </form>
      <p className="auth-switch">
        Don’t know it?{" "}
        <RouteLink to="/login?door=team" navigate={navigate}>Sign in without it</RouteLink>
      </p>
      <p className="auth-scope-note">
        New here? Open the invitation link your manager sent you to set up your account first.
      </p>
    </DoorLayout>
  );
}

// ------------------------------------------------------------------ /w/:slug
export function WorkspaceLoginPage({ slug, navigate }: { slug: string; navigate: Navigate }) {
  const [workspace, setWorkspace] = useState<WorkspacePage | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    getWorkspacePage(slug, controller.signal)
      .then(setWorkspace)
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setError(errorMessage(reason, "We couldn’t find that workspace."));
      });
    return () => controller.abort();
  }, [slug]);

  if (workspace) return <LoginPage navigate={navigate} workspace={workspace} />;
  return (
    <DoorLayout
      navigate={navigate}
      overline="YOUR WORKSPACE"
      title={<>Finding your<br /><em>workspace…</em></>}
      intro="One moment."
    >
      {error ? (
        <>
          <h2>Workspace not found</h2>
          <p className="form-alert" role="alert">{error}</p>
          <RouteLink to="/work" navigate={navigate} className="button">Try another link</RouteLink>
        </>
      ) : (
        <p role="status">Loading…</p>
      )}
    </DoorLayout>
  );
}

// ------------------------------------------------------------------ /join
export function JoinPage({ code: initialCode, navigate }: { code: string | null; navigate: Navigate }) {
  const { status, getAccessToken } = useAuth();
  const [code, setCode] = useState(initialCode ?? "");
  const [preview, setPreview] = useState<JoinCodePreview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [roomId, setRoomId] = useState("");
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState<JoinRequestInfo | null>(null);

  async function check(value: string) {
    setLoading(true);
    setError("");
    try {
      setPreview(await previewJoinCode(value));
    } catch (reason) {
      setPreview(null);
      setError(errorMessage(reason, "That code didn’t work."));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (initialCode) void check(initialCode);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialCode]);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!preview) return;
    setError("");
    if (preview.flats.length > 0 && !roomId) {
      setError("Choose your flat.");
      return;
    }
    const room = roomId ? Number(roomId) : null;
    setSending(true);
    try {
      const token = status === "authenticated" ? getAccessToken() : null;
      if (token) {
        setSent(await joinWithCode(token, preview.code, room, note));
      } else {
        if (!fullName.trim() || !email.trim()) {
          setError("Enter your name and email.");
          return;
        }
        if (password.length < 12) {
          setError("Use a password of at least 12 characters.");
          return;
        }
        setSent(await joinAsNewPerson(preview.code, { full_name: fullName.trim(), email: email.trim(), password, room_id: room, note }));
      }
    } catch (reason) {
      setError(errorMessage(reason, "Your request couldn’t be sent."));
    } finally {
      setSending(false);
    }
  }

  const signedIn = status === "authenticated";

  return (
    <DoorLayout
      navigate={navigate}
      overline="RESIDENTS & MEMBERS"
      title={<>Join your<br /><em>building.</em></>}
      intro="Your manager gives each building a join code. Enter it, choose your flat, and the manager approves your request."
    >
      {sent ? (
        <div role="status">
          <h2>Request sent</h2>
          <p>
            A manager at <strong>{sent.organization_name}</strong> will check it
            {sent.room_label ? <> for <strong>{sent.room_label}</strong></> : null}. You can sign in any time to
            see if you’ve been approved.
          </p>
          <RouteLink to={signedIn ? "/app" : "/login?door=member"} navigate={navigate} className="button button-primary">
            {signedIn ? "Back to Harbour" : "Go to sign in"}
          </RouteLink>
        </div>
      ) : !preview ? (
        <>
          <h2>Enter your join code</h2>
          <p className="auth-card-subtitle">It looks like ABCD-2345.</p>
          {error && <p className="form-alert" role="alert">{error}</p>}
          <form onSubmit={(event) => { event.preventDefault(); if (code.trim()) void check(code.trim()); }} noValidate>
            <div className="form-field">
              <label htmlFor="join-code">Join code</label>
              <input
                id="join-code"
                autoCapitalize="characters"
                spellCheck={false}
                value={code}
                onChange={(event) => setCode(event.target.value)}
              />
            </div>
            <button className="button button-primary auth-submit" type="submit" disabled={loading || !code.trim()}>
              {loading ? "Checking…" : "Continue →"}
            </button>
          </form>
          <p className="auth-scope-note">Got an invitation link instead? Just open it: it takes you straight in.</p>
        </>
      ) : (
        <>
          <h2>Join {preview.organization_name}</h2>
          <p className="auth-card-subtitle">
            {preview.building_name ? `${preview.building_name} · ` : ""}code {preview.code}
          </p>
          {error && <p className="form-alert" role="alert">{error}</p>}
          <form onSubmit={(event) => void send(event)} noValidate>
            {preview.flats.length > 0 && (
              <div className="form-field">
                <label htmlFor="join-flat">Your flat</label>
                <select id="join-flat" value={roomId} onChange={(event) => setRoomId(event.target.value)}>
                  <option value="">Choose…</option>
                  {preview.flats.map((flat) => (
                    <option key={flat.id} value={flat.id}>{flat.label}</option>
                  ))}
                </select>
              </div>
            )}
            {!signedIn && (
              <>
                <div className="form-field">
                  <label htmlFor="join-name">Your full name</label>
                  <input id="join-name" autoComplete="name" value={fullName} onChange={(event) => setFullName(event.target.value)} />
                </div>
                <div className="form-field">
                  <label htmlFor="join-email">Email address</label>
                  <input id="join-email" type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} />
                </div>
                <div className="form-field">
                  <label htmlFor="join-password">Choose a password</label>
                  <input id="join-password" type="password" autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} />
                  <small>At least 12 characters.</small>
                </div>
              </>
            )}
            <div className="form-field">
              <label htmlFor="join-note">Note for the manager (optional)</label>
              <input id="join-note" maxLength={300} value={note} onChange={(event) => setNote(event.target.value)} placeholder="e.g. Tenant of Mr Rao, moved in March" />
            </div>
            <button className="button button-primary auth-submit" type="submit" disabled={sending}>
              {sending ? "Sending…" : "Send join request"}
            </button>
          </form>
          {!signedIn && (
            <p className="auth-switch">
              Already have a Harbour account?{" "}
              <RouteLink to={`/login?door=member&returnTo=${encodeURIComponent(`/join/${preview.code}`)}`} navigate={navigate}>
                Sign in first
              </RouteLink>
            </p>
          )}
        </>
      )}
    </DoorLayout>
  );
}

// ------------------------------------------------------------------ /track
function when(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "—"
    : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

export function TrackPage({ ticket: initialTicket, navigate }: { ticket: string | null; navigate: Navigate }) {
  const [ticket, setTicket] = useState(initialTicket ?? "");
  const [result, setResult] = useState<TicketStatus | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function look(value: string) {
    setLoading(true);
    setError("");
    try {
      setResult(await trackTicket(value));
    } catch (reason) {
      setResult(null);
      setError(
        reason instanceof ApiError && reason.status === 404
          ? "We couldn’t find a report with that ticket number. Check it and try again."
          : errorMessage(reason, "We couldn’t check that ticket."),
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (initialTicket) void look(initialTicket);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialTicket]);

  return (
    <DoorLayout
      navigate={navigate}
      overline="REPORT A PROBLEM"
      title={<>Follow your<br /><em>report.</em></>}
      intro="To report a problem, scan the Harbour QR code in the room or on the equipment: no account needed. You’ll get a ticket number to follow it here."
    >
      <h2>Track a report</h2>
      {error && <p className="form-alert" role="alert">{error}</p>}
      <form onSubmit={(event) => { event.preventDefault(); if (ticket.trim()) void look(ticket.trim()); }} noValidate>
        <div className="form-field">
          <label htmlFor="ticket-input">Ticket number</label>
          <input id="ticket-input" autoCapitalize="characters" spellCheck={false} placeholder="e.g. K7P2Q-X9MAB" value={ticket} onChange={(event) => setTicket(event.target.value)} />
        </div>
        <button className="button button-primary auth-submit" type="submit" disabled={loading || !ticket.trim()}>
          {loading ? "Checking…" : "Check status"}
        </button>
      </form>
      {result && (
        <div className="ticket-status" role="status">
          <p className="ticket-status-line"><span className="members-badge">{result.status_text}</span></p>
          <dl>
            <div><dt>Problem</dt><dd>{result.title}</dd></div>
            {result.location_label && <div><dt>Where</dt><dd>{result.location_label}</dd></div>}
            {result.organization_name && <div><dt>Place</dt><dd>{result.organization_name}</dd></div>}
            <div><dt>Reported</dt><dd>{when(result.reported_at)}</dd></div>
            <div><dt>Last update</dt><dd>{when(result.completed_at ?? result.updated_at)}</dd></div>
          </dl>
        </div>
      )}
    </DoorLayout>
  );
}
