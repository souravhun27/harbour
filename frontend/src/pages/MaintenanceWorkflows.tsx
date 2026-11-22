import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import {
  AlertCircle,
  ArrowLeft,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  ClipboardList,
  RefreshCw,
  UserRound,
} from "lucide-react";
import { MaintenanceAttachments } from "../components/MaintenanceAttachments";
import { MaintenanceTimeline } from "../components/MaintenanceTimeline";
import { useAuth } from "../auth/AuthContext";
import {
  addMaintenanceWorkNote,
  ApiError,
  assignMaintenanceRequest,
  changeMaintenanceRequestTeam,
  claimMaintenanceRequest,
  listTeams,
  errorMessage,
  getMaintenanceRequest,
  listMaintenanceRequests,
  listOrganizationMembers,
  type MaintenanceAction,
  transitionMaintenanceRequest,
  unassignMaintenanceRequest,
} from "../lib/api";
import type {
  MaintenanceRequestDetails,
  MaintenanceRequestList,
  OrganizationAccessMembership,
  OrganizationMember,
  Priority,
  RequestStatus,
  WorkNote,
} from "../types/api";

type WorkRole = "STAFF" | "MANAGER";
type RequestFilter = RequestStatus | "ALL";
type PriorityFilter = Priority | "ALL";
type StaffWorkView = "active" | "history" | "team";
type Confirmation =
  | { type: "assign"; membershipId: number }
  | { type: "unassign" }
  | { type: "complete" }
  | { type: "cancel" }
  | null;

const statuses: RequestStatus[] = [
  "OPEN",
  "ASSIGNED",
  "IN_PROGRESS",
  "ON_HOLD",
  "COMPLETED",
  "CANCELLED",
];
const priorities: Priority[] = ["LOW", "MEDIUM", "HIGH", "URGENT"];
const pageSize = 15;

function statusLabel(status: RequestStatus): string {
  return status.replaceAll("_", " ").toLowerCase().replace(/^\w/, (letter) => letter.toUpperCase());
}

function priorityLabel(priority: Priority): string {
  return priority.toLowerCase().replace(/^\w/, (letter) => letter.toUpperCase());
}

function dateLabel(value: string | null): string {
  if (!value) return "Not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

function dateBoundary(value: string, endOfDay: boolean): string {
  if (!value) return "";
  return new Date(
    `${value}T${endOfDay ? "23:59:59.999" : "00:00:00"}`,
  ).toISOString();
}

function requestLocation(request: {
  room_id: number | null;
  asset_id: number | null;
  room_name?: string | null;
  asset_name?: string | null;
}): string {
  const parts: string[] = [];
  if (request.room_id !== null) parts.push(request.room_name ?? `Room #${request.room_id}`);
  if (request.asset_id !== null) parts.push(request.asset_name ?? `Asset #${request.asset_id}`);
  return parts.length ? parts.join(" · ") : "Location not specified";
}

function useWorkQueue(
  organizationId: number,
  role: WorkRole,
  status: RequestFilter,
  priority: PriorityFilter,
  category: string,
  assignedStaffId: string,
  workView: StaffWorkView,
  search: string,
  roomId: number | undefined,
  assetId: number | undefined,
  completedFrom: string,
  completedTo: string,
  offset: number,
  refresh: number,
  teamFilter = "",
) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [state, setState] = useState<
    | { status: "loading" }
    | { status: "error"; message: string }
    | { status: "loaded"; data: MaintenanceRequestList }
  >({ status: "loading" });
  const [retryCount, setRetryCount] = useState(0);
  const retry = useCallback(() => setRetryCount((value) => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading" });
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }

    listMaintenanceRequests(organizationId, token, {
      ...(status === "ALL"
        ? {}
        : role === "STAFF" && workView === "history"
          ? { statusGroup: status === "COMPLETED" ? "completed" as const : "cancelled" as const }
          : { status }),
      ...(role === "STAFF" ? { assignmentScope: workView } : {}),
      ...(role === "MANAGER" && teamFilter === "none" ? { unrouted: true } : {}),
      ...(role === "MANAGER" && teamFilter && teamFilter !== "none" ? { teamId: Number(teamFilter) } : {}),
      ...(priority === "ALL" ? {} : { priority }),
      ...(role === "MANAGER" && category ? { category } : {}),
      ...(role === "MANAGER" && assignedStaffId
        ? { assignedStaffId: Number(assignedStaffId) }
        : {}),
      ...(search ? { search } : {}),
      ...(roomId ? { roomId } : {}),
      ...(assetId ? { assetId } : {}),
      ...(role === "STAFF" && workView === "history" && completedFrom
        ? { completedFrom }
        : {}),
      ...(role === "STAFF" && workView === "history" && completedTo
        ? { completedTo }
        : {}),
      limit: pageSize,
      offset,
      sort: role === "STAFF" && workView === "history" ? "updated_desc" : "created_desc",
      signal: controller.signal,
    })
      .then((data) => {
        if (!controller.signal.aborted) setState({ status: "loaded", data });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          invalidateSession();
          return;
        }
        setState({
          status: "error",
          message: errorMessage(error, "Harbour could not load this work queue."),
        });
      });

    return () => controller.abort();
  }, [
    assignedStaffId,
    category,
    completedFrom,
    completedTo,
    getAccessToken,
    invalidateSession,
    offset,
    organizationId,
    priority,
    refresh,
    retryCount,
    role,
    roomId,
    assetId,
    search,
    status,
    teamFilter,
    workView,
  ]);

  return { state, retry };
}

