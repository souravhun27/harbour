import type {
  MaintenanceRequestList,
  MaintenanceRequestDetails,
  MaintenanceAttachmentList,
  MaintenanceAttachment,
  QRCodeList,
  QRCodeRecord,
  QRResourceList,
  QRResolution,
  PublicReportTarget,
  PublicReportReceipt,
  QRTargetType,
  OrganizationAccessMembership,
  OrganizationListResponse,
  OrganizationMember,
  InvitationAcceptance,
  InvitationCreated,
  InvitationPreview,
  InvitationSummary,
  MembershipRole,
  Page,
  LoginRequest,
  LoginResponse,
  Priority,
  RegisterRequest,
  RegisterResponse,
  RequestStatus,
  UserProfile,
  WorkNote,
  BookingList,
  BookingStatus,
  OrganizationContact,
  OrganizationInformation,
  OrganizationInformationSection,
  OrganizationProfile,
  ResidentInformationSection,
  ManagerWidget,
  RoomType,
  Space,
  SpaceList,
  SpaceBooking,
  Announcement,
  AnnouncementAudience,
  AnnouncementCategory,
  AnnouncementList,
  NotificationItem,
  NotificationList,
  ConversationDetail,
  ConversationList,
  DashboardRole,
  EffectiveDashboard,
  ExperienceConfig,
  InformationAudience,
  InformationField,
  InformationFieldType,
  PresetChangeSummary,
  PresetStrategy,
  PlatformAdminInvitation,
  PlatformOrgAdminsData,
  EligibleAdminUser,
  AdminCenterOverview,
  AdminCenterMember,
  ManagerOversightItem,
  StaffMonitoringItem,
  RoomDetailedHistory,
  ComplaintRegisterItem,
  RepairAnalyticsData,
  OrganizationReportsData,
} from "../types/api";
import type {
  FlatOption,
  HQPasswordStepResult,
  InvitePayload,
  JoinCodeInfo,
  JoinCodePreview,
  JoinRequestInfo,
  PlanInfo,
  TicketStatus,
  WorkspacePage,
} from "../types/joining";
import type {
  AuditEntry,
  OperationsReport,
  PageOf,
  PlatformOrgDetail,
  PlatformOrgSummary,
  PlatformSettingItem,
  PlatformStats,
  PlatformSupportOverview,
  PlatformUserDetail,
  PlatformUserSummary,
} from "../types/platform";
import type {
  BillingInfo,
  DeletionState,
  OwnerOverview,
  SupportAccessGrant,
  SupportAccessLog,
} from "../types/owner";
import type { OrganizationPositions, PositionChangeResult } from "../types/positions";
import type { AreaChange, AreaOptions, AreaView } from "../types/areas";
import type { TeamInfo, TeamsOverview } from "../types/teams";

const configuredBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim();
// Same-origin by default: the Vite dev server proxies /api to the backend and
// in production the backend serves the website itself. Set VITE_API_BASE_URL
// only when the API lives on a different host.
export const API_BASE_URL = (configuredBaseUrl || "/api/v1").replace(/\/+$/, "");

export interface ApiErrorField {
  field: string;
  message: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly fields: ApiErrorField[];

  constructor(message: string, status: number, fields: ApiErrorField[] = []) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.fields = fields;
  }
}

function validationFields(detail: unknown): ApiErrorField[] {
  if (!Array.isArray(detail)) {
    return [];
  }
  return detail.flatMap((item: unknown) => {
    if (typeof item !== "object" || item === null) {
      return [];
    }
    const issue = item as { loc?: unknown[]; msg?: unknown };
    const location = Array.isArray(issue.loc)
      ? issue.loc.filter((part) => typeof part === "string")
      : [];
    const field = location.at(-1);
    if (typeof field !== "string" || typeof issue.msg !== "string") {
      return [];
    }
    return [{ field, message: issue.msg }];
  });
}

function friendlyMessage(status: number, detail: unknown): string {
  if (status === 401) {
    return "That email and password combination wasn’t recognized.";
  }
  if (status === 403) {
    return "This account doesn’t have permission for that action.";
  }
  if (status === 404) {
    return "The requested Harbour information isn’t available.";
  }
  if (status === 409) {
    if (typeof detail === "string" && detail.length < 180) {
      if (detail.toLowerCase().includes("maintenance")) {
        return "The request changed or this action is no longer available. Review the current status and try again.";
      }
      return detail;
    }
    return "This operation conflicts with the current information or request state. Refresh and try again.";
  }
  if (status === 422) {
    return "Check the highlighted fields and try again.";
  }
  if (status >= 500) {
    return "Harbour couldn’t respond just now. Please try again shortly.";
  }
  if (typeof detail === "string" && detail.length < 180) {
    return detail;
  }
  return "Something went wrong. Please try again.";
}

async function request<T>(
  path: string,
  options: {
    method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
    token?: string;
    body?: unknown;
    signal?: AbortSignal;
  } = {},
): Promise<T> {
  let response: Response;
  const isFormData =
    typeof FormData !== "undefined" && options.body instanceof FormData;
  const requestBody: BodyInit | undefined =
    options.body === undefined
      ? undefined
      : typeof FormData !== "undefined" && options.body instanceof FormData
        ? options.body
        : JSON.stringify(options.body);
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: options.method ?? "GET",
      headers: {
        Accept: "application/json",
        ...(options.body === undefined || isFormData
          ? {}
          : { "Content-Type": "application/json" }),
        ...(options.token
          ? { Authorization: `Bearer ${options.token}` }
          : {}),
      },
      ...(requestBody === undefined ? {} : { body: requestBody }),
      ...(options.signal ? { signal: options.signal } : {}),
    });
  } catch (reason) {
    // A cancelled request (component unmounted, filters changed) is not a
    // connection problem: let callers recognise it as an AbortError.
    if (options.signal?.aborted) throw reason;
    throw new ApiError(
      "Couldn’t reach Harbour. Check your connection and try again.",
      0,
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let data: unknown;
  try {
    data = await response.json();
  } catch {
    if (response.ok) {
      throw new ApiError(
        "Harbour returned an unreadable response. Please try again.",
        response.status,
      );
    }
    data = undefined;
  }

  if (!response.ok) {
    const detail =
      typeof data === "object" && data !== null && "detail" in data
        ? data.detail
        : undefined;
    throw new ApiError(
      friendlyMessage(response.status, detail),
      response.status,
      validationFields(detail),
    );
  }

  return data as T;
}

async function requestBlob(
  path: string,
  token: string,
  signal?: AbortSignal,
): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      headers: {
        Accept: "application/octet-stream",
        Authorization: `Bearer ${token}`,
      },
      ...(signal ? { signal } : {}),
    });
  } catch (reason) {
    if (signal?.aborted) throw reason;
    throw new ApiError(
      "Couldn’t reach Harbour. Check your connection and try again.",
      0,
    );
  }
  if (!response.ok) {
    let data: unknown;
    try {
      data = await response.json();
    } catch {
      data = undefined;
    }
    const detail =
      typeof data === "object" && data !== null && "detail" in data
        ? data.detail
        : undefined;
    throw new ApiError(
      friendlyMessage(response.status, detail),
      response.status,
      validationFields(detail),
    );
  }
  return response.blob();
}

export function login(payload: LoginRequest): Promise<LoginResponse> {
  return request<LoginResponse>("/auth/login", {
    method: "POST",
    body: { ...payload, email: payload.email.trim().toLowerCase() },
  });
}

export function register(payload: RegisterRequest): Promise<RegisterResponse> {
  return request<RegisterResponse>("/auth/register", {
    method: "POST",
    body: { ...payload, email: payload.email.trim().toLowerCase() },
  });
}

export function requestPasswordReset(email: string): Promise<{ message: string }> {
  return request<{ message: string }>("/auth/forgot-password", {
    method: "POST",
    body: { email: email.trim().toLowerCase() },
  });
}

export function resetPassword(token: string, password: string): Promise<{ message: string }> {
  return request<{ message: string }>("/auth/reset-password", {
    method: "POST",
    body: { token: token.trim(), password },
  });
}

export function getCurrentUser(token: string): Promise<UserProfile> {
  return request<UserProfile>("/auth/me", { token });
}

export function listMyOrganizations(
  token: string,
  signal?: AbortSignal,
): Promise<OrganizationAccessMembership[]> {
  return request<OrganizationAccessMembership[]>("/organizations/me", {
    token,
    signal,
  });
}

