import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  AlertCircle,
  Building2,
  Calendar,
  Clock,
  Download,
  FileText,
  RefreshCw,
  Shield,
  Users,
  Wrench,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { OwnerArea, SupportAccessPanel } from "./OwnerArea";
import { PositionsPanel } from "./PositionsPanel";
import { TeamsPanel } from "./TeamsPanel";
import type { Navigate } from "../App";
import {
  API_BASE_URL,
  errorMessage,
  getAdminCenterActivity,
  getAdminCenterBuildingsHierarchy,
  getAdminCenterComplaints,
  getAdminCenterManagers,
  getAdminCenterOverview,
  getAdminCenterPeople,
  getAdminCenterRepairAnalytics,
  getAdminCenterReports,
  getAdminCenterRoomHistory,
  getAdminCenterStaff,
  getPlatformOrgAdmins,
  invitePlatformOrgAdmin,
  removePlatformOrgAdmin,
  resendAdminInvitation,
  revokeAdminInvitation,
  updatePlatformOrganization,
} from "../lib/api";
import type {
  AdminCenterMember,
  AdminCenterOverview,
  ComplaintRegisterItem,
  ManagerOversightItem,
  OrganizationReportsData,
  PlatformOrgAdminsData,
  RepairAnalyticsData,
  RoomDetailedHistory,
  StaffMonitoringItem,
} from "../types/api";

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

const SECTIONS: { id: AdminSection; label: string; description: string; icon: any }[] = [
  { id: "overview", label: "Overview", description: "Everything happening in your workspace at a glance.", icon: Shield },
  { id: "people", label: "People & Access", description: "Who is in the workspace, their roles and whether they can sign in.", icon: Users },
  { id: "admins", label: "Owner & Co-admins", description: "The people who run this workspace with you.", icon: Shield },
  { id: "positions", label: "Positions & Template", description: "Job titles people hold and what each one can do.", icon: Users },
  { id: "teams", label: "Teams & Routing", description: "Choose which team handles which kind of complaint.", icon: Wrench },
  { id: "managers", label: "Manager Oversight", description: "How each manager's area is doing.", icon: Users },
  { id: "staff", label: "Staff Monitoring", description: "Workload and progress of your maintenance staff.", icon: Wrench },
  { id: "buildings", label: "Buildings & Spaces", description: "Towers, floors, flats and common areas.", icon: Building2 },
  { id: "complaints", label: "Maintenance & Complaints", description: "Every open and closed request across the workspace.", icon: Wrench },
  { id: "repair-history", label: "Repair History", description: "Completed repairs with their timestamps.", icon: Clock },
  { id: "bookings", label: "Bookings & Resources", description: "Bookings of shared spaces and their status.", icon: Calendar },
  { id: "announcements", label: "Communication", description: "Announcements and notices sent to residents.", icon: FileText },
  { id: "reports", label: "Reports & Analytics", description: "Trends and numbers you can export and share.", icon: Download },
  { id: "activity", label: "Organization Activity", description: "A full log of important actions in the workspace.", icon: Clock },
  { id: "settings", label: "Organization Settings", description: "Name, timezone and workspace preferences.", icon: Shield },
  { id: "support", label: "Support Access", description: "Let Harbour support look at your workspace when you need help.", icon: Shield },
  { id: "owner", label: "Owner Area", description: "Ownership, backup owner, export and deletion. Only you can see this.", icon: Shield },
];

/** "INVITATION_CREATED" → "Invitation created". */
function humanize(code: string | null | undefined): string {
  if (!code) return "";
  const words = code.replace(/^ORGANIZATION_/, "").toLowerCase().split("_").filter(Boolean);
  const text = words.join(" ").replace(/\bqr\b/g, "QR").replace(/\bhq\b/g, "HQ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Plain-English line for an audit entry instead of raw codes. */
function activityText(item: { action?: string; entity_type?: string; entity_id?: string | number | null; summary?: string }) {
  const action = item.action ?? item.summary?.split(" ")[0] ?? "";
  const thing = humanize(item.entity_type);
  return {
    title: humanize(action) || item.summary || "Activity",
    detail: thing ? `${thing}${item.entity_id ? ` #${item.entity_id}` : ""}` : "",
  };
}

/** Sidebar and breadcrumb label for a Control Centre section. */
export function adminSectionLabel(section: string): string {
  return SECTIONS.find((item) => item.id === section)?.label ?? "Overview";
}

function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) {
    const m = Math.floor(seconds / 60);
    const s = Math.round(seconds % 60);
    return `${m}m ${s}s`;
  }
  if (seconds < 86400) {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    return `${h}h ${m}m`;
  }
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  return `${d}d ${h}h`;
}

