/** OWNER is the workspace owner; ORGANIZATION_ADMIN is shown as "Co-admin". */
export type MembershipRole = "RESIDENT" | "STAFF" | "MANAGER" | "ORGANIZATION_ADMIN" | "OWNER";
export type MembershipStatus = "ACTIVE" | "INACTIVE";
export type OrganizationType =
  | "HOSTEL"
  | "RESIDENTIAL"
  | "HOTEL"
  | "COWORKING"
  | "HEALTHCARE"
  | "OTHER";
export type RequestStatus =
  | "OPEN"
  | "ASSIGNED"
  | "IN_PROGRESS"
  | "ON_HOLD"
  | "COMPLETED"
  | "CANCELLED";
export type Priority = "LOW" | "MEDIUM" | "HIGH" | "URGENT";
export type RoomType =
  | "ACCOMMODATION"
  | "STUDY"
  | "COMMON"
  | "LAUNDRY"
  | "GYM"
  | "MEETING"
  | "EVENT"
  | "OTHER";
export type BookingStatus =
  | "PENDING"
  | "CONFIRMED"
  | "REJECTED"
  | "CANCELLED"
  | "COMPLETED";
export type InformationSectionType = "FACILITY" | "POLICY" | "RESIDENT_INFO" | "FAQ";
export type ContactCategory =
  | "MANAGEMENT"
  | "RECEPTION"
  | "MAINTENANCE"
  | "SECURITY"
  | "FACILITIES"
  | "HOSPITALITY"
  | "EMERGENCY"
  | "MEDICAL"
  | "HOUSEKEEPING"
  | "OTHER";
export type InformationAudience = "ALL" | "RESIDENTS" | "STAFF" | "MANAGERS";
export type ManagerWidget = "maintenance" | "bookings" | "spaces" | "information";
export type ResidentInformationSection =
  | "overview"
  | "contacts"
  | "facilities"
  | "policies"
  | "resident_info"
  | "faqs";
export type AnnouncementCategory =
  | "GENERAL"
  | "MAINTENANCE"
  | "SAFETY"
  | "EVENT"
  | "FACILITY"
  | "POLICY";
export type AnnouncementAudience = "ALL" | "RESIDENTS" | "STAFF" | "MANAGERS";
export type AnnouncementStatus = "DRAFT" | "PUBLISHED" | "ARCHIVED";

export interface Announcement {
  id: number;
  organization_id: number;
  title: string;
  body: string;
  category: AnnouncementCategory;
  audience: AnnouncementAudience;
  status: AnnouncementStatus;
  is_pinned: boolean;
  created_by_name: string;
  created_at: string;
  updated_at: string;
  published_at: string | null;
  expires_at: string | null;
}

export interface AnnouncementList {
  items: Announcement[];
  total: number;
  limit: number;
  offset: number;
}

export interface NotificationItem {
  id: number;
  notification_type: string;
  title: string;
  message: string;
  read_at: string | null;
  created_at: string;
  resource_type: string | null;
  resource_id: number | null;
  destination: string | null;
}