function WorkFrame({
  role,
  organizationName,
  children,
}: {
  role: WorkRole;
  organizationName: string;
  children: ReactNode;
}) {
  const manager = role === "MANAGER";
  return (
    <div className="dashboard-page maintenance-workspace">
      <header className="dashboard-page-heading">
        <div>
          <p className="section-overline">
            {manager ? "ORGANIZATION OPERATIONS" : "MAINTENANCE WORKSPACE"}
            <span aria-hidden="true"> / </span>
            {organizationName}
          </p>
          <h1>{manager ? "Maintenance work, in focus." : "Your work, in view."}</h1>
          <p>
            {manager
              ? "Review requests and keep work with the right people."
              : "A focused queue of work currently assigned to your active membership."}
          </p>
        </div>
        <span className="maintenance-work-role">
          <ClipboardList size={16} aria-hidden="true" />
          {manager ? "Manager queue" : "My assigned work"}
        </span>
      </header>
      {children}
    </div>
  );
}

function QueueLoading() {
  return (
    <section className="dashboard-loading" aria-label="Loading maintenance queue" aria-busy="true">
      <span className="dashboard-skeleton dashboard-skeleton-heading" />
      <span className="dashboard-skeleton dashboard-skeleton-copy" />
      <span className="dashboard-skeleton dashboard-skeleton-table" />
    </section>
  );
}

function QueueError({
  message,
  retry,
}: {
  message: string;
  retry: () => void;
}) {
  return (
    <div className="dashboard-error" role="alert">
      <AlertCircle size={19} aria-hidden="true" />
      <div>
        <strong>We couldn’t load this work queue.</strong>
        <p>{message}</p>
      </div>
      <button className="dashboard-retry" type="button" onClick={retry}>
        <RefreshCw size={15} aria-hidden="true" /> Retry
      </button>
    </div>
  );
}

function AccessibleDialog({
  confirmation,
  request,
  selectedStaff,
  note,
  setNote,
  busy,
  error,
  onClose,
  onConfirm,
}: {
  confirmation: Confirmation;
  request: MaintenanceRequestDetails;
  selectedStaff: OrganizationMember | undefined;
  note: string;
  setNote: (value: string) => void;
  busy: boolean;
  error: string;
  onClose: () => void;
  onConfirm: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (confirmation && !element.open) {
      if (typeof element.showModal === "function") {
        element.showModal();
      } else {
        element.setAttribute("open", "");
      }
    } else if (!confirmation && element.open) {
      element.close();
    }
  }, [confirmation]);

  if (!confirmation) return null;

  const heading = confirmation.type === "assign"
    ? request.current_assignment ? "Confirm reassignment" : "Confirm assignment"
    : confirmation.type === "unassign"
      ? "Remove this assignment?"
      : confirmation.type === "complete"
        ? "Complete this work?"
        : "Cancel this request?";
  const description = confirmation.type === "assign"
    ? `${request.title} will be assigned to ${selectedStaff?.full_name ?? "the selected staff member"}.`
    : confirmation.type === "unassign"
      ? `${request.title} will return to the open queue.`
      : confirmation.type === "complete"
        ? `${request.title} will be marked complete. This cannot be reopened.`
        : `${request.title} will be cancelled. This cannot be reopened.`;

  return (
    <dialog
      ref={dialog}
      className="maintenance-dialog"
      aria-labelledby="maintenance-dialog-title"
      aria-describedby="maintenance-dialog-description"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
    >
      <h2 id="maintenance-dialog-title">{heading}</h2>
      <p id="maintenance-dialog-description">{description}</p>
      {(confirmation.type === "complete" || confirmation.type === "cancel") && (
        <label className="maintenance-field">
          <span>{confirmation.type === "complete" ? "Completion note" : "Cancellation reason"} <small>Optional</small></span>
          <textarea
            value={note}
            maxLength={1000}
            onChange={(event) => setNote(event.target.value)}
            placeholder="Add context for the work history"
            rows={3}
          />
        </label>
      )}
      {error && <p className="maintenance-inline-error" role="alert">{error}</p>}
      <div className="maintenance-dialog-actions">
        <button className="maintenance-button" type="button" onClick={onClose} disabled={busy}>
          Keep request
        </button>
        <button
          className="maintenance-button maintenance-button-primary"
          type="button"
          onClick={onConfirm}
          disabled={busy}
          data-dialog-focus
          autoFocus
        >
          {busy ? "Saving…" : "Confirm"}
        </button>
      </div>
    </dialog>
  );
}