export function listMaintenanceRequests(
  organizationId: number,
  token: string,
  options: {
    status?: RequestStatus;
    statusGroup?: "active" | "completed" | "cancelled";
    assignmentScope?: "active" | "history" | "team";
    priority?: Priority;
    category?: string;
    search?: string;
    roomId?: number;
    assetId?: number;
    completedFrom?: string;
    completedTo?: string;
    assignedStaffId?: number;
    teamId?: number;
    unrouted?: boolean;
    limit?: number;
    offset?: number;
    sort?: "created_asc" | "created_desc" | "updated_desc";
    signal?: AbortSignal;
  } = {},
): Promise<MaintenanceRequestList> {
  const params = new URLSearchParams({
    limit: String(options.limit ?? 10),
    offset: String(options.offset ?? 0),
    sort: options.sort ?? "created_desc",
  });
  if (options.status) params.set("status", options.status);
  if (options.statusGroup) params.set("status_group", options.statusGroup);
  if (options.assignmentScope) params.set("assignment_scope", options.assignmentScope);
  if (options.teamId) params.set("team_id", String(options.teamId));
  if (options.unrouted) params.set("unrouted", "true");
  if (options.priority) params.set("priority", options.priority);
  if (options.category) params.set("category", options.category);
  if (options.search) params.set("search", options.search);
  if (options.roomId) params.set("room_id", String(options.roomId));
  if (options.assetId) params.set("asset_id", String(options.assetId));
  if (options.completedFrom) params.set("completed_from", options.completedFrom);
  if (options.completedTo) params.set("completed_to", options.completedTo);
  if (options.assignedStaffId) {
    params.set("assigned_staff_id", String(options.assignedStaffId));
  }
  return request<MaintenanceRequestList>(
    `/organizations/${organizationId}/maintenance-requests?${params.toString()}`,
    { token, signal: options.signal },
  );
}

