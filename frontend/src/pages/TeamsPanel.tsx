import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { AlertCircle, RefreshCw } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  addRoutingRule,
  addTeamMember,
  addTemplateTeams,
  createTeam,
  deleteRoutingRule,
  errorMessage,
  listBuildings,
  listMemberDirectory,
  listTeams,
  removeTeamMember,
  routeWaitingRequests,
  updateTeam,
} from "../lib/api";
import type { TeamInfo, TeamsOverview } from "../types/teams";
import { REQUEST_CATEGORIES } from "../types/teams";

const CATEGORY_LABELS: Record<string, string> = { HVAC: "HVAC", IT: "IT" };

function label(category: string): string {
  return CATEGORY_LABELS[category] ?? category.charAt(0) + category.slice(1).toLowerCase();
}

/**
 * v2 stage 4: teams and routing rules.
 * Owner and co-admins (canManageTeams) create teams and rules; managers add and
 * remove staff on teams.
 */
export function TeamsPanel({ organizationId, canManageTeams }: { organizationId: number; canManageTeams: boolean }) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [data, setData] = useState<TeamsOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [staff, setStaff] = useState<{ id: number; full_name: string }[]>([]);
  const [buildings, setBuildings] = useState<{ id: number; name: string }[]>([]);
  const [newTeam, setNewTeam] = useState("");
  const [newTeamAuto, setNewTeamAuto] = useState(false);
  const [routeSummary, setRouteSummary] = useState<string | null>(null);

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
      setData(await withToken((token) => listTeams(token, organizationId)));
    } catch (caught) {
      setError(errorMessage(caught, "Could not load teams."));
    }
  }, [organizationId, withToken]);

  useEffect(() => {
    void load();
    const token = getAccessToken();
    if (!token) return;
    listMemberDirectory(organizationId, token, { role: "STAFF", status: "ACTIVE", pageSize: 100 })
      .then((page) => setStaff(page.items.map((m) => ({ id: m.id, full_name: m.full_name }))))
      .catch(() => setStaff([]));
    listBuildings(organizationId, token)
      .then((items) => setBuildings(items.map((b) => ({ id: b.id, name: b.name }))))
      .catch(() => setBuildings([]));
  }, [getAccessToken, load, organizationId]);

  async function act(message: string, run: (token: string) => Promise<unknown>) {
    setBusy(true);
    setNotice(null);
    setActionError(null);
    try {
      const result = await withToken(run);
      const returned = (result as { jobs_returned_to_team_queue?: number[] } | null)?.jobs_returned_to_team_queue?.length ?? 0;
      setNotice(returned ? `${message} ${returned} open job${returned === 1 ? "" : "s"} went back to the team queue.` : message || null);
      await load();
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
  if (!data) return <p className="platform-loading" role="status">Loading teams…</p>;

  return (
    <div className="platform-stack teams-panel" style={{ gap: "1.5rem" }}>
      <section className="phase-nine-panel" aria-labelledby="teams-title">
        <div className="phase-nine-panel-heading">
          <div>
            <h2 id="teams-title">Teams &amp; routing</h2>
            <p>
              New requests go to a team by their category (and building, if a rule says so). Anything no rule matches
              waits in the manager queue — {data.manager_queue_waiting} right now.
            </p>
          </div>
        </div>
        {notice && <p className="platform-notice" role="status">{notice}</p>}
        {actionError && <p className="form-alert" role="alert">{actionError}</p>}
        {canManageTeams && (
          <div className="teams-toolbar">
            {data.manager_queue_waiting > 0 && data.teams.some((team) => team.is_active && team.rules.length > 0) && (
              <button
                type="button"
                className="button"
                disabled={busy}
                onClick={() => void act("", async (token) => {
                  const result = await routeWaitingRequests(token, organizationId);
                  setRouteSummary(
                    `Checked ${result.checked} waiting request${result.checked === 1 ? "" : "s"}: ${result.routed} sent to a team` +
                      (result.auto_assigned ? ` (${result.auto_assigned} auto-assigned)` : "") +
                      `, ${result.still_in_manager_queue} still need a manager.`,
                  );
                })}
              >
                Route waiting requests now
              </button>
            )}
            {routeSummary && <p className="platform-notice" role="status">{routeSummary}</p>}
            {data.template_teams_missing.length > 0 && (
              <button
                type="button"
                className="button"
                disabled={busy}
                onClick={() => void act("Template teams added.", (token) => addTemplateTeams(token, organizationId))}
              >
                Add template teams ({data.template_teams_missing.join(", ")})
              </button>
            )}
            <form
              className="owner-inline-form"
              onSubmit={(event: FormEvent) => {
                event.preventDefault();
                if (!newTeam.trim()) return;
                void act(`Team “${newTeam.trim()}” created.`, async (token) => {
                  await createTeam(token, organizationId, newTeam.trim(), newTeamAuto);
                  setNewTeam("");
                  setNewTeamAuto(false);
                });
              }}
            >
              <label className="phase-nine-field">
                <span>New team</span>
                <input value={newTeam} maxLength={80} onChange={(event) => setNewTeam(event.target.value)} placeholder="e.g. Lift maintenance" />
              </label>
              <label className="area-option">
                <input type="checkbox" checked={newTeamAuto} onChange={(event) => setNewTeamAuto(event.target.checked)} />
                Auto-assign new jobs
              </label>
              <button type="submit" className="button button-primary" disabled={busy || !newTeam.trim()}>Create team</button>
            </form>
          </div>
        )}
      </section>

      {data.teams.length === 0 ? (
        <p className="phase-nine-empty">No teams yet. {canManageTeams ? "Add your template's teams or create one." : "Ask the owner or a co-admin to create teams."}</p>
      ) : (
        <ul className="teams-list" aria-label="Teams">
          {data.teams.map((team) => (
            <TeamCard
              key={team.id}
              team={team}
              canManageTeams={canManageTeams}
              staff={staff}
              buildings={buildings}
              busy={busy}
              act={act}
              organizationId={organizationId}
            />
          ))}
        </ul>
      )}
    </div>
  );
}

function TeamCard({
  team,
  canManageTeams,
  staff,
  buildings,
  busy,
  act,
  organizationId,
}: {
  team: TeamInfo;
  canManageTeams: boolean;
  staff: { id: number; full_name: string }[];
  buildings: { id: number; name: string }[];
  busy: boolean;
  act: (message: string, run: (token: string) => Promise<unknown>) => Promise<void>;
  organizationId: number;
}) {
  const [memberChoice, setMemberChoice] = useState("");
  const [ruleCategory, setRuleCategory] = useState("PLUMBING");
  const [ruleBuilding, setRuleBuilding] = useState("");
  const [rulePriority, setRulePriority] = useState(100);
  const memberIds = new Set(team.members.map((m) => m.membership_id));
  const addable = staff.filter((s) => !memberIds.has(s.id));

  return (
    <li className={`teams-item ${team.is_active ? "" : "is-closed"}`} aria-label={`Team ${team.name}`}>
      <div className="positions-item-head">
        <strong>{team.name}</strong>
        <span className="positions-level">{team.is_active ? (team.auto_assign ? "Auto-assign on" : "Manual pick-up") : "Closed"}</span>
        <span className="positions-count">{team.waiting_requests} waiting</span>
      </div>

      {canManageTeams && (
        <div className="teams-actions">
          {team.is_active && (
            <label className="area-option">
              <input
                type="checkbox"
                checked={team.auto_assign}
                disabled={busy}
                onChange={(event) => void act(
                  event.target.checked ? `${team.name}: new jobs are now auto-assigned.` : `${team.name}: staff now pick up jobs from the team queue.`,
                  (token) => updateTeam(token, organizationId, team.id, { auto_assign: event.target.checked }),
                )}
              />
              Auto-assign to the least-busy member
            </label>
          )}
          <button
            type="button"
            className={`phase-nine-text-button ${team.is_active ? "platform-danger" : ""}`}
            disabled={busy}
            onClick={() => void act(
              team.is_active ? `${team.name} closed; its waiting requests went to the manager queue.` : `${team.name} reopened.`,
              (token) => updateTeam(token, organizationId, team.id, { is_active: !team.is_active }),
            )}
          >
            {team.is_active ? "Close team" : "Reopen team"}
          </button>
        </div>
      )}

      <h4>Routing rules</h4>
      {team.rules.length === 0 ? (
        <p className="platform-hint">No rules — this team only gets requests a manager moves to it.</p>
      ) : (
        <div className="positions-chips" aria-label={`${team.name} routing rules`}>
          {team.rules.map((rule) => (
            <span key={rule.id} className="positions-chip">
              {label(rule.category)}{rule.building_name ? ` · ${rule.building_name}` : ""}{rule.priority !== 100 ? ` · priority ${rule.priority}` : ""}
              {canManageTeams && (
                <button
                  type="button"
                  className="teams-chip-remove"
                  aria-label={`Remove rule ${label(rule.category)}${rule.building_name ? ` in ${rule.building_name}` : ""}`}
                  disabled={busy}
                  onClick={() => void act("Rule removed.", (token) => deleteRoutingRule(token, organizationId, rule.id))}
                >
                  ×
                </button>
              )}
            </span>
          ))}
        </div>
      )}
      {canManageTeams && team.is_active && (
        <form
          className="owner-inline-form teams-rule-form"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            void act("Rule added.", (token) => addRoutingRule(token, organizationId, team.id, {
              category: ruleCategory,
              building_id: ruleBuilding ? Number(ruleBuilding) : null,
              priority: rulePriority,
            }));
          }}
        >
          <label className="phase-nine-field">
            <span>Category</span>
            <select aria-label={`Rule category for ${team.name}`} value={ruleCategory} onChange={(event) => setRuleCategory(event.target.value)}>
              {REQUEST_CATEGORIES.map((c) => <option key={c} value={c}>{label(c)}</option>)}
            </select>
          </label>
          <label className="phase-nine-field">
            <span>Where</span>
            <select aria-label={`Rule building for ${team.name}`} value={ruleBuilding} onChange={(event) => setRuleBuilding(event.target.value)}>
              <option value="">Anywhere</option>
              {buildings.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
          </label>
          <label className="phase-nine-field">
            <span>Priority (lower wins)</span>
            <input type="number" min={0} max={10000} value={rulePriority} onChange={(event) => setRulePriority(Number(event.target.value) || 0)} />
          </label>
          <button type="submit" className="button" disabled={busy}>Add rule</button>
        </form>
      )}

      <h4>Members</h4>
      {team.members.length === 0 ? (
        <p className="platform-hint">Nobody yet.</p>
      ) : (
        <ul className="platform-list" aria-label={`${team.name} members`}>
          {team.members.map((member) => (
            <li key={member.membership_id}>
              <span>{member.full_name}{member.status !== "ACTIVE" ? " (inactive)" : ""}</span>
              <button
                type="button"
                className="phase-nine-text-button platform-danger"
                disabled={busy}
                onClick={() => void act(`${member.full_name} removed from ${team.name}.`, (token) => removeTeamMember(token, organizationId, team.id, member.membership_id))}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      {team.is_active && addable.length > 0 && (
        <form
          className="owner-inline-form"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            if (!memberChoice) return;
            const person = addable.find((s) => String(s.id) === memberChoice);
            void act(`${person?.full_name ?? "Member"} added to ${team.name}.`, async (token) => {
              await addTeamMember(token, organizationId, team.id, Number(memberChoice));
              setMemberChoice("");
            });
          }}
        >
          <label className="phase-nine-field">
            <span>Add staff</span>
            <select aria-label={`Add staff to ${team.name}`} value={memberChoice} onChange={(event) => setMemberChoice(event.target.value)}>
              <option value="">Choose…</option>
              {addable.map((s) => <option key={s.id} value={s.id}>{s.full_name}</option>)}
            </select>
          </label>
          <button type="submit" className="button" disabled={busy || !memberChoice}>Add</button>
        </form>
      )}
    </li>
  );
}
