/** Harbour v2 joining: invites with extras, join codes, flats, HQ door, plans. */

export type InviteArea = {
  whole_organization?: boolean;
  common_areas?: boolean;
  building_ids?: number[];
  floor_ids?: number[];
};

export type InvitePayload = {
  email: string;
  role: "MANAGER" | "STAFF" | "RESIDENT" | "ORGANIZATION_ADMIN";
  position_key?: string;
  full_name?: string;
  area?: InviteArea;
  team_id?: number;
  room_id?: number;
};

export type FlatOption = { id: number; label: string };

export type JoinCodeInfo = {
  id: number;
  code: string;
  building_id: number | null;
  building_name: string | null;
  is_active: boolean;
  expired: boolean;
  expires_at: string | null;
  uses: number;
  created_at: string;
};

export type JoinRequestInfo = {
  id: number;
  organization_id: number;
  organization_name: string | null;
  status: "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";
  room_id: number | null;
  room_label: string | null;
  note: string | null;
  full_name?: string | null;
  email?: string | null;
  created_at: string;
  decided_at: string | null;
};

export type JoinCodePreview = {
  code: string;
  organization_name: string;
  organization_slug: string;
  building_name: string | null;
  flats: FlatOption[];
};

export type WorkspacePage = { name: string; slug: string; organization_type: string };

export type TicketStatus = {
  ticket: string;
  title: string;
  status: string;
  status_text: string;
  organization_name: string | null;
  location_label: string | null;
  reported_at: string;
  updated_at: string;
  completed_at: string | null;
};

export type HQPasswordStepResult = {
  /** Present when two-step is switched off on this server: signed in already. */
  access_token?: string;
  two_step?: boolean;
  challenge: string;
  setup_required: boolean;
  secret?: string;
  otpauth_uri?: string;
  qr_svg?: string | null;
};

export type PlanInfo = {
  key: string;
  label: string;
  price_inr_month: number | null;
  seats: number | null;
  buildings: number | null;
};