function DetailPanel({
  role,
  request,
  teams = [],
  eligibleStaff,
  eligibleStaffError,
  onBack,
  onMutated,
  onUnavailable,
}: {
  role: WorkRole;
  request: MaintenanceRequestDetails;
  teams?: { id: number; name: string }[];
  eligibleStaff: OrganizationMember[];
  eligibleStaffError: string;
  onBack: () => void;
  onMutated: (updated: MaintenanceRequestDetails) => void;
  onUnavailable: (message: string) => void;
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [selectedStaffId, setSelectedStaffId] = useState("");
  const [confirmation, setConfirmation] = useState<Confirmation>(null);
  const [dialogNote, setDialogNote] = useState("");
  const [holdNote, setHoldNote] = useState("");
  const [workNote, setWorkNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [noteError, setNoteError] = useState("");
  const [notice, setNotice] = useState("");
  const [holdFormOpen, setHoldFormOpen] = useState(false);
  const [noteBusy, setNoteBusy] = useState(false);
  const isManager = role === "MANAGER";
  const isStaff = role === "STAFF";
  const currentStatus = request.status;
  const eligibleForAssignment = isManager && ["OPEN", "ASSIGNED"].includes(currentStatus);
  const selectedStaff = eligibleStaff.find((member) => String(member.id) === selectedStaffId);
  const [teamChoice, setTeamChoice] = useState(request.team_id ? String(request.team_id) : "");
  const canClaim = isStaff && request.status === "OPEN" && !request.current_assignment && Boolean(request.team_id);

  async function runTeamAction(kind: "claim" | "move") {
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setBusy(true);
    setActionError("");
    setNotice("");
    try {
      const updated = kind === "claim"
        ? await claimMaintenanceRequest(request.organization_id, request.id, token)
        : await changeMaintenanceRequestTeam(request.organization_id, request.id, teamChoice ? Number(teamChoice) : null, token);
      onMutated(updated);
      setNotice(
        kind === "claim"
          ? "You've taken this job. It's now in your active work."
          : updated.team_name ? `Moved to the ${updated.team_name} team.` : "Moved to the manager queue.",
      );
    } catch (error: unknown) {
      if (error instanceof ApiError && error.status === 401) {
        invalidateSession();
        return;
      }
      setActionError(errorMessage(error, kind === "claim" ? "Couldn't claim this job." : "Couldn't move this request."));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    setSelectedStaffId(
      request.current_assignment
        ? String(request.current_assignment.staff_membership_id)
        : "",
    );
  }, [request.current_assignment, request.id]);

  async function runAction(
    action: MaintenanceAction | "assign" | "unassign",
    note?: string,
    membershipId?: number,
  ) {
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setBusy(true);
    setActionError("");
    setNotice("");
    try {
      const updated = action === "assign"
        ? await assignMaintenanceRequest(
            request.organization_id,
            request.id,
            membershipId!,
            token,
          )
        : action === "unassign"
          ? await unassignMaintenanceRequest(request.organization_id, request.id, token)
          : await transitionMaintenanceRequest(
              request.organization_id,
              request.id,
              action,
              token,
              note,
            );
      onMutated(updated);
      setConfirmation(null);
      setDialogNote("");
      setHoldNote("");
      setHoldFormOpen(false);
      setNotice(
        action === "assign"
          ? "Assignment saved."
          : action === "unassign"
            ? "Request returned to the open queue."
            : `Request ${action === "cancel" ? "cancelled" : action === "complete" ? "completed" : action === "hold" ? "placed on hold" : action === "resume" ? "resumed" : "started"}.`,
      );
    } catch (error: unknown) {
      if (await recoverAfterFailure(error, token)) return;
      setActionError(
        errorMessage(error, "Harbour could not update this request. Refresh and try again."),
      );
    } finally {
      setBusy(false);
    }
  }

  async function submitWorkNote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = workNote.trim();
    if (!trimmed || trimmed.length > 4000) {
      setNoteError("Enter a work note between 1 and 4,000 characters.");
      return;
    }
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setNoteBusy(true);
    setNoteError("");
    setNotice("");
    try {
      const savedNote = await addMaintenanceWorkNote(
        request.organization_id,
        request.id,
        trimmed,
        token,
      );
      setWorkNote("");
      setNotice("Work note added.");
      onMutated({ ...request, work_notes: [...request.work_notes, savedNote] });
    } catch (error: unknown) {
      if (await recoverAfterFailure(error, token)) return;
      setNoteError(errorMessage(error, "Harbour could not save this work note."));
    } finally {
      setNoteBusy(false);
    }
  }

  async function confirmAction() {
    if (!confirmation) return;
    switch (confirmation.type) {
      case "assign":
        await runAction("assign", undefined, confirmation.membershipId);
        break;
      case "unassign":
        await runAction("unassign");
        break;
      case "complete":
        await runAction("complete", dialogNote.trim() || undefined);
        break;
      case "cancel":
        await runAction("cancel", dialogNote.trim() || undefined);
        break;
    }
  }

  const canCancel = isStaff && ["ASSIGNED", "IN_PROGRESS", "ON_HOLD"].includes(currentStatus);

  async function recoverAfterFailure(error: unknown, token: string): Promise<boolean> {
    if (error instanceof ApiError && error.status === 401) {
      invalidateSession();
      return true;
    }
    if (error instanceof ApiError && [403, 404].includes(error.status)) {
      onUnavailable(errorMessage(error, "This request is no longer available to your account."));
      return true;
    }
    if (error instanceof ApiError && error.status === 409) {
      try {
        const latest = await getMaintenanceRequest(request.organization_id, request.id, token);
        onMutated(latest);
      } catch (refreshError: unknown) {
        if (refreshError instanceof ApiError && refreshError.status === 401) {
          invalidateSession();
          return true;
        }
        onUnavailable(
          `The request changed and could not be refreshed. ${errorMessage(refreshError, "Return to the queue and try again.")}`,
        );
        return true;
      }
    }
    return false;
  }

  return (
    <section className="maintenance-detail" aria-labelledby="maintenance-detail-title">
      <button className="maintenance-back" type="button" onClick={onBack}>
        <ArrowLeft size={15} aria-hidden="true" /> Back to work queue
      </button>
      <header className="maintenance-detail-heading">
        <div>
          <p className="maintenance-request-id">REQUEST #{request.id}</p>
          <h2 id="maintenance-detail-title">{request.title}</h2>
          <p>{request.category} <span aria-hidden="true">·</span> {requestLocation(request)}</p>
        </div>
        <div className="maintenance-detail-badges">
          <span className={`priority-label priority-${request.priority.toLowerCase()}`}>{priorityLabel(request.priority)}</span>
          <span className={`status-label status-${request.status.toLowerCase()}`}>{statusLabel(request.status)}</span>
        </div>
      </header>

      {((actionError && !confirmation) || notice) && (
        <p className={actionError && !confirmation ? "maintenance-inline-error" : "maintenance-success"} role={actionError && !confirmation ? "alert" : "status"}>
          {(actionError && !confirmation) || notice}
        </p>
      )}

      <div className="maintenance-detail-grid">
        <div className="maintenance-detail-main">
          <section className="maintenance-section">
            <h3>Request details</h3>
            <p className="maintenance-description">{request.description}</p>
            <dl className="maintenance-facts">
              <div><dt>Created</dt><dd>{dateLabel(request.created_at)}</dd></div>
              <div><dt>Last updated</dt><dd>{dateLabel(request.updated_at)}</dd></div>
              {request.completed_at && <div><dt>Completed</dt><dd>{dateLabel(request.completed_at)}</dd></div>}
              <div><dt>Location</dt><dd>{requestLocation(request)}</dd></div>
              <div><dt>Team</dt><dd>{request.team_name ?? "Manager queue"}</dd></div>
            </dl>
            {canClaim && (
              <div className="maintenance-claim">
                <p className="maintenance-muted">This job is waiting in your team's queue.</p>
                <button type="button" className="button button-primary" disabled={busy} onClick={() => void runTeamAction("claim")}>
                  Claim this job
                </button>
              </div>
            )}
          </section>

          <MaintenanceAttachments
            organizationId={request.organization_id}
            requestId={request.id}
            canUpload={
              !["COMPLETED", "CANCELLED"].includes(request.status) &&
              (isManager || (isStaff && request.current_assignment !== null))
            }
          />

          {isManager && !["COMPLETED", "CANCELLED"].includes(request.status) && (
            <section className="maintenance-section" aria-labelledby="team-heading">
              <h3 id="team-heading">Team</h3>
              <div className="maintenance-assignment-control">
                <label className="maintenance-field">
                  <span>Routed to</span>
                  <select
                    aria-label="Team for this request"
                    value={teamChoice}
                    onChange={(event) => setTeamChoice(event.target.value)}
                    disabled={busy}
                  >
                    <option value="">Manager queue (no team)</option>
                    {teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
                  </select>
                </label>
                <button
                  type="button"
                  className="button"
                  disabled={busy || teamChoice === (request.team_id ? String(request.team_id) : "")}
                  onClick={() => void runTeamAction("move")}
                >
                  Move request
                </button>
              </div>
            </section>
          )}

          {isManager && (
            <section className="maintenance-section" aria-labelledby="assignment-heading">
              <h3 id="assignment-heading">Assignment</h3>
              {request.current_assignment ? (
                <p className="maintenance-assignee">
                  <UserRound size={16} aria-hidden="true" />
                  <span><strong>{request.current_assignment.staff_name}</strong><small>Assigned {dateLabel(request.current_assignment.assigned_at)}</small></span>
                </p>
              ) : (
                <p className="maintenance-muted">No staff member is assigned.</p>
              )}
              {eligibleForAssignment && (
                <div className="maintenance-assignment-control">
                  <label className="maintenance-field">
                    <span>{request.current_assignment ? "Choose a replacement" : "Assign to staff"}</span>
                    <select
                      aria-label="Eligible maintenance staff"
                      value={selectedStaffId}
                      onChange={(event) => setSelectedStaffId(event.target.value)}
                      disabled={busy || eligibleStaff.length === 0}
                    >
                      <option value="">Select an active staff member</option>
                      {eligibleStaff.map((member) => (
                        <option key={member.id} value={member.id}>{member.full_name}</option>
                      ))}
                    </select>
                  </label>
                  {eligibleStaffError && <p className="maintenance-inline-error" role="alert">{eligibleStaffError}</p>}
                  {!eligibleStaffError && eligibleStaff.length === 0 && <p className="maintenance-muted">No active staff members are available in this organization.</p>}
                  <button
                    className="maintenance-button maintenance-button-primary"
                    type="button"
                    onClick={() => selectedStaff && setConfirmation({ type: "assign", membershipId: selectedStaff.id })}
                    disabled={
                      busy ||
                      !selectedStaff ||
                      selectedStaff.id === request.current_assignment?.staff_membership_id
                    }
                  >
                    {request.current_assignment ? "Review reassignment" : "Review assignment"}
                  </button>
                  {request.status === "ASSIGNED" && request.current_assignment && (
                    <button
                      className="maintenance-button"
                      type="button"
                      onClick={() => setConfirmation({ type: "unassign" })}
                      disabled={busy}
                    >
                      Unassign request
                    </button>
                  )}
                </div>
              )}
              {request.assignment_history.length > 0 && (
                <ol className="maintenance-history-list">
                  {request.assignment_history.map((assignment) => (
                    <li key={assignment.id}>
                      <strong>{assignment.staff_name}</strong>
                      <span>{assignment.ended_at ? "Previous assignment" : "Current assignment"} · {dateLabel(assignment.assigned_at)}</span>
                      <small>Assigned by {assignment.assigned_by_name}</small>
                    </li>
                  ))}
                </ol>
              )}
            </section>
          )}

          {isStaff &&
            request.current_assignment !== null &&
            !["COMPLETED", "CANCELLED"].includes(request.status) && (
            <section className="maintenance-section" aria-labelledby="work-actions-heading">
              <h3 id="work-actions-heading">Work actions</h3>
              <div className="maintenance-action-list">
                {currentStatus === "ASSIGNED" && (
                  <button className="maintenance-button maintenance-button-primary" type="button" onClick={() => void runAction("start")} disabled={busy}>
                    {busy ? "Saving…" : "Start work"}
                  </button>
                )}
                {currentStatus === "IN_PROGRESS" && (
                  <>
                    <button className="maintenance-button" type="button" onClick={() => setHoldFormOpen((value) => !value)} disabled={busy}>
                      Put on hold
                    </button>
                    <button className="maintenance-button maintenance-button-primary" type="button" onClick={() => setConfirmation({ type: "complete" })} disabled={busy}>
                      Complete work
                    </button>
                  </>
                )}
                {currentStatus === "ON_HOLD" && (
                  <button className="maintenance-button maintenance-button-primary" type="button" onClick={() => void runAction("resume")} disabled={busy}>
                    {busy ? "Saving…" : "Resume work"}
                  </button>
                )}
                {canCancel && (
                  <button className="maintenance-button maintenance-button-danger" type="button" onClick={() => setConfirmation({ type: "cancel" })} disabled={busy}>
                    Cancel request
                  </button>
                )}
              </div>
              {holdFormOpen && currentStatus === "IN_PROGRESS" && (
                <form
                  className="maintenance-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    if (holdNote.trim()) void runAction("hold", holdNote.trim());
                  }}
                >
                  <label className="maintenance-field">
                    <span>Reason for hold <strong aria-hidden="true">*</strong></span>
                    <textarea
                      required
                      maxLength={1000}
                      value={holdNote}
                      onChange={(event) => setHoldNote(event.target.value)}
                      rows={3}
                    />
                  </label>
                  <div className="maintenance-action-list">
                    <button className="maintenance-button maintenance-button-primary" type="submit" disabled={busy || !holdNote.trim()}>
                      {busy ? "Saving…" : "Save hold"}
                    </button>
                    <button className="maintenance-button" type="button" onClick={() => setHoldFormOpen(false)} disabled={busy}>Keep working</button>
                  </div>
                </form>
              )}
              {["OPEN", "COMPLETED", "CANCELLED"].includes(currentStatus) && (
                <p className="maintenance-muted">No work actions are available for this status.</p>
              )}
            </section>
          )}

          <section className="maintenance-section" aria-labelledby="work-notes-heading">
            <h3 id="work-notes-heading">Work notes</h3>
            {request.work_notes.length === 0 ? (
              <p className="maintenance-muted">No work notes have been recorded.</p>
            ) : (
              <ol className="maintenance-note-list">
                {request.work_notes.map((item: WorkNote) => (
                  <li key={item.id}>
                    <p>{item.note}</p>
                    <span>{item.author_name} · {dateLabel(item.created_at)}</span>
                  </li>
                ))}
              </ol>
            )}
            {isStaff && !["COMPLETED", "CANCELLED"].includes(request.status) && (
              <form className="maintenance-form" onSubmit={(event) => void submitWorkNote(event)}>
                <label className="maintenance-field">
                  <span>Add a work note <strong aria-hidden="true">*</strong></span>
                  <textarea
                    required
                    minLength={1}
                    maxLength={4000}
                    value={workNote}
                    onChange={(event) => {
                      setWorkNote(event.target.value);
                      setNoteError("");
                    }}
                    placeholder="Record work completed, findings, or parts needed"
                    rows={3}
                    aria-describedby={noteError ? "work-note-error" : undefined}
                  />
                </label>
                {noteError && <p id="work-note-error" className="maintenance-inline-error" role="alert">{noteError}</p>}
                <button className="maintenance-button maintenance-button-primary" type="submit" disabled={noteBusy || !workNote.trim()}>
                  {noteBusy ? "Saving note…" : "Add note"}
                </button>
              </form>
            )}
          </section>
        </div>

        <MaintenanceTimeline request={request} />
      </div>

      <AccessibleDialog
        confirmation={confirmation}
        request={request}
        selectedStaff={selectedStaff}
        note={dialogNote}
        setNote={setDialogNote}
        busy={busy}
        error={actionError}
        onClose={() => {
          if (!busy) {
            setConfirmation(null);
            setDialogNote("");
            setActionError("");
          }
        }}
        onConfirm={() => void confirmAction()}
      />
    </section>
  );
}

