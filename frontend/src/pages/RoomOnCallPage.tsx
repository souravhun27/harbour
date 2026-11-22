import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  DoorOpen,
  Filter,
  Layers,
  MapPin,
  Paperclip,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Tag,
  Trash2,
  Undo2,
  User,
  Users,
  Wrench,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { MaintenanceAttachments } from "../components/MaintenanceAttachments";
import {
  ApiError,
  createMaintenanceRequest,
  getRoomOnCall,
  reopenMaintenanceIssue,
  resolveMaintenanceIssue,
  uploadMaintenanceAttachment,
} from "../lib/api";
import type {
  MaintenanceIssue,
  MaintenanceIssueCreate,
  MaintenanceRequestDetails,
  MembershipRole,
  Priority,
  RoomOnCallView,
} from "../types/api";

interface RoomOnCallPageProps {
  organizationId: number;
  roomId: number;
  role: MembershipRole;
  navigate?: (path: string) => void;
}

interface IssueDraft {
  id: string;
  title: string;
  description: string;
  category: string;
  priority: Priority;
}

const CATEGORIES = [
  "GENERAL",
  "PLUMBING",
  "ELECTRICAL",
  "CARPENTRY",
  "HVAC",
  "APPLIANCE",
  "CLEANING",
  "SAFETY",
  "SECURITY",
  "OTHER",
];

const PRIORITIES: Priority[] = ["LOW", "MEDIUM", "HIGH", "URGENT"];

function priorityColor(priority: Priority): string {
  switch (priority) {
    case "URGENT":
      return "var(--danger)";
    case "HIGH":
      return "var(--warning)";
    case "MEDIUM":
      return "var(--info)";
    case "LOW":
    default:
      return "var(--text-2)";
  }
}

function formatDate(isoString: string | null | undefined): string {
  if (!isoString) return "N/A";
  try {
    const d = new Date(isoString);
    if (Number.isNaN(d.getTime())) return "N/A";
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(d);
  } catch {
    return isoString;
  }
}

