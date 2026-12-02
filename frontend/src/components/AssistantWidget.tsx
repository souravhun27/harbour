import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ArrowRight, Check, ChevronDown, MessageCircleQuestion, Send, Sparkles, X } from "lucide-react";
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

type Message = AssistantTurn & {
  steps?: string[];
  title?: string | null;
  link?: string | null;
  note?: string | null;
  suggestions?: AssistantReply["suggestions"];
};

/** The guide being followed: survives closing the panel and changing page. */
type ActiveGuide = { title: string; steps: string[]; done: boolean[]; link: string | null };

const PHONE = "(max-width: 640px)";

function normalise(text: string): string {
  return text.replace(/\s+/g, " ").replace(/[→*]/g, "").trim().toLowerCase();
}

function isVisible(element: Element): boolean {
  for (let node: Element | null = element; node; node = node.parentElement) {
    const style = window.getComputedStyle(node);
    if (style.display === "none" || style.visibility === "hidden" || node.hasAttribute("hidden")) return false;
  }
  return true;
}

function onPhone(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia(PHONE).matches;
}

function spotlight(element: Element) {
  element.scrollIntoView?.({ behavior: "smooth", block: "center" });
  element.classList.remove("assistant-spotlight");
  // Restart the glow animation if it was already showing.
  void (element as HTMLElement).offsetWidth;
  element.classList.add("assistant-spotlight");
  window.setTimeout(() => element.classList.remove("assistant-spotlight"), 2600);
}

/**
 * Show someone where a menu item, button or field is:
 * a menu item is opened, anything else on the page is scrolled to and glows.
 * Returns false when it isn't on this page.
 */
export function pointTo(label: string): boolean {
  const wanted = normalise(label);
  if (!wanted) return false;
  const navButtons = [...document.querySelectorAll('nav[aria-label="Workspace navigation"] button')];
  const navItem = navButtons.find((button) => normalise(button.textContent ?? "").replace(/^\d+\s*/, "") === wanted
    || normalise(button.getAttribute("aria-label") ?? "") === wanted);
  if (navItem) {
    (navItem as HTMLButtonElement).click();
    window.setTimeout(() => spotlight(navItem), 60);
    return true;
  }
  const main = document.querySelector("#workspace-main") ?? document.body;
  const candidates = [...main.querySelectorAll("button, a, summary, label, h1, h2, h3, legend, [role=tab]")]
    .filter(isVisible);
  const exact = candidates.find((el) => normalise(el.textContent ?? "") === wanted);
  const partial = exact ?? candidates.find((el) => {
    const text = normalise(el.textContent ?? "");
    return text.length < wanted.length + 24 && text.includes(wanted);
  });
  if (!partial) return false;
  const target = partial.tagName === "LABEL" ? (partial.closest(".form-field, div") ?? partial) : partial;
  spotlight(target);
  return true;
}

/** Text with **UI labels** turned into chips that point at the real thing. */
function RichText({ text, onPoint }: { text: string; onPoint: (label: string) => void }) {
  const parts = text.split(/\*\*(.+?)\*\*/g);
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <button
            key={index}
            type="button"
            className="assistant-chip"
            onClick={() => onPoint(part)}
            title={`Show me “${part.trim()}”`}
          >
            {part.trim()}
          </button>
        ) : (
          <Fragment key={index}>{part}</Fragment>
        ),
      )}
    </>
  );
}

/**
 * Harbour Assistant: a step-by-step guide built into the workspace. It knows
 * the page you're on, answers with numbered steps you can tick off, opens
 * the right page and points at the exact menu item or button to use.
 */
