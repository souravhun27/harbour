import { useCallback, useEffect, useState } from "react";
import { AlertCircle, RefreshCw } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { ApiError, changeOrganizationTemplate, errorMessage, getOrganizationPositions } from "../lib/api";
import type { OrganizationPositions } from "../types/positions";
import { LEVEL_LABELS } from "../types/positions";

/**
 * v2 stage 2: the workspace's template and its fixed positions.
 * Owner and co-admins can switch template; everyone else with access reads it.
 */
export function PositionsPanel({ organizationId, canChangeTemplate }: { organizationId: number; canChangeTemplate: boolean }) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [data, setData] = useState<OrganizationPositions | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [choice, setChoice] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const withToken = useCallback(
    async <T,>(run: (token: string) => Promise<T>): Promise<T> => {
      const token = getAccessToken();
      if (!token) {
        invalidateSession();
        throw new ApiError("Your session has ended. Please sign in again.", 401);
      }
      try {
        return await run(token);
      } catch (caught) {
        if (caught instanceof ApiError && caught.status === 401) invalidateSession();
        throw caught;
      }
    },
    [getAccessToken, invalidateSession],
  );

  const load = useCallback(async () => {
    setError(null);
    try {
      const result = await withToken((token) => getOrganizationPositions(token, organizationId));
      setData(result);
      setChoice(result.template.key);
    } catch (caught) {
      setError(errorMessage(caught, "Could not load positions."));
    }
  }, [organizationId, withToken]);

  useEffect(() => {
    void load();
  }, [load]);

  async function switchTemplate() {
    if (!data || choice === data.template.key) return;
    setBusy(true);
    setNotice(null);
    setActionError(null);
    try {
      const result = await withToken((token) => changeOrganizationTemplate(token, organizationId, choice));
      setData(result);
      setNotice(`Template changed to ${result.template.label}. People whose position doesn't exist there now have their level's default position.`);
    } catch (caught) {
      setActionError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  if (error) {
    return (
      <div className="dashboard-error" role="alert">
        <AlertCircle size={18} aria-hidden="true" />
        <p>{error}</p>
        <button type="button" className="dashboard-retry" onClick={() => void load()}>
          <RefreshCw size={14} aria-hidden="true" /> Try again
        </button>
      </div>
    );
  }
  if (!data) return <p className="platform-loading" role="status">Loading positions…</p>;

  const permissionLabel = new Map(data.permissions.map((p) => [p.key, p.label]));

  return (
    <div className="platform-stack positions-panel" style={{ gap: "1.5rem" }}>
      <section className="phase-nine-panel" aria-labelledby="positions-template-title">
        <div className="phase-nine-panel-heading">
          <div>
            <h2 id="positions-template-title">Positions &amp; template</h2>
            <p>
              Your workspace uses the <strong>{data.template.label}</strong> template. Positions are fixed for now; each one
              sits on a level (manager, staff or member) and lists exactly what it can do.
            </p>
          </div>
        </div>
        {canChangeTemplate && (
          <div className="owner-inline-form">
            <label className="phase-nine-field">
              <span>Template</span>
              <select value={choice} onChange={(event) => setChoice(event.target.value)}>
                {data.available_templates.map((template) => (
                  <option key={template.key} value={template.key}>{template.label}</option>
                ))}
              </select>
            </label>
            <div className="phase-nine-form-actions">
              <button type="button" className="button button-primary" disabled={busy || choice === data.template.key} onClick={() => void switchTemplate()}>
                {busy ? "Switching…" : "Use this template"}
              </button>
            </div>
          </div>
        )}
        {notice && <p className="platform-notice" role="status">{notice}</p>}
        {actionError && <p className="form-alert" role="alert">{actionError}</p>}
      </section>

      <section className="phase-nine-panel" aria-labelledby="positions-list-title">
        <div className="phase-nine-panel-heading">
          <h2 id="positions-list-title">Positions</h2>
        </div>
        <ul className="positions-list" aria-label="Positions">
          {data.positions.map((position) => (
            <li key={position.key} className="positions-item">
              <div className="positions-item-head">
                <strong>{position.label}</strong>
                <span className="positions-level">{LEVEL_LABELS[position.base_role]}</span>
                <span className="positions-count">{position.member_count ?? 0} {position.member_count === 1 ? "person" : "people"}</span>
              </div>
              <p>{position.description}</p>
              <div className="positions-chips" aria-label={`${position.label} permissions`}>
                {position.base_role === "OWNER" || position.base_role === "ORGANIZATION_ADMIN" ? (
                  <span className="positions-chip">Everything{position.base_role === "OWNER" ? ", including billing, transfer and deletion" : " except owner-only powers"}</span>
                ) : (
                  position.permissions.map((key) => (
                    <span key={key} className="positions-chip">{permissionLabel.get(key) ?? key}</span>
                  ))
                )}
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section className="phase-nine-panel" aria-labelledby="positions-teams-title">
        <div className="phase-nine-panel-heading">
          <h2 id="positions-teams-title">Default teams</h2>
        </div>
        <p className="platform-hint">These teams come with the template. Add them, with their routing rules, from Teams &amp; Routing.</p>
        <div className="positions-chips">
          {data.template.default_teams.map((team) => (
            <span key={team} className="positions-chip">{team}</span>
          ))}
        </div>
      </section>
    </div>
  );
}