function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function OrganizationAdminCenter({
  organizationId,
  initialSection = "overview",
  navigate,
  isOwner = false,
  onOwnershipTransferred,
}: {
  organizationId: number;
  initialSection?: AdminSection;
  navigate: Navigate;
  /** v2: only the workspace owner sees the Owner Area. */
  isOwner?: boolean;
  onOwnershipTransferred?: () => void;
}) {
  const { getAccessToken } = useAuth();
  const sessionToken = getAccessToken();
  // The sidebar (the page address) is the only navigation: no second tab menu.
  const activeSection: AdminSection = SECTIONS.some((item) => item.id === initialSection) ? initialSection : "overview";
  const goToSection = useCallback(
    (section: AdminSection) => {
      const params = new URLSearchParams(window.location.search);
      params.set("section", section);
      navigate(`${window.location.pathname}?${params.toString()}`);
    },
    [navigate],
  );
  const sectionInfo = SECTIONS.find((item) => item.id === activeSection) ?? SECTIONS[0]!;
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Data states
  const [overview, setOverview] = useState<AdminCenterOverview | null>(null);
  const [people, setPeople] = useState<{ items: AdminCenterMember[]; total: number } | null>(null);
  const [peopleRoleFilter, setPeopleRoleFilter] = useState<string>("");
  const [peopleStatusFilter, setPeopleStatusFilter] = useState<string>("");
  const [peopleSearch, setPeopleSearch] = useState<string>("");

  const [adminsData, setAdminsData] = useState<PlatformOrgAdminsData | null>(null);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteFullName, setInviteFullName] = useState("");
  const [showInviteModal, setShowInviteModal] = useState(false);
  const [generatedInviteLink, setGeneratedInviteLink] = useState<{ email: string; link: string; expires_at?: string } | null>(null);
  const [copiedInviteLink, setCopiedInviteLink] = useState(false);
  const [copiedInviteId, setCopiedInviteId] = useState<number | null>(null);
  const [confirmRemoveAdmin, setConfirmRemoveAdmin] = useState<any | null>(null);
  const [adminActionBusy, setAdminActionBusy] = useState(false);
  const [adminActionNotice, setAdminActionNotice] = useState<string | null>(null);
  const [adminActionError, setAdminActionError] = useState<string | null>(null);

  const [managers, setManagers] = useState<ManagerOversightItem[]>([]);
  const [staff, setStaff] = useState<StaffMonitoringItem[]>([]);

  const [hierarchy, setHierarchy] = useState<any[]>([]);
  const [selectedRoomId, setSelectedRoomId] = useState<number | null>(null);
  const [roomHistory, setRoomHistory] = useState<RoomDetailedHistory | null>(null);

  const [complaints, setComplaints] = useState<ComplaintRegisterItem[]>([]);
  const [complaintFilterStatus, setComplaintFilterStatus] = useState<string>("");
  const [complaintFilterPriority, setComplaintFilterPriority] = useState<string>("");
  const [complaintSearch, setComplaintSearch] = useState<string>("");
  const [selectedComplaint, setSelectedComplaint] = useState<ComplaintRegisterItem | null>(null);

  const [repairAnalytics, setRepairAnalytics] = useState<RepairAnalyticsData | null>(null);
  const [reports, setReports] = useState<OrganizationReportsData | null>(null);
  const [activity, setActivity] = useState<any[]>([]);

  // Settings form
  const [settingsForm, setSettingsForm] = useState({
    name: "",
    description: "",
    address: "",
    contact_email: "",
    contact_phone: "",
  });
  const [settingsBusy, setSettingsBusy] = useState(false);
  const [settingsNotice, setSettingsNotice] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!sessionToken) return;
    setLoading(true);
    setError(null);
    try {
      const results = await Promise.allSettled([
        getAdminCenterOverview(organizationId, sessionToken),
        getPlatformOrgAdmins(sessionToken, organizationId),
        getAdminCenterManagers(organizationId, sessionToken),
        getAdminCenterStaff(organizationId, sessionToken),
        getAdminCenterRepairAnalytics(organizationId, sessionToken),
        getAdminCenterReports(organizationId, sessionToken),
        getAdminCenterActivity(organizationId, sessionToken, 40),
      ]);

      const [ovRes, admRes, mgrRes, stfRes, rprRes, repRes, actRes] = results;

      if (ovRes.status === "rejected") {
        throw ovRes.reason;
      }

      const ov = ovRes.value;
      setOverview(ov);

      if (admRes.status === "fulfilled") {
        setAdminsData(admRes.value);
      }
      if (mgrRes.status === "fulfilled") {
        setManagers(mgrRes.value.items || []);
      }
      if (stfRes.status === "fulfilled") {
        setStaff(stfRes.value.items || []);
      }
      if (rprRes.status === "fulfilled") {
        setRepairAnalytics(rprRes.value);
      }
      if (repRes.status === "fulfilled") {
        setReports(repRes.value);
      }
      if (actRes.status === "fulfilled") {
        setActivity(actRes.value.items || []);
      }

      if (ov.organization) {
        setSettingsForm({
          name: ov.organization.name || "",
          description: ov.organization.description || "",
          address: ov.organization.address || "",
          contact_email: ov.organization.contact_email || "",
          contact_phone: ov.organization.contact_phone || "",
        });
      }
    } catch (err) {
      setError(errorMessage(err, "Failed to load Organization Admin Control Centre."));
    } finally {
      setLoading(false);
    }
  }, [organizationId, sessionToken]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  // Load people when switching or filtering
  useEffect(() => {
    if (!sessionToken || activeSection !== "people") return;
    getAdminCenterPeople(organizationId, sessionToken, {
      role: peopleRoleFilter || undefined,
      status: peopleStatusFilter || undefined,
      search: peopleSearch || undefined,
    }).then(setPeople).catch((err) => console.error(err));
  }, [organizationId, sessionToken, activeSection, peopleRoleFilter, peopleStatusFilter, peopleSearch]);

  // Load complaints when switching or filtering
  useEffect(() => {
    if (!sessionToken || activeSection !== "complaints") return;
    getAdminCenterComplaints(organizationId, sessionToken, {
      status: complaintFilterStatus || undefined,
      priority: complaintFilterPriority || undefined,
      search: complaintSearch || undefined,
    }).then((res) => setComplaints(res.items)).catch((err) => console.error(err));
  }, [organizationId, sessionToken, activeSection, complaintFilterStatus, complaintFilterPriority, complaintSearch]);

  // Load hierarchy when switching
  useEffect(() => {
    if (!sessionToken || activeSection !== "buildings") return;
    getAdminCenterBuildingsHierarchy(organizationId, sessionToken)
      .then((res) => setHierarchy(Array.isArray(res) ? res : res.buildings ?? []))
      .catch((err) => console.error(err));
  }, [organizationId, sessionToken, activeSection]);

  // Load room history when selected
  useEffect(() => {
    if (!sessionToken || !selectedRoomId) {
      setRoomHistory(null);
      return;
    }
    getAdminCenterRoomHistory(organizationId, selectedRoomId, sessionToken)
      .then(setRoomHistory)
      .catch((err) => console.error(err));
  }, [organizationId, sessionToken, selectedRoomId]);

  async function handleInviteAdmin(e: FormEvent) {
    e.preventDefault();
    if (!sessionToken || !inviteEmail.trim()) return;
    setAdminActionBusy(true);
    setAdminActionError(null);
    setAdminActionNotice(null);
    try {
      const res = await invitePlatformOrgAdmin(sessionToken, organizationId, inviteEmail.trim(), inviteFullName.trim() || undefined);
      const link = res.invite_url || (res.token ? `${window.location.origin}/invite/${res.token}` : `${window.location.origin}${res.invite_path || ""}`);
      setGeneratedInviteLink({ email: inviteEmail.trim(), link, expires_at: res.expires_at });
      setAdminActionNotice(`Invitation link generated for ${inviteEmail.trim()}`);
      setInviteEmail("");
      setInviteFullName("");
      setShowInviteModal(false);
      const updated = await getPlatformOrgAdmins(sessionToken, organizationId);
      setAdminsData(updated);
    } catch (err) {
      setAdminActionError(errorMessage(err, "Failed to invite administrator."));
    } finally {
      setAdminActionBusy(false);
    }
  }

  async function handleCopyInviteLink(inv: { id: number; email: string }) {
    if (!sessionToken) return;
    setAdminActionBusy(true);
    setAdminActionError(null);
    try {
      const res = await resendAdminInvitation(sessionToken, organizationId, inv.id);
      const link = res.invite_url || `${window.location.origin}/invite/${res.token}`;
      await navigator.clipboard.writeText(link);
      setCopiedInviteId(inv.id);
      setAdminActionNotice(`Invitation link for ${inv.email} copied to clipboard.`);
      setTimeout(() => setCopiedInviteId(null), 3000);
      const updated = await getPlatformOrgAdmins(sessionToken, organizationId);
      setAdminsData(updated);
    } catch (err) {
      setAdminActionError(errorMessage(err, "Could not copy invitation link."));
    } finally {
      setAdminActionBusy(false);
    }
  }

  async function handleRemoveAdmin(membershipId: number) {
    if (!sessionToken) return;
    setAdminActionBusy(true);
    setAdminActionError(null);
    try {
      await removePlatformOrgAdmin(sessionToken, organizationId, membershipId, false);
      setAdminActionNotice("Organization Admin removed.");
      setConfirmRemoveAdmin(null);
      const updated = await getPlatformOrgAdmins(sessionToken, organizationId);
      setAdminsData(updated);
    } catch (err) {
      setAdminActionError(errorMessage(err, "Could not remove administrator."));
    } finally {
      setAdminActionBusy(false);
    }
  }

  async function handleResendInvite(inviteId: number) {
    if (!sessionToken) return;
    setAdminActionBusy(true);
    setAdminActionError(null);
    try {
      await resendAdminInvitation(sessionToken, organizationId, inviteId);
      setAdminActionNotice("Invitation resent successfully.");
      const updated = await getPlatformOrgAdmins(sessionToken, organizationId);
      setAdminsData(updated);
    } catch (err) {
      setAdminActionError(errorMessage(err, "Could not resend invitation."));
    } finally {
      setAdminActionBusy(false);
    }
  }

  async function handleRevokeInvite(inviteId: number) {
    if (!sessionToken) return;
    setAdminActionBusy(true);
    setAdminActionError(null);
    try {
      await revokeAdminInvitation(sessionToken, organizationId, inviteId);
      setAdminActionNotice("Invitation revoked.");
      const updated = await getPlatformOrgAdmins(sessionToken, organizationId);
      setAdminsData(updated);
    } catch (err) {
      setAdminActionError(errorMessage(err, "Could not revoke invitation."));
    } finally {
      setAdminActionBusy(false);
    }
  }

  async function handleSaveSettings(e: FormEvent) {
    e.preventDefault();
    if (!sessionToken) return;
    setSettingsBusy(true);
    setSettingsNotice(null);
    try {
      await updatePlatformOrganization(sessionToken, organizationId, settingsForm);
      setSettingsNotice("Organization details updated successfully.");
      await loadData();
    } catch (err) {
      alert(errorMessage(err, "Could not update organization settings."));
    } finally {
      setSettingsBusy(false);
    }
  }

  function handleExport(format: "csv" | "json") {
    if (!sessionToken) return;
    const url = `${API_BASE_URL}/organizations/${organizationId}/admin-center/export?format=${format}`;
    fetch(url, { headers: { Authorization: `Bearer ${sessionToken}` } })
      .then((res) => {
        if (!res.ok) {
          throw new Error(
            res.status === 403
              ? "This account doesn’t have permission to export this report."
              : `The server responded with ${res.status}.`,
          );
        }
        return res.blob();
      })
      .then((blob) => {
        const objectUrl = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = objectUrl;
        link.download = `organization_${organizationId}_report.${format}`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
      })
      .catch((err: unknown) =>
        alert("Export failed: " + (err instanceof Error ? err.message : "Unknown error")),
      );
  }

  if (loading) {
    return (
      <div className="phase-nine-panel" style={{ padding: "2.5rem", textAlign: "center" }}>
        <RefreshCw className="spin" size={24} style={{ margin: "0 auto 1rem" }} />
        <p>Loading Organization Admin Control Centre…</p>
      </div>
    );
  }

  if (error || !overview) {
    return (
      <div className="phase-nine-panel" style={{ padding: "2rem" }}>
        <div className="phase-nine-alert" role="alert">
          <AlertCircle size={20} />
          <p>{error || "Organization not found."}</p>
        </div>
        <button type="button" className="button button-quiet" onClick={() => void loadData()}>
          Retry
        </button>
      </div>
    );
  }

  const org = overview.organization || {
    id: organizationId,
    name: "Organization",
    slug: "",
    organization_type: "other",
    is_active: true,
    description: null,
    address: null,
    contact_email: null,
    contact_phone: null,
  };
  const counts = overview.counts || {
    buildings: 0,
    blocks: 0,
    floors: 0,
    rooms: 0,
    org_admins: 0,
    managers: 0,
    staff: 0,
    residents: 0,
    total_active_members: 0,
    pending_invitations: 0,
  };
  const cCounts = overview.complaint_counts || {
    open: 0,
    in_progress: 0,
    on_hold: 0,
    completed: 0,
    cancelled: 0,
    total: 0,
    overdue: 0,
  };
  const bookings = overview.bookings || {
    total: 0,
    pending: 0,
    confirmed: 0,
  };
  const recentActivity = overview.recent_activity || [];

  return (
    <div className="platform-stack" style={{ gap: "1.5rem" }}>
      {/* Slim header for the current section; the sidebar is the menu. */}
      <header className="cc-header" aria-label="Section header">
        <div className="cc-header-text">
          <p className="cc-eyebrow">
            {org.name}
            <span aria-hidden="true"> · </span>
            {isOwner ? "Owner" : "Co-admin"}
            {!org.is_active && <span className="status-pill is-paused">Suspended</span>}
          </p>
          <h1 className="cc-title">{sectionInfo.label}</h1>
          <p className="cc-subtitle">{sectionInfo.description}</p>
        </div>
        {(activeSection === "overview" || activeSection === "reports") && (
          <details className="cc-export">
            <summary className="button button-quiet">
              <Download size={14} aria-hidden="true" /> Export
            </summary>
            <div className="cc-export-menu" role="menu">
              <button type="button" role="menuitem" onClick={() => handleExport("csv")}>
                Spreadsheet (CSV)
              </button>
              <button type="button" role="menuitem" onClick={() => handleExport("json")}>
                Data file (JSON)
              </button>
            </div>
          </details>
        )}
      </header>

      {/* SECTION 1: OVERVIEW */}
      {activeSection === "overview" && (
        <div className="platform-stack" style={{ gap: "1.5rem" }}>
          {/* KPI Grid */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: "1rem" }}>
            {/* Card 1: People */}
            <div className="phase-nine-panel" style={{ padding: "1.25rem" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.75rem", color: "var(--text)" }}>
                <Users size={18} />
                <strong style={{ fontSize: "1rem" }}>People & Roles</strong>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>Org Admins</small>
                  <strong style={{ fontSize: "1.4rem", color: "var(--text)" }}>{counts.org_admins}</strong>
                </div>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>Managers</small>
                  <strong style={{ fontSize: "1.4rem", color: "var(--text)" }}>{counts.managers}</strong>
                </div>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>Staff</small>
                  <strong style={{ fontSize: "1.4rem", color: "var(--text)" }}>{counts.staff}</strong>
                </div>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>Residents</small>
                  <strong style={{ fontSize: "1.4rem", color: "var(--text)" }}>{counts.residents}</strong>
                </div>
              </div>
              <div style={{ marginTop: "0.75rem", paddingTop: "0.75rem", borderTop: "1px solid var(--border)", display: "flex", justifyContent: "space-between" }}>
                <small style={{ color: "var(--text-2)" }}>Total Active:</small>
                <strong style={{ color: "var(--text)" }}>{counts.total_active_members}</strong>
              </div>
            </div>

            {/* Card 2: Property & Spaces */}
            <div className="phase-nine-panel" style={{ padding: "1.25rem" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.75rem", color: "var(--text)" }}>
                <Building2 size={18} />
                <strong style={{ fontSize: "1rem" }}>Property Structure</strong>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>Buildings</small>
                  <strong style={{ fontSize: "1.4rem", color: "var(--text)" }}>{counts.buildings}</strong>
                </div>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>Blocks / Wings</small>
                  <strong style={{ fontSize: "1.4rem", color: "var(--text)" }}>{counts.blocks}</strong>
                </div>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>Floors</small>
                  <strong style={{ fontSize: "1.4rem", color: "var(--text)" }}>{counts.floors}</strong>
                </div>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>Total Rooms</small>
                  <strong style={{ fontSize: "1.4rem", color: "var(--text)" }}>{counts.rooms}</strong>
                </div>
              </div>
            </div>

            {/* Card 3: Complaints & Issues */}
            <div className="phase-nine-panel" style={{ padding: "1.25rem" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.75rem", color: "var(--text)" }}>
                <Wrench size={18} />
                <strong style={{ fontSize: "1rem" }}>Maintenance Issues</strong>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>Open</small>
                  <strong style={{ fontSize: "1.4rem", color: "var(--warning)" }}>{cCounts.open}</strong>
                </div>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>In Progress</small>
                  <strong style={{ fontSize: "1.4rem", color: "var(--text)" }}>{cCounts.in_progress}</strong>
                </div>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>Resolved</small>
                  <strong style={{ fontSize: "1.4rem", color: "var(--text)" }}>{cCounts.completed}</strong>
                </div>
                <div>
                  <small style={{ color: "var(--text-2)", display: "block" }}>Overdue</small>
                  <strong style={{ fontSize: "1.4rem", color: cCounts.overdue > 0 ? "var(--danger)" : "var(--text-2)" }}>
                    {cCounts.overdue}
                  </strong>
                </div>
              </div>
              <div style={{ marginTop: "0.75rem", paddingTop: "0.75rem", borderTop: "1px solid var(--border)", display: "flex", justifyContent: "space-between" }}>
                <small style={{ color: "var(--text-2)" }}>Total Reported:</small>
                <strong>{cCounts.total}</strong>
              </div>
            </div>

            {/* Card 4: Repair Metrics */}
            <div className="phase-nine-panel" style={{ padding: "1.25rem" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.75rem", color: "var(--text)" }}>
                <Clock size={18} />
                <strong style={{ fontSize: "1rem" }}>Repair Speed</strong>
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <small style={{ color: "var(--text-2)" }}>Avg Time to Acknowledge:</small>
                  <strong>{formatDuration(repairAnalytics?.summary.avg_time_to_acknowledge_seconds)}</strong>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <small style={{ color: "var(--text-2)" }}>Avg Time to Assign:</small>
                  <strong>{formatDuration(repairAnalytics?.summary.avg_time_to_assign_seconds)}</strong>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <small style={{ color: "var(--text-2)" }}>Avg Active Repair Duration:</small>
                  <strong style={{ color: "var(--text)" }}>{formatDuration(repairAnalytics?.summary.avg_active_repair_duration_seconds)}</strong>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", paddingTop: "0.35rem", borderTop: "1px solid var(--border)" }}>
                  <small style={{ color: "var(--text-2)" }}>Avg Total Resolution Time:</small>
                  <strong style={{ color: "var(--text)" }}>{formatDuration(repairAnalytics?.summary.avg_total_resolution_time_seconds)}</strong>
                </div>
              </div>
            </div>
          </div>

          {/* Recent Audit Timeline Preview */}
          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading">
              <div>
                <h2>Recent Organization Activity</h2>
                <p>Audited actions recorded within {org.name}.</p>
              </div>
              <button type="button" className="phase-nine-text-button" onClick={() => goToSection("activity")}>
                View full activity log →
              </button>
            </div>
            {recentActivity.length === 0 ? (
              <p className="phase-nine-empty">No activity recorded yet.</p>
            ) : (
              <ul className="platform-table" aria-label="Recent activity">
                {recentActivity.slice(0, 6).map((item) => (
                  <li key={item.id} className="platform-row">
                    <div>
                      <strong>{activityText(item).title}</strong>
                      <small>
                        {[activityText(item).detail, `by ${item.actor_name || "System"}`].filter(Boolean).join(" · ")}
                      </small>
                    </div>
                    <div>
                      <small>{formatDate(item.created_at)}</small>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}

      {/* SECTION 2: PEOPLE & ACCESS */}
      {activeSection === "people" && (
        <section className="phase-nine-panel">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>People & Access Directory</h2>
              <p>Complete directory of all Organization Admins, Managers, Staff and Residents registered in {org.name}.</p>
            </div>
          </div>

          {/* Filters */}
          <div style={{ display: "flex", gap: "1rem", flexWrap: "wrap", marginBottom: "1.5rem" }}>
            <label className="phase-nine-field" style={{ minWidth: "220px", flex: 1 }}>
              <span>Search people</span>
              <input
                type="search"
                value={peopleSearch}
                onChange={(e) => setPeopleSearch(e.target.value)}
                placeholder="Name or email address…"
              />
            </label>
            <label className="phase-nine-field">
              <span>Filter by Role</span>
              <select value={peopleRoleFilter} onChange={(e) => setPeopleRoleFilter(e.target.value)}>
                <option value="">All roles</option>
                <option value="OWNER">Owner</option>
                <option value="ORGANIZATION_ADMIN">Co-admin</option>
                <option value="MANAGER">Manager</option>
                <option value="STAFF">Staff</option>
                <option value="RESIDENT">Resident</option>
              </select>
            </label>
            <label className="phase-nine-field">
              <span>Filter by Status</span>
              <select value={peopleStatusFilter} onChange={(e) => setPeopleStatusFilter(e.target.value)}>
                <option value="">All statuses</option>
                <option value="ACTIVE">Active</option>
                <option value="INACTIVE">Inactive</option>
              </select>
            </label>
          </div>

          {!people || people.items.length === 0 ? (
            <p className="phase-nine-empty">No members match the selected filters.</p>
          ) : (
            <ul className="platform-table" aria-label="People directory">
              {people.items.map((person) => (
                <li key={person.id} className="platform-row">
                  <div>
                    <strong>{person.full_name}</strong>
                    <small>{person.email}</small>
                  </div>
                  <div>
                    <small>Position</small>
                    <span style={{ fontWeight: 600, color: person.role === "ORGANIZATION_ADMIN" || person.role === "OWNER" ? "var(--text)" : undefined }}>
                      {person.position_label ?? person.role.replace("_", " ")}
                    </span>
                  </div>
                  <div>
                    <small>Status</small>
                    <span className={`status-pill ${person.status === "ACTIVE" ? "is-open" : "is-paused"}`}>
                      {person.status}
                    </span>
                  </div>
                  <div>
                    <small>Joined / Last Active</small>
                    <span>{formatDate(person.last_activity_at || person.created_at)}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* SECTION 3: ORGANIZATION ADMINS */}
      {activeSection === "admins" && (
        <div className="platform-stack" style={{ gap: "1.5rem" }}>
          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading">
              <div>
                <h2>Owner &amp; co-admins</h2>
                <p>
                  The owner holds every power, including billing, transfer and deletion. Co-admins run the workspace with the
                  owner. The owner can never be removed; ownership can only be transferred from the Owner Area.
                </p>
              </div>
              <button type="button" className="button button-primary" onClick={() => setShowInviteModal(true)}>
                + Invite co-admin
              </button>
            </div>

            {adminActionNotice && <p className="platform-notice" role="status">{adminActionNotice}</p>}
            {adminActionError && <p className="form-alert" role="alert">{adminActionError}</p>}

            <h3>Owner and co-admins</h3>
            {!adminsData || adminsData.admins.length === 0 ? (
              <p className="phase-nine-empty">No co-admins yet.</p>
            ) : (
              <ul className="platform-table" aria-label="Owner and co-admins">
                {adminsData.admins.map((adm) => (
                  <li key={adm.membership_id} className="platform-row">
                    <div>
                      <strong>{adm.full_name}</strong>
                      <small>
                        {adm.is_owner ? "Owner" : "Co-admin"}
                        {adm.is_backup_owner ? " · Backup owner" : ""} · {adm.email}
                      </small>
                    </div>
                    <div>
                      <small>Status</small>
                      <span className={`status-pill ${adm.status === "ACTIVE" ? "is-open" : "is-paused"}`}>
                        {adm.status}
                      </span>
                    </div>
                    <div>
                      <small>Assigned</small>
                      <span>{formatDate(adm.assigned_at)}</span>
                    </div>
                    <div>
                      <small>Last Active</small>
                      <span>{formatDate(adm.last_activity_at)}</span>
                    </div>
                    <div className="phase-nine-row-actions">
                      {!adm.is_owner && (
                        <button
                          type="button"
                          className="phase-nine-text-button platform-danger"
                          disabled={adminActionBusy}
                          onClick={() => setConfirmRemoveAdmin(adm)}
                        >
                          Remove
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}

            <div style={{ marginTop: "2rem" }}>
              <h3>Pending Administrator Invitations</h3>
              {!adminsData || adminsData.pending_invitations.length === 0 ? (
                <p className="phase-nine-empty">No pending administrator invitations.</p>
              ) : (
                <ul className="platform-table" aria-label="Pending invitations">
                  {adminsData.pending_invitations.map((inv) => (
                    <li key={inv.id} className="platform-row">
                      <div>
                        <strong>{inv.email}</strong>
                        <small>Invited {formatDate(inv.created_at)} · Expires {formatDate(inv.expires_at)}</small>
                      </div>
                      <div>
                        <span className="status-pill is-paused">{inv.status}</span>
                      </div>
                      <div className="phase-nine-row-actions">
                        <button
                          type="button"
                          className="phase-nine-text-button"
                          disabled={adminActionBusy}
                          onClick={() => void handleCopyInviteLink(inv)}
                        >
                          {copiedInviteId === inv.id ? "✓ Copied" : "Copy Link"}
                        </button>
                        <button
                          type="button"
                          className="phase-nine-text-button"
                          disabled={adminActionBusy}
                          onClick={() => handleResendInvite(inv.id)}
                        >
                          Resend
                        </button>
                        <button
                          type="button"
                          className="phase-nine-text-button platform-danger"
                          disabled={adminActionBusy}
                          onClick={() => handleRevokeInvite(inv.id)}
                        >
                          Revoke
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>

          {/* Generated Invite Link Modal */}
          {generatedInviteLink && (
            <div className="platform-dialog-backdrop">
              <div className="platform-dialog" role="dialog" aria-modal="true" style={{ maxWidth: "560px", width: "95%" }}>
                <h3>Organization Administrator Invitation Link</h3>
                <p>
                  An invitation has been generated for <strong>{generatedInviteLink.email}</strong> to join <strong>{org.name}</strong> as an Organization Admin.
                </p>
                {generatedInviteLink.expires_at && (
                  <small style={{ color: "var(--text-2)", display: "block", marginBottom: "0.5rem" }}>
                    Expires: {formatDate(generatedInviteLink.expires_at)}
                  </small>
                )}
                <div style={{ margin: "1rem 0" }}>
                  <label className="phase-nine-field">
                    <span>Invitation URL</span>
                    <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.25rem" }}>
                      <input
                        type="text"
                        readOnly
                        value={generatedInviteLink.link}
                        style={{ flex: 1, fontFamily: "monospace", fontSize: "0.85rem", padding: "0.5rem" }}
                        onClick={(e) => (e.target as HTMLInputElement).select()}
                      />
                      <button
                        type="button"
                        className="button button-primary"
                        onClick={async () => {
                          await navigator.clipboard.writeText(generatedInviteLink.link);
                          setCopiedInviteLink(true);
                          setTimeout(() => setCopiedInviteLink(false), 3000);
                        }}
                      >
                        {copiedInviteLink ? "✓ Copied" : "Copy Link"}
                      </button>
                    </div>
                  </label>
                </div>
                <div className="phase-nine-form-actions">
                  <button
                    type="button"
                    className="button button-quiet"
                    onClick={() => setGeneratedInviteLink(null)}
                  >
                    Done
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Remove Admin Confirmation Modal */}
          {confirmRemoveAdmin && (
            <div className="platform-dialog-backdrop">
              <div className="platform-dialog" role="alertdialog" aria-modal="true">
                <h3>Remove Organization Administrator?</h3>
                <p>
                  Are you sure you want to remove <strong>{confirmRemoveAdmin.full_name}</strong> as an Organization Admin
                  for <strong>{org.name}</strong>?
                </p>
                <p style={{ fontSize: "0.875rem", color: "var(--danger)" }}>
                  Safeguard Rule: Harbour requires at least one active Organization Admin per organization. If this is the last active admin, the removal will be prevented.
                </p>
                <div className="phase-nine-form-actions">
                  <button type="button" className="button button-quiet" onClick={() => setConfirmRemoveAdmin(null)} disabled={adminActionBusy}>
                    Cancel
                  </button>
                  <button
                    type="button"
                    className="button button-primary platform-danger"
                    disabled={adminActionBusy}
                    onClick={() => void handleRemoveAdmin(confirmRemoveAdmin.membership_id)}
                  >
                    {adminActionBusy ? "Removing…" : "Remove Administrator"}
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Invite Modal */}
          {showInviteModal && (
            <div className="platform-dialog-backdrop">
              <div className="platform-dialog" role="dialog" aria-modal="true" aria-labelledby="invite-modal-title">
                <h3 id="invite-modal-title">Invite New Organization Administrator</h3>
                <p>Send an email invitation to join {org.name} as an Organization Admin.</p>
                <form onSubmit={handleInviteAdmin}>
                  <label className="phase-nine-field" style={{ marginBottom: "1rem" }}>
                    <span>Email address</span>
                    <input
                      type="email"
                      required
                      value={inviteEmail}
                      onChange={(e) => setInviteEmail(e.target.value)}
                      placeholder="admin@example.com"
                    />
                  </label>
                  <div className="phase-nine-form-actions">
                    <button type="button" className="button button-quiet" onClick={() => setShowInviteModal(false)}>
                      Cancel
                    </button>
                    <button type="submit" className="button button-primary" disabled={adminActionBusy}>
                      {adminActionBusy ? "Sending…" : "Send Invitation"}
                    </button>
                  </div>
                </form>
              </div>
            </div>
          )}
        </div>
      )}

      {/* SECTION 4: MANAGER OVERSIGHT */}
      {activeSection === "managers" && (
        <section className="phase-nine-panel">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Manager Oversight</h2>
              <p>Operational workload, assigned areas, and issue completion metrics for all Managers.</p>
            </div>
          </div>

          {managers.length === 0 ? (
            <p className="phase-nine-empty">No Managers currently registered in this organization.</p>
          ) : (
            <ul className="platform-table" aria-label="Manager oversight list">
              {managers.map((mgr) => (
                <li key={mgr.user_id} className="platform-row">
                  <div>
                    <strong>{mgr.full_name}</strong>
                    <small>{mgr.email}</small>
                  </div>
                  <div>
                    <small>Managed Buildings</small>
                    <span>{mgr.managed_buildings.length ? mgr.managed_buildings.join(", ") : "All organization areas"}</span>
                  </div>
                  <div>
                    <small>Open / In Progress</small>
                    <span style={{ color: "var(--warning)", fontWeight: 600 }}>{mgr.open_tasks} open / {mgr.in_progress_tasks} active</span>
                  </div>
                  <div>
                    <small>Completed / Overdue</small>
                    <span>
                      <strong style={{ color: "var(--text)" }}>{mgr.completed_tasks} done</strong>
                      {mgr.overdue_tasks > 0 && <span style={{ color: "var(--danger)", marginLeft: "0.5rem" }}>({mgr.overdue_tasks} overdue)</span>}
                    </span>
                  </div>
                  <div>
                    <small>Last Active</small>
                    <span>{formatDate(mgr.last_active_at)}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* SECTION 5: STAFF MONITORING */}
      {activeSection === "staff" && (
        <section className="phase-nine-panel">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Staff Monitoring</h2>
              <p>Real-time task tracking, active assignments with exact building & room, and repair workload.</p>
            </div>
          </div>

          {staff.length === 0 ? (
            <p className="phase-nine-empty">No Staff currently registered in this organization.</p>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
              {staff.map((st) => (
                <div key={st.user_id} style={{ border: "1px solid var(--border)", borderRadius: "8px", padding: "1.25rem", background: "var(--bg)" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: "1rem", marginBottom: "0.75rem" }}>
                    <div>
                      <strong style={{ fontSize: "1.1rem", color: "var(--text)" }}>{st.full_name}</strong>
                      <small style={{ display: "block", color: "var(--text-2)" }}>{st.email}</small>
                    </div>
                    <div style={{ display: "flex", gap: "1rem" }}>
                      <span className="layout-preview-badge">
                        Active Tasks: {st.active_assignments_count}
                      </span>
                      <span className="layout-preview-badge" style={{ background: "var(--surface-3)", color: "var(--text)" }}>
                        Completed: {st.completed_tasks_count}
                      </span>
                      <small style={{ color: "var(--text-2)", alignSelf: "center" }}>Last active: {formatDate(st.last_active_at)}</small>
                    </div>
                  </div>

                  {st.active_tasks.length === 0 ? (
                    <p style={{ margin: 0, fontSize: "0.875rem", color: "var(--text-2)", fontStyle: "italic" }}>
                      No currently active repair assignments.
                    </p>
                  ) : (
                    <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                      <strong style={{ fontSize: "0.85rem", color: "var(--text)" }}>Currently Working On:</strong>
                      {st.active_tasks.map((task) => (
                        <div
                          key={task.complaint_id}
                          style={{
                            background: "var(--surface)",
                            border: "1px solid var(--border)",
                            padding: "0.75rem",
                            borderRadius: "6px",
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            flexWrap: "wrap",
                            gap: "0.5rem",
                          }}
                        >
                          <div>
                            <span style={{ fontWeight: 600, color: "var(--text)" }}>#{task.complaint_id} {task.title}</span>
                            <small style={{ display: "block", color: "var(--text-2)" }}>
                              Location: {task.building} · Room {task.room} · Priority: {task.priority}
                            </small>
                          </div>
                          <div style={{ textAlign: "right" }}>
                            <span style={{ fontSize: "0.85rem", color: "var(--text)", fontWeight: 600 }}>
                              Active Repair Duration: {formatDuration(task.active_repair_duration_seconds)}
                            </span>
                            {task.is_overdue && (
                              <span style={{ display: "block", color: "var(--danger)", fontSize: "0.75rem", fontWeight: 700 }}>
                                OVERDUE
                              </span>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* SECTION 6: BUILDINGS & SPACES */}
      {activeSection === "buildings" && (
        <section className="phase-nine-panel">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Buildings & Spaces Hierarchy</h2>
              <p>Complete structural tree from Buildings down to individual Rooms with live complaint statistics.</p>
            </div>
          </div>

          {hierarchy.length === 0 ? (
            <p className="phase-nine-empty">No buildings registered yet.</p>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "1.5rem" }}>
              {hierarchy.map((bldg: any) => (
                <div key={bldg.id} style={{ border: "1px solid var(--warm-border)", borderRadius: "8px", padding: "1.25rem", background: "var(--surface)" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
                    <div>
                      <h3 style={{ margin: 0, fontSize: "1.2rem", color: "var(--text)" }}>{bldg.name}</h3>
                      <small style={{ color: "var(--text-2)" }}>
                        {bldg.blocks_count} Blocks · {bldg.floors_count} Floors · {bldg.rooms_count} Rooms
                      </small>
                    </div>
                    <span className="layout-preview-badge" style={{ background: bldg.complaints_count > 0 ? "var(--warning-soft)" : "var(--surface-3)" }}>
                      {bldg.complaints_count} Total Complaints
                    </span>
                  </div>

                  {/* Blocks */}
                  {(bldg.blocks ?? []).map((block: any) => (
                    <div key={block.id ?? "unassigned"} style={{ marginLeft: "1rem", marginTop: "0.75rem", paddingLeft: "1rem", borderLeft: "2px solid var(--border-strong)" }}>
                      <strong style={{ fontSize: "0.95rem", color: "var(--text)" }}>Block: {block.name}</strong>
                      {block.floors.map((fl: any) => (
                        <div key={fl.id ?? "no-floor"} style={{ marginLeft: "1rem", marginTop: "0.5rem" }}>
                          <small style={{ fontWeight: 600, color: "var(--text-2)" }}>
                            {fl.floor_number === null ? fl.name : `Floor ${fl.floor_number}${fl.name ? ` (${fl.name})` : ""}`}
                          </small>
                          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", marginTop: "0.35rem" }}>
                            {fl.rooms.map((rm: any) => (
                              <button
                                key={rm.id}
                                type="button"
                                onClick={() => setSelectedRoomId(rm.id)}
                                style={{
                                  padding: "0.35rem 0.65rem",
                                  borderRadius: "4px",
                                  border: "1px solid var(--border-strong)",
                                  background: rm.complaints_count > 0 ? "var(--warning-soft)" : "var(--surface)",
                                  fontSize: "0.825rem",
                                  cursor: "pointer",
                                  display: "flex",
                                  alignItems: "center",
                                  gap: "0.4rem",
                                }}
                              >
                                <span>Unit {rm.unit_number}</span>
                                {rm.complaints_count > 0 && (
                                  <span style={{ background: "var(--danger-solid)", color: "var(--on-primary)", borderRadius: "10px", padding: "0 5px", fontSize: "0.7rem", fontWeight: 700 }}>
                                    {rm.complaints_count}
                                  </span>
                                )}
                              </button>
                            ))}
                          </div>
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}

          {/* Room History Modal */}
          {selectedRoomId !== null && roomHistory && (
            <div className="platform-dialog-backdrop">
              <div className="platform-dialog" role="dialog" aria-modal="true" style={{ maxWidth: "680px", width: "95%" }}>
                <h3>Room {roomHistory.room.unit_number} Maintenance History</h3>
                <p style={{ color: "var(--text-2)", marginBottom: "1rem" }}>
                  {roomHistory.room.building} · {roomHistory.room.block} · {roomHistory.room.floor} · Type: {roomHistory.room.room_type} · Occupants: {roomHistory.room.occupants_count}
                </p>

                {roomHistory.recurring_issue_flag && (
                  <div className="phase-nine-alert" role="alert" style={{ marginBottom: "1rem" }}>
                    <AlertCircle size={18} />
                    <p>Recurring Issue Detected: This room has registered {roomHistory.complaints_count} complaints.</p>
                  </div>
                )}

                <div style={{ maxHeight: "360px", overflowY: "auto" }}>
                  {roomHistory.complaints.length === 0 ? (
                    <p className="phase-nine-empty">No complaints recorded for this room.</p>
                  ) : (
                    <ul className="platform-table">
                      {roomHistory.complaints.map((c) => (
                        <li key={c.id} className="platform-row">
                          <div>
                            <strong>#{c.id} {c.title}</strong>
                            <small>{c.category} · Priority: {c.priority} · Staff: {c.staff_name || "Unassigned"}</small>
                          </div>
                          <div>
                            <span className="status-pill is-open">{c.status}</span>
                            <small style={{ display: "block", marginTop: "0.25rem" }}>
                              Resolution: {formatDuration(c.total_resolution_time_seconds)}
                            </small>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="phase-nine-form-actions" style={{ marginTop: "1.25rem" }}>
                  <button type="button" className="button button-quiet" onClick={() => setSelectedRoomId(null)}>
                    Close
                  </button>
                </div>
              </div>
            </div>
          )}
        </section>
      )}

      {/* SECTION 7: MAINTENANCE & COMPLAINTS */}
      {activeSection === "complaints" && (
        <section className="phase-nine-panel">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Maintenance & Complaints Register</h2>
              <p>Organization-wide register of all complaints, assignments, and resolution timelines.</p>
            </div>
          </div>

          {/* Filters */}
          <div style={{ display: "flex", gap: "1rem", flexWrap: "wrap", marginBottom: "1.5rem" }}>
            <label className="phase-nine-field" style={{ minWidth: "220px", flex: 1 }}>
              <span>Search complaints</span>
              <input
                type="search"
                value={complaintSearch}
                onChange={(e) => setComplaintSearch(e.target.value)}
                placeholder="Title, reporter, or room…"
              />
            </label>
            <label className="phase-nine-field">
              <span>Status</span>
              <select value={complaintFilterStatus} onChange={(e) => setComplaintFilterStatus(e.target.value)}>
                <option value="">All statuses</option>
                <option value="OPEN">Open</option>
                <option value="ASSIGNED">Assigned</option>
                <option value="IN_PROGRESS">In Progress</option>
                <option value="ON_HOLD">On Hold</option>
                <option value="COMPLETED">Completed</option>
                <option value="CANCELLED">Cancelled</option>
              </select>
            </label>
            <label className="phase-nine-field">
              <span>Priority</span>
              <select value={complaintFilterPriority} onChange={(e) => setComplaintFilterPriority(e.target.value)}>
                <option value="">All priorities</option>
                <option value="URGENT">Urgent</option>
                <option value="HIGH">High</option>
                <option value="MEDIUM">Medium</option>
                <option value="LOW">Low</option>
              </select>
            </label>
          </div>

          {complaints.length === 0 ? (
            <p className="phase-nine-empty">No complaints match the filter criteria.</p>
          ) : (
            <ul className="platform-table" aria-label="Complaints register">
              {complaints.map((c) => (
                <li
                  key={c.id}
                  className="platform-row"
                  style={{ cursor: "pointer" }}
                  onClick={() => setSelectedComplaint(c)}
                  title="Click to inspect full audit timeline"
                >
                  <div>
                    <strong>#{c.id} {c.title}</strong>
                    <small>
                      {c.building_name} · Room {c.room_number} · Reported by {c.reported_by_name} ({formatDate(c.reported_at)})
                    </small>
                  </div>
                  <div>
                    <small>Staff / Manager</small>
                    <span>{c.assigned_staff_name || "Unassigned"} · {c.manager_name || "No manager"}</span>
                  </div>
                  <div>
                    <small>Priority</small>
                    <span style={{ fontWeight: 600, color: c.priority === "URGENT" ? "var(--danger)" : undefined }}>
                      {c.priority}
                    </span>
                  </div>
                  <div>
                    <span className="status-pill is-open">{c.status}</span>
                    {c.is_overdue && (
                      <span style={{ display: "block", color: "var(--danger)", fontSize: "0.75rem", fontWeight: 700 }}>
                        OVERDUE ({formatDuration(c.overdue_duration_seconds)})
                      </span>
                    )}
                  </div>
                  <div>
                    <small>Active / Total Time</small>
                    <span>{formatDuration(c.active_repair_duration_seconds)} / {formatDuration(c.total_resolution_time_seconds)}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}

          {/* Issue Detail & Timeline Modal */}
          {selectedComplaint && (
            <div className="platform-dialog-backdrop">
              <div className="platform-dialog" role="dialog" aria-modal="true" style={{ maxWidth: "700px", width: "95%" }}>
                <h3>#{selectedComplaint.id} {selectedComplaint.title}</h3>
                <p style={{ color: "var(--text-2)" }}>
                  Location: {selectedComplaint.building_name} · Room {selectedComplaint.room_number} · Category: {selectedComplaint.category}
                </p>

                {/* Duration breakdown metrics */}
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))", gap: "0.5rem", margin: "1rem 0", padding: "0.75rem", background: "var(--surface-2)", borderRadius: "6px" }}>
                  <div>
                    <small style={{ color: "var(--text-2)", display: "block" }}>Acknowledge</small>
                    <strong>{formatDuration(selectedComplaint.time_to_acknowledge_seconds)}</strong>
                  </div>
                  <div>
                    <small style={{ color: "var(--text-2)", display: "block" }}>Assign Time</small>
                    <strong>{formatDuration(selectedComplaint.time_to_assign_seconds)}</strong>
                  </div>
                  <div>
                    <small style={{ color: "var(--text-2)", display: "block" }}>Waiting Time</small>
                    <strong>{formatDuration(selectedComplaint.waiting_time_seconds)}</strong>
                  </div>
                  <div>
                    <small style={{ color: "var(--text-2)", display: "block" }}>Active Repair</small>
                    <strong style={{ color: "var(--text)" }}>{formatDuration(selectedComplaint.active_repair_duration_seconds)}</strong>
                  </div>
                  <div>
                    <small style={{ color: "var(--text-2)", display: "block" }}>Total Resolution</small>
                    <strong style={{ color: "var(--text)" }}>{formatDuration(selectedComplaint.total_resolution_time_seconds)}</strong>
                  </div>
                </div>

                <h4>Status History Timeline</h4>
                <div style={{ maxHeight: "280px", overflowY: "auto", margin: "0.75rem 0" }}>
                  {selectedComplaint.status_history.length === 0 ? (
                    <p className="phase-nine-empty">No status transitions recorded.</p>
                  ) : (
                    <ul className="platform-table">
                      {selectedComplaint.status_history.map((sh, idx) => (
                        <li key={idx} className="platform-row">
                          <div>
                            <strong>{sh.from_status ? `${sh.from_status} → ${sh.to_status}` : `Created as ${sh.to_status}`}</strong>
                            {sh.note && <small style={{ display: "block", color: "var(--text)" }}>"{sh.note}"</small>}
                          </div>
                          <div>
                            <small>{sh.actor_name || "System"}</small>
                            <span style={{ fontSize: "0.8rem", color: "var(--text-2)" }}>{formatDate(sh.created_at)}</span>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="phase-nine-form-actions">
                  <button type="button" className="button button-quiet" onClick={() => setSelectedComplaint(null)}>
                    Close
                  </button>
                </div>
              </div>
            </div>
          )}
        </section>
      )}

      {/* SECTION 8: REPAIR HISTORY & TIMESTAMPS */}
      {activeSection === "repair-history" && (
        <div className="platform-stack" style={{ gap: "1.5rem" }}>
          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading">
              <div>
                <h2>Repair History & Duration Analytics</h2>
                <p>
                  Precise duration calculations distinguishing Waiting Time, Active Repair Duration (work started to resolved),
                  and Total Resolution Time (reported to resolved).
                </p>
              </div>
            </div>

            {/* Average Durations KPI */}
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "1rem", marginBottom: "1.5rem" }}>
              <div style={{ padding: "1rem", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "8px" }}>
                <small style={{ color: "var(--text-2)", display: "block" }}>Avg Time to Acknowledge</small>
                <strong style={{ fontSize: "1.5rem", color: "var(--text)" }}>
                  {formatDuration(repairAnalytics?.summary.avg_time_to_acknowledge_seconds)}
                </strong>
              </div>
              <div style={{ padding: "1rem", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "8px" }}>
                <small style={{ color: "var(--text-2)", display: "block" }}>Avg Time to Assign</small>
                <strong style={{ fontSize: "1.5rem", color: "var(--text)" }}>
                  {formatDuration(repairAnalytics?.summary.avg_time_to_assign_seconds)}
                </strong>
              </div>
              <div style={{ padding: "1rem", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "8px" }}>
                <small style={{ color: "var(--text-2)", display: "block" }}>Avg Waiting Time</small>
                <strong style={{ fontSize: "1.5rem", color: "var(--warning)" }}>
                  {formatDuration(repairAnalytics?.summary.avg_waiting_time_seconds)}
                </strong>
              </div>
              <div style={{ padding: "1rem", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "8px" }}>
                <small style={{ color: "var(--text-2)", display: "block" }}>Avg Active Repair Duration</small>
                <strong style={{ fontSize: "1.5rem", color: "var(--text)" }}>
                  {formatDuration(repairAnalytics?.summary.avg_active_repair_duration_seconds)}
                </strong>
              </div>
              <div style={{ padding: "1rem", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "8px" }}>
                <small style={{ color: "var(--text-2)", display: "block" }}>Avg Total Resolution Time</small>
                <strong style={{ fontSize: "1.5rem", color: "var(--text)" }}>
                  {formatDuration(repairAnalytics?.summary.avg_total_resolution_time_seconds)}
                </strong>
              </div>
            </div>

            {/* Performance by Priority */}
            <h3>Performance Breakdown by Priority</h3>
            <ul className="platform-table" aria-label="Priority breakdown">
              {Object.entries(repairAnalytics?.by_priority || {}).map(([prio, data]) => (
                <li key={prio} className="platform-row">
                  <div>
                    <strong>{prio} Priority</strong>
                    <small>{data.count} resolved repairs</small>
                  </div>
                  <div>
                    <small>Avg Active Repair Duration</small>
                    <span style={{ fontWeight: 600 }}>{formatDuration(data.avg_active_repair_duration_seconds)}</span>
                  </div>
                  <div>
                    <small>Avg Total Resolution Time</small>
                    <span style={{ fontWeight: 600, color: "var(--text)" }}>{formatDuration(data.avg_total_resolution_time_seconds)}</span>
                  </div>
                </li>
              ))}
            </ul>

            {/* Recent Completed Cycles */}
            <div style={{ marginTop: "2rem" }}>
              <h3>Recent Completed Repair Cycles</h3>
              {!repairAnalytics || repairAnalytics.recent_cycles.length === 0 ? (
                <p className="phase-nine-empty">No completed repair cycles recorded yet.</p>
              ) : (
                <ul className="platform-table" aria-label="Recent repair cycles">
                  {repairAnalytics.recent_cycles.map((cycle) => (
                    <li key={cycle.id} className="platform-row">
                      <div>
                        <strong>#{cycle.id} {cycle.title}</strong>
                        <small>Priority: {cycle.priority} · Resolved {formatDate(cycle.resolved_at)}</small>
                      </div>
                      <div>
                        <small>Active Repair Duration</small>
                        <strong style={{ color: "var(--text)" }}>{formatDuration(cycle.active_repair_duration_seconds)}</strong>
                      </div>
                      <div>
                        <small>Total Resolution Time</small>
                        <strong style={{ color: "var(--text)" }}>{formatDuration(cycle.total_resolution_time_seconds)}</strong>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>
        </div>
      )}

      {/* SECTION 9: BOOKINGS & RESOURCES */}
      {activeSection === "bookings" && (
        <section className="phase-nine-panel">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Bookings & Resource Oversight</h2>
              <p>Organization-wide shared spaces, common rooms, and resident bookings.</p>
            </div>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "1rem" }}>
            <div style={{ padding: "1.25rem", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "8px" }}>
              <small style={{ color: "var(--text-2)", display: "block" }}>Total Bookings</small>
              <strong style={{ fontSize: "1.6rem", color: "var(--text)" }}>{bookings.total}</strong>
            </div>
            <div style={{ padding: "1.25rem", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "8px" }}>
              <small style={{ color: "var(--text-2)", display: "block" }}>Pending Approval</small>
              <strong style={{ fontSize: "1.6rem", color: "var(--warning)" }}>{bookings.pending}</strong>
            </div>
            <div style={{ padding: "1.25rem", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: "8px" }}>
              <small style={{ color: "var(--text-2)", display: "block" }}>Confirmed Reservations</small>
              <strong style={{ fontSize: "1.6rem", color: "var(--text)" }}>{bookings.confirmed}</strong>
            </div>
          </div>
        </section>
      )}

      {/* SECTION 10: ANNOUNCEMENTS */}
      {activeSection === "announcements" && (
        <section className="phase-nine-panel">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Communication & Announcements</h2>
              <p>Published management broadcasts and notices across {org.name}.</p>
            </div>
            <button type="button" className="button button-quiet" onClick={() => navigate("/app/announcements/manage")}>
              Manage Announcements →
            </button>
          </div>
          <p style={{ color: "var(--text-2)" }}>
            Announcements are managed through the Communication Hub. As an Organization Admin, all notices published to residents and staff remain visible under your administrative view.
          </p>
        </section>
      )}

      {/* SECTION 11: REPORTS & ANALYTICS */}
      {activeSection === "reports" && (
        <div className="platform-stack" style={{ gap: "1.5rem" }}>
          <section className="phase-nine-panel">
            <div className="phase-nine-panel-heading">
              <div>
                <h2>Organization Reports & Analytics</h2>
                <p>Comprehensive historical breakdowns, recurring issue detection, and staff workload distribution.</p>
              </div>
              <div style={{ display: "flex", gap: "0.5rem" }}>
                <button type="button" className="button button-primary" onClick={() => handleExport("csv")}>
                  <Download size={14} aria-hidden="true" /> Download CSV
                </button>
                <button type="button" className="button button-quiet" onClick={() => handleExport("json")}>
                  <Download size={14} aria-hidden="true" /> Download JSON
                </button>
              </div>
            </div>

            {/* Building Breakdown */}
            <h3>Building Performance Breakdown</h3>
            {!reports || reports.building_reports.length === 0 ? (
              <p className="phase-nine-empty">No building report data available.</p>
            ) : (
              <ul className="platform-table" aria-label="Building reports">
                {reports.building_reports.map((b) => (
                  <li key={b.building_id} className="platform-row">
                    <div>
                      <strong>{b.building_name}</strong>
                      <small>{b.total_rooms} rooms</small>
                    </div>
                    <div>
                      <small>Complaints</small>
                      <span>{b.complaints_count} total ({b.open_complaints} open)</span>
                    </div>
                    <div>
                      <small>Avg Resolution</small>
                      <strong style={{ color: "var(--text)" }}>{formatDuration(b.avg_resolution_seconds)}</strong>
                    </div>
                  </li>
                ))}
              </ul>
            )}

            {/* Top Recurring Problem Rooms */}
            <div style={{ marginTop: "2rem" }}>
              <h3>Top Recurring Problem Rooms</h3>
              {!reports || reports.top_recurring_rooms.length === 0 ? (
                <p className="phase-nine-empty">No recurring issues flagged.</p>
              ) : (
                <ul className="platform-table" aria-label="Recurring rooms">
                  {reports.top_recurring_rooms.map((rm) => (
                    <li key={rm.room_id} className="platform-row">
                      <div>
                        <strong>Unit {rm.unit_number}</strong>
                        <small>{rm.building_name}</small>
                      </div>
                      <div>
                        <span style={{ color: "var(--danger)", fontWeight: 700 }}>
                          {rm.complaints_count} complaints logged
                        </span>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {/* Staff Workload */}
            <div style={{ marginTop: "2rem" }}>
              <h3>Staff Workload Distribution</h3>
              {!reports || reports.staff_workload.length === 0 ? (
                <p className="phase-nine-empty">No staff data available.</p>
              ) : (
                <ul className="platform-table" aria-label="Staff workload">
                  {reports.staff_workload.map((sw) => (
                    <li key={sw.user_id} className="platform-row">
                      <div>
                        <strong>{sw.staff_name}</strong>
                      </div>
                      <div>
                        <small>Active Assignments</small>
                        <span style={{ fontWeight: 600, color: "var(--text)" }}>{sw.active_tasks}</span>
                      </div>
                      <div>
                        <small>Completed Repairs</small>
                        <strong style={{ color: "var(--text)" }}>{sw.completed_tasks}</strong>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>
        </div>
      )}

      {/* SECTION 12: ORGANIZATION ACTIVITY */}
      {activeSection === "activity" && (
        <section className="phase-nine-panel">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Organization Activity & Audit Log</h2>
              <p>Historical audit timeline of administrative, operational, and user actions in {org.name}.</p>
            </div>
          </div>

          {activity.length === 0 ? (
            <p className="phase-nine-empty">No activity records found.</p>
          ) : (
            <ul className="platform-table" aria-label="Organization activity">
              {activity.map((entry) => (
                <li key={entry.id} className="platform-row">
                  <div>
                    <strong>{activityText(entry).title}</strong>
                    <small>
                      {[activityText(entry).detail, `by ${entry.actor_name || "System"}`].filter(Boolean).join(" · ")}
                    </small>
                  </div>
                  <div>
                    <span className={`status-pill ${entry.outcome === "SUCCESS" ? "is-open" : "is-paused"}`}>
                      {entry.outcome}
                    </span>
                  </div>
                  <div>
                    <small>{formatDate(entry.created_at)}</small>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* SECTION 13: ORGANIZATION SETTINGS */}
      {activeSection === "owner" && isOwner && (
        <OwnerArea organizationId={organizationId} onOwnershipTransferred={onOwnershipTransferred} />
      )}

      {activeSection === "support" && <SupportAccessPanel organizationId={organizationId} />}

      {activeSection === "positions" && <PositionsPanel organizationId={organizationId} canChangeTemplate />}

      {activeSection === "teams" && <TeamsPanel organizationId={organizationId} canManageTeams />}

      {activeSection === "settings" && (
        <section className="phase-nine-panel">
          <div className="phase-nine-panel-heading">
            <div>
              <h2>Organization Settings & Profile</h2>
              <p>Manage public profile, contact details, and core attributes for {org.name}.</p>
            </div>
          </div>

          {settingsNotice && <p className="platform-notice" role="status">{settingsNotice}</p>}

          <form onSubmit={handleSaveSettings} style={{ display: "flex", flexDirection: "column", gap: "1rem", maxWidth: "600px" }}>
            <label className="phase-nine-field">
              <span>Organization Name</span>
              <input
                type="text"
                required
                value={settingsForm.name}
                onChange={(e) => setSettingsForm({ ...settingsForm, name: e.target.value })}
              />
            </label>
            <label className="phase-nine-field">
              <span>Description</span>
              <textarea
                rows={3}
                value={settingsForm.description}
                onChange={(e) => setSettingsForm({ ...settingsForm, description: e.target.value })}
              />
            </label>
            <label className="phase-nine-field">
              <span>Physical Address</span>
              <input
                type="text"
                value={settingsForm.address}
                onChange={(e) => setSettingsForm({ ...settingsForm, address: e.target.value })}
              />
            </label>
            <label className="phase-nine-field">
              <span>Contact Email</span>
              <input
                type="email"
                value={settingsForm.contact_email}
                onChange={(e) => setSettingsForm({ ...settingsForm, contact_email: e.target.value })}
              />
            </label>
            <label className="phase-nine-field">
              <span>Contact Phone</span>
              <input
                type="text"
                value={settingsForm.contact_phone}
                onChange={(e) => setSettingsForm({ ...settingsForm, contact_phone: e.target.value })}
              />
            </label>

            <div className="phase-nine-form-actions">
              <button type="submit" className="button button-primary" disabled={settingsBusy}>
                {settingsBusy ? "Saving…" : "Save Changes"}
              </button>
            </div>
          </form>
        </section>
      )}
    </div>
  );
}
