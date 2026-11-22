import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { AlertCircle, RefreshCw } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  cancelWorkspaceDeletion,
  clearBackupOwner,
  errorMessage,
  exportWorkspace,
  getOwnerOverview,
  getSupportAccessLog,
  grantSupportAccess,
  requestWorkspaceDeletion,
  revokeSupportAccess,
  setBackupOwner,
  transferOwnership,
  updateBillingContact,
} from "../lib/api";
import type { OwnerOverview, SupportAccessLog } from "../types/owner";

function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function titleCase(value: string | null | undefined): string {
  if (!value) return "—";
  return value
    .toLowerCase()
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

/** Runs an API call with a fresh token; signs out on 401. */
function useRun() {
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

function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="dashboard-error" role="alert">
      <AlertCircle size={18} aria-hidden="true" />
      <p>{message}</p>
      {onRetry && (
        <button type="button" className="dashboard-retry" onClick={onRetry}>
          <RefreshCw size={14} aria-hidden="true" /> Try again
        </button>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ Owner area */
export function OwnerArea({ organizationId, onOwnershipTransferred }: { organizationId: number; onOwnershipTransferred?: () => void }) {
  const run = useRun();
  const [data, setData] = useState<OwnerOverview | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [billingEmail, setBillingEmail] = useState("");
  const [backupChoice, setBackupChoice] = useState("");
  const [transferTarget, setTransferTarget] = useState("");
  const [transferPassword, setTransferPassword] = useState("");
  const [deleteName, setDeleteName] = useState("");
  const [deletePassword, setDeletePassword] = useState("");
  const [supportHours, setSupportHours] = useState(24);
  const [supportReason, setSupportReason] = useState("");

  const load = useCallback(async () => {
    setLoadError(null);
    try {
      const overview = await run((token) => getOwnerOverview(token, organizationId));
      setData(overview);
      setBillingEmail(overview.billing.billing_contact_email ?? "");
      setBackupChoice(overview.backup_owner ? String(overview.backup_owner.membership_id) : "");
    } catch (caught) {
      setLoadError(errorMessage(caught, "Could not load the owner area."));
    }
  }, [organizationId, run]);

  useEffect(() => {
    void load();
  }, [load]);

  async function act(label: string, action: () => Promise<unknown>, after?: () => void) {
    setBusy(true);
    setNotice(null);
    setActionError(null);
    try {
      await action();
      setNotice(label);
      after?.();
      await load();
    } catch (caught) {
      setActionError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  if (loadError) return <ErrorBox message={loadError} onRetry={() => void load()} />;
  if (!data) return <p className="platform-loading" role="status">Loading owner area…</p>;

  const hasBackup = data.backup_owner !== null;
  const pendingDeletion = data.deletion.requested_at !== null;
  const activeGrant = data.support_access.active_grant;

  async function downloadExport() {
    setBusy(true);
    setActionError(null);
    try {
      const payload = await run((token) => exportWorkspace(token, organizationId));
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `harbour-workspace-${organizationId}.json`;
      link.click();
      URL.revokeObjectURL(url);
      setNotice("Workspace export downloaded.");
    } catch (caught) {
      setActionError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="platform-stack owner-area" style={{ gap: "1.5rem" }}>
      <section className="phase-nine-panel">
        <div className="phase-nine-panel-heading">
          <div>
            <h2>Owner area</h2>
            <p>Only you, as the owner of {data.organization_name}, can see and use this page.</p>
          </div>
        </div>
        {data.warnings.map((warning) => (
          <p key={warning} className="form-alert" role="alert">{warning}</p>
        ))}
        {notice && <p className="platform-notice" role="status">{notice}</p>}
        {actionError && <p className="form-alert" role="alert">{actionError}</p>}
      </section>

      {/* Backup owner */}
      <section className="phase-nine-panel" aria-labelledby="owner-backup-title">
        <div className="phase-nine-panel-heading">
          <h2 id="owner-backup-title">Backup owner</h2>
          <span className={`phase-nine-status ${hasBackup ? "is-open" : "is-paused"}`}>{hasBackup ? "Set" : "Not set"}</span>
        </div>
        <p className="platform-hint">
          A co-admin who can take over if you lose access. Needed before you can transfer ownership or delete the workspace.
        </p>
        {data.co_admins.length === 0 ? (
          <p className="phase-nine-empty">Promote someone to co-admin first (Owner &amp; co-admins section).</p>
        ) : (
          <form
            className="owner-inline-form"
            onSubmit={(event: FormEvent) => {
              event.preventDefault();
              if (!backupChoice) return;
              void act("Backup owner saved.", () => run((token) => setBackupOwner(token, organizationId, Number(backupChoice))));
            }}
          >
            <label className="phase-nine-field">
              <span>Co-admin</span>
              <select value={backupChoice} onChange={(event) => setBackupChoice(event.target.value)}>
                <option value="">Choose a co-admin…</option>
                {data.co_admins.map((person) => (
                  <option key={person.membership_id} value={person.membership_id}>
                    {person.full_name} ({person.email})
                  </option>
                ))}
              </select>
            </label>
            <div className="phase-nine-form-actions">
              {hasBackup && (
                <button
                  type="button"
                  className="button button-quiet"
                  disabled={busy}
                  onClick={() => void act("Backup owner removed.", () => run((token) => clearBackupOwner(token, organizationId)))}
                >
                  Remove backup
                </button>
              )}
              <button type="submit" className="button button-primary" disabled={busy || !backupChoice}>Save backup owner</button>
            </div>
          </form>
        )}
      </section>

      {/* Billing */}
      <section className="phase-nine-panel" aria-labelledby="owner-billing-title">
        <div className="phase-nine-panel-heading">
          <h2 id="owner-billing-title">Plan &amp; billing</h2>
        </div>
        <dl className="platform-facts">
          <div><dt>Plan</dt><dd>{titleCase(data.billing.plan)}</dd></div>
          <div><dt>Status</dt><dd>{titleCase(data.billing.subscription_status)}</dd></div>
          <div><dt>Trial ends</dt><dd>{formatDate(data.billing.trial_ends_at)}</dd></div>
        </dl>
        <p className="platform-hint">Online payments are not connected yet. You can set who receives billing emails.</p>
        <form
          className="owner-inline-form"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            void act("Billing contact saved.", () =>
              run((token) => updateBillingContact(token, organizationId, billingEmail.trim() || null)),
            );
          }}
        >
          <label className="phase-nine-field">
            <span>Billing contact email</span>
            <input type="email" value={billingEmail} maxLength={320} onChange={(event) => setBillingEmail(event.target.value)} />
          </label>
          <div className="phase-nine-form-actions">
            <button type="submit" className="button button-primary" disabled={busy}>Save</button>
          </div>
        </form>
      </section>

      {/* Support access */}
      <section className="phase-nine-panel" aria-labelledby="owner-support-title">
        <div className="phase-nine-panel-heading">
          <h2 id="owner-support-title">Harbour support access</h2>
          <span className={`phase-nine-status ${activeGrant ? "is-open" : "is-paused"}`}>{activeGrant ? "Open" : "Closed"}</span>
        </div>
        <p className="platform-hint">
          Harbour staff cannot see your people or data. If you need help, open read-only access for a limited time. Every view
          they make is listed under Support access.
        </p>
        {activeGrant ? (
          <div className="phase-nine-form-actions">
            <span>Open until {formatDate(activeGrant.expires_at)} — “{activeGrant.reason}”</span>
            <button
              type="button"
              className="button button-quiet platform-danger"
              disabled={busy}
              onClick={() => void act("Support access closed.", () => run((token) => revokeSupportAccess(token, organizationId, activeGrant.id)))}
            >
              Close now
            </button>
          </div>
        ) : (
          <form
            className="owner-inline-form"
            onSubmit={(event: FormEvent) => {
              event.preventDefault();
              void act(
                "Support access opened.",
                () => run((token) => grantSupportAccess(token, organizationId, supportHours, supportReason.trim())),
                () => setSupportReason(""),
              );
            }}
          >
            <label className="phase-nine-field">
              <span>How long</span>
              <select value={supportHours} onChange={(event) => setSupportHours(Number(event.target.value))}>
                <option value={4}>4 hours</option>
                <option value={24}>24 hours</option>
                <option value={48}>48 hours</option>
                <option value={72}>72 hours (maximum)</option>
              </select>
            </label>
            <label className="phase-nine-field">
              <span>Reason</span>
              <input value={supportReason} minLength={3} maxLength={300} required onChange={(event) => setSupportReason(event.target.value)} />
            </label>
            <div className="phase-nine-form-actions">
              <button type="submit" className="button button-primary" disabled={busy || supportReason.trim().length < 3}>Open support access</button>
            </div>
          </form>
        )}
      </section>

      {/* Transfer */}
      <section className="phase-nine-panel" aria-labelledby="owner-transfer-title">
        <div className="phase-nine-panel-heading">
          <h2 id="owner-transfer-title">Transfer ownership</h2>
        </div>
        <p className="platform-hint">Hand the workspace to a co-admin. You become a co-admin.</p>
        <form
          className="owner-inline-form"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            void act(
              "Ownership transferred. You are now a co-admin.",
              () => run((token) => transferOwnership(token, organizationId, Number(transferTarget), transferPassword)),
              () => {
                setTransferPassword("");
                onOwnershipTransferred?.();
              },
            );
          }}
        >
          <label className="phase-nine-field">
            <span>New owner</span>
            <select value={transferTarget} onChange={(event) => setTransferTarget(event.target.value)} disabled={!hasBackup}>
              <option value="">Choose a co-admin…</option>
              {data.co_admins.map((person) => (
                <option key={person.membership_id} value={person.membership_id}>{person.full_name}</option>
              ))}
            </select>
          </label>
          <label className="phase-nine-field">
            <span>Your password</span>
            <input type="password" autoComplete="current-password" value={transferPassword} onChange={(event) => setTransferPassword(event.target.value)} disabled={!hasBackup} />
          </label>
          <div className="phase-nine-form-actions">
            <button type="submit" className="button button-primary" disabled={busy || !hasBackup || !transferTarget || !transferPassword}>
              Transfer ownership
            </button>
          </div>
          {!hasBackup && <p className="platform-hint">Set a backup owner first.</p>}
        </form>
      </section>

      {/* Export & delete */}
      <section className="phase-nine-panel" aria-labelledby="owner-data-title">
        <div className="phase-nine-panel-heading">
          <h2 id="owner-data-title">Export or delete workspace</h2>
        </div>
        <div className="phase-nine-form-actions" style={{ justifyContent: "flex-start" }}>
          <button type="button" className="button button-quiet" disabled={busy} onClick={() => void downloadExport()}>
            Download all data (JSON)
          </button>
        </div>
        {pendingDeletion ? (
          <div className="platform-stack">
            <p className="form-alert" role="alert">
              Deletion requested {formatDate(data.deletion.requested_at)}. The workspace is closed to members and will be removed after{" "}
              {formatDate(data.deletion.purge_after)}.
            </p>
            <div className="phase-nine-form-actions" style={{ justifyContent: "flex-start" }}>
              <button
                type="button"
                className="button button-primary"
                disabled={busy}
                onClick={() => void act("Deletion cancelled. The workspace is open again.", () => run((token) => cancelWorkspaceDeletion(token, organizationId)))}
              >
                Cancel deletion
              </button>
            </div>
          </div>
        ) : (
          <form
            className="owner-inline-form"
            onSubmit={(event: FormEvent) => {
              event.preventDefault();
              void act(
                `Deletion requested. You have ${data.deletion.grace_days} days to cancel.`,
                () => run((token) => requestWorkspaceDeletion(token, organizationId, deleteName, deletePassword)),
                () => setDeletePassword(""),
              );
            }}
          >
            <p className="platform-hint">
              Members lose access at once. You can still export data or cancel for {data.deletion.grace_days} days.
            </p>
            <label className="phase-nine-field">
              <span>Type “{data.organization_name}” to confirm</span>
              <input value={deleteName} onChange={(event) => setDeleteName(event.target.value)} disabled={!hasBackup} />
            </label>
            <label className="phase-nine-field">
              <span>Your password</span>
              <input type="password" autoComplete="current-password" value={deletePassword} onChange={(event) => setDeletePassword(event.target.value)} disabled={!hasBackup} />
            </label>
            <div className="phase-nine-form-actions">
              <button
                type="submit"
                className="button button-quiet platform-danger"
                disabled={busy || !hasBackup || deleteName !== data.organization_name || !deletePassword}
              >
                Delete workspace
              </button>
            </div>
            {!hasBackup && <p className="platform-hint">Set a backup owner first.</p>}
          </form>
        )}
      </section>
    </div>
  );
}

/* ------------------------------------------------------------ Support access log */
export function SupportAccessPanel({ organizationId }: { organizationId: number }) {
  const run = useRun();
  const [data, setData] = useState<SupportAccessLog | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setData(await run((token) => getSupportAccessLog(token, organizationId)));
    } catch (caught) {
      setError(errorMessage(caught, "Could not load the support access log."));
    }
  }, [organizationId, run]);

  useEffect(() => {
    void load();
  }, [load]);

  if (error) return <ErrorBox message={error} onRetry={() => void load()} />;
  if (!data) return <p className="platform-loading" role="status">Loading support access…</p>;

  return (
    <div className="platform-stack" style={{ gap: "1.5rem" }}>
      <section className="phase-nine-panel">
        <div className="phase-nine-panel-heading">
          <div>
            <h2>Support access</h2>
            <p>Harbour staff can only look inside this workspace while the owner has opened support access.</p>
          </div>
          <span className={`phase-nine-status ${data.active_grant ? "is-open" : "is-paused"}`}>
            {data.active_grant ? `Open until ${formatDate(data.active_grant.expires_at)}` : "Closed"}
          </span>
        </div>
        <h3>Grants</h3>
        {data.grants.length === 0 ? (
          <p className="phase-nine-empty">Support access has never been opened.</p>
        ) : (
          <ul className="platform-list" aria-label="Support access grants">
            {data.grants.map((grant) => (
              <li key={grant.id}>
                <span>{grant.reason}</span>
                <span>
                  {formatDate(grant.created_at)} → {formatDate(grant.expires_at)}
                  {grant.revoked_at ? ` · closed ${formatDate(grant.revoked_at)}` : grant.active ? " · open" : " · expired"}
                </span>
              </li>
            ))}
          </ul>
        )}
        <h3 style={{ marginTop: "1.5rem" }}>What Harbour staff looked at</h3>
        {data.events.length === 0 ? (
          <p className="phase-nine-empty">No support views recorded.</p>
        ) : (
          <ul className="platform-list" aria-label="Support access log">
            {data.events.map((event) => (
              <li key={event.id}>
                <span>
                  {event.method} {event.path}
                </span>
                <span>
                  {event.status_code === 403 ? "Refused" : "Viewed"} · {formatDate(event.created_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
