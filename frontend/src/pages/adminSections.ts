/** Control Centre sections: ids, names and one-line purposes.
 *  Kept apart from the (large, lazily loaded) Control Centre page so the
 *  sidebar and breadcrumb can use them straight away. */
export type AdminSection =
  | "overview"
  | "people"
  | "admins"
  | "managers"
  | "staff"
  | "buildings"
  | "complaints"
  | "repair-history"
  | "bookings"
  | "announcements"
  | "reports"
  | "activity"
  | "settings"
  | "support"
  | "positions"
  | "teams"
  | "owner";

export const ADMIN_SECTIONS: { id: AdminSection; label: string; description: string }[] = [
  { id: "overview", label: "Overview", description: "Everything happening in your workspace at a glance." },
  { id: "people", label: "People & Access", description: "Who is in the workspace, their roles and whether they can sign in." },
  { id: "admins", label: "Owner & Co-admins", description: "The people who run this workspace with you." },
  { id: "positions", label: "Positions & Template", description: "Job titles people hold and what each one can do." },
  { id: "teams", label: "Teams & Routing", description: "Choose which team handles which kind of complaint." },
  { id: "managers", label: "Manager Oversight", description: "How each manager's area is doing." },
  { id: "staff", label: "Staff Monitoring", description: "Workload and progress of your maintenance staff." },
  { id: "buildings", label: "Buildings & Spaces", description: "Towers, floors, flats and common areas." },
  { id: "complaints", label: "Maintenance & Complaints", description: "Every open and closed request across the workspace." },
  { id: "repair-history", label: "Repair History", description: "Completed repairs with their timestamps." },
  { id: "bookings", label: "Bookings & Resources", description: "Bookings of shared spaces and their status." },
  { id: "announcements", label: "Communication", description: "Announcements and notices sent to residents." },
  { id: "reports", label: "Reports & Analytics", description: "Trends and numbers you can export and share." },
  { id: "activity", label: "Organization Activity", description: "A full log of important actions in the workspace." },
  { id: "settings", label: "Organization Settings", description: "Name, timezone and workspace preferences." },
  { id: "support", label: "Support Access", description: "Let Harbour support look at your workspace when you need help." },
  { id: "owner", label: "Owner Area", description: "Ownership, backup owner, export and deletion. Only you can see this." },
];

/** Sidebar and breadcrumb label for a Control Centre section. */
export function adminSectionLabel(section: string): string {
  return ADMIN_SECTIONS.find((item) => item.id === section)?.label ?? "Overview";
}