export function RoomOnCallPage({
  organizationId,
  roomId,
  role,
  navigate,
}: RoomOnCallPageProps) {
  const { getAccessToken, invalidateSession } = useAuth();

  const [data, setData] = useState<RoomOnCallView | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"open" | "history" | "info">("open");

  // Complaint reporting form state
  const [showReportModal, setShowReportModal] = useState(false);
  const [reportTitle, setReportTitle] = useState("");
  const [reportCategory, setReportCategory] = useState("GENERAL");
  const [reportPriority, setReportPriority] = useState<Priority>("MEDIUM");
  const [reportDescription, setReportDescription] = useState("");
  const [draftIssues, setDraftIssues] = useState<IssueDraft[]>([]);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [formSuccess, setFormSuccess] = useState<string | null>(null);

  // Issue resolution modal state
  const [resolvingIssue, setResolvingIssue] = useState<{
    requestId: number;
    issue: MaintenanceIssue;
  } | null>(null);
  const [resolutionNotes, setResolutionNotes] = useState("");
  const [resolvingBusy, setResolvingBusy] = useState(false);
  const [resolvingError, setResolvingError] = useState<string | null>(null);

  // Reopen issue state
  const [reopeningIssueId, setReopeningIssueId] = useState<number | null>(null);

  // History filters
  const [historyStatusFilter, setHistoryStatusFilter] = useState<string>("ALL");
  const [historyPriorityFilter, setHistoryPriorityFilter] = useState<string>("ALL");
  const [historySearch, setHistorySearch] = useState<string>("");

  const canManage = role === "MANAGER" || role === "STAFF";

  const loadRoomData = useCallback(
    async (showIndicator = true) => {
      if (showIndicator) setLoading(true);
      setError(null);
      try {
        const token = await getAccessToken();
        if (!token) {
          invalidateSession();
          return;
        }
        const res = await getRoomOnCall(organizationId, roomId, token);
        setData(res);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          invalidateSession();
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load room on-call details");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [getAccessToken, invalidateSession, organizationId, roomId]
  );

  useEffect(() => {
    void loadRoomData();
  }, [loadRoomData]);

  const handleAddDraftIssue = () => {
    setDraftIssues((prev) => [
      ...prev,
      {
        id: Math.random().toString(36).substring(2, 9),
        title: "",
        description: "",
        category: reportCategory,
        priority: reportPriority,
      },
    ]);
  };

  const handleUpdateDraftIssue = (id: string, field: keyof IssueDraft, val: string) => {
    setDraftIssues((prev) =>
      prev.map((iss) => (iss.id === id ? { ...iss, [field]: val } : iss))
    );
  };

  const handleRemoveDraftIssue = (id: string) => {
    setDraftIssues((prev) => prev.filter((iss) => iss.id !== id));
  };

  const handleSubmitComplaint = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reportTitle.trim()) {
      setFormError("Complaint title is required.");
      return;
    }
    if (!reportDescription.trim()) {
      setFormError("Description is required.");
      return;
    }

    // Validate child issues if any were added
    for (let i = 0; i < draftIssues.length; i++) {
      const issue = draftIssues[i];
      if (!issue) continue;
      if (!issue.title.trim()) {
        setFormError(`Issue #${i + 1} requires a title.`);
        return;
      }
      if (!issue.description.trim()) {
        setFormError(`Issue #${i + 1} requires a description.`);
        return;
      }
    }

    setSubmitting(true);
    setFormError(null);
    setFormSuccess(null);

    try {
      const token = await getAccessToken();
      if (!token) {
        invalidateSession();
        return;
      }
      const issuesPayload: MaintenanceIssueCreate[] = draftIssues.map((iss) => ({
        title: iss.title.trim(),
        description: iss.description.trim(),
        category: iss.category,
        priority: iss.priority,
      }));

      const created = await createMaintenanceRequest(
        organizationId,
        {
          title: reportTitle.trim(),
          description: reportDescription.trim(),
          category: reportCategory,
          priority: reportPriority,
          room_id: roomId,
          issues: issuesPayload,
        },
        token
      );

      // Upload any attachments if selected
      if (selectedFiles.length > 0) {
        for (const file of selectedFiles) {
          try {
            await uploadMaintenanceAttachment(organizationId, created.id, file, token);
          } catch (fileErr) {
            console.error("Failed to upload attachment:", fileErr);
          }
        }
      }

      setFormSuccess("Complaint reported successfully.");
      // Reset form
      setReportTitle("");
      setReportDescription("");
      setDraftIssues([]);
      setSelectedFiles([]);
      setTimeout(() => {
        setShowReportModal(false);
        setFormSuccess(null);
      }, 1500);

      // Refresh room on-call view
      await loadRoomData(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        invalidateSession();
        return;
      }
      setFormError(err instanceof Error ? err.message : "Failed to report complaint.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleResolveIssueConfirm = async () => {
    if (!resolvingIssue) return;
    setResolvingBusy(true);
    setResolvingError(null);
    try {
      const token = await getAccessToken();
      if (!token) {
        invalidateSession();
        return;
      }
      await resolveMaintenanceIssue(
        organizationId,
        resolvingIssue.requestId,
        resolvingIssue.issue.id,
        token,
        resolutionNotes.trim() || undefined
      );
      setResolvingIssue(null);
      setResolutionNotes("");
      await loadRoomData(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        invalidateSession();
        return;
      }
      setResolvingError(err instanceof Error ? err.message : "Failed to resolve issue.");
    } finally {
      setResolvingBusy(false);
    }
  };

  const handleReopenIssue = async (requestId: number, issueId: number) => {
    setReopeningIssueId(issueId);
    try {
      const token = await getAccessToken();
      if (!token) {
        invalidateSession();
        return;
      }
      await reopenMaintenanceIssue(organizationId, requestId, issueId, token, "Reopened from Room On-Call view");
      await loadRoomData(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        invalidateSession();
        return;
      }
      alert(err instanceof Error ? err.message : "Failed to reopen issue.");
    } finally {
      setReopeningIssueId(null);
    }
  };

  if (loading) {
    return (
      <div style={{ padding: "2rem", textAlign: "center" }}>
        <RefreshCw className="spin" size={24} style={{ margin: "0 auto 1rem" }} />
        <p>Loading room on-call information...</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div style={{ padding: "2rem" }}>
        <button
          className="button"
          onClick={() => (navigate ? navigate("/app/buildings") : window.history.back())}
          style={{ marginBottom: "1rem", display: "inline-flex", alignItems: "center", gap: "0.5rem" }}
        >
          <ArrowLeft size={16} /> Back
        </button>
        <div className="notice-banner notice-banner-error">
          <AlertCircle size={20} />
          <div>
            <strong>Error loading room</strong>
            <p>{error ?? "Room not found or inaccessible."}</p>
          </div>
        </div>
      </div>
    );
  }

  const { hierarchy } = data;

  // Filtered complaint history
  const filteredHistory = data.complaint_history.filter((req) => {
    if (historyStatusFilter !== "ALL" && req.status !== historyStatusFilter) return false;
    if (historyPriorityFilter !== "ALL" && req.priority !== historyPriorityFilter) return false;
    if (historySearch.trim()) {
      const query = historySearch.toLowerCase();
      const matchTitle = req.title.toLowerCase().includes(query);
      const matchDesc = req.description.toLowerCase().includes(query);
      const matchIssues = req.issues?.some(
        (iss) =>
          iss.title.toLowerCase().includes(query) ||
          iss.description.toLowerCase().includes(query)
      );
      if (!matchTitle && !matchDesc && !matchIssues) return false;
    }
    return true;
  });

  return (
    <div style={{ padding: "1.5rem", maxWidth: "1200px", margin: "0 auto" }}>
      {/* Top Navigation / Breadcrumbs */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "1rem",
          marginBottom: "1.25rem",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
          <button
            className="button"
            type="button"
            onClick={() => (navigate ? navigate("/app/buildings") : window.history.back())}
            style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem", padding: "0.4rem 0.8rem" }}
          >
            <ArrowLeft size={15} /> Buildings
          </button>
          <span style={{ color: "var(--text-3)" }}>/</span>
          {hierarchy.building_name && (
            <>
              {hierarchy.building_id && navigate ? (
                <button
                  type="button"
                  style={{
                    background: "none",
                    border: "none",
                    padding: 0,
                    color: "var(--accent)",
                    cursor: "pointer",
                    textDecoration: "underline",
                    fontSize: "0.9rem",
                  }}
                  onClick={() => navigate(`/app/buildings/${hierarchy.building_id}`)}
                >
                  {hierarchy.building_name}
                </button>
              ) : (
                <span style={{ fontSize: "0.9rem" }}>{hierarchy.building_name}</span>
              )}
              <span style={{ color: "var(--text-3)" }}>/</span>
            </>
          )}
          {hierarchy.block_name && (
            <>
              <span style={{ fontSize: "0.9rem" }}>{hierarchy.block_name}</span>
              <span style={{ color: "var(--text-3)" }}>/</span>
            </>
          )}
          {hierarchy.floor_number !== null && (
            <>
              <span style={{ fontSize: "0.9rem" }}>
                {hierarchy.floor_label || `Floor ${hierarchy.floor_number}`}
              </span>
              <span style={{ color: "var(--text-3)" }}>/</span>
            </>
          )}
          <strong style={{ fontSize: "0.9rem" }}>{data.name}</strong>
        </div>

        <div style={{ display: "flex", gap: "0.5rem" }}>
          <button
            className="button"
            type="button"
            onClick={() => {
              setRefreshing(true);
              void loadRoomData(false);
            }}
            disabled={refreshing}
            title="Refresh on-call room view"
          >
            <RefreshCw size={15} className={refreshing ? "spin" : ""} /> Refresh
          </button>
          <button
            className="button button-primary"
            type="button"
            onClick={() => setShowReportModal(true)}
            style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}
          >
            <Plus size={16} /> Report Complaint
          </button>
        </div>
      </div>

      {/* Room Hero / Status Header */}
      <div
        className="auth-card"
        style={{
          padding: "1.5rem",
          marginBottom: "1.5rem",
          borderRadius: "8px",
          backgroundColor: "var(--surface)",
          border: "1px solid var(--border)",
          boxShadow: "0 1px 3px rgba(0,0,0,0.05)",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: "1rem" }}>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap", marginBottom: "0.5rem" }}>
              <h1 style={{ margin: 0, fontSize: "1.6rem", display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <DoorOpen size={24} color="var(--accent)" />
                {data.name}
              </h1>
              <span className="members-badge" style={{ backgroundColor: "var(--info-soft)", color: "var(--info)" }}>
                {data.room_type}
              </span>
              <span
                className="members-badge"
                style={{
                  backgroundColor: data.is_active ? "var(--success-soft)" : "var(--danger-soft)",
                  color: data.is_active ? "var(--success)" : "var(--danger)",
                }}
              >
                {data.is_active ? "OPERATIONAL" : "INACTIVE"}
              </span>
              {data.is_bookable && (
                <span className="members-badge" style={{ backgroundColor: "var(--info-soft)", color: "var(--info)" }}>
                  BOOKABLE
                </span>
              )}
            </div>

            {/* Hierarchy Path Badge */}
            <div
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: "0.35rem",
                fontSize: "0.85rem",
                color: "var(--text-3)",
                background: "var(--surface-2)",
                padding: "0.3rem 0.6rem",
                borderRadius: "4px",
                border: "1px solid var(--border)",
                marginBottom: "0.75rem",
              }}
            >
              <MapPin size={14} />
              <span>
                <strong>Hierarchy:</strong> {hierarchy.path}
              </span>
            </div>

            {data.description && (
              <p style={{ margin: "0.25rem 0 0.75rem", color: "var(--text-2)", fontSize: "0.95rem" }}>
                {data.description}
              </p>
            )}

            {/* Amenities & Capacity */}
            <div style={{ display: "flex", alignItems: "center", gap: "1.25rem", flexWrap: "wrap", fontSize: "0.875rem" }}>
              {data.capacity !== null && (
                <div style={{ display: "flex", alignItems: "center", gap: "0.3rem", color: "var(--text-3)" }}>
                  <Users size={15} /> Capacity: <strong>{data.capacity}</strong>
                </div>
              )}
              {data.amenities && data.amenities.length > 0 && (
                <div style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                  <Tag size={14} style={{ color: "var(--text-3)" }} />
                  {data.amenities.map((am) => (
                    <span
                      key={am}
                      style={{
                        fontSize: "0.75rem",
                        padding: "0.15rem 0.45rem",
                        borderRadius: "3px",
                        backgroundColor: "var(--bg)",
                        color: "var(--text)",
                      }}
                    >
                      {am}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Assigned Staff Box */}
          <div
            style={{
              padding: "0.85rem 1.15rem",
              borderRadius: "6px",
              backgroundColor: "var(--surface-2)",
              border: "1px solid var(--border)",
              minWidth: "220px",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", marginBottom: "0.4rem", fontSize: "0.85rem", fontWeight: 600 }}>
              <ShieldCheck size={16} color="var(--accent)" />
              <span>Assigned On-Call Staff</span>
            </div>
            {data.assigned_staff_names.length === 0 ? (
              <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--text-3)" }}>
                No maintenance staff currently assigned to open complaints.
              </p>
            ) : (
              <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
                {data.assigned_staff_names.map((staffName) => (
                  <li
                    key={staffName}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: "0.35rem",
                      fontSize: "0.85rem",
                      fontWeight: 500,
                      color: "var(--text)",
                      padding: "0.15rem 0",
                    }}
                  >
                    <User size={13} color="var(--text-2)" /> {staffName}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>

      {/* Tabs */}
      <nav
        className="phase-nine-tabs"
        aria-label="Room details sections"
      >
        <button
          type="button"
          aria-pressed={activeTab === "open"}
          onClick={() => setActiveTab("open")}
          className={`phase-nine-tab ${activeTab === "open" ? "is-active" : ""}`}
        >
          <Wrench size={16} /> Open Complaints ({data.open_complaints.length})
        </button>
        <button
          type="button"
          aria-pressed={activeTab === "history"}
          onClick={() => setActiveTab("history")}
          className={`phase-nine-tab ${activeTab === "history" ? "is-active" : ""}`}
        >
          <Clock size={16} /> Complaint History ({data.complaint_history.length})
        </button>
        <button
          type="button"
          aria-pressed={activeTab === "info"}
          onClick={() => setActiveTab("info")}
          className={`phase-nine-tab ${activeTab === "info" ? "is-active" : ""}`}
        >
          <Layers size={16} /> Hierarchy & Metadata
        </button>
      </nav>

      {/* TAB 1: OPEN COMPLAINTS */}
      {activeTab === "open" && (
        <div>
          {data.open_complaints.length === 0 ? (
            <div
              style={{
                textAlign: "center",
                padding: "3rem 1.5rem",
                backgroundColor: "var(--surface)",
                border: "1px dashed var(--border)",
                borderRadius: "8px",
              }}
            >
              <CheckCircle2 size={40} color="var(--success)" style={{ margin: "0 auto 0.75rem" }} />
              <h3 style={{ margin: "0 0 0.5rem", color: "var(--text)" }}>No open complaints for this room</h3>
              <p style={{ margin: "0 0 1.25rem", color: "var(--text-3)", fontSize: "0.9rem" }}>
                All systems in this room are operational. If an issue arises, report a new complaint.
              </p>
              <button
                className="button button-primary"
                type="button"
                onClick={() => setShowReportModal(true)}
              >
                <Plus size={16} /> Report Complaint
              </button>
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
              {data.open_complaints.map((complaint) => (
                <ComplaintCard
                  key={complaint.id}
                  complaint={complaint}
                  organizationId={organizationId}
                  canManage={canManage}
                  onResolveClick={(issue) => {
                    setResolvingIssue({ requestId: complaint.id, issue });
                    setResolutionNotes("");
                    setResolvingError(null);
                  }}
                  onReopenClick={(issueId) => handleReopenIssue(complaint.id, issueId)}
                  reopeningIssueId={reopeningIssueId}
                />
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: COMPLAINT HISTORY */}
      {activeTab === "history" && (
        <div>
          {/* History Filters */}
          <div
            style={{
              display: "flex",
              gap: "1rem",
              flexWrap: "wrap",
              alignItems: "center",
              marginBottom: "1.25rem",
              padding: "0.75rem 1rem",
              backgroundColor: "var(--surface-2)",
              borderRadius: "6px",
              border: "1px solid var(--border)",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", flex: 1, minWidth: "200px" }}>
              <Search size={16} color="var(--text-3)" />
              <input
                type="text"
                placeholder="Search history by title, details or issues..."
                value={historySearch}
                onChange={(e) => setHistorySearch(e.target.value)}
                style={{
                  width: "100%",
                  padding: "0.4rem 0.6rem",
                  fontSize: "0.85rem",
                  border: "1px solid var(--border)",
                  borderRadius: "4px",
                }}
              />
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <Filter size={15} color="var(--text-3)" />
              <label htmlFor="history-status-select" className="sr-only">Filter by status</label>
              <select
                id="history-status-select"
                aria-label="Filter by status"
                value={historyStatusFilter}
                onChange={(e) => setHistoryStatusFilter(e.target.value)}
                style={{
                  padding: "0.4rem 0.6rem",
                  fontSize: "0.85rem",
                  border: "1px solid var(--border)",
                  borderRadius: "4px",
                }}
              >
                <option value="ALL">All Statuses</option>
                <option value="COMPLETED">Completed</option>
                <option value="CANCELLED">Cancelled</option>
              </select>

              <label htmlFor="history-priority-select" className="sr-only">Filter by priority</label>
              <select
                id="history-priority-select"
                aria-label="Filter by priority"
                value={historyPriorityFilter}
                onChange={(e) => setHistoryPriorityFilter(e.target.value)}
                style={{
                  padding: "0.4rem 0.6rem",
                  fontSize: "0.85rem",
                  border: "1px solid var(--border)",
                  borderRadius: "4px",
                }}
              >
                <option value="ALL">All Priorities</option>
                <option value="LOW">Low</option>
                <option value="MEDIUM">Medium</option>
                <option value="HIGH">High</option>
                <option value="URGENT">Urgent</option>
              </select>
            </div>
          </div>

          {filteredHistory.length === 0 ? (
            <div
              style={{
                textAlign: "center",
                padding: "2.5rem 1.5rem",
                backgroundColor: "var(--surface)",
                border: "1px solid var(--border)",
                borderRadius: "8px",
                color: "var(--text-3)",
              }}
            >
              <Clock size={36} style={{ margin: "0 auto 0.5rem", opacity: 0.5 }} />
              <p>No complaints match the selected history filters.</p>
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
              {filteredHistory.map((complaint) => (
                <ComplaintCard
                  key={complaint.id}
                  complaint={complaint}
                  organizationId={organizationId}
                  canManage={canManage}
                  isHistoryView
                  onResolveClick={(issue) => {
                    setResolvingIssue({ requestId: complaint.id, issue });
                    setResolutionNotes("");
                    setResolvingError(null);
                  }}
                  onReopenClick={(issueId) => handleReopenIssue(complaint.id, issueId)}
                  reopeningIssueId={reopeningIssueId}
                />
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 3: HIERARCHY & METADATA */}
      {activeTab === "info" && (
        <div
          className="auth-card"
          style={{
            padding: "1.5rem",
            borderRadius: "8px",
            backgroundColor: "var(--surface)",
            border: "1px solid var(--border)",
          }}
        >
          <h3 style={{ margin: "0 0 1rem", fontSize: "1.1rem" }}>Building Hierarchy Context</h3>
          <table className="members-table" style={{ width: "100%", marginBottom: "1.5rem" }}>
            <tbody>
              <tr>
                <th style={{ width: "220px", textAlign: "left", padding: "0.6rem" }}>Building</th>
                <td style={{ padding: "0.6rem" }}>{hierarchy.building_name || "Unassigned"}</td>
              </tr>
              <tr>
                <th style={{ textAlign: "left", padding: "0.6rem" }}>Block / Wing</th>
                <td style={{ padding: "0.6rem" }}>{hierarchy.block_name || "None / Single Building"}</td>
              </tr>
              <tr>
                <th style={{ textAlign: "left", padding: "0.6rem" }}>Floor</th>
                <td style={{ padding: "0.6rem" }}>
                  {hierarchy.floor_label || (hierarchy.floor_number !== null ? `Floor ${hierarchy.floor_number}` : "Unassigned")}
                </td>
              </tr>
              <tr>
                <th style={{ textAlign: "left", padding: "0.6rem" }}>Room / Space</th>
                <td style={{ padding: "0.6rem" }}>{data.name}</td>
              </tr>
              <tr>
                <th style={{ textAlign: "left", padding: "0.6rem" }}>Full Canonical Path</th>
                <td style={{ padding: "0.6rem" }}>
                  <code>{hierarchy.path}</code>
                </td>
              </tr>
            </tbody>
          </table>

          <h3 style={{ margin: "0 0 1rem", fontSize: "1.1rem" }}>Operational Specifications</h3>
          <table className="members-table" style={{ width: "100%" }}>
            <tbody>
              <tr>
                <th style={{ width: "220px", textAlign: "left", padding: "0.6rem" }}>Space Category</th>
                <td style={{ padding: "0.6rem" }}>{data.room_type}</td>
              </tr>
              <tr>
                <th style={{ textAlign: "left", padding: "0.6rem" }}>Capacity</th>
                <td style={{ padding: "0.6rem" }}>{data.capacity !== null ? `${data.capacity} persons` : "Unspecified"}</td>
              </tr>
              <tr>
                <th style={{ textAlign: "left", padding: "0.6rem" }}>Bookable Resource</th>
                <td style={{ padding: "0.6rem" }}>{data.is_bookable ? "Yes (Accepts reservations)" : "No"}</td>
              </tr>
              <tr>
                <th style={{ textAlign: "left", padding: "0.6rem" }}>Status</th>
                <td style={{ padding: "0.6rem" }}>{data.is_active ? "Operational" : "Inactive / Maintenance Hold"}</td>
              </tr>
              <tr>
                <th style={{ textAlign: "left", padding: "0.6rem" }}>Registered Amenities</th>
                <td style={{ padding: "0.6rem" }}>
                  {data.amenities.length > 0 ? data.amenities.join(", ") : "None specified"}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      )}

      {/* MODAL: REPORT COMPLAINT WITH MULTIPLE ISSUES */}
      {showReportModal && (
        <div
          style={{
            position: "fixed",
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            backgroundColor: "color-mix(in srgb, var(--primary-bg) 50%, transparent)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 1000,
            padding: "1rem",
          }}
        >
          <div
            style={{
              backgroundColor: "var(--surface)",
              borderRadius: "8px",
              padding: "1.5rem",
              maxWidth: "680px",
              width: "100%",
              maxHeight: "90vh",
              overflowY: "auto",
              boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.1)",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
              <h2 style={{ margin: 0, fontSize: "1.25rem", display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <Wrench size={20} color="var(--accent)" />
                Report Room Complaint
              </h2>
              <button
                type="button"
                className="button"
                onClick={() => setShowReportModal(false)}
                style={{ padding: "0.25rem 0.5rem", fontSize: "0.85rem" }}
              >
                ✕
              </button>
            </div>

            {/* Room Context Indicator */}
            <div
              style={{
                padding: "0.6rem 0.8rem",
                backgroundColor: "var(--info-soft)",
                border: "1px solid var(--info-border)",
                borderRadius: "6px",
                marginBottom: "1rem",
                fontSize: "0.85rem",
                color: "var(--info)",
              }}
            >
              <strong>Location:</strong> {hierarchy.path}
            </div>

            {formError && (
              <div className="notice-banner notice-banner-error" style={{ marginBottom: "1rem" }}>
                <AlertCircle size={16} />
                <span>{formError}</span>
              </div>
            )}

            {formSuccess && (
              <div className="notice-banner notice-banner-success" style={{ marginBottom: "1rem" }}>
                <CheckCircle2 size={16} />
                <span>{formSuccess}</span>
              </div>
            )}

            <form onSubmit={handleSubmitComplaint}>
              <div style={{ marginBottom: "1rem" }}>
                <label style={{ display: "block", fontSize: "0.875rem", fontWeight: 500, marginBottom: "0.3rem" }}>
                  Complaint Title *
                </label>
                <input
                  type="text"
                  placeholder="e.g. Room 305 Maintenance / Multiple Issues"
                  value={reportTitle}
                  onChange={(e) => setReportTitle(e.target.value)}
                  required
                  style={{
                    width: "100%",
                    padding: "0.5rem",
                    border: "1px solid var(--border)",
                    borderRadius: "4px",
                    fontSize: "0.9rem",
                  }}
                />
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "1rem", marginBottom: "1rem" }}>
                <div>
                  <label style={{ display: "block", fontSize: "0.875rem", fontWeight: 500, marginBottom: "0.3rem" }}>
                    Category
                  </label>
                  <select
                    value={reportCategory}
                    onChange={(e) => setReportCategory(e.target.value)}
                    style={{
                      width: "100%",
                      padding: "0.5rem",
                      border: "1px solid var(--border)",
                      borderRadius: "4px",
                      fontSize: "0.9rem",
                    }}
                  >
                    {CATEGORIES.map((cat) => (
                      <option key={cat} value={cat}>
                        {cat}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label style={{ display: "block", fontSize: "0.875rem", fontWeight: 500, marginBottom: "0.3rem" }}>
                    Overall Priority
                  </label>
                  <select
                    value={reportPriority}
                    onChange={(e) => setReportPriority(e.target.value as Priority)}
                    style={{
                      width: "100%",
                      padding: "0.5rem",
                      border: "1px solid var(--border)",
                      borderRadius: "4px",
                      fontSize: "0.9rem",
                    }}
                  >
                    {PRIORITIES.map((p) => (
                      <option key={p} value={p}>
                        {p}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div style={{ marginBottom: "1.25rem" }}>
                <label style={{ display: "block", fontSize: "0.875rem", fontWeight: 500, marginBottom: "0.3rem" }}>
                  Primary Description *
                </label>
                <textarea
                  placeholder="Provide an overview of what is wrong in the room..."
                  rows={3}
                  value={reportDescription}
                  onChange={(e) => setReportDescription(e.target.value)}
                  required
                  style={{
                    width: "100%",
                    padding: "0.5rem",
                    border: "1px solid var(--border)",
                    borderRadius: "4px",
                    fontSize: "0.9rem",
                  }}
                />
              </div>

              {/* Child Issues Section */}
              <div
                style={{
                  borderTop: "1px solid var(--border)",
                  paddingTop: "1rem",
                  marginBottom: "1.25rem",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
                  <div>
                    <h3 style={{ margin: 0, fontSize: "0.95rem" }}>Individual Problem Items (Optional)</h3>
                    <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--text-3)" }}>
                      Break down complex complaints into separate trackable issues (e.g. Light broken, Tap leaking).
                    </p>
                  </div>
                  <button
                    type="button"
                    className="button"
                    onClick={handleAddDraftIssue}
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "0.3rem",
                      padding: "0.3rem 0.6rem",
                      fontSize: "0.85rem",
                    }}
                  >
                    <Plus size={14} /> Add Issue
                  </button>
                </div>

                {draftIssues.map((iss, index) => (
                  <div
                    key={iss.id}
                    style={{
                      backgroundColor: "var(--surface-2)",
                      border: "1px solid var(--border)",
                      borderRadius: "6px",
                      padding: "0.75rem",
                      marginBottom: "0.75rem",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
                      <strong style={{ fontSize: "0.85rem", color: "var(--text)" }}>Issue #{index + 1}</strong>
                      <button
                        type="button"
                        onClick={() => handleRemoveDraftIssue(iss.id)}
                        style={{
                          background: "none",
                          border: "none",
                          color: "var(--danger)",
                          cursor: "pointer",
                          padding: 0,
                          fontSize: "0.8rem",
                          display: "inline-flex",
                          alignItems: "center",
                          gap: "0.2rem",
                        }}
                      >
                        <Trash2 size={13} /> Remove
                      </button>
                    </div>

                    <div style={{ marginBottom: "0.5rem" }}>
                      <input
                        type="text"
                        placeholder="Issue title (e.g. Ceiling light not working)"
                        value={iss.title}
                        onChange={(e) => handleUpdateDraftIssue(iss.id, "title", e.target.value)}
                        style={{
                          width: "100%",
                          padding: "0.4rem",
                          border: "1px solid var(--border)",
                          borderRadius: "4px",
                          fontSize: "0.85rem",
                        }}
                      />
                    </div>

                    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem", marginBottom: "0.5rem" }}>
                      <div>
                        <select
                          value={iss.category}
                          onChange={(e) => handleUpdateDraftIssue(iss.id, "category", e.target.value)}
                          style={{
                            width: "100%",
                            padding: "0.35rem",
                            border: "1px solid var(--border)",
                            borderRadius: "4px",
                            fontSize: "0.8rem",
                          }}
                        >
                          {CATEGORIES.map((cat) => (
                            <option key={cat} value={cat}>
                              {cat}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <select
                          value={iss.priority}
                          onChange={(e) => handleUpdateDraftIssue(iss.id, "priority", e.target.value as Priority)}
                          style={{
                            width: "100%",
                            padding: "0.35rem",
                            border: "1px solid var(--border)",
                            borderRadius: "4px",
                            fontSize: "0.8rem",
                          }}
                        >
                          {PRIORITIES.map((p) => (
                            <option key={p} value={p}>
                              {p}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <div>
                      <textarea
                        placeholder="Specific issue description and details..."
                        rows={2}
                        value={iss.description}
                        onChange={(e) => handleUpdateDraftIssue(iss.id, "description", e.target.value)}
                        style={{
                          width: "100%",
                          padding: "0.4rem",
                          border: "1px solid var(--border)",
                          borderRadius: "4px",
                          fontSize: "0.85rem",
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>

              {/* Attachments Upload */}
              <div style={{ marginBottom: "1.25rem" }}>
                <label style={{ display: "block", fontSize: "0.875rem", fontWeight: 500, marginBottom: "0.3rem" }}>
                  Photo / Document Attachments (Optional)
                </label>
                <input
                  type="file"
                  multiple
                  onChange={(e) => {
                    if (e.target.files) {
                      setSelectedFiles(Array.from(e.target.files));
                    }
                  }}
                  style={{ fontSize: "0.85rem" }}
                />
                {selectedFiles.length > 0 && (
                  <p style={{ margin: "0.35rem 0 0", fontSize: "0.8rem", color: "var(--text-3)" }}>
                    {selectedFiles.length} file(s) selected for upload upon submission.
                  </p>
                )}
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.75rem", borderTop: "1px solid var(--border)", paddingTop: "1rem" }}>
                <button
                  type="button"
                  className="button"
                  onClick={() => setShowReportModal(false)}
                  disabled={submitting}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="button button-primary"
                  disabled={submitting}
                  style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}
                >
                  {submitting ? (
                    <>
                      <RefreshCw size={14} className="spin" /> Submitting...
                    </>
                  ) : (
                    <>
                      <Send size={14} /> Submit Complaint
                    </>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL: RESOLVE ISSUE */}
      {resolvingIssue && (
        <div
          style={{
            position: "fixed",
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            backgroundColor: "color-mix(in srgb, var(--primary-bg) 50%, transparent)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 1000,
            padding: "1rem",
          }}
        >
          <div
            style={{
              backgroundColor: "var(--surface)",
              borderRadius: "8px",
              padding: "1.5rem",
              maxWidth: "500px",
              width: "100%",
              boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.1)",
            }}
          >
            <h3 style={{ margin: "0 0 0.5rem", fontSize: "1.15rem", display: "flex", alignItems: "center", gap: "0.4rem" }}>
              <CheckCircle2 size={18} color="var(--success)" /> Confirm Issue Resolution
            </h3>
            <p style={{ margin: "0 0 1rem", fontSize: "0.875rem", color: "var(--text-3)" }}>
              Mark <strong>"{resolvingIssue.issue.title}"</strong> as resolved and recorded in room history.
            </p>

            {resolvingError && (
              <div className="notice-banner notice-banner-error" style={{ marginBottom: "0.75rem" }}>
                <AlertCircle size={15} />
                <span>{resolvingError}</span>
              </div>
            )}

            <div style={{ marginBottom: "1rem" }}>
              <label style={{ display: "block", fontSize: "0.85rem", fontWeight: 500, marginBottom: "0.3rem" }}>
                Resolution Notes (Optional)
              </label>
              <textarea
                placeholder="Describe how the problem was resolved (e.g. replaced bulb, repaired pipe seal)..."
                rows={3}
                value={resolutionNotes}
                onChange={(e) => setResolutionNotes(e.target.value)}
                style={{
                  width: "100%",
                  padding: "0.5rem",
                  border: "1px solid var(--border)",
                  borderRadius: "4px",
                  fontSize: "0.85rem",
                }}
              />
            </div>

            <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
              <button
                type="button"
                className="button"
                onClick={() => setResolvingIssue(null)}
                disabled={resolvingBusy}
              >
                Cancel
              </button>
              <button
                type="button"
                className="button button-primary"
                onClick={() => void handleResolveIssueConfirm()}
                disabled={resolvingBusy}
                style={{ display: "inline-flex", alignItems: "center", gap: "0.3rem" }}
              >
                {resolvingBusy ? <RefreshCw size={14} className="spin" /> : <CheckCircle2 size={14} />}
                Confirm Fixed
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ── COMPLAINT CARD COMPONENT ──────────────────────────────────────────────────

function ComplaintCard({
  complaint,
  organizationId,
  canManage,
  isHistoryView = false,
  onResolveClick,
  onReopenClick,
  reopeningIssueId,
}: {
  complaint: MaintenanceRequestDetails;
  organizationId: number;
  canManage: boolean;
  isHistoryView?: boolean;
  onResolveClick: (issue: MaintenanceIssue) => void;
  onReopenClick: (issueId: number) => void;
  reopeningIssueId: number | null;
}) {
  const [showAttachments, setShowAttachments] = useState(false);
  const [issuesOpen, setIssuesOpen] = useState(true);

  const issues = complaint.issues || [];
  const openIssues = issues.filter((iss) => iss.status !== "COMPLETED");
  const resolvedIssues = issues.filter((iss) => iss.status === "COMPLETED");

  return (
    <div
      className="auth-card"
      style={{
        padding: "1.25rem",
        borderRadius: "8px",
        backgroundColor: "var(--surface)",
        border: "1px solid var(--border)",
        boxShadow: "0 1px 2px rgba(0,0,0,0.04)",
      }}
    >
      {/* Complaint Card Header */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: "0.75rem", marginBottom: "0.5rem" }}>
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap", marginBottom: "0.3rem" }}>
            <span style={{ fontSize: "0.8rem", color: "var(--text-3)", fontWeight: 600 }}>
              COMPLAINT #{complaint.id}
            </span>
            <span
              className="members-badge"
              style={{
                backgroundColor:
                  complaint.status === "COMPLETED"
                    ? "var(--success-soft)"
                    : complaint.status === "IN_PROGRESS"
                    ? "var(--info-soft)"
                    : "var(--on-primary)",
                color:
                  complaint.status === "COMPLETED"
                    ? "var(--success)"
                    : complaint.status === "IN_PROGRESS"
                    ? "var(--info)"
                    : "var(--text)",
              }}
            >
              {complaint.status}
            </span>
            <span
              className="members-badge"
              style={{
                backgroundColor: "var(--surface)",
                border: `1px solid ${priorityColor(complaint.priority)}`,
                color: priorityColor(complaint.priority),
              }}
            >
              {complaint.priority}
            </span>
            <span className="members-badge" style={{ backgroundColor: "var(--bg)", color: "var(--text-2)" }}>
              {complaint.category}
            </span>
          </div>
          <h2 style={{ margin: 0, fontSize: "1.15rem", color: "var(--text)" }}>{complaint.title}</h2>
        </div>

        <div style={{ textAlign: "right", fontSize: "0.8rem", color: "var(--text-3)" }}>
          <div>Reported: {formatDate(complaint.created_at)}</div>
          {complaint.completed_at && <div>Resolved: {formatDate(complaint.completed_at)}</div>}
          {complaint.current_assignment && (
            <div style={{ marginTop: "0.2rem", fontWeight: 500, color: "var(--text)" }}>
              Assigned: {complaint.current_assignment.staff_name}
            </div>
          )}
        </div>
      </div>

      {/* Main Complaint Description */}
      <p style={{ margin: "0.5rem 0 1rem", fontSize: "0.9rem", color: "var(--text-2)" }}>
        {complaint.description}
      </p>

      {/* Sub-Issues Section */}
      {issues.length > 0 && (
        <div
          style={{
            backgroundColor: "var(--surface-2)",
            borderRadius: "6px",
            border: "1px solid var(--border)",
            padding: "0.75rem",
            marginBottom: "0.75rem",
          }}
        >
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              cursor: "pointer",
              userSelect: "none",
            }}
            onClick={() => setIssuesOpen(!issuesOpen)}
          >
            <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", fontSize: "0.85rem", fontWeight: 600 }}>
              {issuesOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
              <span>
                Tracked Issues ({resolvedIssues.length}/{issues.length} Fixed)
              </span>
            </div>
            <span style={{ fontSize: "0.75rem", color: "var(--text-3)" }}>
              {openIssues.length > 0 ? `${openIssues.length} open` : "All issues resolved"}
            </span>
          </div>

          {issuesOpen && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem", marginTop: "0.75rem" }}>
              {issues.map((iss) => {
                const isResolved = iss.status === "COMPLETED";
                return (
                  <div
                    key={iss.id}
                    style={{
                      backgroundColor: "var(--surface)",
                      borderRadius: "4px",
                      border: "1px solid var(--border)",
                      padding: "0.6rem 0.8rem",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "flex-start",
                      flexWrap: "wrap",
                      gap: "0.5rem",
                    }}
                  >
                    <div style={{ flex: 1, minWidth: "200px" }}>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", flexWrap: "wrap", marginBottom: "0.2rem" }}>
                        {isResolved ? (
                          <CheckCircle2 size={14} color="var(--success)" />
                        ) : (
                          <Wrench size={14} color="var(--warning)" />
                        )}
                        <strong
                          style={{
                            fontSize: "0.85rem",
                            textDecoration: isResolved ? "line-through" : "none",
                            color: isResolved ? "var(--text-3)" : "var(--text)",
                          }}
                        >
                          {iss.title}
                        </strong>
                        <span
                          style={{
                            fontSize: "0.7rem",
                            padding: "0.1rem 0.35rem",
                            borderRadius: "3px",
                            backgroundColor: isResolved ? "var(--success-soft)" : "var(--warning-soft)",
                            color: isResolved ? "var(--success)" : "var(--warning)",
                            fontWeight: 600,
                          }}
                        >
                          {iss.status}
                        </span>
                        <span
                          style={{
                            fontSize: "0.7rem",
                            padding: "0.1rem 0.35rem",
                            borderRadius: "3px",
                            backgroundColor: "var(--bg)",
                            color: priorityColor(iss.priority),
                            fontWeight: 600,
                          }}
                        >
                          {iss.priority}
                        </span>
                      </div>
                      <p style={{ margin: "0.2rem 0", fontSize: "0.8rem", color: "var(--text-2)" }}>{iss.description}</p>
                      {isResolved && (
                        <div style={{ fontSize: "0.75rem", color: "var(--success)", marginTop: "0.3rem" }}>
                          ✓ Resolved {formatDate(iss.resolved_at)}
                          {iss.resolved_by_name && ` by ${iss.resolved_by_name}`}
                          {iss.resolution_notes && (
                            <div style={{ fontStyle: "italic", marginTop: "0.1rem" }}>
                              Note: {iss.resolution_notes}
                            </div>
                          )}
                        </div>
                      )}
                    </div>

                    {/* Action buttons on individual issues */}
                    {canManage && (
                      <div style={{ display: "flex", gap: "0.4rem", alignItems: "center" }}>
                        {!isResolved ? (
                          <button
                            type="button"
                            className="button button-primary"
                            onClick={() => onResolveClick(iss)}
                            style={{
                              padding: "0.25rem 0.55rem",
                              fontSize: "0.75rem",
                              display: "inline-flex",
                              alignItems: "center",
                              gap: "0.25rem",
                              backgroundColor: "var(--success-solid)",
                              borderColor: "var(--success)",
                            }}
                          >
                            <CheckCircle2 size={12} /> Mark Fixed
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="button"
                            onClick={() => onReopenClick(iss.id)}
                            disabled={reopeningIssueId === iss.id}
                            style={{
                              padding: "0.25rem 0.55rem",
                              fontSize: "0.75rem",
                              display: "inline-flex",
                              alignItems: "center",
                              gap: "0.25rem",
                            }}
                          >
                            {reopeningIssueId === iss.id ? (
                              <RefreshCw size={12} className="spin" />
                            ) : (
                              <Undo2 size={12} />
                            )}
                            Reopen
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Attachments Collapsible */}
      <div style={{ borderTop: "1px solid var(--border)", paddingTop: "0.75rem" }}>
        <button
          type="button"
          onClick={() => setShowAttachments(!showAttachments)}
          style={{
            background: "none",
            border: "none",
            padding: 0,
            fontSize: "0.8rem",
            color: "var(--accent)",
            cursor: "pointer",
            display: "inline-flex",
            alignItems: "center",
            gap: "0.3rem",
          }}
        >
          <Paperclip size={13} />
          {showAttachments ? "Hide Attachments" : "View Attachments / Photos"}
        </button>

        {showAttachments && (
          <div style={{ marginTop: "0.75rem" }}>
            <MaintenanceAttachments
              organizationId={organizationId}
              requestId={complaint.id}
              canUpload={!isHistoryView && canManage}
            />
          </div>
        )}
      </div>
    </div>
  );
}
