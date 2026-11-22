import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import {
  AlertCircle,
  ArrowLeft,
  ArrowDownRight,
  ArrowUpRight,
  Building2,
  CheckCircle2,
  Clock3,
  ClipboardList,
  RefreshCw,
  Search,
  ShieldCheck,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  createMaintenanceRequest,
  getMaintenanceRequest,
  listMaintenanceRequests,
  listPlatformOrganizations,
  transitionMaintenanceRequest,
} from "../lib/api";
import type {
  MaintenanceRequestDetails,
  MaintenanceRequestSummary,
  OrganizationAccessMembership,
  OrganizationSummary,
  Priority,
  RequestStatus,
} from "../types/api";
import { MaintenanceAttachments } from "../components/MaintenanceAttachments";
import { MaintenanceTimeline } from "../components/MaintenanceTimeline";
import { MaintenanceWorkflows } from "./MaintenanceWorkflows";
import { PhaseNineWorkflows } from "./PhaseNineWorkflows";
import type { ManagerWidget } from "../types/api";

type OrganizationRole = "RESIDENT" | "STAFF" | "MANAGER";
type DashboardState<T> =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "loaded"; data: T };

interface RequestBoard {
  requests: MaintenanceRequestSummary[];
  requestListTotal: number;
  requestListLimit: number;
  requestListOffset: number;
  statusCounts: Partial<Record<RequestStatus, number>>;
  priorityCounts: Partial<Record<Priority, number>>;
  total: number;
}

interface PlatformBoard {
  organizations: OrganizationSummary[];
  total: number;
  limit: number;
  offset: number;
}

const ALL_STATUSES: RequestStatus[] = [
  "OPEN",
  "ASSIGNED",
  "IN_PROGRESS",
  "ON_HOLD",
  "COMPLETED",
  "CANCELLED",
];

const ROLE_COPY: Record<
  OrganizationRole,
  { title: string; description: string; eyebrow: string }
> = {
  RESIDENT: {
    title: "Your home, in view.",
    description: "Follow the maintenance requests you’ve raised with your organization.",
    eyebrow: "RESIDENT WORKSPACE",
  },
  STAFF: {
    title: "Your work, in view.",
    description: "A focused queue of maintenance requests currently assigned to you.",
    eyebrow: "MAINTENANCE WORKSPACE",
  },
  MANAGER: {
    title: "A clearer view of the work.",
    description: "See maintenance activity across the organization you manage.",
    eyebrow: "ORGANIZATION OPERATIONS",
  },
};

const ROLE_STATUS_FILTERS: Record<OrganizationRole, RequestStatus[]> = {
  RESIDENT: ALL_STATUSES,
  STAFF: ["ASSIGNED", "IN_PROGRESS", "ON_HOLD"],
  MANAGER: ALL_STATUSES,
};

async function loadRequestBoard(
  organizationId: number,
  role: OrganizationRole,
  token: string,
  signal: AbortSignal,
  statusGroup: "active" | "completed" | "cancelled" | undefined,
  search: string | undefined,
  offset: number,
): Promise<RequestBoard> {
  const statuses = ROLE_STATUS_FILTERS[role];
  const statusResponses = await Promise.all(
    statuses.map((status) =>
      listMaintenanceRequests(organizationId, token, {
        status,
        limit: 1,
        signal,
      }),
    ),
  );
  const requestResponse = await listMaintenanceRequests(organizationId, token, {
    ...(statusGroup ? { statusGroup } : {}),
    ...(search ? { search } : {}),
    limit: 10,
    offset,
    sort: "updated_desc",
    signal,
  });
  const statusCounts = Object.fromEntries(
    statuses.map((status, index) => [status, statusResponses[index]?.total ?? 0]),
  ) as Partial<Record<RequestStatus, number>>;
  const total = statuses.reduce((sum, status) => sum + (statusCounts[status] ?? 0), 0);

  if (role !== "MANAGER") {
    return {
      requests: requestResponse.items,
      requestListTotal: requestResponse.total,
      requestListLimit: requestResponse.limit,
      requestListOffset: requestResponse.offset,
      statusCounts,
      priorityCounts: {},
      total,
    };
  }

  const [high, urgent] = await Promise.all([
    listMaintenanceRequests(organizationId, token, {
      priority: "HIGH",
      limit: 1,
      signal,
    }),
    listMaintenanceRequests(organizationId, token, {
      priority: "URGENT",
      limit: 1,
      signal,
    }),
  ]);
  return {
    requests: requestResponse.items,
    requestListTotal: requestResponse.total,
    requestListLimit: requestResponse.limit,
    requestListOffset: requestResponse.offset,
    statusCounts,
    priorityCounts: { HIGH: high.total, URGENT: urgent.total },
    total,
  };
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date unavailable";
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(date);
}

