import { useEffect, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { ArrowLeft, Eye, Pin, Plus, RefreshCw, Send } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import {
  archiveAnnouncement,
  createAnnouncement,
  errorMessage,
  getAnnouncement,
  listAnnouncements,
  publishAnnouncement,
  setAnnouncementPinned,
  updateAnnouncement,
} from "../lib/api";
import type {
  Announcement,
  AnnouncementAudience,
  AnnouncementCategory,
  AnnouncementStatus,
  MembershipRole,
} from "../types/api";
import type { Navigate } from "../App";

type PageMode = "feed" | "manage" | "detail";

interface AnnouncementWorkspaceProps {
  organizationId: number;
  role: MembershipRole;
  mode: PageMode;
  announcementId?: number;
  navigate: Navigate;
}

interface AnnouncementForm {
  title: string;
  body: string;
  category: AnnouncementCategory;
  audience: AnnouncementAudience;
  is_pinned: boolean;
}

const blankForm: AnnouncementForm = {
  title: "",
  body: "",
  category: "GENERAL",
  audience: "ALL",
  is_pinned: false,
};

const categories: AnnouncementCategory[] = [
  "GENERAL",
  "MAINTENANCE",
  "SAFETY",
  "EVENT",
  "FACILITY",
  "POLICY",
];
const audiences: { value: AnnouncementAudience; label: string }[] = [
  { value: "ALL", label: "All active members" },
  { value: "RESIDENTS", label: "Residents" },
  { value: "STAFF", label: "Staff" },
  { value: "MANAGERS", label: "Managers" },
];

function categoryLabel(value: string): string {
  return value.toLowerCase().replaceAll("_", " ");
}

function formatDate(value: string | null): string {
  if (!value) return "Not published";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
}

function PageMessage({
  heading,
  message,
  action,
  role = "status",
}: {
  heading: string;
  message: string;
  action?: ReactNode;
  role?: "status" | "alert";
}) {
  return (
    <div className="announcement-state" role={role}>
      <h2>{heading}</h2>
      <p>{message}</p>
      {action}
    </div>
  );
}

export function AnnouncementWorkspace({
  organizationId,
  role,
  mode,
  announcementId,
  navigate,
}: AnnouncementWorkspaceProps) {
  const { getAccessToken, invalidateSession } = useAuth();
  const isManagerView = mode === "manage";
  const isManager = role === "MANAGER";
  const [items, setItems] = useState<Announcement[]>([]);
  const [detail, setDetail] = useState<Announcement | null>(null);
  const [form, setForm] = useState<AnnouncementForm>(blankForm);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [preview, setPreview] = useState(false);
  const [statusFilter, setStatusFilter] = useState<"ALL" | AnnouncementStatus>("ALL");
  const [categoryFilter, setCategoryFilter] = useState<"" | AnnouncementCategory>("");
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState(0);
  const [reload, setReload] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }
    if (mode === "detail" && announcementId !== undefined) {
      getAnnouncement(organizationId, announcementId, token, controller.signal)
        .then((announcement) => {
          if (!controller.signal.aborted) setDetail(announcement);
        })
        .catch((reason: unknown) => {
          if (controller.signal.aborted) return;
          if (reason instanceof Error && "status" in reason && reason.status === 401) {
            invalidateSession();
            return;
          }
          setError(errorMessage(reason, "This announcement could not be loaded."));
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false);
        });
      return () => controller.abort();
    }

    if (isManagerView && !isManager) {
      setLoading(false);
      setError("Announcement management is available to organization managers.");
      return () => controller.abort();
    }
    listAnnouncements(organizationId, token, {
      manager: isManagerView,
      ...(isManagerView && statusFilter !== "ALL" ? { status: statusFilter } : {}),
      ...(!isManagerView && categoryFilter ? { category: categoryFilter } : {}),
      limit: 20,
      offset,
      signal: controller.signal,
    })
      .then((result) => {
        if (controller.signal.aborted) return;
        setItems(result.items);
        setTotal(result.total);
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        if (reason instanceof Error && "status" in reason && reason.status === 401) {
          invalidateSession();
          return;
        }
        setError(errorMessage(reason, "Announcements could not be loaded."));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [
    announcementId,
    categoryFilter,
    getAccessToken,
    invalidateSession,
    isManager,
    isManagerView,
    mode,
    offset,
    organizationId,
    reload,
    statusFilter,
  ]);

  function editDraft(announcement: Announcement) {
    setEditingId(announcement.id);
    setForm({
      title: announcement.title,
      body: announcement.body,
      category: announcement.category,
      audience: announcement.audience,
      is_pinned: announcement.is_pinned,
    });
    setPreview(false);
    setNotice("");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function resetEditor() {
    setEditingId(null);
    setForm(blankForm);
    setPreview(false);
    setNotice("");
  }

  async function saveDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const saved = editingId === null
        ? await createAnnouncement(organizationId, token, form)
        : await updateAnnouncement(organizationId, editingId, token, form);
      setNotice(editingId === null ? "Draft saved." : "Draft updated.");
      setEditingId(saved.id);
      setPreview(false);
      setReload((value) => value + 1);
    } catch (reason: unknown) {
      setError(errorMessage(reason, "The draft could not be saved."));
    } finally {
      setSaving(false);
    }
  }

  async function publish(announcement: Announcement) {
    if (!window.confirm(`Publish “${announcement.title}” to ${audiences.find((item) => item.value === announcement.audience)?.label.toLowerCase()}?`)) {
      return;
    }
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setSaving(true);
    setError("");
    try {
      await publishAnnouncement(organizationId, announcement.id, token);
      setNotice("Announcement published.");
      setReload((value) => value + 1);
    } catch (reason: unknown) {
      setError(errorMessage(reason, "The announcement could not be published."));
    } finally {
      setSaving(false);
    }
  }

  async function archive(announcement: Announcement) {
    if (!window.confirm(`Archive “${announcement.title}”? It will leave the active feed.`)) {
      return;
    }
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setSaving(true);
    setError("");
    try {
      await archiveAnnouncement(organizationId, announcement.id, token);
      setNotice("Announcement archived.");
      setReload((value) => value + 1);
    } catch (reason: unknown) {
      setError(errorMessage(reason, "The announcement could not be archived."));
    } finally {
      setSaving(false);
    }
  }

  async function setPinned(announcement: Announcement) {
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setSaving(true);
    setError("");
    try {
      await setAnnouncementPinned(
        organizationId,
        announcement.id,
        !announcement.is_pinned,
        token,
      );
      setNotice(announcement.is_pinned ? "Announcement unpinned." : "Announcement pinned.");
      setReload((value) => value + 1);
    } catch (reason: unknown) {
      setError(errorMessage(reason, "The pin setting could not be updated."));
    } finally {
      setSaving(false);
    }
  }

  if (mode === "detail") {
    return (
      <section className="announcement-page" aria-labelledby="announcement-page-title">
        <button
          className="button button-secondary announcement-back"
          type="button"
          onClick={() => navigate("/app/announcements")}
        >
          <ArrowLeft size={16} aria-hidden="true" /> Back to announcements
        </button>
        {loading ? (
          <PageMessage heading="Loading announcement" message="Checking access and retrieving the full announcement." />
        ) : error ? (
          <PageMessage
            heading="Announcement unavailable"
            message={error}
            role="alert"
            action={<button className="button button-secondary" onClick={() => setReload((value) => value + 1)} type="button"><RefreshCw size={15} aria-hidden="true" /> Try again</button>}
          />
        ) : detail ? (
          <article className="announcement-detail">
            <div className="announcement-detail-meta">
              <span className={`announcement-category category-${detail.category.toLowerCase()}`}>{categoryLabel(detail.category)}</span>
              {detail.is_pinned && <span className="announcement-pinned"><Pin size={13} aria-hidden="true" /> Pinned</span>}
              <time dateTime={detail.published_at ?? detail.created_at}>{formatDate(detail.published_at)}</time>
            </div>
            <h1 id="announcement-page-title">{detail.title}</h1>
            <p className="announcement-author">Posted by {detail.created_by_name}</p>
            <div className="announcement-body">{detail.body}</div>
          </article>
        ) : null}
      </section>
    );
  }

  if (isManagerView && !isManager) {
    return (
      <PageMessage
        heading="Manager access required"
        message="Only an active manager of this organization can manage announcements."
        role="alert"
      />
    );
  }

  return (
    <section className="announcement-page" aria-labelledby="announcement-page-title">
      <div className="announcement-page-heading">
        <div>
          <h1 id="announcement-page-title">{isManagerView ? "Manage announcements" : "Announcements"}</h1>
          <p>{isManagerView ? "Prepare clear updates for the people in this organization." : "Updates from your organization, all in one place."}</p>
        </div>
        {!isManagerView && (
          <label className="announcement-filter">
            <span>Category</span>
            <select
              value={categoryFilter}
              onChange={(event) => {
                setCategoryFilter(event.target.value as "" | AnnouncementCategory);
                setOffset(0);
              }}
            >
              <option value="">All categories</option>
              {categories.map((category) => <option key={category} value={category}>{categoryLabel(category)}</option>)}
            </select>
          </label>
        )}
        {isManagerView && (
          <label className="announcement-filter">
            <span>Status</span>
            <select
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value as "ALL" | AnnouncementStatus);
                setOffset(0);
              }}
            >
              <option value="ALL">All statuses</option>
              <option value="DRAFT">Draft</option>
              <option value="PUBLISHED">Published</option>
              <option value="ARCHIVED">Archived</option>
            </select>
          </label>
        )}
      </div>

      {isManagerView && (
        <section className="announcement-editor" aria-labelledby="announcement-editor-title">
          <div className="announcement-editor-heading">
            <h2 id="announcement-editor-title">{editingId === null ? "Create a draft" : "Edit draft"}</h2>
            {editingId !== null && <button className="text-action" type="button" onClick={resetEditor}>New draft</button>}
          </div>
          <form onSubmit={saveDraft}>
            <label>
              <span>Title</span>
              <input
                required
                aria-label="Title"
                maxLength={180}
                value={form.title}
                onChange={(event) => setForm({ ...form, title: event.target.value })}
                placeholder="What should people know?"
              />
              <small>{form.title.length}/180</small>
            </label>
            <label>
              <span>Message</span>
              <textarea
                required
                aria-label="Message"
                maxLength={12000}
                rows={5}
                value={form.body}
                onChange={(event) => setForm({ ...form, body: event.target.value })}
                placeholder="Write the information people need to act on."
              />
              <small>{form.body.length}/12,000</small>
            </label>
            <div className="announcement-form-row">
              <label>
                <span>Category</span>
                <select aria-label="Category" value={form.category} onChange={(event) => setForm({ ...form, category: event.target.value as AnnouncementCategory })}>
                  {categories.map((category) => <option key={category} value={category}>{categoryLabel(category)}</option>)}
                </select>
              </label>
              <label>
                <span>Audience</span>
                <select aria-label="Audience" value={form.audience} onChange={(event) => setForm({ ...form, audience: event.target.value as AnnouncementAudience })}>
                  {audiences.map((audience) => <option key={audience.value} value={audience.value}>{audience.label}</option>)}
                </select>
              </label>
            </div>
            <label className="announcement-pin-option">
              <input
                type="checkbox"
                checked={form.is_pinned}
                onChange={(event) => setForm({ ...form, is_pinned: event.target.checked })}
              />
              Pin this announcement in the feed
            </label>
            {preview && (
              <article className="announcement-preview">
                <div className="announcement-detail-meta">
                  <span className="announcement-category">{categoryLabel(form.category)}</span>
                  {form.is_pinned && <span className="announcement-pinned"><Pin size={13} aria-hidden="true" /> Pinned</span>}
                  <span>Preview</span>
                </div>
                <h3>{form.title || "Announcement title"}</h3>
                <p>{form.body || "Your message preview will appear here."}</p>
              </article>
            )}
            {notice && <p className="announcement-feedback" role="status">{notice}</p>}
            {error && <p className="announcement-feedback announcement-feedback-error" role="alert">{error}</p>}
            <div className="announcement-editor-actions">
              <button className="button button-secondary" type="button" onClick={() => setPreview((value) => !value)}>
                <Eye size={15} aria-hidden="true" /> {preview ? "Hide preview" : "Preview"}
              </button>
              <button className="button button-primary" type="submit" disabled={saving || !form.title.trim() || !form.body.trim()}>
                <Plus size={15} aria-hidden="true" /> {saving ? "Saving…" : "Save draft"}
              </button>
            </div>
          </form>
        </section>
      )}

      <div className="announcement-list-heading">
        <h2>{isManagerView ? "Your announcements" : "Recent updates"}</h2>
        <button
          className="announcement-refresh"
          type="button"
          aria-label="Refresh announcements"
          onClick={() => setReload((value) => value + 1)}
        >
          <RefreshCw size={15} aria-hidden="true" /> Refresh
        </button>
      </div>
      {loading ? (
        <PageMessage heading="Loading announcements" message="Retrieving updates for this organization." />
      ) : error && !isManagerView ? (
        <PageMessage
          heading="Announcements could not be loaded"
          message={error}
          role="alert"
          action={<button className="button button-secondary" onClick={() => setReload((value) => value + 1)} type="button"><RefreshCw size={15} aria-hidden="true" /> Try again</button>}
        />
      ) : items.length === 0 ? (
        <PageMessage
          heading={isManagerView ? "No announcements yet" : "You’re all caught up"}
          message={isManagerView ? "Save a draft to start sharing an update with your organization." : "There are no active announcements for this audience right now."}
        />
      ) : (
        <div className="announcement-list">
          {items.map((announcement) => (
            <article className="announcement-row" key={announcement.id}>
              <div className="announcement-row-main">
                <div className="announcement-detail-meta">
                  <span className={`announcement-category category-${announcement.category.toLowerCase()}`}>{categoryLabel(announcement.category)}</span>
                  {announcement.is_pinned && <span className="announcement-pinned"><Pin size={13} aria-hidden="true" /> Pinned</span>}
                  {isManagerView && <span className={`announcement-status status-${announcement.status.toLowerCase()}`}>{categoryLabel(announcement.status)}</span>}
                  <time dateTime={announcement.published_at ?? announcement.created_at}>{formatDate(announcement.published_at ?? announcement.created_at)}</time>
                </div>
                <h3>
                  {isManagerView
                    ? announcement.title
                    : <button type="button" onClick={() => navigate(`/app/announcements/${announcement.id}`)}>{announcement.title}</button>}
                </h3>
                <p>{announcement.body}</p>
                {isManagerView && <small>Audience: {audiences.find((item) => item.value === announcement.audience)?.label ?? announcement.audience}</small>}
              </div>
              {isManagerView && (
                <div className="announcement-row-actions">
                  {announcement.status === "DRAFT" && (
                    <>
                      <button className="text-action" type="button" onClick={() => editDraft(announcement)} disabled={saving}>Edit</button>
                      <button className="button button-primary" type="button" onClick={() => void publish(announcement)} disabled={saving}><Send size={14} aria-hidden="true" /> Publish</button>
                    </>
                  )}
                  {announcement.status === "PUBLISHED" && (
                    <>
                      <button className="button button-secondary" type="button" onClick={() => void setPinned(announcement)} disabled={saving}>
                        <Pin size={14} aria-hidden="true" /> {announcement.is_pinned ? "Unpin" : "Pin"}
                      </button>
                      <button className="button button-secondary" type="button" onClick={() => void archive(announcement)} disabled={saving}>Archive</button>
                    </>
                  )}
                </div>
              )}
            </article>
          ))}
        </div>
      )}
      {total > 20 && (
        <nav className="announcement-pagination" aria-label="Announcement pages">
          <button className="button button-secondary" type="button" disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - 20))}>Previous</button>
          <span>{offset + 1}–{Math.min(offset + items.length, total)} of {total}</span>
          <button className="button button-secondary" type="button" disabled={offset + 20 >= total || loading} onClick={() => setOffset(offset + 20)}>Next</button>
        </nav>
      )}
    </section>
  );
}
