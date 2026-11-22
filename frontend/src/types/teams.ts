/** Harbour v2 stage 4: teams and routing rules. */

export type TeamRule = {
  id: number;
  category: string;
  building_id: number | null;
  building_name: string | null;
  priority: number;
};

export type TeamInfo = {
  id: number;
  name: string;
  is_active: boolean;
  auto_assign: boolean;
  waiting_requests: number;
  members: { membership_id: number; full_name: string; status: string }[];
  rules: TeamRule[];
};

export type TeamsOverview = {
  teams: TeamInfo[];
  manager_queue_waiting: number;
  template_teams_missing: string[];
};

/** Request categories used across Harbour (routing rules match these). */
export const REQUEST_CATEGORIES = [
  "GENERAL",
  "PLUMBING",
  "ELECTRICAL",
  "CARPENTRY",
  "HVAC",
  "APPLIANCE",
  "CLEANING",
  "SAFETY",
  "SECURITY",
  "IT",
  "OTHER",
];