function statusLabel(status: RequestStatus): string {
  return status.replaceAll("_", " ").toLowerCase().replace(/^\w/, (letter) => letter.toUpperCase());
}

function priorityLabel(priority: Priority): string {
  return priority.toLowerCase().replace(/^\w/, (letter) => letter.toUpperCase());
}

function resourceContext(request: MaintenanceRequestSummary): string {
  const parts: string[] = [];
  if (request.room_id !== null) parts.push(request.room_name ?? `Room #${request.room_id}`);
  if (request.asset_id !== null) parts.push(request.asset_name ?? `Asset #${request.asset_id}`);
  return parts.length ? parts.join(" · ") : "Location not specified";
}

function useRequestBoard(
  organizationId: number,
  role: OrganizationRole,
  statusGroup?: "active" | "completed" | "cancelled",
  search?: string,
  offset = 0,
): { state: DashboardState<RequestBoard>; retry: () => void } {
  const { getAccessToken, invalidateSession } = useAuth();
  const [state, setState] = useState<DashboardState<RequestBoard>>({ status: "loading" });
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

    loadRequestBoard(
      organizationId,
      role,
      token,
      controller.signal,
      statusGroup,
      search,
      offset,
    )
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
          message:
            error instanceof Error
              ? error.message
              : "Harbour could not load this maintenance view.",
        });
      });

    return () => controller.abort();
  }, [
    getAccessToken,
    invalidateSession,
    offset,
    organizationId,
    retryCount,
    role,
    search,
    statusGroup,
  ]);

  return { state, retry };
}

function usePlatformBoard(
  page: number,
): { state: DashboardState<PlatformBoard>; retry: () => void } {
  const { getAccessToken, invalidateSession, user } = useAuth();
  const [state, setState] = useState<DashboardState<PlatformBoard>>({ status: "loading" });
  const [retryCount, setRetryCount] = useState(0);
  const retry = useCallback(() => setRetryCount((value) => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading" });
    if (!user?.is_platform_admin) {
      setState({ status: "error", message: "Platform administrator access is required." });
      return () => controller.abort();
    }
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }

    const limit = 20;
    listPlatformOrganizations(token, {
      limit,
      offset: page * limit,
      signal: controller.signal,
    })
      .then((response) => {
        if (!controller.signal.aborted) {
          setState({
            status: "loaded",
            data: {
              organizations: response.items,
              total: response.total,
              limit: response.limit,
              offset: response.offset,
            },
          });
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          invalidateSession();
          return;
        }
        setState({
          status: "error",
          message:
            error instanceof Error
              ? error.message
              : "Harbour could not load the organization directory.",
        });
      });

    return () => controller.abort();
  }, [getAccessToken, invalidateSession, page, retryCount, user?.is_platform_admin]);

  return { state, retry };
}

function LoadingPanel({ label }: { label: string }) {
  return (
    <section className="dashboard-loading" aria-label={label} aria-busy="true">
      <span className="dashboard-skeleton dashboard-skeleton-heading" />
      <span className="dashboard-skeleton dashboard-skeleton-copy" />
      <div className="dashboard-skeleton-grid">
        <span className="dashboard-skeleton" />
        <span className="dashboard-skeleton" />
        <span className="dashboard-skeleton" />
      </div>
      <span className="dashboard-skeleton dashboard-skeleton-table" />
    </section>
  );
}

