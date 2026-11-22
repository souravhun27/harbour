/** Harbour v2 stage 2: fixed positions and organization templates. */

export type PositionBaseRole = "OWNER" | "ORGANIZATION_ADMIN" | "MANAGER" | "STAFF" | "RESIDENT";

export type PositionInfo = {
  key: string;
  label: string;
  base_role: PositionBaseRole;
  description: string;
  assignable: boolean;
  permissions: string[];
  member_count?: number;
};

export type OrganizationPositions = {
  template: {
    key: string;
    label: string;
    description: string;
    member_label: string;
    default_teams: string[];
    is_default: boolean;
  };
  positions: PositionInfo[];
  available_templates: { key: string; label: string; description: string }[];
  permissions: { key: string; label: string }[];
};

export type PositionChangeResult = {
  id: number;
  user_id: number;
  role: PositionBaseRole;
  status: string;
  position_key: string;
  position_label: string;
};

/** Which level a position belongs to, in plain words. */
export const LEVEL_LABELS: Record<PositionBaseRole, string> = {
  OWNER: "Owner",
  ORGANIZATION_ADMIN: "Co-admin",
  MANAGER: "Manager level",
  STAFF: "Staff level",
  RESIDENT: "Member level",
};
