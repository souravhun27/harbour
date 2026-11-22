/** Harbour v2 owner area and support-access types. */

export type OwnerPerson = {
  membership_id: number;
  user_id: number;
  full_name: string;
  email: string;
  role: string;
};

export type BillingInfo = {
  plan: string | null;
  subscription_status: string | null;
  trial_ends_at: string | null;
  billing_contact_email: string | null;
  payments_enabled: boolean;
};

export type DeletionState = {
  requested_at: string | null;
  purge_after: string | null;
  grace_days: number;
};

export type SupportAccessGrant = {
  id: number;
  reason: string;
  created_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  active: boolean;
};

export type SupportAccessState = {
  active_grant: SupportAccessGrant | null;
  grants: SupportAccessGrant[];
};

export type SupportAccessEvent = {
  id: number;
  grant_id: number;
  method: string;
  path: string;
  status_code: number;
  created_at: string | null;
};

export type SupportAccessLog = SupportAccessState & { events: SupportAccessEvent[] };

export type OwnerOverview = {
  organization_id: number;
  organization_name: string;
  backup_owner: OwnerPerson | null;
  co_admins: OwnerPerson[];
  billing: BillingInfo;
  deletion: DeletionState;
  support_access: SupportAccessState;
  warnings: string[];
};