export function MaintenanceWorkflows({
  role,
  membership,
}: {
  role: WorkRole;
  membership: OrganizationAccessMembership;
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const [status, setStatus] = useState<RequestFilter>("ALL");
  const [priority, setPriority] = useState<PriorityFilter>("ALL");
  const [workView, setWorkView] = useState<StaffWorkView>("active");
  const [teamFilter, setTeamFilter] = useState("");
  const [teams, setTeams] = useState<{ id: number; name: string }[]>([]);
  const [categoryDraft, setCategoryDraft] = useState("");
  const [category, setCategory] = useState("");
  const [assignedStaffId, setAssignedStaffId] = useState("");
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [roomIdDraft, setRoomIdDraft] = useState("");
  const [roomId, setRoomId] = useState<number | undefined>();
  const [assetIdDraft, setAssetIdDraft] = useState("");
  const [assetId, setAssetId] = useState<number | undefined>();
  const [completedFromDraft, setCompletedFromDraft] = useState("");
  const [completedFrom, setCompletedFrom] = useState("");
  const [completedToDraft, setCompletedToDraft] = useState("");
  const [completedTo, setCompletedTo] = useState("");
  const [filterError, setFilterError] = useState("");
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [selectedRequestId, setSelectedRequestId] = useState<number | null>(null);
  const [detailVersion, setDetailVersion] = useState(0);
  const [detailState, setDetailState] = useState<
    | { status: "idle" | "loading" }
    | { status: "error"; message: string }
    | { status: "loaded"; data: MaintenanceRequestDetails }
  >({ status: "idle" });
  const [members, setMembers] = useState<OrganizationMember[]>([]);
  const [memberError, setMemberError] = useState("");
  const [memberRetry, setMemberRetry] = useState(0);
  const queue = useWorkQueue(
    membership.organization_id,
    role,
    status,
    priority,
    category,
    assignedStaffId,
    workView,
    search,
    roomId,
    assetId,
    completedFrom ? dateBoundary(completedFrom, false) : "",
    completedTo ? dateBoundary(completedTo, true) : "",
    offset,
    refresh,
    teamFilter,
  );
  const data = queue.state.status === "loaded" ? queue.state.data : null;

  useEffect(() => {
    if (role !== "MANAGER") return;
    const token = getAccessToken();
    if (!token) return;
    const controller = new AbortController();
    listTeams(token, membership.organization_id, controller.signal)
      .then((overview) => setTeams(overview.teams.filter((team) => team.is_active).map(({ id, name }) => ({ id, name }))))
      .catch(() => {
        // Teams are optional; the queue works without them.
      });
    return () => controller.abort();
  }, [getAccessToken, membership.organization_id, role]);
  const eligibleStaff = useMemo(
    () => members.filter(
      (member) =>
        member.role === "STAFF" &&
        member.status === "ACTIVE" &&
        member.user_is_active,
    ),
    [members],
  );

  useEffect(() => {
    if (role !== "MANAGER") return;
    const controller = new AbortController();
    setMemberError("");
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }
    listOrganizationMembers(membership.organization_id, token, controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setMembers(items);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          invalidateSession();
          return;
        }
        setMemberError(errorMessage(error, "Harbour could not load eligible staff."));
      });
    return () => controller.abort();
  }, [getAccessToken, invalidateSession, memberRetry, membership.organization_id, role]);

  useEffect(() => {
    if (selectedRequestId === null) {
      setDetailState({ status: "idle" });
      return;
    }
    const controller = new AbortController();
    setDetailState({ status: "loading" });
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }
    getMaintenanceRequest(
      membership.organization_id,
      selectedRequestId,
      token,
      controller.signal,
    )
      .then((detail) => {
        if (!controller.signal.aborted) setDetailState({ status: "loaded", data: detail });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          invalidateSession();
          return;
        }
        setDetailState({
          status: "error",
          message: errorMessage(error, "This request could not be opened."),
        });
      });
    return () => controller.abort();
  }, [
    detailVersion,
    getAccessToken,
    invalidateSession,
    membership.organization_id,
    selectedRequestId,
  ]);

  const pageCount = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;
  const currentPage = data ? Math.floor(data.offset / data.limit) + 1 : 1;
  const detail = detailState.status === "loaded" ? detailState.data : null;

  function changeStatus(value: string) {
    setStatus(value as RequestFilter);
    setOffset(0);
  }

  function changePriority(value: string) {
    setPriority(value as PriorityFilter);
    setOffset(0);
  }

  function changedCategory(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setCategory(categoryDraft.trim());
    setOffset(0);
  }

  function applyExtendedFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const room = roomIdDraft.trim() ? Number(roomIdDraft) : undefined;
    const asset = assetIdDraft.trim() ? Number(assetIdDraft) : undefined;
    if ((room !== undefined && (!Number.isInteger(room) || room < 1)) ||
      (asset !== undefined && (!Number.isInteger(asset) || asset < 1))) {
      setFilterError("Room and asset IDs must be positive whole numbers.");
      return;
    }
    if (completedFromDraft && completedToDraft && completedFromDraft > completedToDraft) {
      setFilterError("The completion start date must be on or before the end date.");
      return;
    }
    setFilterError("");
    setSearch(searchDraft.trim());
    setRoomId(room);
    setAssetId(asset);
    setCompletedFrom(completedFromDraft);
    setCompletedTo(completedToDraft);
    setOffset(0);
  }

  function changeWorkView(view: StaffWorkView) {
    setWorkView(view);
    setStatus("ALL");
    setOffset(0);
    setFilterError("");
  }

  function updateRequest(updated: MaintenanceRequestDetails) {
    setDetailState({ status: "loaded", data: updated });
    setRefresh((value) => value + 1);
  }

  return (
    <WorkFrame role={role} organizationName={membership.organization_name}>
      {detailState.status === "loading" && (
        <>
          <button className="maintenance-back" type="button" onClick={() => setSelectedRequestId(null)}>
            <ArrowLeft size={15} aria-hidden="true" /> Back to work queue
          </button>
          <QueueLoading />
        </>
      )}
      {detailState.status === "error" && (
        <div className="maintenance-detail-error">
          <QueueError message={detailState.message} retry={() => setDetailVersion((value) => value + 1)} />
          <button className="maintenance-back" type="button" onClick={() => setSelectedRequestId(null)}>
            <ArrowLeft size={15} aria-hidden="true" /> Back to work queue
          </button>
        </div>
      )}
      {detail && (
        <DetailPanel
          role={role}
          request={detail}
          teams={teams}
          eligibleStaff={eligibleStaff}
          eligibleStaffError={memberError}
          onBack={() => setSelectedRequestId(null)}
          onMutated={updateRequest}
          onUnavailable={(message) => setDetailState({ status: "error", message })}
        />
      )}
      {selectedRequestId === null && (
        <>
          {role === "STAFF" && (
            <div className="maintenance-work-tabs" role="group" aria-label="My maintenance work">
              <button
                type="button"
                aria-pressed={workView === "active"}
                onClick={() => changeWorkView("active")}
              >
                Active work
              </button>
              <button
                type="button"
                aria-pressed={workView === "history"}
                onClick={() => changeWorkView("history")}
              >
                Completed history
              </button>
              <button
                type="button"
                aria-pressed={workView === "team"}
                onClick={() => changeWorkView("team")}
              >
                Team queue
              </button>
            </div>
          )}
          <section className="maintenance-queue-toolbar" aria-label="Maintenance queue filters">
            <div className="maintenance-queue-summary">
              <span className="maintenance-queue-icon"><ClipboardList size={18} aria-hidden="true" /></span>
              <div>
                <strong>
                  {role === "MANAGER"
                    ? "Organization requests"
                    : workView === "history"
                      ? "Completed assignment history"
                      : workView === "team"
                        ? "Team queue"
                        : "Active assignments"}
                </strong>
                <small>
                  {data
                    ? `${data.total.toLocaleString()} ${data.total === 1 ? "request" : "requests"} match these filters`
                    : "Filtered and counted by the server"}
                </small>
              </div>
            </div>
            <button
              className="maintenance-button"
              type="button"
              onClick={() => setRefresh((value) => value + 1)}
              disabled={queue.state.status === "loading"}
            >
              <RefreshCw size={14} aria-hidden="true" /> Refresh queue
            </button>
          </section>
          <div className="maintenance-filters">
            <label className="maintenance-field">
              <span>Status</span>
              <select value={status} onChange={(event) => changeStatus(event.target.value)}>
                <option value="ALL">{role === "STAFF" && workView === "history" ? "All history" : "All statuses"}</option>
                {(role === "STAFF"
                  ? workView === "history"
                    ? ["COMPLETED", "CANCELLED"] as RequestStatus[]
                    : workView === "team"
                      ? ["OPEN"] as RequestStatus[]
                      : ["ASSIGNED", "IN_PROGRESS", "ON_HOLD"] as RequestStatus[]
                  : statuses
                ).map((value) => <option key={value} value={value}>{statusLabel(value)}</option>)}
              </select>
            </label>
            <label className="maintenance-field">
              <span>Priority</span>
              <select value={priority} onChange={(event) => changePriority(event.target.value)}>
                <option value="ALL">All priorities</option>
                {priorities.map((value) => <option key={value} value={value}>{priorityLabel(value)}</option>)}
              </select>
            </label>
            {role === "MANAGER" && (
              <>
                <label className="maintenance-field">
                  <span>Team</span>
                  <select
                    value={teamFilter}
                    onChange={(event) => {
                      setTeamFilter(event.target.value);
                      setOffset(0);
                    }}
                    aria-label="Filter by team"
                  >
                    <option value="">All teams</option>
                    <option value="none">Manager queue (no team)</option>
                    {teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
                  </select>
                </label>
                <label className="maintenance-field">
                  <span>Assigned staff</span>
                  <select
                    value={assignedStaffId}
                    onChange={(event) => {
                      setAssignedStaffId(event.target.value);
                      setOffset(0);
                    }}
                    aria-label="Filter by assigned staff"
                  >
                    <option value="">All staff</option>
                    {eligibleStaff.map((member) => <option key={member.id} value={member.id}>{member.full_name}</option>)}
                  </select>
                </label>
                <form className="maintenance-field maintenance-category-filter" onSubmit={changedCategory}>
                  <label htmlFor="request-category-filter">Category</label>
                  <div>
                    <input
                      id="request-category-filter"
                      value={categoryDraft}
                      onChange={(event) => setCategoryDraft(event.target.value)}
                      maxLength={80}
                      placeholder="e.g. Plumbing"
                    />
                    <button className="maintenance-button" type="submit">Apply</button>
                  </div>
                </form>
              </>
            )}
          </div>
          <form className="maintenance-filters maintenance-extended-filters" onSubmit={applyExtendedFilters}>
            <label className="maintenance-field" htmlFor="maintenance-search">
              <span>Search</span>
              <input
                id="maintenance-search"
                type="search"
                maxLength={120}
                value={searchDraft}
                onChange={(event) => setSearchDraft(event.target.value)}
                placeholder="Title, description, category"
              />
            </label>
            <label className="maintenance-field" htmlFor="maintenance-room-filter">
              <span>Room ID</span>
              <input
                id="maintenance-room-filter"
                type="number"
                min="1"
                step="1"
                value={roomIdDraft}
                onChange={(event) => setRoomIdDraft(event.target.value)}
              />
            </label>
            <label className="maintenance-field" htmlFor="maintenance-asset-filter">
              <span>Asset ID</span>
              <input
                id="maintenance-asset-filter"
                type="number"
                min="1"
                step="1"
                value={assetIdDraft}
                onChange={(event) => setAssetIdDraft(event.target.value)}
              />
            </label>
            {role === "STAFF" && workView === "history" && (
              <>
                <label className="maintenance-field" htmlFor="maintenance-completed-from">
                  <span>Completed from</span>
                  <input
                    id="maintenance-completed-from"
                    type="date"
                    value={completedFromDraft}
                    max={completedToDraft || undefined}
                    onChange={(event) => setCompletedFromDraft(event.target.value)}
                  />
                </label>
                <label className="maintenance-field" htmlFor="maintenance-completed-to">
                  <span>Completed to</span>
                  <input
                    id="maintenance-completed-to"
                    type="date"
                    value={completedToDraft}
                    min={completedFromDraft || undefined}
                    onChange={(event) => setCompletedToDraft(event.target.value)}
                  />
                </label>
              </>
            )}
            <button className="maintenance-button" type="submit">Apply filters</button>
          </form>
          {filterError && <p className="maintenance-inline-error" role="alert">{filterError}</p>}
          {role === "MANAGER" && memberError && (
            <div className="maintenance-member-error" role="alert">
              <span>{memberError}</span>
              <button type="button" onClick={() => setMemberRetry((value) => value + 1)}>Retry staff list</button>
            </div>
          )}
          {queue.state.status === "loading" && <QueueLoading />}
          {queue.state.status === "error" && <QueueError message={queue.state.message} retry={queue.retry} />}
          {data && (
            <section className="dashboard-panel maintenance-queue-panel" aria-labelledby="maintenance-queue-heading">
              <div className="dashboard-panel-heading">
                <div>
                  <h2 id="maintenance-queue-heading">{role === "MANAGER" ? "Maintenance queue" : workView === "team" ? "Waiting in your team queue" : "Work assigned to you"}</h2>
                  <p>{role === "MANAGER" ? "Select a request to review or manage its assignment." : "Only requests authorized for your active staff membership are listed."}</p>
                </div>
                <span className="panel-heading-mark"><CheckCircle2 size={16} aria-hidden="true" /></span>
              </div>
              {data.items.length === 0 ? (
                <div className="dashboard-empty">
                  <span className="dashboard-empty-icon"><ClipboardList size={20} aria-hidden="true" /></span>
                  <h3>{role === "MANAGER" ? "No requests match these filters" : workView === "team" ? "Nothing is waiting in your team queue" : "No work is assigned to you"}</h3>
                  <p>{role === "MANAGER" ? "Adjust the filters or check back when requests are created." : "A manager can assign work to your active staff membership."}</p>
                </div>
              ) : (
                <div className="dashboard-table-wrap">
                  <table className="dashboard-table maintenance-queue-table">
                    <caption className="visually-hidden">
                      {role === "MANAGER" ? "Organization maintenance request queue" : workView === "team" ? "Unassigned requests in your team queue" : "Maintenance requests assigned to you"}
                    </caption>
                    <thead>
                      <tr>
                        <th scope="col">Request</th>
                        <th scope="col">Location</th>
                        <th scope="col">Priority</th>
                        <th scope="col">Status</th>
                        {role === "STAFF" && workView === "history" && <th scope="col">Completed</th>}
                        <th scope="col">{role === "MANAGER" ? "Assignee" : "Assigned"}</th>
                        <th scope="col">Created</th>
                        <th scope="col">Updated</th>
                        <th scope="col"><span className="visually-hidden">Open</span></th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.items.map((request) => (
                        <tr key={request.id}>
                          <td data-label="Request">
                            <strong>{request.title}</strong>
                            <span className="table-secondary">#{request.id} · {request.category}{request.team_name ? ` · Team: ${request.team_name}` : ""}</span>
                          </td>
                          <td data-label="Location"><span className="table-secondary">{requestLocation(request)}</span></td>
                          <td data-label="Priority"><span className={`priority-label priority-${request.priority.toLowerCase()}`}>{priorityLabel(request.priority)}</span></td>
                          <td data-label="Status"><span className={`status-label status-${request.status.toLowerCase()}`}>{statusLabel(request.status)}</span></td>
                          {role === "STAFF" && workView === "history" && (
                            <td data-label="Completed">
                              <time dateTime={request.completed_at ?? undefined}>
                                {dateLabel(request.completed_at)}
                              </time>
                            </td>
                          )}
                          <td data-label={role === "MANAGER" ? "Assignee" : "Assigned"}>
                            <span className="table-secondary">
                              {role === "MANAGER"
                                ? request.current_assignment?.staff_name ?? "Unassigned"
                                : request.current_assignment?.assigned_at
                                  ? dateLabel(request.current_assignment.assigned_at)
                                  : workView === "team"
                                    ? "Not yet — claim it"
                                    : "Date unavailable"}
                            </span>
                          </td>
                          <td data-label="Created"><time dateTime={request.created_at}>{dateLabel(request.created_at)}</time></td>
                          <td data-label="Updated"><time dateTime={request.updated_at}>{dateLabel(request.updated_at)}</time></td>
                          <td data-label="Open">
                            <button className="maintenance-open-request" type="button" onClick={() => setSelectedRequestId(request.id)}>
                              Open <ArrowUpRight size={14} aria-hidden="true" />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <div className="dashboard-pagination" aria-label="Maintenance request pagination">
                <span>
                  {data.total === 0
                    ? "No matching requests"
                    : `Showing ${data.offset + 1}–${Math.min(data.offset + data.items.length, data.total)} of ${data.total}`}
                </span>
                <div>
                  <button
                    type="button"
                    onClick={() => setOffset((value) => Math.max(0, value - data.limit))}
                    disabled={offset === 0 || queue.state.status !== "loaded"}
                    aria-label="Previous page"
                  >
                    <ArrowDownRight className="pagination-previous" size={15} aria-hidden="true" /> Previous
                  </button>
                  <span>Page {currentPage} of {pageCount}</span>
                  <button
                    type="button"
                    onClick={() => setOffset((value) => Math.min((pageCount - 1) * data.limit, value + data.limit))}
                    disabled={currentPage >= pageCount || queue.state.status !== "loaded"}
                    aria-label="Next page"
                  >
                    Next <ArrowUpRight size={15} aria-hidden="true" />
                  </button>
                </div>
              </div>
            </section>
          )}
          <p className="dashboard-footnote">
            {role === "MANAGER"
              ? "Every request and staff option is scoped to the active organization by the API."
              : workView === "history"
                ? "Historical assignments are read-only; completion dates and request history come from the server."
                : workView === "team"
                  ? "Only jobs for your teams inside your working area are listed. Claim one to make it yours."
                  : "Active assignments and request details are restricted to your staff membership."}
          </p>
        </>
      )}
    </WorkFrame>
  );
}