export interface NotificationList {
  items: NotificationItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface OrganizationMembershipProfile {
  organization_id: number;
  organization_name: string;
  role: MembershipRole;
  status: MembershipStatus;
  organization_slug?: string | null;
}

export interface OrganizationAccessMembership {
  organization_id: number;
  organization_name: string;
  organization_slug: string;
  organization_type: OrganizationType;
  organization_is_active: boolean;
  membership_id: number;
  role: MembershipRole;
  status: MembershipStatus;
  /** Set by the app shell: true when the signed-in user owns this workspace. */
  is_owner?: boolean;
  /** v2 stage 2: the member's position in the workspace template. */
  position_key?: string | null;
  position_label?: string | null;
  member_label?: string | null;
  /** v2 joining: a resident's own flat. */
  home_room_id?: number | null;
  home_label?: string | null;
}

export interface UserProfile {
  id: number;
  full_name: string;
  email: string;
  is_active: boolean;
  is_platform_admin: boolean;
  memberships: OrganizationMembershipProfile[];
  /** v2: true only for a session opened at /hq with the authenticator code. */
  hq_session?: boolean;
}

export interface MaintenanceRequestSummary {
  id: number;
  /** v2: names for the room and asset, so lists don't show "Room #8". */
  room_name?: string | null;
  asset_name?: string | null;
  organization_id: number;
  created_by: number | null;
  /** MEMBER for in-app reports, PUBLIC_QR for anonymous reports made by scanning a room QR code. */
  source?: "MEMBER" | "PUBLIC_QR";
  reporter_name?: string | null;
  reporter_contact?: string | null;
  room_id: number | null;
  asset_id: number | null;
  title: string;
  description: string;
  category: string;
  priority: Priority;
  status: RequestStatus;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  /** v2 stage 4: routed team (null = manager queue). */
  team_id?: number | null;
  team_name?: string | null;
  current_assignment: {
    id: number;
    staff_membership_id: number | null;
    staff_name: string;
    assigned_at: string;
    accepted_at: string | null;
  } | null;
  issue_count?: number;
  resolved_issue_count?: number;
}

export interface MaintenanceIssue {
  id: number;
  maintenance_request_id: number;
  title: string;
  description: string;
  category: string;
  priority: Priority;
  status: RequestStatus;
  resolved_at: string | null;
  resolved_by_user_id: number | null;
  resolved_by_name: string | null;
  resolution_notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface MaintenanceIssueCreate {
  title: string;
  description: string;
  category?: string;
  priority?: Priority;
}

export interface MaintenanceRequestList {
  items: MaintenanceRequestSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface MaintenanceAssignment {
  id: number;
  staff_membership_id: number | null;
  staff_name: string;
  assigned_at: string;
  accepted_at: string | null;
}

export interface MaintenanceAssignmentHistory extends MaintenanceAssignment {
  assigned_by_user_id: number | null;
  assigned_by_name: string | null;
  ended_at: string | null;
  status: "ACTIVE" | "ACCEPTED" | "COMPLETED" | "ENDED";
}

export interface WorkNote {
  id: number;
  author_user_id: number | null;
  author_name: string;
  note: string;
  created_at: string;
}

export interface MaintenanceStatusHistory {
  id: number;
  previous_status: RequestStatus | null;
  new_status: RequestStatus;
  actor_user_id: number | null;
  actor_name: string;
  note: string | null;
  created_at: string;
}

export interface MaintenanceRequestDetails extends MaintenanceRequestSummary {
  assignment_history: MaintenanceAssignmentHistory[];
  work_notes: WorkNote[];
  status_history: MaintenanceStatusHistory[];
  issues?: MaintenanceIssue[];
}

export interface MaintenanceAttachment {
  id: number;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  uploaded_by_name: string;
  created_at: string;
  content_url: string;
}

export interface MaintenanceAttachmentList {
  items: MaintenanceAttachment[];
  total: number;
  limit: number;
  offset: number;
  max_per_request: number;
  max_file_bytes: number;
}

export type QRTargetType = "ROOM" | "ASSET";

export interface QRResource {
  target_type: QRTargetType;
  target_id: number;
  label: string;
  detail: string;
  is_active: boolean;
}

export interface QRResourceList {
  items: QRResource[];
  total: number;
  limit: number;
  offset: number;
}

export interface QRCodeRecord {
  id: number;
  target_type: QRTargetType;
  target_id: number;
  target_label: string;
  is_active: boolean;
  created_at: string;
  revoked_at: string | null;
  image_available: boolean;
  /** Only right after creation: the link printed inside the code. */
  public_url?: string | null;
}

export interface QRCodeList {
  items: QRCodeRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface PublicReportTarget {
  organization_name: string;
  location_label: string;
  location_detail: string;
  categories: string[];
}

export interface PublicReportReceipt {
  reference: string;
  /** v2: secret ticket number the reporter uses to follow the report. */
  ticket?: string | null;
  organization_name: string;
  location_label: string;
}

export interface QRResolution {
  organization_id: number;
  organization_name: string;
  target_type: QRTargetType;
  target_id: number;
  label: string;
  detail: string;
}

export interface OrganizationMember {
  id: number;
  user_id: number;
  full_name: string;
  email: string;
  user_is_active: boolean;
  role: MembershipRole;
  status: MembershipStatus;
  created_at: string;
  updated_at: string;
  position_key?: string | null;
  position_label?: string | null;
  /** v2 stage 3: the manager's or staff member's working area. */
  area_label?: string | null;
  /** v2 joining: a resident's flat. */
  home_room_id?: number | null;
  home_label?: string | null;
}

export type InvitationStatus = "PENDING" | "ACCEPTED" | "REVOKED" | "EXPIRED";

export interface InvitationSummary {
  id: number;
  email: string;
  role: MembershipRole;
  status: InvitationStatus;
  invited_by_name: string;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  created_at: string;
  position_key?: string | null;
  position_label?: string | null;
  /** v2 joining: what the person gets when they accept. */
  full_name?: string | null;
  area_label?: string | null;
  team_name?: string | null;
  room_label?: string | null;
}

export interface InvitationCreated {
  invitation: InvitationSummary;
  invite_path: string;
  invite_url: string;
  email_delivery: string;
  notice: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface InvitationPreview {
  status: InvitationStatus;
  organization_name: string | null;
  role: MembershipRole | null;
  email: string | null;
  expires_at: string | null;
  account_exists: boolean | null;
}

export interface InvitationAcceptance {
  organization_id: number;
  organization_name: string;
  role: MembershipRole;
  status: MembershipStatus;
  email: string;
}

export interface Space {
  id: number;
  organization_id: number;
  name: string;
  room_type: RoomType;
  description: string | null;
  capacity: number | null;
  amenities: string[];
  is_bookable: boolean;
  is_active: boolean;
  building_id?: number | null;
  block_id?: number | null;
  floor_id?: number | null;
  organization_timezone: string;
  created_at: string;
  updated_at: string;
}

export interface SpaceList {
  items: Space[];
  total: number;
  limit: number;
  offset: number;
}

export interface BookingStatusHistory {
  id: number;
  previous_status: BookingStatus | null;
  new_status: BookingStatus;
  actor_name: string;
  note: string | null;
  created_at: string;
}

export interface SpaceBooking {
  id: number;
  organization_id: number;
  room_id: number;
  room_name: string;
  room_type: RoomType;
  room_is_active: boolean;
  room_is_bookable: boolean;
  booked_by_user_id: number;
  booked_by_name: string;
  start_at: string;
  end_at: string;
  purpose: string | null;
  attendee_count: number | null;
  status: BookingStatus;
  reviewed_by_user_id: number | null;
  reviewed_at: string | null;
  decision_reason: string | null;
  organization_timezone: string;
  created_at: string;
  updated_at: string;
  status_history: BookingStatusHistory[];
}

export interface BookingList {
  items: SpaceBooking[];
  total: number;
  limit: number;
  offset: number;
}

export interface OrganizationProfile {
  building_name: string | null;
  introduction: string | null;
  description: string | null;
  address: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  website_url: string | null;
  office_hours: string | null;
  office_location: string | null;
  maintenance_contact: string | null;
  management_contact: string | null;
  support_contact: string | null;
  general_notices: string | null;
  accessibility_information: string | null;
  wifi_instructions: string | null;
  parking_information: string | null;
  visitor_policy: string | null;
  quiet_hours: string | null;
  shared_space_rules: string | null;
  waste_instructions: string | null;
  move_in_information: string | null;
  maintenance_instructions: string | null;
  emergency_procedures: string | null;
  is_published: boolean;
  updated_at: string | null;
}

export interface OrganizationContact {
  id: number;
  display_name: string;
  category: ContactCategory;
  phone: string | null;
  email: string | null;
  availability: string | null;
  description: string | null;
  is_emergency: boolean;
  location: string | null;
  audience: InformationAudience;
  display_order: number;
  is_published: boolean;
  is_archived: boolean;
  updated_at: string;
}

export interface OrganizationInformationSection {
  id: number;
  section_type: InformationSectionType;
  title: string;
  content: string;
  display_order: number;
  is_published: boolean;
  is_archived: boolean;
  updated_at: string;
}

export interface OrganizationInformation {
  organization_id: number;
  organization_name: string;
  organization_type: OrganizationType;
  organization_timezone: string;
  profile: OrganizationProfile;
  contacts: OrganizationContact[];
  sections: OrganizationInformationSection[];
  resident_sections: ResidentInformationSection[];
  manager_widgets?: ManagerWidget[];
}

export interface OrganizationSummary {
  id: number;
  name: string;
  slug: string;
  organization_type: OrganizationType;
  is_active: boolean;
  settings: {
    timezone: string;
    default_language: string;
    contact_email: string | null;
  };
  member_count: number;
  active_manager_count: number;
  created_at: string;
  updated_at: string;
}

export interface OrganizationListResponse {
  items: OrganizationSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
}

export interface RegisterRequest {
  full_name: string;
  email: string;
  password: string;
  organization_name: string;
  organization_type: OrganizationType;
  /** Optional; whoever creates a workspace becomes its Owner. */
  membership_role?: "OWNER" | "ORGANIZATION_ADMIN";
}

export interface RegisterResponse {
  id: number;
  full_name: string;
  email: string;
  organization: {
    id: number;
    name: string;
    role: MembershipRole;
    status: MembershipStatus;
  };
}

export type DashboardRole = "RESIDENT" | "STAFF" | "MANAGER" | "ORGANIZATION_ADMIN";
export type PresetStrategy = "preview" | "keep" | "merge" | "reset";
export type InformationFieldType =
  | "SHORT_TEXT"
  | "LONG_TEXT"
  | "PHONE"
  | "EMAIL"
  | "URL"
  | "BOOLEAN"
  | "DATE";

export interface DashboardSection {
  widget: string;
  visible: boolean;
  title: string | null;
  label: string;
  description: string;
  path: string;
  category?: string | null;
}

export interface EffectiveDashboard {
  organization_id: number;
  role: DashboardRole;
  preset: string;
  labels: Record<string, string>;
  sections: DashboardSection[];
  organization_sections: DashboardSection[];
  has_personal_preferences: boolean;
}

export interface ExperienceLayout {
  version: number;
  published_at: string | null;
  has_unpublished_changes: boolean;
  draft: DashboardSection[];
  published: DashboardSection[] | null;
}

export interface ExperienceConfig {
  organization_type: string;
  preset: string;
  labels: Record<string, string>;
  preset_labels: Record<string, string>;
  disabled_features: string[];
  layouts: Record<DashboardRole, ExperienceLayout>;
  catalog: {
    presets: { id: string; label: string; description: string }[];
    widgets: { id: string; label: string; description: string; roles: DashboardRole[] }[];
    label_keys: string[];
  };
}

export interface PresetChangeSummary {
  current_preset: string;
  new_preset: string;
  strategy: PresetStrategy;
  applied: boolean;
  layout_changes: { role: DashboardRole; would_add: string[]; would_hide: string[] }[];
  custom_labels_in_conflict: string[];
  current_labels: Record<string, string>;
}

export interface InformationField {
  id: number;
  key: string;
  label: string;
  description: string | null;
  field_type: InformationFieldType;
  is_required: boolean;
  audience: InformationAudience;
  display_order: number;
  is_archived: boolean;
  value: string | null;
  missing_required: boolean;
}

export interface ConversationSummary {
  id: number;
  subject: string;
  status: "OPEN" | "RESOLVED";
  resident_user_id: number;
  resident_name: string;
  last_message_at: string;
  created_at: string;
  unread: boolean;
}

export interface ConversationMessage {
  id: number;
  body: string;
  from_resident: boolean;
  sender_name: string;
  is_mine: boolean;
  created_at: string;
}

export interface ConversationList {
  items: ConversationSummary[];
  total: number;
  unread_count: number;
}

export interface ConversationDetail extends ConversationSummary {
  messages: ConversationMessage[];
}


// ── Building Hierarchy (WP1) ──────────────────────────────────────────────────

export interface BuildingSummary {
  id: number;
  organization_id: number;
  name: string;
  code: string | null;
  address: string | null;
  is_active: boolean;
  block_count: number;
  floor_count: number;
  room_count: number;
  created_at: string;
  updated_at: string;
}

export interface BuildingDetail {
  id: number;
  organization_id: number;
  name: string;
  code: string | null;
  address: string | null;
  description: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface BlockDetail {
  id: number;
  organization_id: number;
  building_id: number;
  name: string;
  code: string | null;
  description: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface FloorDetail {
  id: number;
  organization_id: number;
  building_id: number;
  block_id: number | null;
  floor_number: number;
  floor_label: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface RoomHierarchyPath {
  building_id: number | null;
  building_name: string | null;
  block_id: number | null;
  block_name: string | null;
  floor_id: number | null;
  floor_number: number | null;
  floor_label: string | null;
}

export interface RoomWithPath {
  id: number;
  name: string;
  room_type: string;
  capacity: number | null;
  is_bookable: boolean;
  is_active: boolean;
  hierarchy: RoomHierarchyPath;
}

export interface FloorNode {
  floor: FloorDetail;
  rooms: RoomWithPath[];
}

export interface BlockNode {
  block: BlockDetail;
  floors: FloorNode[];
  rooms: RoomWithPath[];
}

export interface BuildingTree {
  building: BuildingDetail;
  blocks: BlockNode[];
  floors: FloorNode[];
  rooms: RoomWithPath[];
}

export interface BuildingCreateRequest {
  name: string;
  code?: string;
  address?: string;
  description?: string;
}

export interface BuildingPatchRequest {
  name?: string;
  code?: string;
  address?: string;
  description?: string;
  is_active?: boolean;
}

export interface BlockCreateRequest {
  name: string;
  code?: string;
  description?: string;
}

export interface BlockPatchRequest {
  name?: string;
  code?: string;
  description?: string;
  is_active?: boolean;
}

export interface FloorCreateRequest {
  floor_number: number;
  floor_label?: string;
  block_id?: number;
}

export interface FloorPatchRequest {
  floor_number?: number;
  floor_label?: string;
  block_id?: number;
  is_active?: boolean;
}


// ── Room On-Call Views (WP2) ──────────────────────────────────────────────────

export interface RoomHierarchyInfo {
  building_id: number | null;
  building_name: string | null;
  block_id: number | null;
  block_name: string | null;
  floor_id: number | null;
  floor_number: number | null;
  floor_label: string | null;
  path: string;
}

export interface RoomOnCallView {
  room_id: number;
  organization_id: number;
  name: string;
  room_type: string;
  description: string | null;
  capacity: number | null;
  is_active: boolean;
  is_bookable: boolean;
  amenities: string[];
  hierarchy: RoomHierarchyInfo;
  open_complaints: MaintenanceRequestDetails[];
  complaint_history: MaintenanceRequestDetails[];
  assigned_staff_names: string[];
}


// ── Organization Admin & Control Centre Types ───────────────────────────────

export type PlatformAdminItem = {
  membership_id: number;
  user_id: number;
  full_name: string;
  email: string;
  assigned_at: string;
  status: "ACTIVE" | "INACTIVE";
  last_activity_at: string | null;
  role?: "OWNER" | "ORGANIZATION_ADMIN";
  is_owner?: boolean;
  is_backup_owner?: boolean;
};

export type PlatformAdminInvitation = {
  id: number;
  email: string;
  role: string;
  status: string;
  expires_at: string;
  created_at: string;
};

export type PlatformOrgAdminsData = {
  organization_id: number;
  organization_name: string;
  admins: PlatformAdminItem[];
  pending_invitations: PlatformAdminInvitation[];
  total_admins: number;
};

export type EligibleAdminUser = {
  user_id: number;
  full_name: string;
  email: string;
  is_active: boolean;
  is_platform_admin?: boolean;
  current_org_role: string | null;
  current_role_in_org?: string | null;
  is_already_admin?: boolean;
  memberships?: { organization_id: number; organization_name: string; role: string; status: string }[];
  all_memberships?: { organization_name: string; role: string }[];
};

export type AdminCenterOverview = {
  organization: {
    id: number;
    name: string;
    slug: string;
    organization_type: string;
    is_active: boolean;
    description: string | null;
    address: string | null;
    contact_email: string | null;
    contact_phone: string | null;
  };
  counts: {
    buildings: number;
    blocks: number;
    floors: number;
    rooms: number;
    org_admins: number;
    managers: number;
    staff: number;
    residents: number;
    total_active_members: number;
    pending_invitations: number;
  };
  complaint_counts: {
    open: number;
    in_progress: number;
    on_hold: number;
    completed: number;
    cancelled: number;
    total: number;
    overdue: number;
  };
  bookings: { total: number; pending: number; confirmed: number };
  recent_activity: {
    id: number;
    action: string;
    entity_type: string;
    summary: string;
    created_at: string;
    actor_name: string | null;
  }[];
};

export type AdminCenterMember = {
  id: number;
  user_id: number;
  full_name: string;
  email: string;
  role: MembershipRole;
  status: MembershipStatus;
  created_at: string;
  last_activity_at: string | null;
  position_label?: string | null;
};

export type ManagerOversightItem = {
  user_id: number;
  full_name: string;
  email: string;
  status: string;
  managed_buildings: string[];
  assigned_tasks_count: number;
  open_tasks: number;
  in_progress_tasks: number;
  completed_tasks: number;
  overdue_tasks: number;
  last_active_at: string | null;
};

export type StaffMonitoringItem = {
  user_id: number;
  full_name: string;
  email: string;
  status: string;
  active_assignments_count: number;
  active_tasks: {
    complaint_id: number;
    title: string;
    priority: string;
    building: string;
    room: string;
    assigned_at: string | null;
    work_started_at: string | null;
    active_repair_duration_seconds: number | null;
    is_overdue: boolean;
  }[];
  completed_tasks_count: number;
  last_active_at: string | null;
};

export type RoomDetailedHistory = {
  room: {
    id: number;
    unit_number: string;
    room_type: string;
    building: string;
    block: string;
    floor: string;
    occupants_count: number;
  };
  complaints_count: number;
  recurring_issue_flag: boolean;
  complaints: {
    id: number;
    title: string;
    category: string;
    priority: string;
    status: string;
    created_at: string;
    resolved_at: string | null;
    total_resolution_time_seconds: number | null;
    staff_name: string | null;
  }[];
};

export type ComplaintRegisterItem = {
  id: number;
  title: string;
  description: string;
  category: string;
  priority: string;
  status: string;
  building_name: string;
  block_name: string;
  floor_name: string;
  room_number: string;
  reported_by_name: string;
  reported_by_email: string;
  assigned_staff_name: string | null;
  manager_name: string | null;
  reported_at: string;
  acknowledged_at: string | null;
  assigned_at: string | null;
  work_started_at: string | null;
  resolved_at: string | null;
  time_to_acknowledge_seconds: number | null;
  time_to_assign_seconds: number | null;
  waiting_time_seconds: number | null;
  active_repair_duration_seconds: number | null;
  total_resolution_time_seconds: number | null;
  is_overdue: boolean;
  overdue_duration_seconds: number | null;
  status_history: {
    from_status: string | null;
    to_status: string;
    note: string | null;
    created_at: string;
    actor_name: string | null;
  }[];
};

export type RepairAnalyticsData = {
  summary: {
    total_reported: number;
    total_resolved: number;
    currently_open: number;
    overdue_count: number;
    avg_time_to_acknowledge_seconds: number | null;
    avg_time_to_assign_seconds: number | null;
    avg_waiting_time_seconds: number | null;
    avg_active_repair_duration_seconds: number | null;
    avg_total_resolution_time_seconds: number | null;
  };
  by_priority: Record<string, {
    count: number;
    avg_active_repair_duration_seconds: number | null;
    avg_total_resolution_time_seconds: number | null;
  }>;
  recent_cycles: {
    id: number;
    title: string;
    priority: string;
    reported_at: string;
    resolved_at: string | null;
    active_repair_duration_seconds: number | null;
    total_resolution_time_seconds: number | null;
  }[];
};

export type OrganizationReportsData = {
  daily_complaints_14d: { date: string; reported: number; resolved: number }[];
  monthly_complaints_12m: { month: string; reported: number; resolved: number }[];
  building_reports: {
    building_id: number;
    building_name: string;
    total_rooms: number;
    complaints_count: number;
    open_complaints: number;
    resolved_complaints: number;
    avg_resolution_seconds: number | null;
  }[];
  top_recurring_rooms: {
    room_id: number;
    unit_number: string;
    building_name: string;
    complaints_count: number;
  }[];
  staff_workload: {
    user_id: number;
    staff_name: string;
    active_tasks: number;
    completed_tasks: number;
  }[];
};