export function listOrganizationMembers(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<OrganizationMember[]> {
  return request<OrganizationMember[]>(`/organizations/${organizationId}/members`, {
    token,
    signal,
  });
}

export interface PageQuery {
  search?: string;
  status?: string;
  role?: string;
  page?: number;
  pageSize?: number;
  signal?: AbortSignal;
}

function pageParams(query: PageQuery): string {
  const params = new URLSearchParams();
  if (query.search?.trim()) params.set("search", query.search.trim());
  if (query.status) params.set("status", query.status);
  if (query.role) params.set("role", query.role);
  params.set("page", String(query.page ?? 1));
  params.set("page_size", String(query.pageSize ?? 10));
  return params.toString();
}

export function listMemberDirectory(
  organizationId: number,
  token: string,
  query: PageQuery = {},
): Promise<Page<OrganizationMember>> {
  return request<Page<OrganizationMember>>(
    `/organizations/${organizationId}/members/directory?${pageParams(query)}`,
    { token, signal: query.signal },
  );
}

export function listInvitations(
  organizationId: number,
  token: string,
  query: PageQuery = {},
): Promise<Page<InvitationSummary>> {
  return request<Page<InvitationSummary>>(
    `/organizations/${organizationId}/invitations?${pageParams(query)}`,
    { token, signal: query.signal },
  );
}

export function createInvitation(
  organizationId: number,
  payload: { email: string; role: MembershipRole; position_key?: string },
  token: string,
): Promise<InvitationCreated> {
  return request<InvitationCreated>(`/organizations/${organizationId}/invitations`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function revokeInvitation(
  organizationId: number,
  invitationId: number,
  token: string,
): Promise<InvitationSummary> {
  return request<InvitationSummary>(
    `/organizations/${organizationId}/invitations/${invitationId}/revoke`,
    { method: "POST", token },
  );
}

export function resendInvitation(
  organizationId: number,
  invitationId: number,
  token: string,
): Promise<InvitationCreated> {
  return request<InvitationCreated>(
    `/organizations/${organizationId}/invitations/${invitationId}/resend`,
    { method: "POST", token },
  );
}

export function updateMemberRole(
  organizationId: number,
  membershipId: number,
  role: MembershipRole,
  token: string,
): Promise<OrganizationMember> {
  return request<OrganizationMember>(
    `/organizations/${organizationId}/members/${membershipId}`,
    { method: "PATCH", token, body: { role } },
  );
}

export function setMemberActive(
  organizationId: number,
  membershipId: number,
  active: boolean,
  token: string,
): Promise<OrganizationMember> {
  return request<OrganizationMember>(
    `/organizations/${organizationId}/members/${membershipId}/${active ? "reactivate" : "deactivate"}`,
    { method: "POST", token },
  );
}

export function validateInvitation(
  inviteToken: string,
  signal?: AbortSignal,
): Promise<InvitationPreview> {
  return request<InvitationPreview>("/invitations/validate", {
    method: "POST",
    body: { token: inviteToken },
    signal,
  });
}

export function acceptInvitationNewUser(payload: {
  token: string;
  full_name: string;
  password: string;
}): Promise<InvitationAcceptance> {
  return request<InvitationAcceptance>("/invitations/accept-new", {
    method: "POST",
    body: payload,
  });
}

export function acceptInvitation(
  inviteToken: string,
  token: string,
): Promise<InvitationAcceptance> {
  return request<InvitationAcceptance>("/invitations/accept", {
    method: "POST",
    token,
    body: { token: inviteToken },
  });
}

function maintenanceRequestPath(organizationId: number, requestId: number): string {
  return `/organizations/${organizationId}/maintenance-requests/${requestId}`;
}

export function createMaintenanceRequest(
  organizationId: number,
  payload: {
    title: string;
    description: string;
    category: string;
    priority?: Priority;
    room_id?: number;
    asset_id?: number;
    issues?: MaintenanceIssueCreate[];
  },
  token: string,
): Promise<MaintenanceRequestDetails> {
  return request<MaintenanceRequestDetails>(
    `/organizations/${organizationId}/maintenance-requests`,
    { method: "POST", token, body: payload },
  );
}

export function getMaintenanceRequest(
  organizationId: number,
  requestId: number,
  token: string,
  signal?: AbortSignal,
): Promise<MaintenanceRequestDetails> {
  return request<MaintenanceRequestDetails>(
    maintenanceRequestPath(organizationId, requestId),
    { token, signal },
  );
}

export function listMaintenanceAttachments(
  organizationId: number,
  requestId: number,
  token: string,
  signal?: AbortSignal,
): Promise<MaintenanceAttachmentList> {
  return request<MaintenanceAttachmentList>(
    `${maintenanceRequestPath(organizationId, requestId)}/attachments`,
    { token, signal },
  );
}

export function uploadMaintenanceAttachment(
  organizationId: number,
  requestId: number,
  file: File,
  token: string,
): Promise<MaintenanceAttachment> {
  const body = new FormData();
  body.append("file", file);
  return request<MaintenanceAttachment>(
    `${maintenanceRequestPath(organizationId, requestId)}/attachments`,
    { method: "POST", token, body },
  );
}

export function downloadMaintenanceAttachment(
  contentUrl: string,
  token: string,
  signal?: AbortSignal,
): Promise<Blob> {
  if (!contentUrl.startsWith("/api/v1/")) {
    throw new ApiError("The attachment link is invalid.", 0);
  }
  return requestBlob(contentUrl, token, signal);
}

export function listQRResources(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<QRResourceList> {
  return request<QRResourceList>(
    `/organizations/${organizationId}/qr/resources?limit=200`,
    { token, signal },
  );
}

export function listQRCodes(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<QRCodeList> {
  return request<QRCodeList>(
    `/organizations/${organizationId}/qr-codes?limit=100`,
    { token, signal },
  );
}

export function createQRCode(
  organizationId: number,
  targetType: QRTargetType,
  targetId: number,
  token: string,
): Promise<QRCodeRecord> {
  return request<QRCodeRecord>(
    `/organizations/${organizationId}/qr-codes`,
    {
      method: "POST",
      token,
      body: { target_type: targetType, target_id: targetId },
    },
  );
}

export function revokeQRCode(
  organizationId: number,
  qrId: number,
  token: string,
): Promise<QRCodeRecord> {
  return request<QRCodeRecord>(
    `/organizations/${organizationId}/qr-codes/${qrId}/revoke`,
    { method: "POST", token },
  );
}

export function downloadQRCode(
  organizationId: number,
  qrId: number,
  token: string,
  signal?: AbortSignal,
): Promise<Blob> {
  return requestBlob(
    `/organizations/${organizationId}/qr-codes/${qrId}/image`,
    token,
    signal,
  );
}

export function resolveQRCode(
  token: string,
  accessToken: string,
  signal?: AbortSignal,
): Promise<QRResolution> {
  return request<QRResolution>(
    `/qr-codes/resolve/${encodeURIComponent(token)}`,
    { token: accessToken, signal },
  );
}

/** Public room/asset QR form: no account needed. */
export function getPublicReportTarget(
  token: string,
  signal?: AbortSignal,
): Promise<PublicReportTarget> {
  return request<PublicReportTarget>(`/public/qr/${encodeURIComponent(token)}`, { signal });
}

export function submitPublicReport(
  token: string,
  form: FormData,
): Promise<PublicReportReceipt> {
  return request<PublicReportReceipt>(`/public/qr/${encodeURIComponent(token)}/reports`, {
    method: "POST",
    body: form,
  });
}

export function assignMaintenanceRequest(
  organizationId: number,
  requestId: number,
  staffMembershipId: number,
  token: string,
): Promise<MaintenanceRequestDetails> {
  return request<MaintenanceRequestDetails>(
    `${maintenanceRequestPath(organizationId, requestId)}/assignments`,
    { method: "POST", token, body: { staff_membership_id: staffMembershipId } },
  );
}

export function unassignMaintenanceRequest(
  organizationId: number,
  requestId: number,
  token: string,
): Promise<MaintenanceRequestDetails> {
  return request<MaintenanceRequestDetails>(
    `${maintenanceRequestPath(organizationId, requestId)}/unassign`,
    { method: "POST", token },
  );
}

export type MaintenanceAction = "start" | "hold" | "resume" | "complete" | "cancel";

export function transitionMaintenanceRequest(
  organizationId: number,
  requestId: number,
  action: MaintenanceAction,
  token: string,
  note?: string,
): Promise<MaintenanceRequestDetails> {
  return request<MaintenanceRequestDetails>(
    `${maintenanceRequestPath(organizationId, requestId)}/${action}`,
    {
      method: "POST",
      token,
      ...(action === "hold" || note !== undefined
        ? { body: action === "hold" ? { note } : note ? { note } : {} }
        : {}),
    },
  );
}

export function addMaintenanceWorkNote(
  organizationId: number,
  requestId: number,
  note: string,
  token: string,
): Promise<WorkNote> {
  return request<WorkNote>(
    `${maintenanceRequestPath(organizationId, requestId)}/notes`,
    { method: "POST", token, body: { note } },
  );
}

export function listPlatformOrganizations(
  token: string,
  options: { limit?: number; offset?: number; signal?: AbortSignal } = {},
): Promise<OrganizationListResponse> {
  const params = new URLSearchParams({
    limit: String(options.limit ?? 20),
    offset: String(options.offset ?? 0),
  });
  return request<OrganizationListResponse>(
    `/admin/organizations?${params.toString()}`,
    { token, signal: options.signal },
  );
}

export function logout(token: string): Promise<void> {
  return request<void>("/auth/logout", { method: "POST", token });
}

function organizationPath(organizationId: number): string {
  return `/organizations/${organizationId}`;
}

export function listSpaces(
  organizationId: number,
  token: string,
  options: {
    manager?: boolean;
    search?: string;
    roomType?: RoomType;
    signal?: AbortSignal;
  } = {},
): Promise<SpaceList> {
  const params = new URLSearchParams({ limit: "100" });
  if (options.manager) params.set("include_inactive", "true");
  if (options.search) params.set("search", options.search);
  if (options.roomType) params.set("room_type", options.roomType);
  return request<SpaceList>(
    `${organizationPath(organizationId)}/spaces?${params.toString()}`,
    { token, signal: options.signal },
  );
}

export function createSpace(
  organizationId: number,
  token: string,
  payload: {
    name: string;
    room_type: RoomType;
    description?: string | null;
    capacity?: number | null;
    amenities: string[];
    is_bookable: boolean;
    is_active: boolean;
    building_id?: number | null;
    floor_id?: number | null;
  },
): Promise<Space> {
  return request<Space>(`${organizationPath(organizationId)}/spaces`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function updateSpace(
  organizationId: number,
  roomId: number,
  token: string,
  payload: Partial<{
    name: string;
    room_type: RoomType;
    description: string | null;
    capacity: number | null;
    amenities: string[];
    is_bookable: boolean;
    is_active: boolean;
    building_id: number | null;
    floor_id: number | null;
  }>,
): Promise<Space> {
  return request<Space>(
    `${organizationPath(organizationId)}/spaces/${roomId}`,
    { method: "PATCH", token, body: payload },
  );
}

export function checkSpaceAvailability(
  organizationId: number,
  roomId: number,
  token: string,
  startLocal: string,
  endLocal: string,
  signal?: AbortSignal,
): Promise<{ available: boolean; organization_timezone: string }> {
  const params = new URLSearchParams({
    start_local: startLocal,
    end_local: endLocal,
  });
  return request(
    `${organizationPath(organizationId)}/spaces/${roomId}/availability?${params}`,
    { token, signal },
  );
}

export function createSpaceBooking(
  organizationId: number,
  roomId: number,
  token: string,
  payload: {
    start_local: string;
    end_local: string;
    purpose?: string | null;
    attendee_count?: number | null;
  },
): Promise<SpaceBooking> {
  return request<SpaceBooking>(
    `${organizationPath(organizationId)}/spaces/${roomId}/bookings`,
    { method: "POST", token, body: payload },
  );
}

export function listSpaceBookings(
  organizationId: number,
  token: string,
  options: {
    manager?: boolean;
    status?: BookingStatus;
    signal?: AbortSignal;
  } = {},
): Promise<BookingList> {
  const params = new URLSearchParams({ limit: "100" });
  if (options.manager) params.set("manager", "true");
  if (options.status) params.set("status", options.status);
  return request<BookingList>(
    `${organizationPath(organizationId)}/bookings?${params.toString()}`,
    { token, signal: options.signal },
  );
}

export function changeSpaceBooking(
  organizationId: number,
  bookingId: number,
  action: "confirm" | "complete" | "reject" | "manager-cancel" | "cancel",
  token: string,
  reason?: string,
): Promise<SpaceBooking> {
  const requiresReason = action === "reject" || action === "manager-cancel";
  return request<SpaceBooking>(
    `${organizationPath(organizationId)}/bookings/${bookingId}/${action}`,
    {
      method: "POST",
      token,
      ...(action === "cancel"
        ? { body: reason ? { reason } : {} }
        : requiresReason
          ? { body: { reason: reason ?? "" } }
          : {}),
    },
  );
}

export function getOrganizationInformation(
  organizationId: number,
  token: string,
  manager = false,
  signal?: AbortSignal,
): Promise<OrganizationInformation> {
  return request<OrganizationInformation>(
    `${organizationPath(organizationId)}/information${manager ? "/manage" : ""}`,
    { token, signal },
  );
}

export function updateOrganizationProfile(
  organizationId: number,
  token: string,
  payload: Partial<OrganizationProfile>,
): Promise<OrganizationProfile> {
  return request<OrganizationProfile>(
    `${organizationPath(organizationId)}/information/profile`,
    { method: "PATCH", token, body: payload },
  );
}

export function createOrganizationContact(
  organizationId: number,
  token: string,
  payload: Omit<OrganizationContact, "id" | "updated_at" | "is_archived">,
): Promise<OrganizationContact> {
  return request<OrganizationContact>(
    `${organizationPath(organizationId)}/information/contacts`,
    { method: "POST", token, body: payload },
  );
}

export function updateOrganizationContact(
  organizationId: number,
  contactId: number,
  token: string,
  payload: Partial<Omit<OrganizationContact, "id" | "updated_at">>,
): Promise<OrganizationContact> {
  return request<OrganizationContact>(
    `${organizationPath(organizationId)}/information/contacts/${contactId}`,
    { method: "PATCH", token, body: payload },
  );
}

export function createOrganizationInformationSection(
  organizationId: number,
  token: string,
  payload: Omit<OrganizationInformationSection, "id" | "updated_at" | "is_archived">,
): Promise<OrganizationInformationSection> {
  return request<OrganizationInformationSection>(
    `${organizationPath(organizationId)}/information/sections`,
    { method: "POST", token, body: payload },
  );
}

export function updateOrganizationInformationSection(
  organizationId: number,
  sectionId: number,
  token: string,
  payload: Partial<Omit<OrganizationInformationSection, "id" | "updated_at">>,
): Promise<OrganizationInformationSection> {
  return request<OrganizationInformationSection>(
    `${organizationPath(organizationId)}/information/sections/${sectionId}`,
    { method: "PATCH", token, body: payload },
  );
}

export function updateDashboardPreferences(
  organizationId: number,
  token: string,
  payload: {
    manager_widgets: ManagerWidget[];
    resident_sections: ResidentInformationSection[];
  },
): Promise<{
  manager_widgets: ManagerWidget[];
  resident_sections: ResidentInformationSection[];
}> {
  return request(
    `${organizationPath(organizationId)}/information/preferences`,
    { method: "PATCH", token, body: payload },
  );
}

export function deleteOrganizationContact(
  organizationId: number,
  contactId: number,
  token: string,
): Promise<void> {
  return request<void>(
    `${organizationPath(organizationId)}/information/contacts/${contactId}`,
    { method: "DELETE", token },
  );
}

export function publishOrganizationInformation(
  organizationId: number,
  token: string,
): Promise<OrganizationInformation> {
  return request<OrganizationInformation>(
    `${organizationPath(organizationId)}/information/publish`,
    { method: "POST", token },
  );
}

export function unpublishOrganizationInformation(
  organizationId: number,
  token: string,
): Promise<OrganizationInformation> {
  return request<OrganizationInformation>(
    `${organizationPath(organizationId)}/information/unpublish`,
    { method: "POST", token },
  );
}

export function fieldError(
  error: unknown,
  field: string,
): string | undefined {
  if (!(error instanceof ApiError)) {
    return undefined;
  }
  return error.fields.find((item) => item.field === field)?.message;
}

export function errorMessage(
  error: unknown,
  fallback = "Something went wrong. Please try again.",
): string {
  return error instanceof ApiError ? error.message : fallback;
}

function dashboardPath(organizationId: number): string {
  return `${organizationPath(organizationId)}`;
}

/** Dashboard layouts are edited only by Harbour HQ, through the platform API. */
function experiencePath(organizationId: number, hq: boolean): string {
  return hq ? `/platform/organizations/${organizationId}` : dashboardPath(organizationId);
}

export function getDashboard(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<EffectiveDashboard> {
  return request<EffectiveDashboard>(`${dashboardPath(organizationId)}/dashboard`, { token, signal });
}

export function savePersonalDashboard(
  organizationId: number,
  token: string,
  sections: { widget: string; visible: boolean }[],
): Promise<EffectiveDashboard> {
  return request<EffectiveDashboard>(`${dashboardPath(organizationId)}/dashboard/preferences`, {
    method: "PUT",
    token,
    body: { sections },
  });
}

export function resetPersonalDashboard(
  organizationId: number,
  token: string,
): Promise<EffectiveDashboard> {
  return request<EffectiveDashboard>(`${dashboardPath(organizationId)}/dashboard/preferences`, {
    method: "DELETE",
    token,
  });
}

export function getExperience(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
  hq = false,
): Promise<ExperienceConfig> {
  return request<ExperienceConfig>(`${experiencePath(organizationId, hq)}/experience`, { token, signal });
}

export function saveLayoutDraft(
  organizationId: number,
  token: string,
  role: DashboardRole,
  sections: { widget: string; visible: boolean; title: string | null }[],
  hq = false,
): Promise<ExperienceConfig> {
  return request<ExperienceConfig>(`${experiencePath(organizationId, hq)}/experience/layouts/${role}`, {
    method: "PUT",
    token,
    body: { sections },
  });
}

export function publishLayout(
  organizationId: number,
  token: string,
  role: DashboardRole,
  hq = false,
): Promise<ExperienceConfig> {
  return request<ExperienceConfig>(
    `${experiencePath(organizationId, hq)}/experience/layouts/${role}/publish`,
    { method: "POST", token },
  );
}

export function resetLayout(
  organizationId: number,
  token: string,
  role: DashboardRole,
  hq = false,
): Promise<ExperienceConfig> {
  return request<ExperienceConfig>(
    `${experiencePath(organizationId, hq)}/experience/layouts/${role}/reset`,
    { method: "POST", token },
  );
}

export function updateExperienceSettings(
  organizationId: number,
  token: string,
  payload: { labels?: Record<string, string | null>; disabled_features?: string[] },
  hq = false,
): Promise<ExperienceConfig> {
  return request<ExperienceConfig>(`${experiencePath(organizationId, hq)}/experience/settings`, {
    method: "PATCH",
    token,
    body: payload,
  });
}

export function changePreset(
  organizationId: number,
  token: string,
  payload: { preset: string; strategy: PresetStrategy; confirm: boolean },
  hq = false,
): Promise<PresetChangeSummary> {
  return request<PresetChangeSummary>(`${experiencePath(organizationId, hq)}/experience/preset`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function listInformationFields(
  organizationId: number,
  token: string,
  manager: boolean,
  signal?: AbortSignal,
): Promise<InformationField[]> {
  return request<InformationField[]>(
    `${dashboardPath(organizationId)}/information/fields${manager ? "/manage" : ""}`,
    { token, signal },
  );
}

export function createInformationField(
  organizationId: number,
  token: string,
  payload: {
    key: string;
    label: string;
    description: string | null;
    field_type: InformationFieldType;
    is_required: boolean;
    audience: InformationAudience;
  },
): Promise<InformationField> {
  return request<InformationField>(`${dashboardPath(organizationId)}/information/fields`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function updateInformationField(
  organizationId: number,
  token: string,
  fieldId: number,
  payload: Partial<{
    label: string;
    description: string | null;
    is_required: boolean;
    audience: InformationAudience;
    is_archived: boolean;
  }>,
): Promise<InformationField> {
  return request<InformationField>(
    `${dashboardPath(organizationId)}/information/fields/${fieldId}`,
    { method: "PATCH", token, body: payload },
  );
}

export function setInformationFieldValue(
  organizationId: number,
  token: string,
  fieldId: number,
  value: string | null,
): Promise<InformationField> {
  return request<InformationField>(
    `${dashboardPath(organizationId)}/information/fields/${fieldId}/value`,
    { method: "PUT", token, body: { value } },
  );
}

export function listConversations(
  organizationId: number,
  token: string,
  status?: "OPEN" | "RESOLVED",
  signal?: AbortSignal,
): Promise<ConversationList> {
  const query = status ? `?status=${status}` : "";
  return request<ConversationList>(`${dashboardPath(organizationId)}/conversations${query}`, {
    token,
    signal,
  });
}

export function conversationUnreadCount(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<{ unread_count: number }> {
  return request<{ unread_count: number }>(
    `${dashboardPath(organizationId)}/conversations/unread-count`,
    { token, signal },
  );
}

export function getConversation(
  organizationId: number,
  token: string,
  conversationId: number,
  signal?: AbortSignal,
): Promise<ConversationDetail> {
  return request<ConversationDetail>(
    `${dashboardPath(organizationId)}/conversations/${conversationId}`,
    { token, signal },
  );
}

export function startConversation(
  organizationId: number,
  token: string,
  payload: { subject: string; body: string },
): Promise<ConversationDetail> {
  return request<ConversationDetail>(`${dashboardPath(organizationId)}/conversations`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function sendConversationMessage(
  organizationId: number,
  token: string,
  conversationId: number,
  body: string,
): Promise<ConversationDetail> {
  return request<ConversationDetail>(
    `${dashboardPath(organizationId)}/conversations/${conversationId}/messages`,
    { method: "POST", token, body: { body } },
  );
}

export function setConversationResolved(
  organizationId: number,
  token: string,
  conversationId: number,
  resolved: boolean,
): Promise<ConversationDetail> {
  return request<ConversationDetail>(
    `${dashboardPath(organizationId)}/conversations/${conversationId}/${resolved ? "resolve" : "reopen"}`,
    { method: "POST", token },
  );
}

function announcementPath(organizationId: number): string {
  return `${organizationPath(organizationId)}/announcements`;
}

export function listAnnouncements(
  organizationId: number,
  token: string,
  options: {
    manager?: boolean;
    status?: "DRAFT" | "PUBLISHED" | "ARCHIVED";
    category?: AnnouncementCategory;
    limit?: number;
    offset?: number;
    signal?: AbortSignal;
  } = {},
): Promise<AnnouncementList> {
  const params = new URLSearchParams({
    limit: String(options.limit ?? 20),
    offset: String(options.offset ?? 0),
  });
  if (options.status) params.set("status", options.status);
  if (options.category) params.set("category", options.category);
  const endpoint = options.manager
    ? `${announcementPath(organizationId)}/manage`
    : announcementPath(organizationId);
  return request<AnnouncementList>(`${endpoint}?${params.toString()}`, {
    token,
    signal: options.signal,
  });
}

export function getAnnouncement(
  organizationId: number,
  announcementId: number,
  token: string,
  signal?: AbortSignal,
): Promise<Announcement> {
  return request<Announcement>(
    `${announcementPath(organizationId)}/${announcementId}`,
    { token, signal },
  );
}

export function createAnnouncement(
  organizationId: number,
  token: string,
  payload: {
    title: string;
    body: string;
    category: AnnouncementCategory;
    audience: AnnouncementAudience;
    is_pinned: boolean;
  },
): Promise<Announcement> {
  return request<Announcement>(announcementPath(organizationId), {
    method: "POST",
    token,
    body: payload,
  });
}

export function updateAnnouncement(
  organizationId: number,
  announcementId: number,
  token: string,
  payload: {
    title: string;
    body: string;
    category: AnnouncementCategory;
    audience: AnnouncementAudience;
    is_pinned: boolean;
  },
): Promise<Announcement> {
  return request<Announcement>(
    `${announcementPath(organizationId)}/${announcementId}`,
    { method: "PATCH", token, body: payload },
  );
}

export function publishAnnouncement(
  organizationId: number,
  announcementId: number,
  token: string,
): Promise<Announcement> {
  return request<Announcement>(
    `${announcementPath(organizationId)}/${announcementId}/publish`,
    { method: "POST", token },
  );
}

export function archiveAnnouncement(
  organizationId: number,
  announcementId: number,
  token: string,
): Promise<Announcement> {
  return request<Announcement>(
    `${announcementPath(organizationId)}/${announcementId}/archive`,
    { method: "POST", token },
  );
}

export function setAnnouncementPinned(
  organizationId: number,
  announcementId: number,
  pinned: boolean,
  token: string,
): Promise<Announcement> {
  return request<Announcement>(
    `${announcementPath(organizationId)}/${announcementId}/${pinned ? "pin" : "unpin"}`,
    { method: "POST", token },
  );
}

export function listNotifications(
  organizationId: number,
  token: string,
  options: { limit?: number; offset?: number; signal?: AbortSignal } = {},
): Promise<NotificationList> {
  const params = new URLSearchParams({
    limit: String(options.limit ?? 8),
    offset: String(options.offset ?? 0),
  });
  return request<NotificationList>(
    `${organizationPath(organizationId)}/notifications?${params.toString()}`,
    { token, signal: options.signal },
  );
}

export function getUnreadNotificationCount(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<{ unread_count: number }> {
  return request(
    `${organizationPath(organizationId)}/notifications/unread-count`,
    { token, signal },
  );
}

export function markNotificationRead(
  organizationId: number,
  notificationId: number,
  token: string,
): Promise<NotificationItem> {
  return request<NotificationItem>(
    `${organizationPath(organizationId)}/notifications/${notificationId}/read`,
    { method: "PATCH", token },
  );
}

export function markAllNotificationsRead(
  organizationId: number,
  token: string,
): Promise<{ updated_count: number }> {
  return request(
    `${organizationPath(organizationId)}/notifications/read-all`,
    { method: "POST", token },
  );
}

// ------------------------------------------------------------ platform console
function queryString(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

type ListParams = Record<string, string | number | boolean | undefined | null>;

export function getPlatformStats(token: string, signal?: AbortSignal): Promise<PlatformStats> {
  return request<PlatformStats>("/platform/stats", { token, signal });
}

export function getPlatformOperations(token: string, signal?: AbortSignal): Promise<OperationsReport> {
  return request<OperationsReport>("/platform/operations", { token, signal });
}

export function listPlatformOrgs(
  token: string,
  params: ListParams,
  signal?: AbortSignal,
): Promise<PageOf<PlatformOrgSummary>> {
  return request(`/platform/organizations${queryString(params)}`, { token, signal });
}

export function getPlatformOrg(
  token: string,
  organizationId: number,
  signal?: AbortSignal,
): Promise<PlatformOrgDetail> {
  return request(`/platform/organizations/${organizationId}`, { token, signal });
}

export function setPlatformOrgActive(
  token: string,
  organizationId: number,
  isActive: boolean,
  reason?: string,
): Promise<PlatformOrgDetail> {
  return request(`/platform/organizations/${organizationId}/status`, {
    method: "POST",
    token,
    body: { is_active: isActive, confirm: true, ...(reason ? { reason } : {}) },
  });
}

export function listPlatformUsers(
  token: string,
  params: ListParams,
  signal?: AbortSignal,
): Promise<PageOf<PlatformUserSummary>> {
  return request(`/platform/users${queryString(params)}`, { token, signal });
}

export function getPlatformUser(
  token: string,
  userId: number,
  signal?: AbortSignal,
): Promise<PlatformUserDetail> {
  return request(`/platform/users/${userId}`, { token, signal });
}

export function setPlatformUserActive(
  token: string,
  userId: number,
  isActive: boolean,
  reason?: string,
): Promise<PlatformUserDetail> {
  return request(`/platform/users/${userId}/status`, {
    method: "POST",
    token,
    body: { is_active: isActive, confirm: true, ...(reason ? { reason } : {}) },
  });
}

export function changePlatformMembership(
  token: string,
  membershipId: number,
  change: { role?: MembershipRole; status?: "ACTIVE" | "INACTIVE" },
): Promise<PlatformOrgDetail> {
  return request(`/platform/memberships/${membershipId}`, {
    method: "POST",
    token,
    body: { ...change, confirm: true },
  });
}

export function listPlatformAudit(
  token: string,
  params: ListParams,
  signal?: AbortSignal,
): Promise<PageOf<AuditEntry>> {
  return request(`/platform/audit-logs${queryString(params)}`, { token, signal });
}

export function getPlatformSettings(
  token: string,
  signal?: AbortSignal,
): Promise<{ items: PlatformSettingItem[] }> {
  return request("/platform/settings", { token, signal });
}

export function savePlatformSettings(
  token: string,
  values: Record<string, boolean>,
): Promise<{ items: PlatformSettingItem[] }> {
  return request("/platform/settings", { method: "PUT", token, body: { values } });
}

// ------------------------------------------------------------ analytics (phase 16)

export type AnalyticsFilters = {
  preset?: string;
  start?: string;
  end?: string;
  category?: string;
  priority?: string;
  status?: string;
  room_id?: number;
  staff_membership_id?: number;
};

export type MaintenanceCounts = {
  OPEN: number;
  ASSIGNED: number;
  IN_PROGRESS: number;
  ON_HOLD: number;
  COMPLETED: number;
  CANCELLED: number;
  total: number;
  backlog: number;
};

export type ResolutionTimes = {
  count: number;
  average_hours: number | null;
  median_hours: number | null;
  min_hours: number | null;
  max_hours: number | null;
};

export type CompletionRate = {
  completed: number;
  total: number;
  rate: number | null;
};

export type PeriodData = {
  total: number;
  backlog: number;
  completed: number;
  completion_rate: number | null;
  avg_resolution_hours: number | null;
};

export type PeriodComparison = {
  current_period: { start: string | null; end: string | null };
  current: PeriodData;
  previous_period: { start: string | null; end: string | null } | null;
  previous: PeriodData | null;
  changes: Record<string, { absolute: number; percentage: number | null }> | null;
};

export type StaffWorkloadItem = {
  membership_id: number;
  staff_name: string;
  total_assignments: number;
  active_assignments: number;
  completed_assignments: number;
};

export type SpaceAnalytics = {
  total: number;
  active: number;
  inactive: number;
  bookable: number;
  by_type: Record<string, number>;
  top_maintenance_rooms: { room_id: number; room_name: string; request_count: number }[];
};

export type AnalyticsInsight = {
  id: string;
  title: string;
  explanation: string;
  severity: "warning" | "info";
  metric: number;
  previous_metric?: number;
  percentage_change?: number | null;
  rule: string;
  timestamp: string;
  link_filter: string | null;
};

export type OrganizationAnalytics = {
  period: { start: string | null; end: string | null };
  summary: MaintenanceCounts;
  by_priority: Record<string, number>;
  by_category: { category: string; count: number }[];
  completion_rate: CompletionRate;
  resolution_times: ResolutionTimes;
  volume_over_time: { date: string; count: number }[];
  comparison: PeriodComparison;
  staff_workload: StaffWorkloadItem[];
  spaces: SpaceAnalytics;
  insights: AnalyticsInsight[];
};

export type PlatformOrgAnalyticsSummary = {
  organization_id: number;
  name: string;
  organization_type: string;
  is_active: boolean;
  member_count: number;
  room_count: number;
  request_count: number;
  completed_count: number;
  completion_rate: number | null;
};

export type PlatformAnalytics = {
  organizations: { total: number; active: number; suspended: number };
  users: { total: number; active: number; suspended: number };
  memberships_by_role: Record<string, number>;
  maintenance: {
    total_requests: number;
    completed_requests: number;
    backlog: number;
    completion_rate: number | null;
  };
  organization_summaries: PlatformOrgAnalyticsSummary[];
  onboarding_trend: { month: string; count: number }[];
};

export type StaffAnalytics = {
  period: { start: string | null; end: string | null };
  personal: {
    total_assignments: number;
    active_assignments: number;
    completed_assignments: number;
    average_resolution_hours: number | null;
  };
};

export type ResidentAnalytics = {
  period: { start: string | null; end: string | null };
  summary: MaintenanceCounts;
  volume_over_time: { date: string; count: number }[];
  resolution_times: ResolutionTimes;
};

function analyticsQuery(filters: AnalyticsFilters): string {
  const params: Record<string, string | number | boolean | undefined | null> = {};
  if (filters.preset) params.preset = filters.preset;
  if (filters.start) params.start = filters.start;
  if (filters.end) params.end = filters.end;
  if (filters.category) params.category = filters.category;
  if (filters.priority) params.priority = filters.priority;
  if (filters.status) params.status = filters.status;
  if (filters.room_id) params.room_id = filters.room_id;
  if (filters.staff_membership_id) params.staff_membership_id = filters.staff_membership_id;
  return queryString(params);
}

export function getPlatformAnalytics(
  token: string,
  filters: AnalyticsFilters = {},
  signal?: AbortSignal,
): Promise<PlatformAnalytics> {
  return request(`/platform/analytics${analyticsQuery(filters)}`, { token, signal });
}

export function getOrganizationAnalytics(
  organizationId: number,
  token: string,
  filters: AnalyticsFilters = {},
  signal?: AbortSignal,
): Promise<OrganizationAnalytics> {
  return request(
    `/organizations/${organizationId}/analytics${analyticsQuery(filters)}`,
    { token, signal },
  );
}

export function getOrganizationInsights(
  organizationId: number,
  token: string,
  filters: AnalyticsFilters = {},
  signal?: AbortSignal,
): Promise<{ insights: AnalyticsInsight[] }> {
  return request(
    `/organizations/${organizationId}/analytics/insights${analyticsQuery(filters)}`,
    { token, signal },
  );
}

export function getStaffAnalytics(
  organizationId: number,
  token: string,
  filters: AnalyticsFilters = {},
  signal?: AbortSignal,
): Promise<StaffAnalytics> {
  return request(
    `/organizations/${organizationId}/analytics/staff${analyticsQuery(filters)}`,
    { token, signal },
  );
}

export function getResidentAnalytics(
  organizationId: number,
  token: string,
  filters: AnalyticsFilters = {},
  signal?: AbortSignal,
): Promise<ResidentAnalytics> {
  return request(
    `/organizations/${organizationId}/analytics/resident${analyticsQuery(filters)}`,
    { token, signal },
  );
}

export function exportMaintenanceCsvFetch(
  organizationId: number,
  token: string,
  filters: AnalyticsFilters = {},
  signal?: AbortSignal,
): Promise<Blob> {
  return requestBlob(
    `/organizations/${organizationId}/analytics/export/maintenance${analyticsQuery(filters)}`,
    token,
    signal,
  );
}

export function exportResidentCsvFetch(
  organizationId: number,
  token: string,
  filters: AnalyticsFilters = {},
  signal?: AbortSignal,
): Promise<Blob> {
  return requestBlob(
    `/organizations/${organizationId}/analytics/export/resident${analyticsQuery(filters)}`,
    token,
    signal,
  );
}


// ── Building Hierarchy API (WP1) ──────────────────────────────────────────────

import type {
  BuildingSummary,
  BuildingDetail,
  BlockDetail,
  FloorDetail,
  BuildingTree,
  BuildingCreateRequest,
  BuildingPatchRequest,
  BlockCreateRequest,
  BlockPatchRequest,
  FloorCreateRequest,
  FloorPatchRequest,
} from "../types/api";

export function listBuildings(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<BuildingSummary[]> {
  return request(`/organizations/${organizationId}/buildings`, {
    token,
    signal,
  });
}

export function createBuilding(
  organizationId: number,
  body: BuildingCreateRequest,
  token: string,
): Promise<BuildingDetail> {
  return request(`/organizations/${organizationId}/buildings`, {
    method: "POST",
    token,
    body,
  });
}

export function getBuilding(
  organizationId: number,
  buildingId: number,
  token: string,
  signal?: AbortSignal,
): Promise<BuildingDetail> {
  return request(`/organizations/${organizationId}/buildings/${buildingId}`, {
    token,
    signal,
  });
}

export function updateBuilding(
  organizationId: number,
  buildingId: number,
  body: BuildingPatchRequest,
  token: string,
): Promise<BuildingDetail> {
  return request(`/organizations/${organizationId}/buildings/${buildingId}`, {
    method: "PATCH",
    token,
    body,
  });
}

export function getBuildingTree(
  organizationId: number,
  buildingId: number,
  token: string,
  signal?: AbortSignal,
): Promise<BuildingTree> {
  return request(`/organizations/${organizationId}/buildings/${buildingId}/tree`, {
    token,
    signal,
  });
}

export function listBlocks(
  organizationId: number,
  buildingId: number,
  token: string,
  signal?: AbortSignal,
): Promise<BlockDetail[]> {
  return request(
    `/organizations/${organizationId}/buildings/${buildingId}/blocks`,
    { token, signal },
  );
}

export function createBlock(
  organizationId: number,
  buildingId: number,
  body: BlockCreateRequest,
  token: string,
): Promise<BlockDetail> {
  return request(
    `/organizations/${organizationId}/buildings/${buildingId}/blocks`,
    {
      method: "POST",
      token,
      body,
    },
  );
}

export function updateBlock(
  organizationId: number,
  buildingId: number,
  blockId: number,
  body: BlockPatchRequest,
  token: string,
): Promise<BlockDetail> {
  return request(
    `/organizations/${organizationId}/buildings/${buildingId}/blocks/${blockId}`,
    {
      method: "PATCH",
      token,
      body,
    },
  );
}

export function listFloors(
  organizationId: number,
  buildingId: number,
  token: string,
  signal?: AbortSignal,
): Promise<FloorDetail[]> {
  return request(
    `/organizations/${organizationId}/buildings/${buildingId}/floors`,
    { token, signal },
  );
}

export function createFloor(
  organizationId: number,
  buildingId: number,
  body: FloorCreateRequest,
  token: string,
): Promise<FloorDetail> {
  return request(
    `/organizations/${organizationId}/buildings/${buildingId}/floors`,
    {
      method: "POST",
      token,
      body,
    },
  );
}

export function updateFloor(
  organizationId: number,
  buildingId: number,
  floorId: number,
  body: FloorPatchRequest,
  token: string,
): Promise<FloorDetail> {
  return request(
    `/organizations/${organizationId}/buildings/${buildingId}/floors/${floorId}`,
    {
      method: "PATCH",
      token,
      body,
    },
  );
}


// -- Room On-Call & Sub-Issues (WP2) -------------------------------------------

import type {
  MaintenanceIssue,
  MaintenanceIssueCreate,
  RoomOnCallView,
} from "../types/api";

export function resolveMaintenanceIssue(
  organizationId: number,
  requestId: number,
  issueId: number,
  token: string,
  resolutionNotes?: string,
): Promise<MaintenanceIssue> {
  return request<MaintenanceIssue>(
    `${maintenanceRequestPath(organizationId, requestId)}/issues/${issueId}/resolve`,
    {
      method: "POST",
      token,
      body: { resolution_notes: resolutionNotes ?? null },
    },
  );
}

export function reopenMaintenanceIssue(
  organizationId: number,
  requestId: number,
  issueId: number,
  token: string,
  note?: string,
): Promise<MaintenanceIssue> {
  return request<MaintenanceIssue>(
    `${maintenanceRequestPath(organizationId, requestId)}/issues/${issueId}/reopen`,
    {
      method: "POST",
      token,
      body: note ? { note } : {},
    },
  );
}

export function getRoomOnCall(
  organizationId: number,
  roomId: number,
  token: string,
  signal?: AbortSignal,
): Promise<RoomOnCallView> {
  return request<RoomOnCallView>(
    `/organizations/${organizationId}/rooms/${roomId}/on-call`,
    { token, signal },
  );
}


// ── Platform Console: Organization & Admin Management ──────────────────────

export type CreatePlatformOrgInput = {
  name: string;
  slug?: string;
  organization_type?: string;
  description?: string;
  address?: string;
  contact_email?: string;
  contact_phone?: string;
  timezone?: string;
  preset?: string;
  admin_user_id?: number;
  admin_invite_email?: string;
  admin_invite_name?: string;
};

export type UpdatePlatformOrgInput = {
  name?: string;
  slug?: string;
  organization_type?: string;
  description?: string;
  address?: string;
  contact_email?: string;
  contact_phone?: string;
  timezone?: string;
  is_active?: boolean;
};

export function createPlatformOrganization(
  token: string,
  body: CreatePlatformOrgInput,
): Promise<
  PlatformOrgDetail & {
    invitation?: {
      id: number;
      token: string;
      invite_url: string;
      invite_path: string;
      email: string;
    };
    assigned_admin?: {
      user_id: number;
      full_name: string;
      email: string;
    };
  }
> {
  return request("/platform/organizations", {
    method: "POST",
    token,
    body,
  });
}

export function updatePlatformOrganization(
  token: string,
  organizationId: number,
  body: UpdatePlatformOrgInput,
): Promise<PlatformOrgDetail> {
  return request(`/platform/organizations/${organizationId}`, {
    method: "PATCH",
    token,
    body,
  });
}

export function getPlatformOrgAdmins(
  token: string,
  organizationId: number,
  signal?: AbortSignal,
): Promise<PlatformOrgAdminsData> {
  return request(`/platform/organizations/${organizationId}/admins`, {
    token,
    signal,
  });
}

export function getEligibleAdminUsers(
  token: string,
  organizationId: number,
  search?: string,
  signal?: AbortSignal,
): Promise<{ items: EligibleAdminUser[] }> {
  const query = search ? `?q=${encodeURIComponent(search)}` : "";
  return request(`/platform/organizations/${organizationId}/eligible-users${query}`, {
    token,
    signal,
  });
}

export function assignPlatformOrgAdmin(
  token: string,
  organizationId: number,
  userId: number,
): Promise<PlatformOrgAdminsData> {
  return request(`/platform/organizations/${organizationId}/admins/assign`, {
    method: "POST",
    token,
    body: { user_id: userId, confirm: true },
  });
}

export function removePlatformOrgAdmin(
  token: string,
  organizationId: number,
  membershipId: number,
  force: boolean = false,
): Promise<{ status: string; detail: string }> {
  return request(`/platform/organizations/${organizationId}/admins/${membershipId}?confirm=true${force ? "&force=true" : ""}`, {
    method: "DELETE",
    token,
  });
}

export function invitePlatformOrgAdmin(
  token: string,
  organizationId: number,
  email: string,
  fullName?: string,
): Promise<PlatformAdminInvitation & { token?: string; invite_url?: string; invite_path?: string }> {
  return request(`/platform/organizations/${organizationId}/admins/invite`, {
    method: "POST",
    token,
    body: { email, full_name: fullName || null },
  });
}

export function resendAdminInvitation(
  token: string,
  organizationId: number,
  invitationId: number,
): Promise<{ id: number; email: string; token: string; invite_url?: string; invite_path?: string }> {
  return request(
    `/platform/organizations/${organizationId}/admins/invitations/${invitationId}/resend`,
    {
      method: "POST",
      token,
    },
  );
}

export function listPlatformInvitations(
  token: string,
  params?: { status?: string; role?: string; q?: string; organization_id?: number; limit?: number; offset?: number },
): Promise<{
  items: Array<{
    id: number;
    email: string;
    role: string;
    status: string;
    organization_id: number;
    organization_name: string;
    invited_by_name: string;
    created_at: string;
    expires_at: string;
    accepted_at: string | null;
    is_expired: boolean;
  }>;
  total: number;
  pending_count: number;
  accepted_count: number;
  expired_count: number;
  revoked_count: number;
}> {
  const q = new URLSearchParams();
  if (params?.status) q.set("status", params.status);
  if (params?.role) q.set("role", params.role);
  if (params?.q) q.set("q", params.q);
  if (params?.organization_id) q.set("organization_id", String(params.organization_id));
  if (params?.limit) q.set("limit", String(params.limit));
  if (params?.offset) q.set("offset", String(params.offset));
  const queryStr = q.toString() ? `?${q.toString()}` : "";
  return request(`/platform/invitations${queryStr}`, { token });
}

export function listAllPlatformAdmins(
  token: string,
  params?: { status?: string; q?: string; organization_id?: number; limit?: number; offset?: number },
): Promise<{
  items: Array<{
    membership_id: number;
    user_id: number;
    full_name: string;
    email: string;
    organization_id: number;
    organization_name: string;
    organization_is_active: boolean;
    status: string;
    assigned_at: string;
    last_activity: string;
  }>;
  total: number;
  active_total: number;
}> {
  const q = new URLSearchParams();
  if (params?.status) q.set("status", params.status);
  if (params?.q) q.set("q", params.q);
  if (params?.organization_id) q.set("organization_id", String(params.organization_id));
  if (params?.limit) q.set("limit", String(params.limit));
  if (params?.offset) q.set("offset", String(params.offset));
  const queryStr = q.toString() ? `?${q.toString()}` : "";
  return request(`/platform/admins${queryStr}`, { token });
}

export function revokeAdminInvitation(
  token: string,
  organizationId: number,
  invitationId: number,
): Promise<{ status: string; detail: string }> {
  return request(
    `/platform/organizations/${organizationId}/admins/invitations/${invitationId}/revoke`,
    {
      method: "POST",
      token,
    },
  );
}

// ── Organization Admin Control Centre ───────────────────────────────────────

export function getAdminCenterOverview(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<AdminCenterOverview> {
  return request(`/organizations/${organizationId}/admin-center/overview`, {
    token,
    signal,
  });
}

export function getAdminCenterPeople(
  organizationId: number,
  token: string,
  params?: { role?: string; status?: string; search?: string },
  signal?: AbortSignal,
): Promise<{ items: AdminCenterMember[]; total: number }> {
  const q = queryString(params ?? {});
  return request(`/organizations/${organizationId}/admin-center/people${q}`, {
    token,
    signal,
  });
}

export function getAdminCenterManagers(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<{ items: ManagerOversightItem[]; total: number }> {
  return request(`/organizations/${organizationId}/admin-center/managers`, {
    token,
    signal,
  });
}

export function getAdminCenterStaff(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<{ items: StaffMonitoringItem[]; total: number }> {
  return request(`/organizations/${organizationId}/admin-center/staff`, {
    token,
    signal,
  });
}

export function getAdminCenterBuildingsHierarchy(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<any[] | { buildings: any[] }> {
  return request(`/organizations/${organizationId}/admin-center/buildings-hierarchy`, {
    token,
    signal,
  });
}

export function getAdminCenterRoomHistory(
  organizationId: number,
  roomId: number,
  token: string,
  signal?: AbortSignal,
): Promise<RoomDetailedHistory> {
  return request(`/organizations/${organizationId}/admin-center/rooms/${roomId}/history`, {
    token,
    signal,
  });
}

export function getAdminCenterComplaints(
  organizationId: number,
  token: string,
  params?: { status?: string; priority?: string; building_id?: number; search?: string },
  signal?: AbortSignal,
): Promise<{ items: ComplaintRegisterItem[]; total: number }> {
  const q = queryString(params ?? {});
  return request(`/organizations/${organizationId}/admin-center/complaints${q}`, {
    token,
    signal,
  });
}

export function getAdminCenterRepairAnalytics(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<RepairAnalyticsData> {
  return request(`/organizations/${organizationId}/admin-center/repair-analytics`, {
    token,
    signal,
  });
}

export function getAdminCenterReports(
  organizationId: number,
  token: string,
  signal?: AbortSignal,
): Promise<OrganizationReportsData> {
  return request(`/organizations/${organizationId}/admin-center/reports`, {
    token,
    signal,
  });
}

export function getAdminCenterActivity(
  organizationId: number,
  token: string,
  limit: number = 50,
  signal?: AbortSignal,
): Promise<{ items: any[]; total: number }> {
  return request(`/organizations/${organizationId}/admin-center/activity?limit=${limit}`, {
    token,
    signal,
  });
}

// ------------------------------------------------------------ v2 owner area
export function getPlatformSupportOverview(
  token: string,
  organizationId: number,
  signal?: AbortSignal,
): Promise<PlatformSupportOverview> {
  return request(`/platform/organizations/${organizationId}/support/overview`, { token, signal });
}

export function getOwnerOverview(token: string, organizationId: number, signal?: AbortSignal): Promise<OwnerOverview> {
  return request(`/organizations/${organizationId}/owner`, { token, signal });
}

export function updateBillingContact(
  token: string,
  organizationId: number,
  billingContactEmail: string | null,
): Promise<BillingInfo> {
  return request(`/organizations/${organizationId}/billing`, {
    method: "PATCH",
    token,
    body: { billing_contact_email: billingContactEmail },
  });
}

export function setBackupOwner(token: string, organizationId: number, membershipId: number): Promise<OwnerOverview> {
  return request(`/organizations/${organizationId}/backup-owner`, {
    method: "PUT",
    token,
    body: { membership_id: membershipId },
  });
}

export function clearBackupOwner(token: string, organizationId: number): Promise<OwnerOverview> {
  return request(`/organizations/${organizationId}/backup-owner`, { method: "DELETE", token });
}

export function transferOwnership(
  token: string,
  organizationId: number,
  membershipId: number,
  password: string,
): Promise<unknown> {
  return request(`/organizations/${organizationId}/ownership/transfer`, {
    method: "POST",
    token,
    body: { membership_id: membershipId, password },
  });
}

export function exportWorkspace(token: string, organizationId: number): Promise<Record<string, unknown>> {
  return request(`/organizations/${organizationId}/export`, { token });
}

export function requestWorkspaceDeletion(
  token: string,
  organizationId: number,
  confirmName: string,
  password: string,
): Promise<DeletionState> {
  return request(`/organizations/${organizationId}/deletion`, {
    method: "POST",
    token,
    body: { confirm_name: confirmName, password },
  });
}

export function cancelWorkspaceDeletion(token: string, organizationId: number): Promise<DeletionState> {
  return request(`/organizations/${organizationId}/deletion`, { method: "DELETE", token });
}

export function getSupportAccessLog(
  token: string,
  organizationId: number,
  signal?: AbortSignal,
): Promise<SupportAccessLog> {
  return request(`/organizations/${organizationId}/support-access`, { token, signal });
}

export function grantSupportAccess(
  token: string,
  organizationId: number,
  hours: number,
  reason: string,
): Promise<SupportAccessGrant> {
  return request(`/organizations/${organizationId}/support-access`, {
    method: "POST",
    token,
    body: { hours, reason },
  });
}

export function revokeSupportAccess(
  token: string,
  organizationId: number,
  grantId: number,
): Promise<SupportAccessGrant> {
  return request(`/organizations/${organizationId}/support-access/${grantId}`, { method: "DELETE", token });
}

// ------------------------------------------------------------ v2 positions
export function getOrganizationPositions(
  token: string,
  organizationId: number,
  signal?: AbortSignal,
): Promise<OrganizationPositions> {
  return request(`/organizations/${organizationId}/positions`, { token, signal });
}

export function changeOrganizationTemplate(
  token: string,
  organizationId: number,
  templateKey: string,
): Promise<OrganizationPositions> {
  return request(`/organizations/${organizationId}/template`, {
    method: "PUT",
    token,
    body: { template_key: templateKey },
  });
}

export function changeMemberPosition(
  token: string,
  organizationId: number,
  membershipId: number,
  positionKey: string,
): Promise<PositionChangeResult> {
  return request(`/organizations/${organizationId}/members/${membershipId}/position`, {
    method: "PUT",
    token,
    body: { position_key: positionKey },
  });
}

// ------------------------------------------------------------ v2 working areas
export function getMyArea(token: string, organizationId: number, signal?: AbortSignal): Promise<AreaView> {
  return request(`/organizations/${organizationId}/my-area`, { token, signal });
}

export function getAreaOptions(token: string, organizationId: number, signal?: AbortSignal): Promise<AreaOptions> {
  return request(`/organizations/${organizationId}/area-options`, { token, signal });
}

export function getMemberArea(token: string, organizationId: number, membershipId: number): Promise<AreaView> {
  return request(`/organizations/${organizationId}/members/${membershipId}/area`, { token });
}

export function setMemberArea(
  token: string,
  organizationId: number,
  membershipId: number,
  change: AreaChange,
): Promise<AreaView> {
  return request(`/organizations/${organizationId}/members/${membershipId}/area`, {
    method: "PUT",
    token,
    body: change,
  });
}

// ------------------------------------------------------------ v2 teams & routing
export function claimMaintenanceRequest(
  organizationId: number,
  requestId: number,
  token: string,
): Promise<MaintenanceRequestDetails> {
  return request<MaintenanceRequestDetails>(`${maintenanceRequestPath(organizationId, requestId)}/claim`, {
    method: "POST",
    token,
  });
}

export function changeMaintenanceRequestTeam(
  organizationId: number,
  requestId: number,
  teamId: number | null,
  token: string,
): Promise<MaintenanceRequestDetails> {
  return request<MaintenanceRequestDetails>(`${maintenanceRequestPath(organizationId, requestId)}/team`, {
    method: "PUT",
    token,
    body: { team_id: teamId },
  });
}

export function listTeams(token: string, organizationId: number, signal?: AbortSignal): Promise<TeamsOverview> {
  return request(`/organizations/${organizationId}/teams`, { token, signal });
}

export function createTeam(token: string, organizationId: number, name: string, autoAssign: boolean): Promise<TeamInfo> {
  return request(`/organizations/${organizationId}/teams`, { method: "POST", token, body: { name, auto_assign: autoAssign } });
}

export function updateTeam(
  token: string,
  organizationId: number,
  teamId: number,
  change: { name?: string; auto_assign?: boolean; is_active?: boolean },
): Promise<TeamInfo> {
  return request(`/organizations/${organizationId}/teams/${teamId}`, { method: "PATCH", token, body: change });
}

export function routeWaitingRequests(
  token: string,
  organizationId: number,
): Promise<TeamsOverview & { checked: number; routed: number; auto_assigned: number; still_in_manager_queue: number }> {
  return request(`/organizations/${organizationId}/teams/route-waiting`, { method: "POST", token });
}

export function addTemplateTeams(token: string, organizationId: number): Promise<TeamsOverview> {
  return request(`/organizations/${organizationId}/teams/template`, { method: "POST", token });
}

export function addRoutingRule(
  token: string,
  organizationId: number,
  teamId: number,
  rule: { category: string; building_id: number | null; priority: number },
): Promise<TeamInfo> {
  return request(`/organizations/${organizationId}/teams/${teamId}/rules`, { method: "POST", token, body: rule });
}

export function deleteRoutingRule(token: string, organizationId: number, ruleId: number): Promise<TeamInfo> {
  return request(`/organizations/${organizationId}/routing-rules/${ruleId}`, { method: "DELETE", token });
}

export function addTeamMember(token: string, organizationId: number, teamId: number, membershipId: number): Promise<TeamInfo> {
  return request(`/organizations/${organizationId}/teams/${teamId}/members`, {
    method: "POST",
    token,
    body: { membership_id: membershipId },
  });
}

export function removeTeamMember(
  token: string,
  organizationId: number,
  teamId: number,
  membershipId: number,
): Promise<TeamInfo & { jobs_returned_to_team_queue: number[] }> {
  return request(`/organizations/${organizationId}/teams/${teamId}/members/${membershipId}`, { method: "DELETE", token });
}

// ------------------------------------------------------------ v2 joining
export function createInvitationWithExtras(
  organizationId: number,
  payload: InvitePayload,
  token: string,
): Promise<InvitationCreated> {
  return request<InvitationCreated>(`/organizations/${organizationId}/invitations`, { method: "POST", token, body: payload });
}

export function getFlatOptions(token: string, organizationId: number, signal?: AbortSignal): Promise<{ items: FlatOption[] }> {
  return request(`/organizations/${organizationId}/flat-options`, { token, signal });
}

export function setMemberHome(
  token: string,
  organizationId: number,
  membershipId: number,
  roomId: number | null,
): Promise<{ membership_id: number; home_room_id: number | null; home_label: string | null }> {
  return request(`/organizations/${organizationId}/members/${membershipId}/home`, { method: "PUT", token, body: { room_id: roomId } });
}

export function listJoinCodes(token: string, organizationId: number, signal?: AbortSignal): Promise<{ items: JoinCodeInfo[] }> {
  return request(`/organizations/${organizationId}/join-codes`, { token, signal });
}

export function createJoinCode(
  token: string,
  organizationId: number,
  buildingId: number | null,
  expiresInDays: number | null,
): Promise<JoinCodeInfo> {
  return request(`/organizations/${organizationId}/join-codes`, {
    method: "POST",
    token,
    body: { building_id: buildingId, expires_in_days: expiresInDays },
  });
}

export function setJoinCodeActive(token: string, organizationId: number, codeId: number, isActive: boolean): Promise<JoinCodeInfo> {
  return request(`/organizations/${organizationId}/join-codes/${codeId}`, { method: "PATCH", token, body: { is_active: isActive } });
}

export function listJoinRequests(token: string, organizationId: number, signal?: AbortSignal): Promise<{ items: JoinRequestInfo[] }> {
  return request(`/organizations/${organizationId}/join-requests`, { token, signal });
}

export function approveJoinRequest(token: string, organizationId: number, requestId: number, roomId?: number | null): Promise<JoinRequestInfo> {
  return request(`/organizations/${organizationId}/join-requests/${requestId}/approve`, {
    method: "POST",
    token,
    body: { room_id: roomId ?? null },
  });
}

export function declineJoinRequest(token: string, organizationId: number, requestId: number): Promise<JoinRequestInfo> {
  return request(`/organizations/${organizationId}/join-requests/${requestId}/decline`, { method: "POST", token });
}

export function getMyJoinRequests(token: string, signal?: AbortSignal): Promise<{ items: JoinRequestInfo[] }> {
  return request(`/me/join-requests`, { token, signal });
}

export function joinWithCode(token: string, code: string, roomId: number | null, note?: string): Promise<JoinRequestInfo> {
  return request(`/me/join-requests`, { method: "POST", token, body: { code, room_id: roomId, note: note || null } });
}

export function cancelMyJoinRequest(token: string, requestId: number): Promise<JoinRequestInfo> {
  return request(`/me/join-requests/${requestId}/cancel`, { method: "POST", token });
}

export function previewJoinCode(code: string, signal?: AbortSignal): Promise<JoinCodePreview> {
  return request(`/public/join/${encodeURIComponent(code)}`, { signal });
}

export function joinAsNewPerson(
  code: string,
  body: { full_name: string; email: string; password: string; room_id: number | null; note?: string },
): Promise<JoinRequestInfo> {
  return request(`/public/join/${encodeURIComponent(code)}`, { method: "POST", body: { ...body, note: body.note || null } });
}

export function getWorkspacePage(slug: string, signal?: AbortSignal): Promise<WorkspacePage> {
  return request(`/public/workspaces/${encodeURIComponent(slug)}`, { signal });
}

export function trackTicket(ticket: string, signal?: AbortSignal): Promise<TicketStatus> {
  return request(`/public/track/${encodeURIComponent(ticket)}`, { signal });
}

// ------------------------------------------------------------ v2 HQ door and plans
export function hqPasswordStep(email: string, password: string): Promise<HQPasswordStepResult> {
  return request(`/auth/hq/login`, { method: "POST", body: { email, password } });
}

export function hqCodeStep(challenge: string, code: string): Promise<LoginResponse> {
  return request(`/auth/hq/verify`, { method: "POST", body: { challenge, code } });
}

export function getPlanCatalog(token: string, signal?: AbortSignal): Promise<{ plans: PlanInfo[]; trial_days: number }> {
  return request(`/platform/plans`, { token, signal });
}

export function setOrganizationSubscription(
  token: string,
  organizationId: number,
  change: { plan?: string; subscription_status?: string; extend_trial_days?: number },
): Promise<PlatformOrgSummary> {
  return request(`/platform/organizations/${organizationId}/subscription`, { method: "PATCH", token, body: change });
}

// --- Harbour Assistant ------------------------------------------------------

export interface AssistantInfo {
  ai_enabled: boolean;
  provider?: string | null;
  starters: string[];
  page?: { title: string; tip: string } | null;
}

export interface AssistantTurn {
  role: "user" | "assistant";
  content: string;
}

export interface AssistantReply {
  answer: string;
  mode: "ai" | "guide";
  suggestions: { title: string; link: string }[];
  /** Numbered steps; text between ** ** is a menu, page or button name. */
  steps?: string[];
  title?: string | null;
  link?: string | null;
  note?: string | null;
}

export function getAssistantInfo(organizationId: number, token: string, signal?: AbortSignal, page?: string) {
  const query = page ? `?page=${encodeURIComponent(page)}` : "";
  return request<AssistantInfo>(`/organizations/${organizationId}/assistant${query}`, { token, signal });
}

export function askAssistant(
  organizationId: number,
  question: string,
  history: AssistantTurn[],
  token: string,
  page?: string,
) {
  return request<AssistantReply>(`/organizations/${organizationId}/assistant`, {
    method: "POST",
    token,
    body: { question, history: history.slice(-12), page: page ?? null },
  });
}


export function changePassword(token: string, currentPassword: string, newPassword: string): Promise<LoginResponse> {
  return request<LoginResponse>(`/auth/change-password`, {
    method: "POST",
    token,
    body: { current_password: currentPassword, new_password: newPassword },
  });
}
