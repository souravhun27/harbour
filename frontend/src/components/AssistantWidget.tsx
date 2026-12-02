import { useEffect, useRef, useState, type FormEvent } from "react";
import { MessageCircleQuestion, Send, Sparkles, X } from "lucide-react";
import type { Navigate } from "../App";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  askAssistant,
  errorMessage,
  getAssistantInfo,
  type AssistantInfo,
  type AssistantReply,
  type AssistantTurn,
} from "../lib/api";

type Message = AssistantTurn & { suggestions?: AssistantReply["suggestions"] };

/**
 * Harbour Assistant: a floating help button in the workspace. It answers
 * "how do I…" questions and knows the person's own requests and jobs.
 * On phones the panel fills the screen.
 */
export function AssistantWidget({
  organizationId,
  organizationName,
  navigate,
}: {
  organizationId: number;
  organizationName: string;
  navigate: Navigate;
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [open, setOpen] = useState(false);
  const [info, setInfo] = useState<AssistantInfo | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // A new workspace starts a new conversation.
  useEffect(() => {
    setMessages([]);
    setInfo(null);
    setError("");
  }, [organizationId]);

  useEffect(() => {
    if (!open || info) return;
    const token = getAccessToken();
    if (!token) return;
    const controller = new AbortController();
    getAssistantInfo(organizationId, token, controller.signal)
      .then(setInfo)
      .catch(() => undefined);
    return () => controller.abort();
  }, [open, info, organizationId, getAccessToken]);

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  useEffect(() => {
    const list = listRef.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, [messages, busy]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  async function send(question: string) {
    const text = question.trim();
    if (!text || busy) return;
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    const history: AssistantTurn[] = messages.map(({ role, content }) => ({ role, content }));
    setMessages((current) => [...current, { role: "user", content: text }]);
    setDraft("");
    setBusy(true);
    setError("");
    try {
      const reply = await askAssistant(organizationId, text, history, token);
      setMessages((current) => [
        ...current,
        { role: "assistant", content: reply.answer, suggestions: reply.suggestions },
      ]);
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
        return;
      }
      setError(errorMessage(reason, "The assistant couldn’t answer right now. Try again in a moment."));
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send(draft);
  }

  return (
    <>
      {!open && (
        <button
          type="button"
          className="assistant-launcher"
          onClick={() => setOpen(true)}
          aria-label="Open Harbour Assistant"
          title="Ask Harbour Assistant"
        >
          <MessageCircleQuestion size={20} aria-hidden="true" />
          <span>Ask</span>
        </button>
      )}
      {open && (
        <section className="assistant-panel" role="dialog" aria-modal="false" aria-labelledby="assistant-title">
          <header className="assistant-header">
            <div>
              <h2 id="assistant-title">
                <Sparkles size={16} aria-hidden="true" /> Harbour Assistant
              </h2>
              <p>
                {organizationName}
                {info ? (info.ai_enabled ? ` · AI by ${info.provider ?? "AI"}` : " · help guide") : ""}
              </p>
            </div>
            <button type="button" className="assistant-close" onClick={() => setOpen(false)} aria-label="Close assistant">
              <X size={18} aria-hidden="true" />
            </button>
          </header>

          <div className="assistant-messages" ref={listRef} aria-live="polite">
            {messages.length === 0 && (
              <div className="assistant-welcome">
                <p>
                  Hi! Ask how to do something in Harbour, or about your requests and jobs. Hindi and Hinglish work too.
                </p>
                <div className="assistant-starters">
                  {(info?.starters ?? []).map((starter) => (
                    <button key={starter} type="button" onClick={() => void send(starter)}>
                      {starter}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((message, index) => (
              <div key={index} className={`assistant-bubble assistant-${message.role}`}>
                <p>{message.content}</p>
                {message.suggestions && message.suggestions.length > 0 && (
                  <div className="assistant-links">
                    {message.suggestions.map((suggestion) => (
                      <button
                        key={suggestion.link + suggestion.title}
                        type="button"
                        onClick={() => {
                          navigate(suggestion.link);
                          if (window.matchMedia("(max-width: 640px)").matches) setOpen(false);
                        }}
                      >
                        Open {suggestion.title} →
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {busy && (
              <div className="assistant-bubble assistant-assistant assistant-typing" aria-label="Assistant is typing">
                <span />
                <span />
                <span />
              </div>
            )}
            {error && <p className="form-alert" role="alert">{error}</p>}
          </div>

          <form className="assistant-form" onSubmit={onSubmit}>
            <label htmlFor="assistant-input" className="visually-hidden">Your question</label>
            <textarea
              id="assistant-input"
              ref={inputRef}
              rows={1}
              maxLength={1000}
              placeholder="Ask a question…"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send(draft);
                }
              }}
            />
            <button type="submit" disabled={busy || !draft.trim()} aria-label="Send question">
              <Send size={17} aria-hidden="true" />
            </button>
          </form>
        </section>
      )}
    </>
  );
}
