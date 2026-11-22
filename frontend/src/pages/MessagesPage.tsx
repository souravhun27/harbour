import { useCallback, useEffect, useState, type FormEvent } from "react";
import type { Navigate } from "../App";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  errorMessage,
  getConversation,
  listConversations,
  sendConversationMessage,
  setConversationResolved,
  startConversation,
} from "../lib/api";
import type {
  ConversationDetail,
  ConversationList,
  DashboardRole,
} from "../types/api";

function when(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? ""
    : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

export function MessagesPage({
  organizationId,
  role,
  conversationId,
  title,
  navigate,
  onUnreadChange,
}: {
  organizationId: number;
  role: DashboardRole;
  conversationId: number | null;
  title: string;
  navigate: Navigate;
  onUnreadChange?: () => void;
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const manager = role === "MANAGER";
  const [list, setList] = useState<ConversationList | null>(null);
  const [listError, setListError] = useState("");
  const [filter, setFilter] = useState<"" | "OPEN" | "RESOLVED">("");
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [detailError, setDetailError] = useState("");
  const [reload, setReload] = useState(0);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");

  const token = useCallback((): string | null => {
    const value = getAccessToken();
    if (!value) invalidateSession();
    return value;
  }, [getAccessToken, invalidateSession]);

  const fail = useCallback(
    (reason: unknown, fallback: string): string => {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
        return "";
      }
      return errorMessage(reason, fallback);
    },
    [invalidateSession],
  );

  useEffect(() => {
    const accessToken = token();
    if (!accessToken) return;
    const controller = new AbortController();
    setListError("");
    listConversations(organizationId, accessToken, filter || undefined, controller.signal)
      .then(setList)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setListError(fail(reason, "Harbour couldn’t load conversations."));
        }
      });
    return () => controller.abort();
  }, [organizationId, filter, reload, token, fail]);

  useEffect(() => {
    if (conversationId === null) {
      setDetail(null);
      setDetailError("");
      return;
    }
    const accessToken = token();
    if (!accessToken) return;
    const controller = new AbortController();
    setDetailError("");
    getConversation(organizationId, accessToken, conversationId, controller.signal)
      .then((value) => {
        setDetail(value);
        onUnreadChange?.();
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setDetail(null);
          setDetailError(fail(reason, "This conversation isn’t available."));
        }
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [organizationId, conversationId, token, fail]);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const accessToken = token();
    if (!accessToken) return;
    setBusy(true);
    setActionError("");
    try {
      const created = await startConversation(organizationId, accessToken, {
        subject: subject.trim(),
        body: body.trim(),
      });
      setSubject("");
      setBody("");
      setReload((value) => value + 1);
      navigate(`/app/messages/${created.id}`);
    } catch (reason) {
      setActionError(fail(reason, "Your message couldn’t be sent."));
    } finally {
      setBusy(false);
    }
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const accessToken = token();
    if (!accessToken || !detail) return;
    setBusy(true);
    setActionError("");
    try {
      setDetail(await sendConversationMessage(organizationId, accessToken, detail.id, reply.trim()));
      setReply("");
      setReload((value) => value + 1);
    } catch (reason) {
      setActionError(fail(reason, "Your reply couldn’t be sent."));
    } finally {
      setBusy(false);
    }
  }

  async function toggleResolved() {
    const accessToken = token();
    if (!accessToken || !detail) return;
    setBusy(true);
    setActionError("");
    try {
      setDetail(
        await setConversationResolved(
          organizationId,
          accessToken,
          detail.id,
          detail.status === "OPEN",
        ),
      );
      setReload((value) => value + 1);
    } catch (reason) {
      setActionError(fail(reason, "The conversation status couldn’t be changed."));
    } finally {
      setBusy(false);
    }
  }

  const canReply = detail !== null && !(manager && detail.status === "RESOLVED");

  return (
    <section className="phase-nine-page messages-page" aria-labelledby="messages-title">
      <p className="section-overline">PRIVATE CONVERSATIONS</p>
      <h1 id="messages-title">{title}</h1>
      <p className="account-lede">
        {manager
          ? "Replies reach only the resident who wrote. Text only — keep urgent safety issues on the emergency contacts."
          : "Write to the management team. Only you and managers can see these conversations."}
      </p>

      <div className="messages-layout">
        <div className="messages-side">
          {!manager && (
            <form className="phase-nine-panel messages-compose" onSubmit={create} aria-label="Start a conversation">
              <h2>Start a conversation</h2>
              <label className="phase-nine-field">
                <span>Subject</span>
                <input value={subject} maxLength={160} onChange={(event) => setSubject(event.target.value)} required />
              </label>
              <label className="phase-nine-field">
                <span>Message</span>
                <textarea value={body} rows={3} maxLength={2000} onChange={(event) => setBody(event.target.value)} required />
              </label>
              <button className="button button-primary" type="submit" disabled={busy || !subject.trim() || !body.trim()}>
                {busy && conversationId === null ? "Sending…" : "Send message"}
              </button>
            </form>
          )}
          <div className="phase-nine-panel">
            <div className="phase-nine-panel-heading">
              <div>
                <h2>{manager ? "Resident conversations" : "Your conversations"}</h2>
                {list && manager && <p>{list.unread_count} unread</p>}
              </div>
              <label className="phase-nine-field">
                <span>Status</span>
                <select value={filter} onChange={(event) => setFilter(event.target.value as "" | "OPEN" | "RESOLVED")}>
                  <option value="">All</option>
                  <option value="OPEN">Open</option>
                  <option value="RESOLVED">Resolved</option>
                </select>
              </label>
            </div>
            {listError && <p className="form-error" role="alert">{listError}</p>}
            {!list && !listError && <p role="status">Loading conversations…</p>}
            {list && list.items.length === 0 && (
              <p className="members-empty">
                {manager ? "No conversations yet." : "You haven’t started a conversation yet."}
              </p>
            )}
            <ul className="messages-list">
              {list?.items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    className={item.id === conversationId ? "messages-item messages-item-active" : "messages-item"}
                    aria-current={item.id === conversationId ? "true" : undefined}
                    onClick={() => navigate(`/app/messages/${item.id}`)}
                  >
                    <div className="messages-item-title-row">
                      <strong className="messages-item-title">
                        {item.unread && <span className="messages-unread" aria-label="Unread">●</span>}
                        {item.subject}
                      </strong>
                    </div>
                    <div className="messages-item-meta">
                      {manager && item.resident_name && (
                        <>
                          <span className="messages-item-author">{item.resident_name}</span>
                          <span className="messages-item-sep" aria-hidden="true">·</span>
                        </>
                      )}
                      <span className={`messages-item-status status-${item.status.toLowerCase()}`}>
                        {item.status === "OPEN" ? "Open" : "Resolved"}
                      </span>
                      <span className="messages-item-sep" aria-hidden="true">·</span>
                      <span className="messages-item-date">{when(item.last_message_at)}</span>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div className="phase-nine-panel messages-thread" aria-live="polite">
          {conversationId === null && <p className="members-empty">Select a conversation to read it.</p>}
          {detailError && <p className="form-error" role="alert">{detailError}</p>}
          {detail && (
            <>
              <div className="phase-nine-panel-heading">
                <div>
                  <h2>{detail.subject}</h2>
                  <p>{manager ? `${detail.resident_name} · ` : ""}{detail.status === "OPEN" ? "Open" : "Resolved"}</p>
                </div>
                {manager && (
                  <button className="button button-quiet" type="button" disabled={busy} onClick={() => void toggleResolved()}>
                    {detail.status === "OPEN" ? "Mark resolved" : "Reopen"}
                  </button>
                )}
              </div>
              <ol className="messages-bubbles">
                {detail.messages.map((message) => (
                  <li key={message.id} className={message.is_mine ? "messages-bubble messages-mine" : "messages-bubble"}>
                    <small>{message.sender_name} · {when(message.created_at)}</small>
                    <p>{message.body}</p>
                  </li>
                ))}
              </ol>
              {canReply ? (
                <form onSubmit={send} className="messages-reply">
                  <label className="phase-nine-field">
                    <span>{manager ? "Reply" : detail.status === "RESOLVED" ? "Reply (reopens this conversation)" : "Reply"}</span>
                    <textarea value={reply} rows={3} maxLength={2000} onChange={(event) => setReply(event.target.value)} required />
                  </label>
                  <button className="button button-primary" type="submit" disabled={busy || !reply.trim()}>Send reply</button>
                </form>
              ) : (
                <p className="members-empty">Reopen this conversation to reply.</p>
              )}
            </>
          )}
          {actionError && <p className="form-error" role="alert">{actionError}</p>}
        </div>
      </div>
    </section>
  );
}
