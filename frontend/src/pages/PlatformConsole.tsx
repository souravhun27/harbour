import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { AlertCircle, RefreshCw } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { DashboardSettingsPage } from "./DashboardSettingsPage";
import type { Navigate } from "../App";
import {
  ApiError,
  createPlatformOrganization,
  errorMessage,
  getPlatformOperations,
  getPlatformOrg,
  getPlatformSettings,
  getPlatformStats,
  getPlatformSupportOverview,
  listPlatformAudit,
  listPlatformOrgs,
  getPlanCatalog,
  setOrganizationSubscription,
  savePlatformSettings,
  setPlatformOrgActive,
} from "../lib/api";
import type {
  AuditEntry,
  OperationalWarning,
  OperationsReport,
  PageOf,
  PlatformOrgDetail,
  PlatformOrgSummary,
  PlatformSettingItem,
  PlatformStats,
  PlatformSupportOverview,
} from "../types/platform";

const PAGE_SIZE = 15;
const TYPES = ["HOSTEL", "RESIDENTIAL", "HOTEL", "COWORKING", "HEALTHCARE", "OTHER"];

type Section =
  | "home"
  | "organizations"
  | "operations"
  | "audit"
  | "settings"
  | "plans";

const SECTIONS: { id: Section; label: string; path: string }[] = [
  { id: "home", label: "Overview", path: "/hq" },
  { id: "organizations", label: "Organizations", path: "/hq/organizations" },
  { id: "plans", label: "Plans & billing", path: "/hq/plans" },
  { id: "operations", label: "Operations", path: "/hq/operations" },
  { id: "audit", label: "Audit log", path: "/hq/audit" },
  { id: "settings", label: "Settings", path: "/hq/settings" },
];

function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString();
}

function titleCase(value: string): string {
  return value.charAt(0) + value.slice(1).toLowerCase().replaceAll("_", " ");
}

// ------------------------------------------------------------------ plumbing
function useLoader<T>(load: (token: string, signal: AbortSignal) => Promise<T>, deps: unknown[]) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const loadRef = useRef(load);
  loadRef.current = load;

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setError(null);
    (async () => {
      try {
        const token = await getAccessToken();
        if (!token) {
          invalidateSession();
          return;
        }
        const result = await loadRef.current(token, controller.signal);
        if (active) setData(result);
      } catch (caught) {
        if (!active || controller.signal.aborted) return;
        if (caught instanceof ApiError && caught.status === 401) {
          invalidateSession();
          return;
        }
        setError(errorMessage(caught));
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick, getAccessToken, invalidateSession]);

  return { data, setData, error, loading, reload: () => setTick((value) => value + 1) };
}

function useAction() {
  const { getAccessToken, invalidateSession } = useAuth();
  return useCallback(
    async <T,>(action: (token: string) => Promise<T>): Promise<T> => {
      const token = await getAccessToken();
      if (!token) {
        invalidateSession();
        throw new ApiError("Your session has ended. Please sign in again.", 401);
      }
      try {
        return await action(token);
      } catch (caught) {
        if (caught instanceof ApiError && caught.status === 401) invalidateSession();
        throw caught;
      }
    },
    [getAccessToken, invalidateSession],
  );
}

function LoadState({
  loading,
  error,
  empty,
  emptyMessage,
  onRetry,
  hasData,
  children,
}: {
  loading: boolean;
  error: string | null;
  empty?: boolean;
  emptyMessage?: string;
  onRetry: () => void;
  hasData: boolean;
  children: ReactNode;
}) {
  if (error) {
    return (
      <div className="dashboard-error" role="alert">
        <AlertCircle size={18} aria-hidden="true" />
        <p>{error}</p>
        <button type="button" className="dashboard-retry" onClick={onRetry}>
          <RefreshCw size={14} aria-hidden="true" /> Try again
        </button>
      </div>
    );
  }
  if (loading && !hasData) {
    return <p className="platform-loading" role="status">Loading…</p>;
  }
  if (empty) return <p className="phase-nine-empty">{emptyMessage ?? "Nothing to show."}</p>;
  return <div aria-busy={loading}>{children}</div>;
}

function Pager({
  total,
  offset,
  limit,
  onChange,
}: {
  total: number;
  offset: number;
  limit: number;
  onChange: (offset: number) => void;
}) {
  if (total <= limit) return <p className="platform-count">{total} total</p>;
  const from = offset + 1;
  const to = Math.min(offset + limit, total);
  return (
    <nav className="platform-pager" aria-label="Pagination">
      <span>{from}–{to} of {total}</span>
      <button type="button" className="button button-quiet" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>
        Previous
      </button>
      <button type="button" className="button button-quiet" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>
        Next
      </button>
    </nav>
  );
}

function StatusPill({ active, activeLabel = "Active", inactiveLabel = "Suspended" }: { active: boolean; activeLabel?: string; inactiveLabel?: string }) {
  return (
    <span className={`phase-nine-status ${active ? "is-open" : "is-paused"}`}>
      {active ? activeLabel : inactiveLabel}
    </span>
  );
}

