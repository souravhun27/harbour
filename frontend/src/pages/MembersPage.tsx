import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  changeMemberPosition,
  getOrganizationPositions,
  errorMessage,
  fieldError,
  listInvitations,
  listMemberDirectory,
  resendInvitation,
  revokeInvitation,
} from "../lib/api";
import type {
  InvitationCreated,
  InvitationSummary,
  MembershipRole,
  OrganizationMember,
  Page,
} from "../types/api";
import type { OrganizationPositions, PositionInfo } from "../types/positions";
import { LEVEL_LABELS } from "../types/positions";
import { AreaEditor } from "./AreaEditor";
import { TeamsPanel } from "./TeamsPanel";
import { createInvitationWithExtras, getAreaOptions, getFlatOptions, getMyArea, listTeams } from "../lib/api";
import type { AreaOptions } from "../types/areas";
import type { FlatOption, InvitePayload } from "../types/joining";
import type { TeamInfo } from "../types/teams";
import { FlatEditor, JoinCodesPanel, JoinRequestsPanel } from "./JoiningPanels";

const PAGE_SIZE = 10;

function dateLabel(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "—"
    : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

type Confirm = { message: string; run: () => Promise<void> } | null;

const ROLE_LABELS: Record<string, string> = {
  OWNER: "Owner",
  ORGANIZATION_ADMIN: "Co-admin",
  MANAGER: "Manager",
  STAFF: "Staff",
  RESIDENT: "Resident",
};

function roleLabel(role: string): string {
  return ROLE_LABELS[role] ?? role;
}

export function MembersPage({
  organizationId,
  currentUserId,
  viewerRole = "MANAGER",
}: {
  organizationId: number;
  currentUserId: number;
  /** The viewer's level, as the app shell routes it (owners arrive as ORGANIZATION_ADMIN). */
  viewerRole?: MembershipRole;
}) {
  const viewerIsAdmin = viewerRole === "ORGANIZATION_ADMIN" || viewerRole === "OWNER";
  const { getAccessToken, invalidateSession } = useAuth();
  const [members, setMembers] = useState<Page<OrganizationMember> | null>(null);
  const [memberError, setMemberError] = useState("");
  const [memberSearch, setMemberSearch] = useState("");
  const [memberRole, setMemberRole] = useState("");
  const [memberStatus, setMemberStatus] = useState("");
  const [memberPage, setMemberPage] = useState(1);

  const [invitations, setInvitations] = useState<Page<InvitationSummary> | null>(null);
  const [inviteError, setInviteError] = useState("");
  const [inviteStatus, setInviteStatus] = useState("");
  const [invitePage, setInvitePage] = useState(1);

  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [areaChoice, setAreaChoice] = useState("");
  const [teamId, setTeamId] = useState("");
  const [roomId, setRoomId] = useState("");
  const [flats, setFlats] = useState<FlatOption[]>([]);
  const [teams, setTeams] = useState<TeamInfo[]>([]);
  const [areaOptions, setAreaOptions] = useState<AreaOptions | null>(null);
  const [flatTarget, setFlatTarget] = useState<number | null>(null);
  const [role, setRole] = useState<MembershipRole>("RESIDENT");
  const [invitePosition, setInvitePosition] = useState("member");
  const [positions, setPositions] = useState<OrganizationPositions | null>(null);
  const [positionNotice, setPositionNotice] = useState("");
  const [areaTarget, setAreaTarget] = useState<OrganizationMember | null>(null);
  const [myArea, setMyArea] = useState("");
  const [formError, setFormError] = useState("");
  const [emailError, setEmailError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [issued, setIssued] = useState<InvitationCreated | null>(null);
  const [copied, setCopied] = useState(false);

  const [confirm, setConfirm] = useState<Confirm>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [reload, setReload] = useState(0);

  const token = useCallback((): string | null => {
    const value = getAccessToken();
    if (!value) invalidateSession();
    return value;
  }, [getAccessToken, invalidateSession]);

  function handleFailure(reason: unknown, fallback: string): string {
    if (reason instanceof ApiError && reason.status === 401) {
      invalidateSession();
      return "";
    }
    return errorMessage(reason, fallback);
  }

  useEffect(() => {
    const accessToken = token();
    if (!accessToken) return;
    const controller = new AbortController();
    setMemberError("");
    listMemberDirectory(organizationId, accessToken, {
      search: memberSearch,
      role: memberRole,
      status: memberStatus,
      page: memberPage,
      pageSize: PAGE_SIZE,
      signal: controller.signal,
    })
      .then(setMembers)
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setMemberError(handleFailure(reason, "Harbour couldn’t load the member directory."));
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [organizationId, memberSearch, memberRole, memberStatus, memberPage, reload, token]);

  useEffect(() => {
    const accessToken = token();
    if (!accessToken) return;
    const controller = new AbortController();
    getOrganizationPositions(accessToken, organizationId, controller.signal)
      .then(setPositions)
      .catch(() => {
        // Positions are optional decoration here; the page works without them.
      });
    getMyArea(accessToken, organizationId, controller.signal)
      .then((area) => setMyArea(area.scoped && !area.whole_organization ? area.label : ""))
      .catch(() => {
        // Optional: shown only to managers with a narrowed area.
      });
    // v2 joining: choices for the invite form (each optional).
    getFlatOptions(accessToken, organizationId, controller.signal)
      .then((result) => setFlats(result.items))
      .catch(() => setFlats([]));
    listTeams(accessToken, organizationId, controller.signal)
      .then((result) => setTeams(result.teams.filter((team) => team.is_active)))
      .catch(() => setTeams([]));
    getAreaOptions(accessToken, organizationId, controller.signal)
      .then(setAreaOptions)
      .catch(() => setAreaOptions(null));
    return () => controller.abort();
  }, [organizationId, token]);

  // Positions the invite form offers: staff and residents; owners and co-admins
  // can also invite managers (co-admins are added from Owner & co-admins).
  const invitablePositions: PositionInfo[] = (positions?.positions ?? []).filter(
    (p) =>
      p.assignable &&
      (p.base_role === "STAFF" || p.base_role === "RESIDENT" || (viewerIsAdmin && p.base_role === "MANAGER")),
  );
  const chosenPosition = invitablePositions.find((p) => p.key === invitePosition);
  const inviteRole: MembershipRole = (chosenPosition?.base_role as MembershipRole | undefined) ?? role;

  function positionOptionsFor(memberRole: MembershipRole): PositionInfo[] {
    const assignable = (positions?.positions ?? []).filter((p) => p.assignable);
    if (viewerIsAdmin) return assignable;
    return assignable.filter((p) => p.base_role === memberRole && (memberRole === "STAFF" || memberRole === "RESIDENT"));
  }

  function canChangePosition(member: OrganizationMember): boolean {
    if (!positions || member.user_id === currentUserId || member.status !== "ACTIVE") return false;
    if (member.role === "OWNER" || member.role === "ORGANIZATION_ADMIN") return false;
    if (viewerIsAdmin) return true;
    return member.role === "STAFF" || member.role === "RESIDENT";
  }

  function canChangeArea(member: OrganizationMember): boolean {
    if (member.user_id === currentUserId || member.status !== "ACTIVE") return false;
    if (member.role === "STAFF") return true;
    return member.role === "MANAGER" && viewerIsAdmin;
  }

  function choosePosition(member: OrganizationMember, key: string) {
    const target = positions?.positions.find((p) => p.key === key);
    if (!target || key === member.position_key) return;
    const levelChange = target.base_role !== member.role;
    ask(
      levelChange
        ? `Make ${member.full_name} a ${target.label}? This changes their level to ${LEVEL_LABELS[target.base_role].toLowerCase()}.`
        : `Make ${member.full_name} a ${target.label}?`,
      async (accessToken) => {
        const result = await changeMemberPosition(accessToken, organizationId, member.id, key);
        setPositionNotice(`${member.full_name} is now ${result.position_label}.`);
      },
    );
  }

  useEffect(() => {
    const accessToken = token();
    if (!accessToken) return;
    const controller = new AbortController();
    setInviteError("");
    listInvitations(organizationId, accessToken, {
      status: inviteStatus,
      page: invitePage,
      pageSize: PAGE_SIZE,
      signal: controller.signal,
    })
      .then(setInvitations)
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setInviteError(handleFailure(reason, "Harbour couldn’t load invitations."));
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [organizationId, inviteStatus, invitePage, reload, token]);

  async function submitInvite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const accessToken = token();
    if (!accessToken) return;
    if (!email.trim()) {
      setEmailError("Enter the invitee’s email address.");
      return;
    }
    setSubmitting(true);
    setFormError("");
    setEmailError("");
    setIssued(null);
    try {
      const chosen = invitablePositions.find((p) => p.key === invitePosition);
      const payload: InvitePayload = chosen
        ? { email: email.trim(), role: chosen.base_role as InvitePayload["role"], position_key: chosen.key }
        : { email: email.trim(), role: role as InvitePayload["role"] };
      if (fullName.trim()) payload.full_name = fullName.trim();
      if ((payload.role === "MANAGER" || payload.role === "STAFF") && areaChoice) {
        payload.area = areaChoice === "whole"
          ? { whole_organization: true }
          : areaChoice === "common"
            ? { common_areas: true }
            : { building_ids: [Number(areaChoice)] };
      }
      if (payload.role === "STAFF" && teamId) payload.team_id = Number(teamId);
      if (payload.role === "RESIDENT" && roomId) payload.room_id = Number(roomId);
      const created = await createInvitationWithExtras(organizationId, payload, accessToken);
      setIssued(created);
      setCopied(false);
      setEmail("");
      setFullName("");
      setRoomId("");
      setInvitePage(1);
      setReload((value) => value + 1);
    } catch (reason: unknown) {
      setEmailError(fieldError(reason, "email") ?? "");
      setFormError(handleFailure(reason, "Harbour couldn’t create this invitation."));
    } finally {
      setSubmitting(false);
    }
  }

  async function copyLink() {
    if (!issued) return;
    try {
      await navigator.clipboard.writeText(issued.invite_url);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  function ask(message: string, run: (accessToken: string) => Promise<void>) {
    setActionError("");
    setConfirm({
      message,
      run: async () => {
        const accessToken = token();
        if (!accessToken) return;
        setActionBusy(true);
        try {
          await run(accessToken);
          setConfirm(null);
          setReload((value) => value + 1);
        } catch (reason: unknown) {
          setActionError(handleFailure(reason, "Harbour couldn’t complete that action."));
          setConfirm(null);
        } finally {
          setActionBusy(false);
        }
      },
    });
  }

  const memberPages = members ? Math.max(1, Math.ceil(members.total / PAGE_SIZE)) : 1;
  const invitePages = invitations ? Math.max(1, Math.ceil(invitations.total / PAGE_SIZE)) : 1;

  return (
    <section className="members-page" aria-labelledby="members-title">
      <header className="members-header">
        <p className="invite-eyebrow">Organization</p>
        <h1 id="members-title">Members and invitations</h1>
        <p>
          {viewerIsAdmin
            ? "Invite managers, staff and residents. Each invite says what the person gets: their post, area, team or flat."
            : "Invite staff and residents into your area, approve people who used a join code, and link residents to their flat."}
        </p>
      </header>

      {confirm && (
        <div className="members-confirm" role="alertdialog" aria-label="Confirm action">
          <p>{confirm.message}</p>
          <div>
            <button className="button button-primary" autoFocus disabled={actionBusy} onClick={() => void confirm.run()}>
              {actionBusy ? "Working…" : "Confirm"}
            </button>
            <button className="button" disabled={actionBusy} onClick={() => setConfirm(null)}>Cancel</button>
          </div>
        </div>
      )}
      {actionError && <p className="form-alert" role="alert">{actionError}</p>}
      {positionNotice && !actionError && <p className="platform-notice" role="status">{positionNotice}</p>}
      {myArea && <p className="platform-hint members-my-area">Your working area: <strong>{myArea}</strong>. You see and manage only what happens there.</p>}
      {areaTarget && (
        <AreaEditor
          organizationId={organizationId}
          membershipId={areaTarget.id}
          memberName={areaTarget.full_name}
          token={token}
          onCancel={() => setAreaTarget(null)}
          onSaved={(message) => {
            setAreaTarget(null);
            setPositionNotice(message);
            setReload((value) => value + 1);
          }}
        />
      )}

      <JoinRequestsPanel
        organizationId={organizationId}
        token={token}
        reloadKey={reload}
        onDecided={(message) => {
          setPositionNotice(message);
          setReload((value) => value + 1);
        }}
      />

      <div className="members-card">
        <div className="members-card-heading">
          <h2>Invite someone</h2>
          {invitablePositions.some((p) => p.base_role === "RESIDENT") && (
            <button
              type="button"
              className="button button-quiet"
              onClick={() => {
                const resident = invitablePositions.find((p) => p.base_role === "RESIDENT");
                if (resident) setInvitePosition(resident.key);
                document.getElementById("invite-name-input")?.focus();
              }}
            >
              + Add a resident
            </button>
          )}
        </div>
        {formError && <p className="form-alert" role="alert">{formError}</p>}
        <form className="members-invite-form" onSubmit={(event) => void submitInvite(event)} noValidate>
          <div className="form-field">
            <label htmlFor="invite-email-input">Email address</label>
            <input
              id="invite-email-input"
              type="email"
              autoComplete="off"
              value={email}
              aria-invalid={Boolean(emailError)}
              onChange={(event) => setEmail(event.target.value)}
            />
            {emailError && <span className="field-error">{emailError}</span>}
          </div>
          <div className="form-field">
            <label htmlFor="invite-name-input">Their name (optional)</label>
            <input
              id="invite-name-input"
              autoComplete="off"
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
            />
          </div>
          {invitablePositions.length > 0 ? (
            <div className="form-field">
              <label htmlFor="invite-role-input">Position</label>
              <select
                id="invite-role-input"
                value={invitePosition}
                onChange={(event) => setInvitePosition(event.target.value)}
              >
                {invitablePositions.map((p) => (
                  <option key={p.key} value={p.key}>{p.label}</option>
                ))}
              </select>
            </div>
          ) : (
            <div className="form-field">
              <label htmlFor="invite-role-input">Role</label>
              <select
                id="invite-role-input"
                value={role}
                onChange={(event) => setRole(event.target.value as MembershipRole)}
              >
                <option value="RESIDENT">Resident</option>
                <option value="STAFF">Staff</option>
                {viewerIsAdmin && <option value="MANAGER">Manager</option>}
              </select>
            </div>
          )}
          {(inviteRole === "MANAGER" || inviteRole === "STAFF") && areaOptions && (
            <div className="form-field">
              <label htmlFor="invite-area-input">Working area</label>
              <select id="invite-area-input" value={areaChoice} onChange={(event) => setAreaChoice(event.target.value)}>
                <option value="">{areaOptions.can_give_whole_organization ? "Whole organization" : `Same as mine${myArea ? ` (${myArea})` : ""}`}</option>
                {areaOptions.buildings.filter((b) => b.selectable).map((b) => (
                  <option key={b.id} value={b.id}>{b.name} only</option>
                ))}
                {areaOptions.can_give_common_areas && <option value="common">Common areas only</option>}
              </select>
            </div>
          )}
          {inviteRole === "STAFF" && teams.length > 0 && (
            <div className="form-field">
              <label htmlFor="invite-team-input">Team</label>
              <select id="invite-team-input" value={teamId} onChange={(event) => setTeamId(event.target.value)}>
                <option value="">No team yet</option>
                {teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
              </select>
            </div>
          )}
          {inviteRole === "RESIDENT" && flats.length > 0 && (
            <div className="form-field">
              <label htmlFor="invite-flat-input">Flat</label>
              <select id="invite-flat-input" value={roomId} onChange={(event) => setRoomId(event.target.value)}>
                <option value="">Choose later</option>
                {flats.map((flat) => <option key={flat.id} value={flat.id}>{flat.label}</option>)}
              </select>
            </div>
          )}
          <button className="button button-primary" type="submit" disabled={submitting}>
            {submitting ? "Creating…" : "Create invitation"}
          </button>
        </form>
        {issued && (
          <div className="members-issued" role="status">
            <p>
              <strong>Invitation created for {issued.invitation.full_name ?? issued.invitation.email}.</strong>{" "}
              {[issued.invitation.position_label, issued.invitation.room_label, issued.invitation.area_label, issued.invitation.team_name]
                .filter(Boolean)
                .join(" · ")}
            </p>
            <p>{issued.notice}</p>
            <div className="invite-entry-row">
              <input readOnly aria-label="Invitation link" value={issued.invite_url} onFocus={(event) => event.target.select()} />
              <button className="button" type="button" onClick={() => void copyLink()}>
                {copied ? "Copied" : "Copy link"}
              </button>
            </div>
            <small>
              Expires {dateLabel(issued.invitation.expires_at)}.{" "}
              {issued.email_delivery === "SENT"
                ? `Email sent to ${issued.invitation.email}.`
                : issued.email_delivery === "FAILED"
                  ? "The email could not be sent."
                  : "Email was not sent (no email service set up)."}
            </small>
          </div>
        )}
      </div>

      <div className="members-card">
        <h2>Pending and past invitations</h2>
        <div className="members-filters">
          <label>
            <span>Status</span>
            <select value={inviteStatus} onChange={(event) => { setInviteStatus(event.target.value); setInvitePage(1); }}>
              <option value="">All</option>
              <option value="PENDING">Pending</option>
              <option value="ACCEPTED">Accepted</option>
              <option value="REVOKED">Revoked</option>
              <option value="EXPIRED">Expired</option>
            </select>
          </label>
        </div>
        {inviteError && <p className="form-alert" role="alert">{inviteError}</p>}
        {!inviteError && !invitations && <p>Loading invitations…</p>}
        {invitations && invitations.items.length === 0 && <p className="members-empty">No invitations yet.</p>}
        {invitations && invitations.items.length > 0 && (
          <div className="members-table-wrap">
            <table className="members-table">
              <thead>
                <tr><th>Email</th><th>Role</th><th>Gets</th><th>Status</th><th>Expires</th><th><span className="sr-only">Actions</span></th></tr>
              </thead>
              <tbody>
                {invitations.items.map((item) => (
                  <tr key={item.id}>
                    <td>{item.full_name ? <>{item.full_name}<br /><small>{item.email}</small></> : item.email}</td>
                    <td>{item.position_label ?? item.role.toLowerCase()}</td>
                    <td>{[item.room_label, item.area_label, item.team_name].filter(Boolean).join(" · ") || "—"}</td>
                    <td><span className={`members-badge members-badge-${item.status.toLowerCase()}`}>{item.status.toLowerCase()}</span></td>
                    <td>{dateLabel(item.expires_at)}</td>
                    <td>
                      <div className="members-actions">
                        {(item.status === "PENDING" || item.status === "EXPIRED") && (
                          <button
                            className="button"
                            type="button"
                            onClick={() => ask(
                              `Send ${item.email} a new link? The previous link will stop working.`,
                              async (accessToken) => {
                                const created = await resendInvitation(organizationId, item.id, accessToken);
                                setIssued(created);
                                setCopied(false);
                              },
                            )}
                          >
                            Resend
                          </button>
                        )}
                        {item.status === "PENDING" && (
                          <button
                            className="button"
                            type="button"
                            onClick={() => ask(
                              `Revoke the invitation for ${item.email}? Their link will stop working.`,
                              async (accessToken) => {
                                await revokeInvitation(organizationId, item.id, accessToken);
                              },
                            )}
                          >
                            Revoke
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {invitations && invitePages > 1 && (
          <nav className="members-pager" aria-label="Invitation pages">
            <button className="button" disabled={invitePage <= 1} onClick={() => setInvitePage(invitePage - 1)}>Previous</button>
            <span>Page {invitePage} of {invitePages}</span>
            <button className="button" disabled={invitePage >= invitePages} onClick={() => setInvitePage(invitePage + 1)}>Next</button>
          </nav>
        )}
      </div>

      <JoinCodesPanel organizationId={organizationId} token={token} />

      <div className="members-card">
        <h2>Member directory</h2>
        <div className="members-filters">
          <label>
            <span>Search</span>
            <input
              type="search"
              value={memberSearch}
              placeholder="Name or email"
              onChange={(event) => { setMemberSearch(event.target.value); setMemberPage(1); }}
            />
          </label>
          <label>
            <span>Role</span>
            <select value={memberRole} onChange={(event) => { setMemberRole(event.target.value); setMemberPage(1); }}>
              <option value="">All</option>
              <option value="MANAGER">Manager</option>
              <option value="STAFF">Staff</option>
              <option value="RESIDENT">Resident</option>
            </select>
          </label>
          <label>
            <span>Status</span>
            <select value={memberStatus} onChange={(event) => { setMemberStatus(event.target.value); setMemberPage(1); }}>
              <option value="">All</option>
              <option value="ACTIVE">Active</option>
              <option value="INACTIVE">Inactive</option>
            </select>
          </label>
        </div>
        {memberError && <p className="form-alert" role="alert">{memberError}</p>}
        {!memberError && !members && <p>Loading members…</p>}
        {members && members.items.length === 0 && <p className="members-empty">No members match these filters.</p>}
        {members && members.items.length > 0 && (
          <div className="members-table-wrap">
            <table className="members-table">
              <thead>
                <tr><th>Name</th><th>Email</th><th>Position</th><th>Area or flat</th><th>Status</th></tr>
              </thead>
              <tbody>
                {members.items.map((member) => {
                  const isSelf = member.user_id === currentUserId;
                  return (
                    <tr key={member.id}>
                      <td>{member.full_name}{isSelf && " (you)"}</td>
                      <td>{member.email}</td>
                      <td>
                        {canChangePosition(member) && positionOptionsFor(member.role).length > 1 ? (
                          <select
                            className="members-position-select"
                            aria-label={`Position for ${member.full_name}`}
                            value={member.position_key ?? ""}
                            disabled={actionBusy}
                            onChange={(event) => choosePosition(member, event.target.value)}
                          >
                            {!member.position_key && <option value="">{roleLabel(member.role)}</option>}
                            {positionOptionsFor(member.role).map((p) => (
                              <option key={p.key} value={p.key}>
                                {p.label}{viewerIsAdmin && p.base_role !== member.role ? ` (${LEVEL_LABELS[p.base_role].toLowerCase()})` : ""}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <span className="members-role">{member.position_label ?? roleLabel(member.role)}</span>
                        )}
                      </td>
                      <td>
                        {member.area_label ? (
                          <span className="members-area">
                            {member.area_label}
                            {canChangeArea(member) && (
                              <button
                                type="button"
                                className="phase-nine-text-button"
                                aria-label={`Change area for ${member.full_name}`}
                                onClick={() => setAreaTarget(member)}
                              >
                                Change
                              </button>
                            )}
                          </span>
                        ) : member.role === "RESIDENT" && flatTarget === member.id ? (
                          <FlatEditor
                            organizationId={organizationId}
                            membershipId={member.id}
                            name={member.full_name}
                            current={member.home_room_id ?? null}
                            flats={flats}
                            token={token}
                            onDone={(message) => {
                              setFlatTarget(null);
                              if (message) {
                                setPositionNotice(message);
                                setReload((value) => value + 1);
                              }
                            }}
                          />
                        ) : member.role === "RESIDENT" && (member.home_label || flats.length > 0) ? (
                          <span className="members-area">
                            {member.home_label ?? <span className="members-area-none">No flat</span>}
                            {flats.length > 0 && member.status === "ACTIVE" && (
                              <button
                                type="button"
                                className="phase-nine-text-button"
                                aria-label={`Change flat for ${member.full_name}`}
                                onClick={() => setFlatTarget(member.id)}
                              >
                                {member.home_label ? "Change" : "Set flat"}
                              </button>
                            )}
                          </span>
                        ) : (
                          <span className="members-area-none" aria-label="Not area-limited">—</span>
                        )}
                      </td>
                      <td><span className={`members-badge members-badge-${member.status.toLowerCase()}`}>{member.status.toLowerCase()}</span></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {members && memberPages > 1 && (
          <nav className="members-pager" aria-label="Member pages">
            <button className="button" disabled={memberPage <= 1} onClick={() => setMemberPage(memberPage - 1)}>Previous</button>
            <span>Page {memberPage} of {memberPages}</span>
            <button className="button" disabled={memberPage >= memberPages} onClick={() => setMemberPage(memberPage + 1)}>Next</button>
          </nav>
        )}
      </div>
      {!viewerIsAdmin && (
        <div className="members-card members-teams">
          <TeamsPanel organizationId={organizationId} canManageTeams={false} />
        </div>
      )}
    </section>
  );
}