function RequestTable({
  requests,
  emptyTitle,
  emptyDescription,
  onOpen,
}: {
  requests: MaintenanceRequestSummary[];
  emptyTitle: string;
  emptyDescription: string;
  onOpen?: (requestId: number) => void;
}) {
  if (requests.length === 0) {
    return (
      <div className="dashboard-empty">
        <span className="dashboard-empty-icon"><ClipboardList size={20} aria-hidden="true" /></span>
        <h3>{emptyTitle}</h3>
        <p>{emptyDescription}</p>
      </div>
    );
  }

  return (
    <div className="dashboard-table-wrap">
      <table className="dashboard-table">
        <caption className="visually-hidden">Maintenance requests visible to your account</caption>
        <thead>
          <tr><th scope="col">Request</th><th scope="col">Location</th><th scope="col">Priority</th><th scope="col">Status</th><th scope="col">Created</th></tr>
        </thead>
        <tbody>
          {requests.map((request) => (
            <tr key={request.id}>
              <td data-label="Request">
                <strong>{request.title}</strong>
                <span className="table-secondary">{request.category}</span>
                {onOpen && (
                  <button
                    className="maintenance-open-request resident-open-request"
                    type="button"
                    onClick={() => onOpen(request.id)}
                  >
                    View request <ArrowUpRight size={14} aria-hidden="true" />
                  </button>
                )}
              </td>
              <td data-label="Location"><span className="table-secondary">{resourceContext(request)}</span></td>
              <td data-label="Priority"><span className={`priority-label priority-${request.priority.toLowerCase()}`}>{priorityLabel(request.priority)}</span></td>
              <td data-label="Status"><span className={`status-label status-${request.status.toLowerCase()}`}>{statusLabel(request.status)}</span></td>
              <td data-label="Created"><time dateTime={request.created_at}>{formatDate(request.created_at)}</time></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CountCard({
  label,
  value,
  icon,
  tone = "sage",
  note,
}: {
  label: string;
  value: number;
  icon: ReactNode;
  tone?: "sage" | "amber" | "blue";
  note: string;
}) {
  return (
    <article className={`dashboard-count-card count-${tone}`}>
      <div className="count-card-top"><span>{label}</span><i aria-hidden="true">{icon}</i></div>
      <strong>{value.toLocaleString()}</strong>
      <small>{note}</small>
    </article>
  );
}

function DashboardError({
  message,
  retry,
}: {
  message: string;
  retry: () => void;
}) {
  return (
    <div className="dashboard-error" role="alert">
      <AlertCircle size={19} aria-hidden="true" />
      <div><strong>We couldn’t load this dashboard.</strong><p>{message}</p></div>
      <button className="dashboard-retry" type="button" onClick={retry}><RefreshCw size={15} aria-hidden="true" /> Retry</button>
    </div>
  );
}

function ResidentDashboard({
  membership,
  view,
  residentWidgets,
}: {
  membership: OrganizationAccessMembership;
  view?: "spaces" | "information";
  residentWidgets?: string[];
}) {
  if (view) {
    return (
      <PhaseNineWorkflows
        role="RESIDENT"
        membership={membership}
        view={view}
        residentWidgets={residentWidgets}
      />
    );
  }
  return <ResidentMaintenanceDashboard membership={membership} />;
}

type ResidentRequestFilter = "all" | "active" | "completed" | "cancelled";

function ResidentMaintenanceDashboard({
  membership,
}: {
  membership: OrganizationAccessMembership;
}) {
  const [requestFilter, setRequestFilter] = useState<ResidentRequestFilter>("all");
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [requestOffset, setRequestOffset] = useState(0);
  const { state: board, retry } = useRequestBoard(
    membership.organization_id,
    "RESIDENT",
    requestFilter === "all" ? undefined : requestFilter,
    search || undefined,
    requestOffset,
  );
  const { getAccessToken, invalidateSession } = useAuth();
  const qrParams = new URLSearchParams(window.location.search);
  const qrOrganizationId = Number(qrParams.get("organization_id"));
  const qrTargetId = Number(qrParams.get("qr_target_id"));
  const qrTargetType = qrParams.get("qr_target_type");
  const qrTarget =
    qrOrganizationId === membership.organization_id &&
    Number.isInteger(qrTargetId) &&
    qrTargetId > 0 &&
    (qrTargetType === "ROOM" || qrTargetType === "ASSET")
      ? { id: qrTargetId, type: qrTargetType }
      : null;
  const [selectedRequestId, setSelectedRequestId] = useState<number | null>(null);
  const [detailVersion, setDetailVersion] = useState(0);
  const [detailState, setDetailState] = useState<
    | { status: "idle" | "loading" }
    | { status: "error"; message: string }
    | { status: "loaded"; data: MaintenanceRequestDetails }
  >({ status: "idle" });
  const [formOpen, setFormOpen] = useState(qrTarget !== null);
  const [inMyFlat, setInMyFlat] = useState(true);
  const [requestTitle, setRequestTitle] = useState("");
  const [requestCategory, setRequestCategory] = useState("General");
  const [requestDescription, setRequestDescription] = useState("");
  const [requestBusy, setRequestBusy] = useState(false);
  const [requestError, setRequestError] = useState("");
  const [requestNotice, setRequestNotice] = useState("");
  const [cancelBusy, setCancelBusy] = useState(false);
  const [cancelError, setCancelError] = useState("");
  const [cancelConfirm, setCancelConfirm] = useState(false);
  const detail = detailState.status === "loaded" ? detailState.data : null;
  const data = board.status === "loaded" ? board.data : null;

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
      .then((request) => {
        if (!controller.signal.aborted) {
          setDetailState({ status: "loaded", data: request });
        }
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        if (reason instanceof ApiError && reason.status === 401) {
          invalidateSession();
          return;
        }
        setDetailState({
          status: "error",
          message: reason instanceof Error
            ? reason.message
            : "Harbour couldn’t open this request.",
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

  async function submitRequest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const title = requestTitle.trim();
    const description = requestDescription.trim();
    const category = requestCategory.trim();
    if (!title || !description || !category) {
      setRequestError("Add a title, category, and description before submitting.");
      return;
    }
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setRequestBusy(true);
    setRequestError("");
    try {
      const created = await createMaintenanceRequest(
        membership.organization_id,
        {
          title,
          description,
          category,
          ...(qrTarget?.type === "ROOM" ? { room_id: qrTarget.id } : {}),
          ...(qrTarget?.type === "ASSET" ? { asset_id: qrTarget.id } : {}),
          ...(!qrTarget && inMyFlat && membership.home_room_id ? { room_id: membership.home_room_id } : {}),
        },
        token,
      );
      setRequestTitle("");
      setRequestDescription("");
      setRequestCategory("General");
      setFormOpen(false);
      setRequestFilter("all");
      setSearch("");
      setSearchDraft("");
      setRequestOffset(0);
      setRequestNotice(`Request #${created.id} was submitted.`);
      setSelectedRequestId(created.id);
      retry();
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
      } else {
        setRequestError(
          reason instanceof Error
            ? reason.message
            : "Harbour couldn’t submit this request.",
        );
      }
    } finally {
      setRequestBusy(false);
    }
  }

  async function cancelRequest() {
    if (!detail) return;
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    setCancelBusy(true);
    setCancelError("");
    try {
      const updated = await transitionMaintenanceRequest(
        detail.organization_id,
        detail.id,
        "cancel",
        token,
      );
      setDetailState({ status: "loaded", data: updated });
      setCancelConfirm(false);
      setRequestNotice(`Request #${detail.id} was cancelled.`);
      retry();
    } catch (reason: unknown) {
      if (reason instanceof ApiError && reason.status === 401) {
        invalidateSession();
      } else {
        setCancelError(
          reason instanceof Error
            ? reason.message
            : "Harbour couldn’t cancel this request.",
        );
      }
    } finally {
      setCancelBusy(false);
    }
  }

  return (
    <DashboardFrame
      role="RESIDENT"
      organizationName={membership.organization_name}
      title={ROLE_COPY.RESIDENT.title}
      description={ROLE_COPY.RESIDENT.description}
      action={selectedRequestId === null ? (
        <button
          className="button button-primary resident-new-request"
          type="button"
          onClick={() => {
            setFormOpen((open) => !open);
            setRequestError("");
          }}
        >
          {formOpen ? "Close form" : "New maintenance request"}
        </button>
      ) : null}
    >
      {requestNotice && (
        <p className="maintenance-success" role="status">{requestNotice}</p>
      )}
      {formOpen && selectedRequestId === null && (
        <form className="dashboard-panel resident-request-form" onSubmit={(event) => void submitRequest(event)}>
          <PanelHeading
            title={
              qrTarget
                ? `Report an issue for this ${qrTarget.type.toLowerCase()}`
                : "Report a maintenance issue"
            }
            detail={
              qrTarget
                ? `This request will be linked to the ${qrTarget.type.toLowerCase()} scanned from QR code #${qrTarget.id}.`
                : "Your request will be shared with this organization’s maintenance team."
            }
          />
          <div className="resident-request-fields">
            <label className="maintenance-field">
              <span>Request title <strong aria-hidden="true">*</strong></span>
              <input
                required
                maxLength={180}
                value={requestTitle}
                onChange={(event) => setRequestTitle(event.target.value)}
                placeholder="e.g. Laundry machine is leaking"
              />
            </label>
            <label className="maintenance-field">
              <span>Category <strong aria-hidden="true">*</strong></span>
              <select
                value={requestCategory}
                onChange={(event) => setRequestCategory(event.target.value)}
              >
                <option value="GENERAL">General</option>
                <option value="PLUMBING">Plumbing</option>
                <option value="ELECTRICAL">Electrical</option>
                <option value="APPLIANCE">Appliance</option>
                <option value="HVAC">Heating and cooling</option>
                <option value="CLEANING">Cleaning</option>
                <option value="SECURITY">Security</option>
                <option value="OTHER">Other</option>
              </select>
            </label>
            {!qrTarget && membership.home_room_id && (
              <label className="maintenance-field">
                <span>Where is it?</span>
                <select value={inMyFlat ? "flat" : "other"} onChange={(event) => setInMyFlat(event.target.value === "flat")}>
                  <option value="flat">In my flat ({membership.home_label ?? "my flat"})</option>
                  <option value="other">Somewhere else (describe below)</option>
                </select>
              </label>
            )}
            <label className="maintenance-field resident-request-description">
              <span>Describe the issue <strong aria-hidden="true">*</strong></span>
              <textarea
                required
                maxLength={5000}
                rows={4}
                value={requestDescription}
                onChange={(event) => setRequestDescription(event.target.value)}
                placeholder="Tell the team what happened and where they can find it."
              />
            </label>
          </div>
          {requestError && <p className="maintenance-inline-error" role="alert">{requestError}</p>}
          <button
            className="maintenance-button maintenance-button-primary"
            type="submit"
            disabled={requestBusy}
          >
            {requestBusy ? "Submitting request…" : "Submit request"}
          </button>
        </form>
      )}

      {selectedRequestId !== null && (
        <section className="resident-request-detail" aria-labelledby="resident-request-detail-title">
          <button
            className="maintenance-back"
            type="button"
            onClick={() => setSelectedRequestId(null)}
          >
            <ArrowLeft size={15} aria-hidden="true" /> Back to my requests
          </button>
          {detailState.status === "loading" && <LoadingPanel label="Loading request details" />}
          {detailState.status === "error" && (
            <DashboardError
              message={detailState.message}
              retry={() => setDetailVersion((version) => version + 1)}
            />
          )}
          {detail && (
            <>
              <header className="resident-request-detail-heading">
                <div>
                  <span className="maintenance-request-id">REQUEST #{detail.id}</span>
                  <h2 id="resident-request-detail-title">{detail.title}</h2>
                  <p>{detail.category} · {formatDate(detail.created_at)}</p>
                </div>
                <span className={`status-label status-${detail.status.toLowerCase()}`}>
                  {statusLabel(detail.status)}
                </span>
              </header>
              <p className="resident-request-description">{detail.description}</p>
              <dl className="maintenance-facts resident-request-facts">
                <div><dt>Created</dt><dd>{formatDate(detail.created_at)}</dd></div>
                <div><dt>Location</dt><dd>{resourceContext(detail)}</dd></div>
                {detail.completed_at && (
                  <div><dt>Completed</dt><dd>{formatDate(detail.completed_at)}</dd></div>
                )}
              </dl>
              {["OPEN", "ASSIGNED"].includes(detail.status) && (
                <section className="resident-cancel-request" aria-label="Cancel maintenance request">
                  {!cancelConfirm ? (
                    <button
                      className="maintenance-button maintenance-button-danger"
                      type="button"
                      onClick={() => {
                        setCancelError("");
                        setCancelConfirm(true);
                      }}
                    >
                      Cancel request
                    </button>
                  ) : (
                    <div className="resident-cancel-confirm" role="group" aria-label="Confirm cancellation">
                      <p>Cancel this request? This action cannot be undone.</p>
                      {cancelError && <p className="maintenance-inline-error" role="alert">{cancelError}</p>}
                      <button
                        className="maintenance-button maintenance-button-danger"
                        type="button"
                        onClick={() => void cancelRequest()}
                        disabled={cancelBusy}
                      >
                        {cancelBusy ? "Cancelling…" : "Confirm cancellation"}
                      </button>
                      <button
                        className="maintenance-button"
                        type="button"
                        onClick={() => setCancelConfirm(false)}
                        disabled={cancelBusy}
                      >
                        Keep request
                      </button>
                    </div>
                  )}
                </section>
              )}
              <MaintenanceTimeline request={detail} />
              <MaintenanceAttachments
                organizationId={detail.organization_id}
                requestId={detail.id}
                canUpload={detail.status === "OPEN"}
              />
            </>
          )}
        </section>
      )}

      {board.status === "loading" && <LoadingPanel label="Loading your requests" />}
      {board.status === "error" && <DashboardError message={board.message} retry={retry} />}
      {data && selectedRequestId === null && (
        <>
          <div className="dashboard-counts">
            <CountCard label="My requests" value={data.total} icon={<ClipboardList size={17} />} note="All requests you can access" />
            <CountCard label="Open" value={data.statusCounts.OPEN ?? 0} icon={<Clock3 size={17} />} tone="amber" note="Waiting for assignment" />
            <CountCard label="In progress" value={(data.statusCounts.IN_PROGRESS ?? 0) + (data.statusCounts.ON_HOLD ?? 0)} icon={<ArrowUpRight size={17} />} tone="blue" note="Being worked on or on hold" />
            <CountCard label="Completed" value={data.statusCounts.COMPLETED ?? 0} icon={<CheckCircle2 size={17} />} note="Resolved maintenance requests" />
          </div>
          <section className="dashboard-panel">
            <PanelHeading title="Your maintenance requests" detail="Search your requests and follow their status from submission through resolution." />
            <div className="resident-request-filters" aria-label="Maintenance request filters">
              <label className="maintenance-field" htmlFor="resident-request-filter">
                <span>Status</span>
                <select
                  id="resident-request-filter"
                  value={requestFilter}
                  onChange={(event) => {
                    setRequestFilter(event.target.value as ResidentRequestFilter);
                    setRequestOffset(0);
                  }}
                >
                  <option value="all">All requests</option>
                  <option value="active">Active</option>
                  <option value="completed">Completed</option>
                  <option value="cancelled">Cancelled</option>
                </select>
              </label>
              <form
                className="resident-request-search"
                onSubmit={(event) => {
                  event.preventDefault();
                  setSearch(searchDraft.trim());
                  setRequestOffset(0);
                }}
              >
                <label className="maintenance-field" htmlFor="resident-request-search">
                  <span>Search requests</span>
                  <input
                    id="resident-request-search"
                    type="search"
                    maxLength={120}
                    value={searchDraft}
                    onChange={(event) => setSearchDraft(event.target.value)}
                    placeholder="Title, description, or category"
                  />
                </label>
                <button className="maintenance-button" type="submit">
                  <Search size={14} aria-hidden="true" /> Search
                </button>
              </form>
            </div>
            <RequestTable
              requests={data.requests}
              emptyTitle="Nothing to follow just yet"
              emptyDescription={
                search || requestFilter !== "all"
                  ? "No requests match these filters. Try another search or status."
                  : "Submit a maintenance request and follow its progress here."
              }
              onOpen={setSelectedRequestId}
            />
            <div className="dashboard-pagination" aria-label="Your maintenance requests pagination">
              <span>
                {data.requestListTotal === 0
                  ? "No matching requests"
                  : `Showing ${data.requestListOffset + 1}–${Math.min(
                      data.requestListOffset + data.requests.length,
                      data.requestListTotal,
                    )} of ${data.requestListTotal}`}
              </span>
              <div>
                <button
                  type="button"
                  onClick={() => setRequestOffset((value) => Math.max(0, value - data.requestListLimit))}
                  disabled={data.requestListOffset === 0 || board.status !== "loaded"}
                  aria-label="Previous page of requests"
                >
                  Previous
                </button>
                <span>
                  Page {Math.floor(data.requestListOffset / data.requestListLimit) + 1} of{" "}
                  {Math.max(1, Math.ceil(data.requestListTotal / data.requestListLimit))}
                </span>
                <button
                  type="button"
                  onClick={() => setRequestOffset((value) => value + data.requestListLimit)}
                  disabled={
                    data.requestListOffset + data.requestListLimit >= data.requestListTotal ||
                    board.status !== "loaded"
                  }
                  aria-label="Next page of requests"
                >
                  Next
                </button>
              </div>
            </div>
          </section>
        </>
      )}
    </DashboardFrame>
  );
}

function StaffDashboard({
  membership,
  view,
}: {
  membership: OrganizationAccessMembership;
  view?: "spaces" | "information";
}) {
  if (view === "information" || view === "spaces") {
    return (
      <PhaseNineWorkflows
        role="STAFF"
        membership={membership}
        view={view}
      />
    );
  }
  return <MaintenanceWorkflows role="STAFF" membership={membership} />;
}

function ManagerDashboard({
  membership,
  view,
  managerWidgets,
}: {
  membership: OrganizationAccessMembership;
  view?: "spaces" | "information";
  managerWidgets: ManagerWidget[];
}) {
  const preferredView = view ?? (
    managerWidgets.includes("maintenance")
      ? undefined
      : managerWidgets.includes("information")
        ? "information"
        : "spaces"
  );
  if (preferredView) {
    return (
      <PhaseNineWorkflows
        role="MANAGER"
        membership={membership}
        view={preferredView}
        managerWidgets={managerWidgets}
      />
    );
  }
  return <MaintenanceWorkflows role="MANAGER" membership={membership} />;
}

function PlatformDashboard() {
  const [page, setPage] = useState(0);
  const { state: board, retry } = usePlatformBoard(page);
  const { user } = useAuth();
  const data = board.status === "loaded" ? board.data : null;

  if (!user?.is_platform_admin) {
    return (
      <div className="dashboard-access-denied" role="alert">
        <ShieldCheck size={23} aria-hidden="true" />
        <h1>Platform administrator access required</h1>
        <p>This area is reserved for provisioned platform administrators. Organization manager membership does not grant platform access.</p>
      </div>
    );
  }

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;
  return (
    <DashboardFrame
      role="PLATFORM"
      organizationName="Harbour platform"
      title="The organizations on Harbour."
      description="A platform-level directory for provisioned administrators. Organization roles remain separate from platform access."
      action={<span className="dashboard-action-disabled">Status changes · managed separately</span>}
    >
      {board.status === "loading" && <LoadingPanel label="Loading platform organizations" />}
      {board.status === "error" && (
        <DashboardError message={board.message} retry={retry} />
      )}
      {data && (
        <>
          <div className="dashboard-counts platform-counts">
            <CountCard label="Organizations" value={data.total} icon={<Building2 size={17} />} note="Exact total from the admin API" />
            <article className="dashboard-unavailable-card">
              <span>Active organization total</span>
              <strong>Not provided</strong>
              <small>The paginated endpoint provides status per organization, not aggregate status counts.</small>
            </article>
            <article className="dashboard-unavailable-card">
              <span>Inactive organization total</span>
              <strong>Not provided</strong>
              <small>No cross-page status aggregation is performed in the browser.</small>
            </article>
          </div>
          <section className="dashboard-panel">
            <PanelHeading title="Organization directory" detail="Names, types, status, creation date, and member count from the platform admin API." />
            {data.organizations.length === 0 ? (
              <div className="dashboard-empty">
                <span className="dashboard-empty-icon"><Building2 size={20} aria-hidden="true" /></span>
                <h3>No organizations on this page</h3>
                <p>{data.total === 0 ? "No organizations have been created yet." : "Use the page controls to browse the directory."}</p>
              </div>
            ) : (
              <div className="dashboard-table-wrap">
                <table className="dashboard-table platform-table">
                  <caption className="visually-hidden">Platform organization directory</caption>
                  <thead><tr><th scope="col">Organization</th><th scope="col">Type</th><th scope="col">Status</th><th scope="col">Members</th><th scope="col">Created</th></tr></thead>
                  <tbody>
                    {data.organizations.map((organization) => (
                      <tr key={organization.id}>
                        <td data-label="Organization"><strong>{organization.name}</strong><span className="table-secondary">{organization.slug}</span></td>
                        <td data-label="Type"><span className="table-secondary">{organization.organization_type.replaceAll("_", " ")}</span></td>
                        <td data-label="Status"><span className={`status-label ${organization.is_active ? "status-active" : "status-inactive"}`}>{organization.is_active ? "Active" : "Inactive"}</span></td>
                        <td data-label="Members">{organization.member_count.toLocaleString()}</td>
                        <td data-label="Created"><time dateTime={organization.created_at}>{formatDate(organization.created_at)}</time></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div className="dashboard-pagination" aria-label="Organization directory pagination">
              <span>{data.total === 0 ? "No organizations" : `Showing ${data.offset + 1}–${Math.min(data.offset + data.organizations.length, data.total)} of ${data.total}`}</span>
              <div>
                <button type="button" onClick={() => setPage((value) => Math.max(0, value - 1))} disabled={page === 0 || board.status !== "loaded"} aria-label="Previous page">
                  <ArrowDownRight className="pagination-previous" size={15} aria-hidden="true" /> Previous
                </button>
                <span>Page {page + 1} of {totalPages}</span>
                <button type="button" onClick={() => setPage((value) => Math.min(totalPages - 1, value + 1))} disabled={page + 1 >= totalPages || board.status !== "loaded"} aria-label="Next page">
                  Next <ArrowUpRight size={15} aria-hidden="true" />
                </button>
              </div>
            </div>
          </section>
          <p className="dashboard-footnote">Platform admin membership does not grant organization-level manager operations. This screen is read-only; status mutation remains in the existing protected API.</p>
        </>
      )}
    </DashboardFrame>
  );
}

function DashboardFrame({
  role,
  organizationName,
  title,
  description,
  action,
  children,
}: {
  role: OrganizationRole | "PLATFORM";
  organizationName: string;
  title: string;
  description: string;
  action: ReactNode;
  children: ReactNode;
}) {
  const eyebrow = role === "PLATFORM" ? "PLATFORM ADMINISTRATION" : ROLE_COPY[role].eyebrow;
  return (
    <div className="dashboard-page">
      <header className="dashboard-page-heading">
        <div>
          <p className="section-overline">{eyebrow}<span aria-hidden="true"> / </span>{organizationName}</p>
          <h1>{title}</h1>
          <p>{description}</p>
        </div>
        {action}
      </header>
      {children}
    </div>
  );
}

function PanelHeading({ title, detail }: { title: string; detail: string }) {
  return (
    <div className="dashboard-panel-heading">
      <div><h2>{title}</h2><p>{detail}</p></div>
      <span className="panel-heading-mark"><CheckCircle2 size={16} aria-hidden="true" /></span>
    </div>
  );
}

export function RoleDashboard({
  role,
  membership,
  view,
  managerWidgets = ["maintenance", "bookings", "spaces", "information"],
  residentWidgets,
}: {
  role: OrganizationRole;
  membership: OrganizationAccessMembership;
  view?: "spaces" | "information";
  managerWidgets?: ManagerWidget[];
  residentWidgets?: string[];
}) {
  if (role === "RESIDENT") return <ResidentDashboard membership={membership} view={view} residentWidgets={residentWidgets} />;
  if (role === "STAFF") return <StaffDashboard membership={membership} view={view} />;
  return <ManagerDashboard membership={membership} view={view} managerWidgets={managerWidgets} />;
}

export function PlatformAdminDashboard() {
  return <PlatformDashboard />;
}