export function AssistantWidget({
  organizationId,
  organizationName,
  navigate,
  page,
}: {
  organizationId: number;
  organizationName: string;
  navigate: Navigate;
  /** Current path and query, e.g. "/app/members". */
  page?: string;
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [open, setOpen] = useState(false);
  const [info, setInfo] = useState<AssistantInfo | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [guide, setGuide] = useState<ActiveGuide | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [hint, setHint] = useState("");
  // While guiding, the steps get the room; the chat is one tap away.
  const [showChat, setShowChat] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // A new workspace starts a new conversation.
  useEffect(() => {
    setMessages([]);
    setGuide(null);
    setInfo(null);
    setError("");
  }, [organizationId]);

  // Starter questions and the "you're on…" tip follow the current page.
  useEffect(() => {
    if (!open) return;
    const token = getAccessToken();
    if (!token) return;
    const controller = new AbortController();
    getAssistantInfo(organizationId, token, controller.signal, page)
      .then(setInfo)
      .catch(() => undefined);
    return () => controller.abort();
  }, [open, organizationId, page, getAccessToken]);

  useEffect(() => {
    if (open && !guide) inputRef.current?.focus();
  }, [open, guide]);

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

  const point = useCallback((label: string) => {
    const found = pointTo(label);
    setHint(found ? "" : `“${label.trim()}” isn't on this page. Use “Take me there” first.`);
    if (found && onPhone()) setOpen(false);
  }, []);

  async function send(question: string) {
    const text = question.trim();
    if (!text || busy) return;
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    const history: AssistantTurn[] = messages.map(({ role, content, steps }) => ({
      role,
      content: steps?.length ? `${content}\n${steps.map((s, i) => `${i + 1}. ${s}`).join("\n")}` : content,
    }));
    setMessages((current) => [...current, { role: "user", content: text }]);
    setDraft("");
    setBusy(true);
    setError("");
    setHint("");
    try {
      const reply = await askAssistant(organizationId, text, history, token, page);
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          content: reply.answer,
          steps: reply.steps ?? [],
          title: reply.title ?? null,
          link: reply.link ?? null,
          note: reply.note ?? null,
          suggestions: reply.suggestions,
        },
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

  function startGuide(message: Message) {
    if (!message.steps?.length) return;
    // Taking them to the page already does an opening "Open **…**" step.
    const opensPage = Boolean(message.link) && /^open \*\*/i.test(message.steps[0] ?? "");
    setShowChat(false);
    setGuide({
      title: message.title ?? "Your steps",
      steps: message.steps,
      done: message.steps.map((_, index) => index === 0 && opensPage),
      link: message.link ?? null,
    });
    if (message.link) navigate(message.link);
    if (onPhone()) setOpen(false);
  }

  function toggleStep(index: number) {
    setGuide((current) =>
      current ? { ...current, done: current.done.map((value, i) => (i === index ? !value : value)) } : current,
    );
  }

  const progress = useMemo(() => {
    if (!guide) return null;
    const finished = guide.done.filter(Boolean).length;
    const next = guide.done.findIndex((value) => !value);
    return { finished, total: guide.steps.length, next: next === -1 ? guide.steps.length : next + 1 };
  }, [guide]);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send(draft);
  }

  const launcherLabel: ReactNode = progress
    ? progress.finished === progress.total
      ? <><Check size={16} aria-hidden="true" /> <span>Done</span></>
      : <><Sparkles size={16} aria-hidden="true" /> <span>Step {progress.next} of {progress.total}</span></>
    : <><MessageCircleQuestion size={20} aria-hidden="true" /> <span>Ask</span></>;

  return (
    <>
      {!open && (
        <button
          type="button"
          className={`assistant-launcher${progress ? " is-guiding" : ""}`}
          onClick={() => setOpen(true)}
          aria-label={progress ? `Open your steps: ${guide?.title}` : "Open Harbour Assistant"}
          title={progress ? guide?.title : "Ask Harbour Assistant"}
        >
          {launcherLabel}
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
                {info ? (info.ai_enabled ? ` · AI by ${info.provider ?? "AI"}` : " · step-by-step guide") : ""}
              </p>
            </div>
            <button type="button" className="assistant-close" onClick={() => setOpen(false)} aria-label="Close assistant">
              {guide ? <ChevronDown size={18} aria-hidden="true" /> : <X size={18} aria-hidden="true" />}
            </button>
          </header>

          {guide && progress && (
            <section className="assistant-guide" aria-label={`Steps: ${guide.title}`}>
              <div className="assistant-guide-head">
                <strong>{guide.title}</strong>
                <span>{progress.finished} of {progress.total} done</span>
              </div>
              <div className="assistant-progress" aria-hidden="true">
                <span style={{ width: `${(progress.finished / progress.total) * 100}%` }} />
              </div>
              <ol className="assistant-steps">
                {guide.steps.map((step, index) => (
                  <li key={index} className={guide.done[index] ? "is-done" : index + 1 === progress.next ? "is-next" : ""}>
                    <button
                      type="button"
                      className="assistant-tick"
                      onClick={() => toggleStep(index)}
                      aria-pressed={guide.done[index]}
                      aria-label={`Mark step ${index + 1} ${guide.done[index] ? "not done" : "done"}`}
                    >
                      {guide.done[index] ? <Check size={13} aria-hidden="true" /> : index + 1}
                    </button>
                    <p><RichText text={step} onPoint={point} /></p>
                  </li>
                ))}
              </ol>
              <div className="assistant-guide-actions">
                {guide.link && (
                  <button type="button" className="assistant-primary" onClick={() => navigate(guide.link!)}>
                    Take me there <ArrowRight size={14} aria-hidden="true" />
                  </button>
                )}
                <button type="button" className="assistant-secondary" onClick={() => setShowChat((value) => !value)}>
                  {showChat ? "Hide chat" : "Show chat"}
                </button>
                <button type="button" className="assistant-secondary" onClick={() => setGuide(null)}>
                  {progress.finished === progress.total ? "Finish" : "Stop guide"}
                </button>
              </div>
            </section>
          )}

          <div
            className={`assistant-messages${guide && !showChat ? " is-collapsed" : ""}`}
            ref={listRef}
            aria-live="polite"
          >
            {messages.length === 0 && (
              <div className="assistant-welcome">
                {info?.page ? (
                  <p>
                    You’re on <strong>{info.page.title}</strong>. {info.page.tip}
                  </p>
                ) : (
                  <p>Hi! Ask how to do anything in Harbour and I’ll walk you through it, step by step.</p>
                )}
                <p className="assistant-muted">Tap a highlighted name in my answers and I’ll show you where it is.</p>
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
                {message.content && (
                  <p>{message.role === "assistant" ? <RichText text={message.content} onPoint={point} /> : message.content}</p>
                )}
                {message.steps && message.steps.length > 0 && (
                  <>
                    <ol className="assistant-inline-steps">
                      {message.steps.map((step, i) => (
                        <li key={i}><RichText text={step} onPoint={point} /></li>
                      ))}
                    </ol>
                    {message.note && <p className="assistant-note">{message.note}</p>}
                    <div className="assistant-links">
                      <button type="button" className="assistant-primary" onClick={() => startGuide(message)}>
                        {message.link ? "Guide me there" : "Guide me"} <ArrowRight size={14} aria-hidden="true" />
                      </button>
                    </div>
                  </>
                )}
                {message.suggestions && message.suggestions.length > 0 && (
                  <div className="assistant-links">
                    {message.suggestions.map((suggestion) => (
                      <button
                        key={suggestion.link + suggestion.title}
                        type="button"
                        onClick={() => void send(`How do I ${suggestion.title.charAt(0).toLowerCase()}${suggestion.title.slice(1)}?`)}
                      >
                        {suggestion.title}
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
            {hint && <p className="assistant-hint" role="status">{hint}</p>}
            {error && <p className="form-alert" role="alert">{error}</p>}
          </div>

          <form className="assistant-form" onSubmit={onSubmit}>
            <label htmlFor="assistant-input" className="visually-hidden">Your question</label>
            <textarea
              id="assistant-input"
              ref={inputRef}
              rows={1}
              maxLength={1000}
              placeholder="Ask how to do something…"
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
