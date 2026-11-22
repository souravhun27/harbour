export type PageOf<T> = { items: T[]; total: number; limit: number; offset: number };

export type AuditEntry = {
  id: number;
  created_at: string;
  actor_user_id: number | null;
  actor_name: string | null;
  actor_email: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  target_organization_id: number | null;
  target_user_id: number | null;
  outcome: "SUCCESS" | "FAILURE";
  summary: string;
  details: Record<string, unknown> | null;
};

export type OperationalWarning = {
  code: string;
  severity: "high" | "medium" | "low" | "info";
  message: string;
  organization_id: number | null;
};

export type PlatformStats = {
  organizations: { total: number; active: number; suspended: number };
  users: { total: number; active: number; suspended: number };
  memberships: { active_by_role: Record<string, number>; active_total: number };
  pending_invitations: number;
  expired_invitations?: number;
  orgs_without_admin?: number;
  /** v2: number of owner-approved HQ support sessions currently open. */
  active_support_grants?: number;
  recent_organizations: {
    id: number;
    name: string;
    organization_type: string;
    is_active: boolean;
    created_at: string;
  }[];
  recent_activity: AuditEntry[];
  warnings: OperationalWarning[];
};

export type PlatformOrgAdmin = { user_id: number; full_name: string; email: string };

export type PlatformOrgSummary = {
  id: number;
  name: string;
  slug: string;
  organization_type: string;
  is_active: boolean;
  created_at: string;
  member_count: number;
  /** v2 privacy wall: counts per role, never names or emails. */
  members_by_role: Record<string, number>;
  has_owner: boolean;
  admin_count: number;
  plan: string | null;
  plan_label?: string | null;
  subscription_status: string | null;
  trial_ends_at?: string | null;
  deletion_requested_at: string | null;
  disabled_features: string[];
};

export type PlatformOrgMembership = {
  membership_id: number;
  user_id: number;
  full_name: string;
  email: string;
  user_is_active: boolean;
  role: "RESIDENT" | "STAFF" | "MANAGER" | "ORGANIZATION_ADMIN" | "OWNER";
  status: "ACTIVE" | "INACTIVE";
  created_at: string;
};

export type PlatformOrgDetail = PlatformOrgSummary & {
  settings: Record<string, unknown>;
  experience: { preset: string; disabled_features: string[] };
  dashboard_layouts: {
    role: string;
    version: number;
    is_published: boolean;
    published_at: string | null;
  }[];
  pending_invitations: number;
  support_access: { active: boolean; expires_at: string | null };
};

/** Read-only view HQ gets while the owner has a support grant open. */
export type PlatformSupportOverview = {
  organization_id: number;
  organization_name: string;
  support_grant: { id: number; expires_at: string; reason: string };
  members: { membership_id: number; full_name: string; role: string; status: string }[];
  maintenance_requests_by_status: Record<string, number>;
  building_count: number;
};

export type PlatformUserSummary = {
  id: number;
  full_name: string;
  email: string;
  is_active: boolean;
  is_platform_admin: boolean;
  created_at: string;
  membership_count: number;
  roles: string[];
};

export type PlatformUserDetail = PlatformUserSummary & {
  memberships: {
    membership_id: number;
    organization_id: number;
    organization_name: string;
    organization_is_active: boolean;
    role: string;
    status: string;
  }[];
  invitations: {
    id: number;
    organization_id: number;
    organization_name: string;
    role: string;
    status: string;
    expires_at: string;
  }[];
  onboarding_incomplete: boolean;
  last_login_captured: boolean;
};

export type PlatformSettingItem = {
  key: string;
  label: string;
  description: string;
  scope: string;
  value: boolean;
  is_default: boolean;
  updated_at: string | null;
};

export type OperationsReport = {
  checked_at: string;
  database: { status: "ok" | "error"; detail: string };
  configuration: { name: string; status: "ok" | "problem"; detail: string }[];
  warnings: OperationalWarning[];
  application_errors: { captured: boolean; detail: string };
  email_delivery: { captured: boolean; detail: string };
};