function ConfirmDialog({
  title,
  body,
  confirmLabel,
  askReason,
  busy,
  error,
  onConfirm,
  onCancel,
}: {
  title: string;
  body: string;
  confirmLabel: string;
  askReason?: boolean;
  busy: boolean;
  error: string | null;
  onConfirm: (reason: string) => void;
  onCancel: () => void;
}) {
  const [reason, setReason] = useState("");
  return (
    <div className="platform-dialog-backdrop">
      <div className="platform-dialog" role="alertdialog" aria-modal="true" aria-labelledby="platform-dialog-title">
        <h3 id="platform-dialog-title">{title}</h3>
        <p>{body}</p>
        {askReason && (
          <label className="phase-nine-field">
            <span>Reason (recorded in the audit log)</span>
            <textarea value={reason} maxLength={300} rows={2} onChange={(event) => setReason(event.target.value)} />
          </label>
        )}
        {error && <p className="form-alert" role="alert">{error}</p>}
        <div className="phase-nine-form-actions">
          <button type="button" className="button button-quiet" onClick={onCancel} disabled={busy}>Cancel</button>
          <button type="button" className="button button-primary" onClick={() => onConfirm(reason.trim())} disabled={busy}>
            {busy ? "Working…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

function Warnings({ warnings, navigate }: { warnings: OperationalWarning[]; navigate: Navigate }) {
  if (warnings.length === 0) return <p className="phase-nine-empty">No warnings from the data Harbour can inspect.</p>;
  return (
    <ul className="platform-warnings">
      {warnings.map((warning) => (
        <li key={`${warning.code}-${warning.organization_id ?? ""}-${warning.message}`} className={`platform-warning severity-${warning.severity}`}>
          <span className="platform-severity">{warning.severity}</span>
          <span>{warning.message}</span>
          {warning.organization_id !== null && (
            <button type="button" className="phase-nine-text-button" onClick={() => navigate(`/hq/organizations/${warning.organization_id}`)}>
              Open
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------------- home
function Home({ navigate }: { navigate: Navigate }) {
  const { data, error, loading, reload } = useLoader<PlatformStats>((token, signal) => getPlatformStats(token, signal), []);
  const [search, setSearch] = useState("");

  function submitSearch(event: FormEvent) {
    event.preventDefault();
    const text = search.trim();
    navigate(`/hq/organizations${text ? `?q=${encodeURIComponent(text)}` : ""}`);
  }

  return (
    <LoadState loading={loading} error={error} onRetry={reload} hasData={data !== null}>
      {data && (
        <div className="platform-stack">
          <form className="platform-search" role="search" onSubmit={submitSearch}>
            <label htmlFor="platform-quick-search" className="visually-hidden">Search organizations</label>
            <input id="platform-quick-search" type="search" placeholder="Find an organization…" value={search} onChange={(event) => setSearch(event.target.value)} />
            <button type="submit" className="button button-primary">Search</button>
          </form>
          <div className="platform-metrics">
            <Metric
              label="Organizations"
              value={data.organizations.total}
              note={`${data.organizations.active} active · ${data.organizations.suspended} suspended`}
            />
            <Metric
              label="Org Admins"
              value={data.memberships.active_by_role["ORGANIZATION_ADMIN"] ?? 0}
              note={data.orgs_without_admin ? `${data.orgs_without_admin} orgs lack admin` : "All active orgs covered"}
            />
            <Metric
              label="Users"
              value={data.users.total}
              note={`${data.users.active} active · ${data.users.suspended} suspended`}
            />
            <Metric
              label="Active memberships"
              value={data.memberships.active_total}
              note={Object.entries(data.memberships.active_by_role)
                .map(([role, count]) => `${count} ${role.toLowerCase()}`)
                .join(" · ")}
            />
            <Metric
              label="Pending invitations"
              value={data.pending_invitations}
              note={data.expired_invitations !== undefined ? `${data.expired_invitations} expired` : "Not yet expired"}
            />
          </div>
          {data.orgs_without_admin !== undefined && data.orgs_without_admin > 0 && (
            <div
              className="dashboard-error"
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                background: "var(--warning-soft)",
                borderColor: "var(--warning)",
                color: "var(--warning)",
                padding: "0.85rem 1.25rem",
                borderRadius: "6px",
              }}
              role="alert"
            >
              <div>
                <strong>Safeguard Alert:</strong> {data.orgs_without_admin} active organization(s) do not currently have an assigned Organization Administrator.
              </div>
              <button
                type="button"
                className="button button-primary"
                style={{ fontSize: "0.85rem", padding: "0.35rem 0.75rem", whiteSpace: "nowrap" }}
                onClick={() => navigate("/hq/organizations")}
              >
                Assign Admins →
              </button>
            </div>
          )}
          <div className="platform-columns">
            <section className="phase-nine-panel">
              <div className="phase-nine-panel-heading"><h2>Warnings</h2></div>
              <Warnings warnings={data.warnings} navigate={navigate} />
            </section>
            <section className="phase-nine-panel">
              <div className="phase-nine-panel-heading"><h2>Recent organizations</h2></div>
              {data.recent_organizations.length === 0 ? (
                <p className="phase-nine-empty">No organizations yet.</p>
              ) : (
                <ul className="platform-list">
                  {data.recent_organizations.map((org) => (
                    <li key={org.id}>
                      <button type="button" className="phase-nine-text-button" onClick={() => navigate(`/hq/organizations/${org.id}`)}>{org.name}</button>
                      <span>{titleCase(org.organization_type)} · {formatDate(org.created_at)}</span>
                      <StatusPill active={org.is_active} />
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading">
              <h2>Recent admin activity</h2>
              <button type="button" className="phase-nine-text-button" onClick={() => navigate("/hq/audit")}>Full audit log</button>
            </div>
            {data.recent_activity.length === 0 ? (
              <p className="phase-nine-empty">No administrative actions recorded yet.</p>
            ) : (
              <ul className="platform-list">
                {data.recent_activity.map((entry) => (
                  <li key={entry.id}>
                    <span>{entry.summary}</span>
                    <span>{entry.actor_name ?? "Unknown"} · {formatDate(entry.created_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading">
              <h2>Privacy wall</h2>
            </div>
            <p className="platform-hint">
              Harbour HQ sees workspace metadata and counts only. People, rooms and requests stay
              private unless a workspace owner opens a time-limited support session.
            </p>
            <p>
              <strong>{data.active_support_grants ?? 0}</strong> owner-approved support session
              {(data.active_support_grants ?? 0) === 1 ? "" : "s"} open right now.
            </p>
          </section>
        </div>
      )}
    </LoadState>
  );
}

function Metric({ label, value, note }: { label: string; value: number; note: string }) {
  return (
    <div className="platform-metric">
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{note}</small>
    </div>
  );
}

// ------------------------------------------------------------- organizations
function Organizations({ navigate }: { navigate: Navigate }) {
  const run = useAction();
  const initial = new URLSearchParams(window.location.search).get("q") ?? "";
  const [query, setQuery] = useState(initial);
  const [applied, setApplied] = useState(initial);
  const [type, setType] = useState("");
  const [status, setStatus] = useState("");
  const [sort, setSort] = useState("name");
  const [direction, setDirection] = useState("asc");
  const [offset, setOffset] = useState(0);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [createForm, setCreateForm] = useState({
    name: "",
    slug: "",
    organization_type: "RESIDENTIAL",
    description: "",
    address: "",
    contact_email: "",
    contact_phone: "",
    timezone: "UTC",
    preset: "residential",
    admin_invite_name: "",
    admin_invite_email: "",
  });
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [createdInviteInfo, setCreatedInviteInfo] = useState<{ url: string; email: string; orgId: number } | null>(null);
  const [copiedCreateInvite, setCopiedCreateInvite] = useState(false);

  const { data, error, loading, reload } = useLoader<PageOf<PlatformOrgSummary>>(
    (token, signal) =>
      listPlatformOrgs(token, { q: applied, organization_type: type, is_active: status, sort, direction, limit: PAGE_SIZE, offset }, signal),
    [applied, type, status, sort, direction, offset],
  );

  function submit(event: FormEvent) {
    event.preventDefault();
    setOffset(0);
    setApplied(query.trim());
  }

  async function handleCreateOrg(e: FormEvent) {
    e.preventDefault();
    if (!createForm.name.trim()) return;
    setCreateBusy(true);
    setCreateError(null);
    try {
      const created = await run((token) =>
        createPlatformOrganization(token, {
          name: createForm.name.trim(),
          slug: createForm.slug.trim() || undefined,
          organization_type: createForm.organization_type,
          description: createForm.description.trim() || undefined,
          address: createForm.address.trim() || undefined,
          contact_email: createForm.contact_email.trim() || undefined,
          contact_phone: createForm.contact_phone.trim() || undefined,
          timezone: createForm.timezone.trim() || undefined,
          preset: createForm.preset,
          admin_invite_name: createForm.admin_invite_name.trim() || undefined,
          admin_invite_email: createForm.admin_invite_email.trim() || undefined,
        }),
      );
      setShowCreateModal(false);
      if (created.invitation) {
        const inviteUrl = created.invitation.invite_url
          ? `${window.location.origin}${created.invitation.invite_url}`
          : `${window.location.origin}/invite/${created.invitation.token}`;
        setCreatedInviteInfo({
          url: inviteUrl,
          email: created.invitation.email,
          orgId: created.id,
        });
      } else {
        navigate(`/hq/organizations/${created.id}`);
      }
    } catch (err) {
      setCreateError(errorMessage(err, "Failed to create organization."));
    } finally {
      setCreateBusy(false);
    }
  }

  return (
    <div className="platform-stack">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
        <form className="platform-filters" onSubmit={submit} style={{ margin: 0, flex: 1 }}>
          <label className="phase-nine-field"><span>Search</span>
            <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Name or slug" />
          </label>
          <label className="phase-nine-field"><span>Type</span>
            <select value={type} onChange={(event) => { setOffset(0); setType(event.target.value); }}>
              <option value="">All types</option>
              {TYPES.map((item) => <option key={item} value={item}>{titleCase(item)}</option>)}
            </select>
          </label>
          <label className="phase-nine-field"><span>Status</span>
            <select value={status} onChange={(event) => { setOffset(0); setStatus(event.target.value); }}>
              <option value="">Any status</option>
              <option value="true">Active</option>
              <option value="false">Suspended</option>
            </select>
          </label>
          <label className="phase-nine-field"><span>Sort by</span>
            <select value={`${sort}:${direction}`} onChange={(event) => { const [s, d] = event.target.value.split(":"); setSort(s ?? "name"); setDirection(d ?? "asc"); setOffset(0); }}>
              <option value="name:asc">Name A–Z</option>
              <option value="name:desc">Name Z–A</option>
              <option value="created_at:desc">Newest first</option>
              <option value="created_at:asc">Oldest first</option>
            </select>
          </label>
          <button type="submit" className="button button-primary">Apply</button>
        </form>
        <button
          type="button"
          className="button button-primary"
          onClick={() => {
            setCreateError(null);
            setShowCreateModal(true);
          }}
          style={{ whiteSpace: "nowrap" }}
        >
          + Create Organization
        </button>
      </div>

      {showCreateModal && (
        <div className="platform-dialog-backdrop">
          <div className="platform-dialog" role="dialog" aria-modal="true" style={{ maxWidth: "600px", width: "95%" }}>
            <h3>Create New Organization</h3>
            <p>Platform Admins can initialize organizations without auto-assigning themselves as members.</p>
            {createError && <p className="form-alert" role="alert">{createError}</p>}
            <form onSubmit={handleCreateOrg} style={{ display: "flex", flexDirection: "column", gap: "0.85rem", marginTop: "1rem" }}>
              <label className="phase-nine-field">
                <span>Organization Name *</span>
                <input
                  type="text"
                  required
                  value={createForm.name}
                  onChange={(e) => setCreateForm({ ...createForm, name: e.target.value })}
                  placeholder="e.g. Elm Crest Residences"
                />
              </label>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <label className="phase-nine-field">
                  <span>Type</span>
                  <select
                    value={createForm.organization_type}
                    onChange={(e) => setCreateForm({ ...createForm, organization_type: e.target.value })}
                  >
                    {TYPES.map((t) => <option key={t} value={t}>{titleCase(t)}</option>)}
                  </select>
                </label>
                <label className="phase-nine-field">
                  <span>Slug (optional)</span>
                  <input
                    type="text"
                    value={createForm.slug}
                    onChange={(e) => setCreateForm({ ...createForm, slug: e.target.value })}
                    placeholder="auto-generated if blank"
                  />
                </label>
              </div>
              <label className="phase-nine-field">
                <span>Description</span>
                <textarea
                  rows={2}
                  value={createForm.description}
                  onChange={(e) => setCreateForm({ ...createForm, description: e.target.value })}
                  placeholder="Short summary of this facility…"
                />
              </label>
              <label className="phase-nine-field">
                <span>Physical Address</span>
                <input
                  type="text"
                  value={createForm.address}
                  onChange={(e) => setCreateForm({ ...createForm, address: e.target.value })}
                  placeholder="Street address, city, postcode"
                />
              </label>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <label className="phase-nine-field">
                  <span>Contact Email</span>
                  <input
                    type="email"
                    value={createForm.contact_email}
                    onChange={(e) => setCreateForm({ ...createForm, contact_email: e.target.value })}
                    placeholder="admin@property.com"
                  />
                </label>
                <label className="phase-nine-field">
                  <span>Contact Phone</span>
                  <input
                    type="text"
                    value={createForm.contact_phone}
                    onChange={(e) => setCreateForm({ ...createForm, contact_phone: e.target.value })}
                    placeholder="+1 555-0199"
                  />
                </label>
              </div>

              <div style={{ marginTop: "0.5rem", padding: "0.85rem", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "6px" }}>
                <strong style={{ fontSize: "0.9rem", color: "var(--text)", display: "block", marginBottom: "0.25rem" }}>
                  Initial Organization Administrator (Recommended)
                </strong>
                <small style={{ color: "var(--text-2)", display: "block", marginBottom: "0.6rem" }}>
                  Invite an administrator immediately. A shareable invitation link will be generated upon creation.
                </small>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                  <label className="phase-nine-field">
                    <span>Admin Full Name</span>
                    <input
                      type="text"
                      value={createForm.admin_invite_name}
                      onChange={(e) => setCreateForm({ ...createForm, admin_invite_name: e.target.value })}
                      placeholder="e.g. Jane Doe"
                    />
                  </label>
                  <label className="phase-nine-field">
                    <span>Admin Email</span>
                    <input
                      type="email"
                      value={createForm.admin_invite_email}
                      onChange={(e) => setCreateForm({ ...createForm, admin_invite_email: e.target.value })}
                      placeholder="e.g. jane@property.com"
                    />
                  </label>
                </div>
              </div>

              <div className="phase-nine-form-actions" style={{ marginTop: "1rem" }}>
                <button type="button" className="button button-quiet" onClick={() => setShowCreateModal(false)} disabled={createBusy}>
                  Cancel
                </button>
                <button type="submit" className="button button-primary" disabled={createBusy}>
                  {createBusy ? "Creating…" : "Create Organization"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {createdInviteInfo && (
        <div className="platform-dialog-backdrop">
          <div className="platform-dialog" role="dialog" aria-modal="true" style={{ maxWidth: "580px", width: "95%" }}>
            <h3 style={{ color: "var(--text)" }}>Organization Created & Admin Invited!</h3>
            <p>
              The organization has been created and an administrator invitation token was generated for <strong>{createdInviteInfo.email}</strong>.
            </p>
            <p style={{ fontSize: "0.85rem", color: "var(--text-2)" }}>
              Copy this secure invitation link and share it directly with the organization administrator to complete their setup:
            </p>
            <div style={{ display: "flex", gap: "0.5rem", margin: "1rem 0" }}>
              <input
                type="text"
                readOnly
                value={createdInviteInfo.url}
                onClick={(e) => (e.target as HTMLInputElement).select()}
                style={{ flex: 1, fontFamily: "monospace", fontSize: "0.85rem", padding: "0.5rem" }}
              />
              <button
                type="button"
                className="button button-primary"
                onClick={async () => {
                  await navigator.clipboard.writeText(createdInviteInfo.url);
                  setCopiedCreateInvite(true);
                  setTimeout(() => setCopiedCreateInvite(false), 2500);
                }}
              >
                {copiedCreateInvite ? "Copied!" : "Copy Link"}
              </button>
            </div>
            <div className="phase-nine-form-actions">
              <button
                type="button"
                className="button button-primary"
                onClick={() => {
                  const orgId = createdInviteInfo.orgId;
                  setCreatedInviteInfo(null);
                  navigate(`/hq/organizations/${orgId}`);
                }}
              >
                Go to Organization Details →
              </button>
            </div>
          </div>
        </div>
      )}
      <LoadState loading={loading} error={error} onRetry={reload} hasData={data !== null} empty={data !== null && data.items.length === 0} emptyMessage="No organizations match these filters.">
        {data && (
          <>
            <ul className="platform-table" aria-label="Organizations">
              {data.items.map((org) => (
                <li key={org.id} className="platform-row">
                  <div>
                    <button type="button" className="phase-nine-text-button platform-name" onClick={() => navigate(`/hq/organizations/${org.id}`)}>{org.name}</button>
                    <small>{titleCase(org.organization_type)} · created {formatDate(org.created_at)}</small>
                  </div>
                  <div>
                    <small>Owner</small>
                    <span>{org.has_owner ? "Assigned" : "Invitation pending"}</span>
                  </div>
                  <div><small>Members</small><span>{org.member_count}</span></div>
                  <StatusPill active={org.is_active} />
                </li>
              ))}
            </ul>
            <Pager total={data.total} offset={offset} limit={PAGE_SIZE} onChange={setOffset} />
          </>
        )}
      </LoadState>
    </div>
  );
}

function OrganizationDetail({ organizationId, navigate }: { organizationId: number; navigate: Navigate }) {
  const run = useAction();
  const { data, setData, error, loading, reload } = useLoader<PlatformOrgDetail>(
    (token, signal) => getPlatformOrg(token, organizationId, signal),
    [organizationId],
  );
  const [pending, setPending] = useState<{ active: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [support, setSupport] = useState<PlatformSupportOverview | null>(null);
  const [supportError, setSupportError] = useState<string | null>(null);

  async function confirm(reason: string) {
    if (!pending) return;
    setBusy(true);
    setActionError(null);
    try {
      const updated = await run((token) => setPlatformOrgActive(token, organizationId, pending.active, reason));
      setData(updated);
      setNotice(pending.active ? "Organization reactivated." : "Organization suspended.");
      setPending(null);
    } catch (caught) {
      setActionError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function openSupportView() {
    setSupportError(null);
    try {
      setSupport(await run((token) => getPlatformSupportOverview(token, organizationId)));
    } catch (caught) {
      setSupportError(errorMessage(caught, "Support access is not open for this workspace."));
    }
  }

  const roleOrder = ["OWNER", "ORGANIZATION_ADMIN", "MANAGER", "STAFF", "RESIDENT"];
  const roleNames: Record<string, string> = {
    OWNER: "Owner",
    ORGANIZATION_ADMIN: "Co-admins",
    MANAGER: "Managers",
    STAFF: "Staff",
    RESIDENT: "Residents",
  };

  return (
    <LoadState loading={loading} error={error} onRetry={reload} hasData={data !== null}>
      {data && (
        <div className="platform-stack">
          <button type="button" className="phase-nine-text-button" onClick={() => navigate("/hq/organizations")}>← All organizations</button>
          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading">
              <h2>{data.name}</h2>
              <StatusPill active={data.is_active} />
            </div>
            <dl className="platform-facts">
              <div><dt>Type</dt><dd>{titleCase(data.organization_type)}</dd></div>
              <div><dt>Slug</dt><dd>{data.slug}</dd></div>
              <div><dt>Created</dt><dd>{formatDate(data.created_at)}</dd></div>
              <div><dt>Owner</dt><dd>{data.has_owner ? "Assigned" : "Invitation pending"}</dd></div>
              <div><dt>Plan</dt><dd>{titleCase(data.plan ?? "TRIAL")} · {titleCase(data.subscription_status ?? "TRIAL")}</dd></div>
              <div><dt>Timezone</dt><dd>{typeof data.settings.timezone === "string" ? data.settings.timezone : "Not set"}</dd></div>
              <div><dt>Preset</dt><dd>{titleCase(data.experience.preset)}</dd></div>
              <div><dt>Pending invitations</dt><dd>{data.pending_invitations}</dd></div>
              {data.deletion_requested_at && (
                <div><dt>Deletion</dt><dd>Requested {formatDate(data.deletion_requested_at)}</dd></div>
              )}
            </dl>
            {notice && <p className="platform-notice" role="status">{notice}</p>}
            <div className="phase-nine-form-actions">
              <button
                type="button"
                className="button button-primary"
                onClick={() => navigate(`/hq/organizations/${organizationId}/dashboards`)}
              >
                Edit dashboards
              </button>
              {data.is_active ? (
                <button type="button" className="button button-quiet platform-danger" onClick={() => { setActionError(null); setPending({ active: false }); }}>Suspend organization</button>
              ) : (
                <button type="button" className="button button-primary" onClick={() => { setActionError(null); setPending({ active: true }); }}>Reactivate organization</button>
              )}
            </div>
          </section>

          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading">
              <h2>Members by role</h2>
              <span className="platform-count">{data.member_count} total</span>
            </div>
            <p className="platform-hint">Counts only. Names and contact details are private to the workspace.</p>
            <dl className="platform-facts">
              {roleOrder.map((role) => (
                <div key={role}><dt>{roleNames[role]}</dt><dd>{data.members_by_role?.[role] ?? 0}</dd></div>
              ))}
            </dl>
          </section>

          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading">
              <h2>Support access</h2>
              <span className={`phase-nine-status ${data.support_access?.active ? "is-open" : "is-paused"}`}>
                {data.support_access?.active ? "Open" : "Closed"}
              </span>
            </div>
            {data.support_access?.active ? (
              <>
                <p className="platform-hint">
                  The owner opened read-only support access until {formatDate(data.support_access.expires_at)}.
                  Every view is logged where the owner can see it.
                </p>
                <div className="phase-nine-form-actions">
                  <button type="button" className="button button-primary" onClick={() => void openSupportView()}>Open read-only support view</button>
                </div>
              </>
            ) : (
              <p className="platform-hint">Only the workspace owner can open support access, from their Owner area.</p>
            )}
            {supportError && <p className="form-alert" role="alert">{supportError}</p>}
            {support && (
              <div className="platform-stack">
                <p className="platform-hint">Reason given by the owner: {support.support_grant.reason}</p>
                <dl className="platform-facts">
                  <div><dt>Buildings</dt><dd>{support.building_count}</dd></div>
                  {Object.entries(support.maintenance_requests_by_status).map(([state, count]) => (
                    <div key={state}><dt>{titleCase(state)} requests</dt><dd>{count}</dd></div>
                  ))}
                </dl>
                <ul className="platform-list" aria-label="Workspace members (support view)">
                  {support.members.map((member) => (
                    <li key={member.membership_id}>
                      <span>{member.full_name}</span>
                      <span>{roleNames[member.role] ?? titleCase(member.role)} · {titleCase(member.status)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>

          {pending && (
            <ConfirmDialog
              title={pending.active ? "Reactivate organization?" : "Suspend organization?"}
              body={pending.active ? "Members will be able to sign in to this workspace again." : "Members lose access until you reactivate it. No data is deleted."}
              confirmLabel={pending.active ? "Reactivate" : "Suspend"}
              askReason
              busy={busy}
              error={actionError}
              onConfirm={(reason) => void confirm(reason)}
              onCancel={() => setPending(null)}
            />
          )}
        </div>
      )}
    </LoadState>
  );
}

function AuditLog() {
  const [query, setQuery] = useState("");
  const [applied, setApplied] = useState("");
  const [actorUserId, setActorUserId] = useState("");
  const [organizationId, setOrganizationId] = useState("");
  const [userId, setUserId] = useState("");
  const [outcome, setOutcome] = useState("");
  const [action, setAction] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [offset, setOffset] = useState(0);
  const { data, error, loading, reload } = useLoader<PageOf<AuditEntry>>(
    (token, signal) =>
      listPlatformAudit(
        token,
        {
          q: applied,
          actor_user_id: actorUserId || undefined,
          outcome,
          action,
          organization_id: organizationId || undefined,
          user_id: userId || undefined,
          start: start ? new Date(`${start}T00:00:00`).toISOString() : "",
          end: end ? new Date(`${end}T23:59:59`).toISOString() : "",
          limit: PAGE_SIZE,
          offset,
        },
        signal,
      ),
    [applied, actorUserId, organizationId, userId, outcome, action, start, end, offset],
  );

  return (
    <div className="platform-stack">
      <form className="platform-filters" onSubmit={(event) => { event.preventDefault(); setOffset(0); setApplied(query.trim()); }}>
        <label className="phase-nine-field"><span>Search</span>
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Summary or target" />
        </label>
        <label className="phase-nine-field"><span>Action</span>
          <select value={action} onChange={(event) => { setOffset(0); setAction(event.target.value); }}>
            <option value="">All actions</option>
            {["ORGANIZATION_SUSPENDED", "ORGANIZATION_REACTIVATED", "USER_SUSPENDED", "USER_REACTIVATED", "MEMBERSHIP_UPDATED", "PLATFORM_SETTING_CHANGED"].map((item) => (
              <option key={item} value={item}>{titleCase(item)}</option>
            ))}
          </select>
        </label>
        <label className="phase-nine-field"><span>Actor user ID</span>
          <input type="number" min={1} value={actorUserId} onChange={(event) => { setOffset(0); setActorUserId(event.target.value); }} />
        </label>
        <label className="phase-nine-field"><span>Target organization ID</span>
          <input type="number" min={1} value={organizationId} onChange={(event) => { setOffset(0); setOrganizationId(event.target.value); }} />
        </label>
        <label className="phase-nine-field"><span>Target user ID</span>
          <input type="number" min={1} value={userId} onChange={(event) => { setOffset(0); setUserId(event.target.value); }} />
        </label>
        <label className="phase-nine-field"><span>Outcome</span>
          <select value={outcome} onChange={(event) => { setOffset(0); setOutcome(event.target.value); }}>
            <option value="">Any outcome</option>
            <option value="SUCCESS">Success</option>
            <option value="FAILURE">Rejected</option>
          </select>
        </label>
        <label className="phase-nine-field"><span>From</span>
          <input type="date" value={start} onChange={(event) => { setOffset(0); setStart(event.target.value); }} />
        </label>
        <label className="phase-nine-field"><span>To</span>
          <input type="date" value={end} onChange={(event) => { setOffset(0); setEnd(event.target.value); }} />
        </label>
        <button type="submit" className="button button-primary">Apply</button>
      </form>
      <LoadState loading={loading} error={error} onRetry={reload} hasData={data !== null} empty={data !== null && data.items.length === 0} emptyMessage="No audit entries match these filters.">
        {data && (
          <>
            <ul className="platform-table" aria-label="Audit log">
              {data.items.map((entry) => (
                <li key={entry.id} className="platform-row platform-audit-row">
                  <div>
                    <strong>{entry.summary}</strong>
                    <small>{titleCase(entry.action)} · {entry.entity_type.toLowerCase().replaceAll("_", " ")} #{entry.entity_id}</small>
                  </div>
                  <div><small>Actor</small><span>{entry.actor_name ?? "Unknown"}</span></div>
                  <div><small>When</small><span>{formatDate(entry.created_at)}</span></div>
                  <span className={`phase-nine-status ${entry.outcome === "SUCCESS" ? "is-open" : "is-paused"}`}>{entry.outcome === "SUCCESS" ? "Success" : "Rejected"}</span>
                </li>
              ))}
            </ul>
            <Pager total={data.total} offset={offset} limit={PAGE_SIZE} onChange={setOffset} />
            <p className="platform-note">Entries are append-only through the application. This is not a tamper-proof ledger: anyone with direct database access could alter it.</p>
          </>
        )}
      </LoadState>
    </div>
  );
}

// ----------------------------------------------------------------- settings
function PlatformSettings() {
  const run = useAction();
  const { data, setData, error, loading, reload } = useLoader<{ items: PlatformSettingItem[] }>((token, signal) => getPlatformSettings(token, signal), []);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  async function toggle(item: PlatformSettingItem) {
    setBusyKey(item.key);
    setActionError(null);
    try {
      setData(await run((token) => savePlatformSettings(token, { [item.key]: !item.value })));
    } catch (caught) {
      setActionError(errorMessage(caught));
    } finally {
      setBusyKey(null);
    }
  }

  return (
    <LoadState loading={loading} error={error} onRetry={reload} hasData={data !== null}>
      {data && (
        <section className="phase-nine-panel">
          <div className="phase-nine-panel-heading"><h2>Platform-wide settings</h2></div>
          <p className="platform-note">Only settings Harbour actually enforces are listed. They apply to every organization and never change a role or grant access. Organization dashboards are configured per organization and are not affected.</p>
          {actionError && <p className="form-alert" role="alert">{actionError}</p>}
          <ul className="platform-table" aria-label="Settings">
            {data.items.map((item) => (
              <li key={item.key} className="platform-row">
                <div><strong>{item.label}</strong><small>{item.description}</small></div>
                <StatusPill active={item.value} activeLabel="On" inactiveLabel="Off" />
                <button type="button" className="button button-quiet" disabled={busyKey === item.key} onClick={() => void toggle(item)} aria-label={`${item.value ? "Turn off" : "Turn on"} ${item.label}`}>
                  {busyKey === item.key ? "Saving…" : item.value ? "Turn off" : "Turn on"}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </LoadState>
  );
}

// --------------------------------------------------------------- operations
function Operations({ navigate }: { navigate: Navigate }) {
  const { data, error, loading, reload } = useLoader<OperationsReport>((token, signal) => getPlatformOperations(token, signal), []);
  return (
    <LoadState loading={loading} error={error} onRetry={reload} hasData={data !== null}>
      {data && (
        <div className="platform-stack">
          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading"><h2>Service checks</h2><small>Checked {formatDate(data.checked_at)}</small></div>
            <ul className="platform-list platform-ops-list">
              <li><strong>Database</strong><span>{data.database.status === "ok" ? "Reachable" : "Problem"} · {data.database.detail}</span></li>
              {data.configuration.map((item) => (
                <li key={item.name}><strong>{item.name}</strong><span>{item.status === "ok" ? "OK" : "Problem"} · {item.detail}</span></li>
              ))}
            </ul>
          </section>
          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading"><h2>Warnings</h2></div>
            <Warnings warnings={data.warnings} navigate={navigate} />
          </section>
          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading"><h2>Not captured</h2></div>
            <ul className="platform-list platform-ops-list">
              <li><strong>Application errors</strong><span>{data.application_errors.detail}</span></li>
              <li><strong>Email delivery</strong><span>{data.email_delivery.detail}</span></li>
            </ul>
          </section>
        </div>
      )}
    </LoadState>
  );
}

// ------------------------------------------------------------------ plans
const STATUS_LABELS: Record<string, string> = {
  TRIAL: "Trial",
  ACTIVE: "Paid",
  PAST_DUE: "Overdue",
  SUSPENDED: "Suspended",
  CANCELLED: "Cancelled",
};

function Plans({ navigate }: { navigate: Navigate }) {
  const [offset, setOffset] = useState(0);
  const [statusFilter, setStatusFilter] = useState("");
  const orgs = useLoader(
    (token, signal) => listPlatformOrgs(token, { limit: PAGE_SIZE, offset }, signal),
    [offset],
  );
  const catalog = useLoader((token, signal) => getPlanCatalog(token, signal), []);
  const run = useAction();
  const [busy, setBusy] = useState<number | null>(null);
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState("");

  async function change(org: PlatformOrgSummary, body: { plan?: string; subscription_status?: string; extend_trial_days?: number }, done: string) {
    setBusy(org.id);
    setNotice("");
    setFailure("");
    try {
      const updated = await run((token) => setOrganizationSubscription(token, org.id, body));
      orgs.setData((current) => current ? { ...current, items: current.items.map((item) => item.id === org.id ? { ...item, ...updated } : item) } : current);
      setNotice(`${org.name}: ${done}.`);
    } catch (caught) {
      setFailure(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }

  function trialText(org: PlatformOrgSummary): string {
    if (!org.trial_ends_at) return "No end date";
    const end = new Date(org.trial_ends_at);
    const days = Math.ceil((end.getTime() - Date.now()) / 86_400_000);
    return days >= 0 ? `Ends ${end.toLocaleDateString()} (${days} days)` : `Ended ${end.toLocaleDateString()}`;
  }

  const items = (orgs.data?.items ?? []).filter((org) => !statusFilter || org.subscription_status === statusFilter);

  return (
    <section className="phase-nine-panel" aria-labelledby="plans-title">
      <div className="phase-nine-panel-heading">
        <div>
          <h2 id="plans-title">Plans & billing</h2>
          <p>Set each workspace’s plan and payment status by hand. Online payment comes later; nothing here charges anyone.</p>
        </div>
        <label className="phase-nine-field">
          <span>Show</span>
          <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
            <option value="">All statuses</option>
            {Object.entries(STATUS_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
      </div>
      {catalog.data && (
        <ul className="plans-catalog" aria-label="Plans">
          {catalog.data.plans.map((plan) => (
            <li key={plan.key}>
              <strong>{plan.label}</strong>
              <span>{plan.price_inr_month === null ? "Custom price" : plan.price_inr_month === 0 ? `Free for ${catalog.data!.trial_days} days` : `₹${plan.price_inr_month.toLocaleString("en-IN")}/month`}</span>
              <small>{plan.seats ? `${plan.seats} people · ${plan.buildings} buildings` : "No fixed limits"}</small>
            </li>
          ))}
        </ul>
      )}
      {notice && <p className="platform-notice" role="status">{notice}</p>}
      {failure && <p className="form-alert" role="alert">{failure}</p>}
      <LoadState loading={orgs.loading} error={orgs.error} onRetry={orgs.reload} hasData={Boolean(orgs.data)}>
        {items.length === 0 ? (
          <p className="phase-nine-empty">No workspaces to show.</p>
        ) : (
          <ul className="platform-table" aria-label="Workspace plans">
            {items.map((org) => (
              <li key={org.id} className="platform-row plans-row">
                <div>
                  <button type="button" className="phase-nine-text-button platform-name" onClick={() => navigate(`/hq/organizations/${org.id}`)}>{org.name}</button>
                  <small>{org.member_count} people · {org.is_active ? "open" : "suspended"}</small>
                </div>
                <label className="phase-nine-field">
                  <span>Plan</span>
                  <select
                    aria-label={`Plan for ${org.name}`}
                    value={org.plan ?? "TRIAL"}
                    disabled={busy === org.id}
                    onChange={(event) => void change(org, { plan: event.target.value }, `plan set to ${event.target.selectedOptions[0]?.text ?? event.target.value}`)}
                  >
                    {(catalog.data?.plans ?? [{ key: org.plan ?? "TRIAL", label: org.plan_label ?? org.plan ?? "Trial" }]).map((plan) => (
                      <option key={plan.key} value={plan.key}>{plan.label}</option>
                    ))}
                  </select>
                </label>
                <label className="phase-nine-field">
                  <span>Status</span>
                  <select
                    aria-label={`Payment status for ${org.name}`}
                    value={org.subscription_status ?? "TRIAL"}
                    disabled={busy === org.id || org.subscription_status === "SUSPENDED"}
                    onChange={(event) => void change(org, { subscription_status: event.target.value }, `status set to ${STATUS_LABELS[event.target.value]}`)}
                  >
                    {Object.entries(STATUS_LABELS)
                      .filter(([key]) => key !== "SUSPENDED" || org.subscription_status === "SUSPENDED")
                      .map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                  </select>
                </label>
                <div>
                  <small>Trial</small>
                  <span>{trialText(org)}</span>
                </div>
                <div className="members-actions">
                  <button type="button" className="button button-quiet" disabled={busy === org.id} onClick={() => void change(org, { extend_trial_days: 7 }, "trial extended by 7 days")}>
                    +7 days trial
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
        {orgs.data && <Pager total={orgs.data.total} offset={offset} limit={PAGE_SIZE} onChange={setOffset} />}
      </LoadState>
    </section>
  );
}

// ----------------------------------------------------------- org-admins-view
export function PlatformConsole({ pathname, navigate }: { pathname: string; navigate: Navigate }) {
  const orgMatch = /^\/hq\/organizations\/(\d+)$/.exec(pathname);
  const dashboardsMatch = /^\/hq\/organizations\/(\d+)\/dashboards$/.exec(pathname);
  let section: Section = "home";
  if (pathname.startsWith("/hq/organizations")) section = "organizations";
  else if (pathname === "/hq/audit") section = "audit";
  else if (pathname === "/hq/settings") section = "settings";
  else if (pathname === "/hq/operations") section = "operations";
  else if (pathname === "/hq/plans") section = "plans";

  return (
    <div className="phase-nine-page platform-console">
      <nav className="platform-tabs" aria-label="Platform administration sections">
        {SECTIONS.map((item) => (
          <button
            key={item.id}
            type="button"
            className={item.id === section ? "platform-tab is-active" : "platform-tab"}
            aria-current={item.id === section ? "page" : undefined}
            onClick={() => navigate(item.path)}
          >
            {item.label}
          </button>
        ))}
      </nav>
      {section === "home" && <Home navigate={navigate} />}
      {section === "organizations" && (
        dashboardsMatch ? (
          <>
            <button
              type="button"
              className="phase-nine-text-button"
              onClick={() => navigate(`/hq/organizations/${dashboardsMatch[1]}`)}
            >
              ← Back to workspace
            </button>
            <DashboardSettingsPage
              key={dashboardsMatch[1]}
              organizationId={Number(dashboardsMatch[1])}
              role="MANAGER"
              onChanged={() => undefined}
              hq
            />
          </>
        ) : orgMatch ? (
          <OrganizationDetail key={orgMatch[1]} organizationId={Number(orgMatch[1])} navigate={navigate} />
        ) : (
          <Organizations navigate={navigate} />
        )
      )}
      {section === "audit" && <AuditLog />}
      {section === "settings" && <PlatformSettings />}
      {section === "operations" && <Operations navigate={navigate} />}
      {section === "plans" && <Plans navigate={navigate} />}
    </div>
  );
}
