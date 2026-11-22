import { useCallback, useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import {
  getOrganizationAnalytics,
  getPlatformAnalytics,
  getStaffAnalytics,
  getResidentAnalytics,
  exportMaintenanceCsvFetch,
  exportResidentCsvFetch,
} from "../lib/api";
import type {
  AnalyticsFilters,
  AnalyticsInsight,
  OrganizationAnalytics,
  PlatformAnalytics,
  StaffAnalytics,
  ResidentAnalytics,
} from "../lib/api";
import type { Navigate } from "../App";

/* ───────── shared helpers ───────── */
const PRESETS = [
  { value: "today", label: "Today" },
  { value: "7d", label: "Last 7 days" },
  { value: "30d", label: "Last 30 days" },
  { value: "90d", label: "Last 90 days" },
  { value: "this_month", label: "This month" },
  { value: "prev_month", label: "Previous month" },
] as const;

function fmtNum(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return n.toLocaleString();
}
function fmtPct(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(1)}%`;
}
function fmtHours(h: number | null | undefined): string {
  if (h === null || h === undefined) return "—";
  if (h < 1) return `${Math.round(h * 60)}m`;
  if (h < 24) return `${h.toFixed(1)}h`;
  return `${(h / 24).toFixed(1)}d`;
}
function changeIndicator(pct: number | null | undefined): string {
  if (pct === null || pct === undefined) return "";
  if (pct > 0) return `▲ ${pct.toFixed(1)}%`;
  if (pct < 0) return `▼ ${Math.abs(pct).toFixed(1)}%`;
  return "— 0%";
}
function changeClass(pct: number | null | undefined, inverted = false): string {
  if (pct === null || pct === undefined) return "";
  const positive = inverted ? pct < 0 : pct > 0;
  const negative = inverted ? pct > 0 : pct < 0;
  if (positive) return "analytics-change-positive";
  if (negative) return "analytics-change-negative";
  return "";
}
function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

/* ───────── KPI card ───────── */
function KpiCard({ label, value, sub, change, changeInverted }: {
  label: string; value: string; sub?: string;
  change?: number | null; changeInverted?: boolean;
}) {
  return (
    <div className="analytics-kpi">
      <span className="analytics-kpi-label">{label}</span>
      <strong className="analytics-kpi-value">{value}</strong>
      {sub && <small className="analytics-kpi-sub">{sub}</small>}
      {change !== undefined && change !== null && (
        <span className={`analytics-kpi-change ${changeClass(change, changeInverted)}`}>
          {changeIndicator(change)}
        </span>
      )}
    </div>
  );
}

/* ───────── Simple bar chart (CSS only) ───────── */
function BarChart({ data, labelKey, valueKey }: {
  data: { [k: string]: string | number }[]; labelKey: string; valueKey: string;
}) {
  const max = Math.max(1, ...data.map(d => Number(d[valueKey]) || 0));
  if (data.length === 0) {
    return <p className="analytics-empty-chart">No data for this period.</p>;
  }
  return (
    <div className="analytics-bar-chart" role="img" aria-label="Bar chart">
      {data.map((d, i) => (
        <div className="analytics-bar-row" key={i}>
          <span className="analytics-bar-label">{String(d[labelKey])}</span>
          <div className="analytics-bar-track">
            <div
              className="analytics-bar-fill"
              style={{ width: `${Math.max(2, (Number(d[valueKey]) / max) * 100)}%` }}
            />
          </div>
          <span className="analytics-bar-value">{fmtNum(Number(d[valueKey]))}</span>
        </div>
      ))}
    </div>
  );
}

/* ───────── Mini sparkline (CSS bars) ───────── */
function Sparkline({ data }: { data: { date: string; count: number }[] }) {
  if (data.length === 0) return <p className="analytics-empty-chart">No volume data.</p>;
  const max = Math.max(1, ...data.map(d => d.count));
  return (
    <div className="analytics-sparkline" role="img" aria-label="Volume over time">
      {data.map((d, i) => (
        <div
          key={i}
          className="analytics-spark-bar"
          style={{ height: `${Math.max(2, (d.count / max) * 100)}%` }}
          title={`${d.date}: ${d.count}`}
        />
      ))}
    </div>
  );
}

/* ───────── Insight card ───────── */
function InsightCard({ insight, navigate, organizationId }: {
  insight: AnalyticsInsight; navigate?: Navigate; organizationId?: number;
}) {
  return (
    <div className={`analytics-insight analytics-insight-${insight.severity}`}>
      <div className="analytics-insight-icon" aria-hidden="true">
        {insight.severity === "warning" ? "⚠" : "ℹ"}
      </div>
      <div className="analytics-insight-body">
        <strong>{insight.title}</strong>
        <p>{insight.explanation}</p>
        <small className="analytics-insight-rule">Rule: {insight.rule}</small>
        {insight.link_filter && navigate && organizationId && (
          <button
            type="button"
            className="analytics-insight-link"
            onClick={() => navigate(`/app/manager?${insight.link_filter}`)}
          >
            View affected requests →
          </button>
        )}
      </div>
    </div>
  );
}

/* ───────── Filter bar ───────── */
function FilterBar({ filters, onChange, onReset, showCategory, showPriority, showStatus }: {
  filters: AnalyticsFilters;
  onChange: (f: AnalyticsFilters) => void;
  onReset: () => void;
  showCategory?: boolean;
  showPriority?: boolean;
  showStatus?: boolean;
}) {
  const [customStart, setCustomStart] = useState(filters.start || "");
  const [customEnd, setCustomEnd] = useState(filters.end || "");
  const hasFilters = filters.preset || filters.start || filters.end ||
    filters.category || filters.priority || filters.status;

  return (
    <div className="analytics-filters">
      <div className="analytics-filter-group">
        <label className="analytics-filter-label">Period</label>
        <div className="analytics-preset-chips">
          {PRESETS.map(p => (
            <button
              key={p.value}
              type="button"
              className={`analytics-chip ${filters.preset === p.value ? "analytics-chip-active" : ""}`}
              onClick={() => onChange({ ...filters, preset: p.value, start: undefined, end: undefined })}
            >
              {p.label}
            </button>
          ))}
        </div>
        <div className="analytics-custom-range">
          <input
            type="date"
            aria-label="Start date"
            value={customStart}
            onChange={e => setCustomStart(e.target.value)}
          />
          <span>to</span>
          <input
            type="date"
            aria-label="End date"
            value={customEnd}
            onChange={e => setCustomEnd(e.target.value)}
          />
          <button
            type="button"
            className="button button-sm"
            disabled={!customStart || !customEnd}
            onClick={() => onChange({
              ...filters,
              preset: undefined,
              start: customStart ? `${customStart}T00:00:00Z` : undefined,
              end: customEnd ? `${customEnd}T23:59:59Z` : undefined,
            })}
          >
            Apply
          </button>
        </div>
      </div>
      <div className="analytics-filter-row">
        {showCategory && (
          <label className="analytics-inline-filter">
            <span>Category</span>
            <input
              type="text"
              placeholder="e.g. Plumbing"
              value={filters.category || ""}
              onChange={e => onChange({ ...filters, category: e.target.value || undefined })}
            />
          </label>
        )}
        {showPriority && (
          <label className="analytics-inline-filter">
            <span>Priority</span>
            <select
              value={filters.priority || ""}
              onChange={e => onChange({ ...filters, priority: e.target.value || undefined })}
            >
              <option value="">All</option>
              <option value="LOW">Low</option>
              <option value="MEDIUM">Medium</option>
              <option value="HIGH">High</option>
              <option value="URGENT">Urgent</option>
            </select>
          </label>
        )}
        {showStatus && (
          <label className="analytics-inline-filter">
            <span>Status</span>
            <select
              value={filters.status || ""}
              onChange={e => onChange({ ...filters, status: e.target.value || undefined })}
            >
              <option value="">All</option>
              <option value="OPEN">Open</option>
              <option value="ASSIGNED">Assigned</option>
              <option value="IN_PROGRESS">In Progress</option>
              <option value="ON_HOLD">On Hold</option>
              <option value="COMPLETED">Completed</option>
              <option value="CANCELLED">Cancelled</option>
            </select>
          </label>
        )}
        {hasFilters && (
          <button type="button" className="analytics-reset" onClick={onReset}>
            ✕ Reset filters
          </button>
        )}
      </div>
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════
   MANAGER ANALYTICS
   ═══════════════════════════════════════════════════════════ */
function ManagerAnalytics({ organizationId, navigate }: {
  organizationId: number; navigate: Navigate;
}) {
  const { getAccessToken } = useAuth();
  const [data, setData] = useState<OrganizationAnalytics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filters, setFilters] = useState<AnalyticsFilters>({ preset: "30d" });
  const [tab, setTab] = useState<"overview" | "maintenance" | "staff" | "spaces" | "insights" | "reports">("overview");
  const [exporting, setExporting] = useState(false);

  const load = useCallback(() => {
    const token = getAccessToken();
    if (!token) return;
    setLoading(true);
    setError("");
    const controller = new AbortController();
    getOrganizationAnalytics(organizationId, token, filters, controller.signal)
      .then(d => { setData(d); setLoading(false); })
      .catch(e => {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setError(e instanceof Error ? e.message : "Failed to load analytics");
        setLoading(false);
      });
    return () => controller.abort();
  }, [organizationId, filters, getAccessToken]);

  useEffect(() => { const cleanup = load(); return cleanup; }, [load]);

  function handleExport() {
    const token = getAccessToken();
    if (!token) return;
    setExporting(true);
    exportMaintenanceCsvFetch(organizationId, token, filters)
      .then(blob => downloadBlob(blob, `maintenance_report_${organizationId}.csv`))
      .catch(() => setError("Export failed. Please try again."))
      .finally(() => setExporting(false));
  }

  if (loading && !data) {
    return (
      <div className="analytics-center">
        <div className="analytics-loading" role="status">
          <div className="analytics-spinner" />
          <p>Loading analytics…</p>
        </div>
      </div>
    );
  }
  if (error && !data) {
    return (
      <div className="analytics-center">
        <div className="analytics-error" role="alert">
          <p>{error}</p>
          <button className="button button-primary" onClick={load}>Retry</button>
        </div>
      </div>
    );
  }
  if (!data) return null;

  const s = data.summary;
  const comp = data.comparison;
  const changes = comp.changes;

  return (
    <div className="analytics-center">
      <header className="analytics-header">
        <div>
          <h1 id="analytics-title">Operations Analytics</h1>
          <p className="analytics-subtitle">Organization performance based on real maintenance records. Dates filter by request creation date.</p>
        </div>
      </header>

      <FilterBar
        filters={filters}
        onChange={setFilters}
        onReset={() => setFilters({ preset: "30d" })}
        showCategory showPriority showStatus
      />

      <nav className="analytics-tabs" aria-label="Analytics sections">
        {(["overview", "maintenance", "staff", "spaces", "insights", "reports"] as const).map(t => (
          <button
            key={t}
            type="button"
            className={tab === t ? "analytics-tab-active" : ""}
            onClick={() => setTab(t)}
            aria-current={tab === t ? "page" : undefined}
          >
            {t === "overview" ? "Overview" :
             t === "maintenance" ? "Maintenance" :
             t === "staff" ? "Staff & Workload" :
             t === "spaces" ? "Spaces" :
             t === "insights" ? `Insights${data.insights.length ? ` (${data.insights.length})` : ""}` :
             "Reports & Export"}
          </button>
        ))}
      </nav>

      {loading && <div className="analytics-loading-bar" aria-label="Refreshing" />}

      {/* ── Overview Tab ── */}
      {tab === "overview" && (
        <section className="analytics-section" aria-labelledby="analytics-title">
          <div className="analytics-kpi-grid">
            <KpiCard label="Total Requests" value={fmtNum(s.total)}
              change={changes?.total?.percentage} />
            <KpiCard label="Open Backlog" value={fmtNum(s.backlog)}
              change={changes?.backlog?.percentage} changeInverted />
            <KpiCard label="Completed" value={fmtNum(s.COMPLETED)}
              change={changes?.completed?.percentage} />
            <KpiCard label="Completion Rate" value={fmtPct(data.completion_rate.rate)}
              sub={`${data.completion_rate.completed} of ${data.completion_rate.total}`} />
            <KpiCard label="Avg Resolution" value={fmtHours(data.resolution_times.average_hours)}
              sub={data.resolution_times.count > 0 ? `${data.resolution_times.count} completed` : undefined} />
            <KpiCard label="Median Resolution" value={fmtHours(data.resolution_times.median_hours)} />
          </div>

          <div className="analytics-two-col">
            <div className="analytics-card">
              <h3>Request Volume</h3>
              <Sparkline data={data.volume_over_time} />
            </div>
            <div className="analytics-card">
              <h3>Status Distribution</h3>
              <BarChart
                data={[
                  { status: "Open", count: s.OPEN },
                  { status: "Assigned", count: s.ASSIGNED },
                  { status: "In Progress", count: s.IN_PROGRESS },
                  { status: "On Hold", count: s.ON_HOLD },
                  { status: "Completed", count: s.COMPLETED },
                  { status: "Cancelled", count: s.CANCELLED },
                ]}
                labelKey="status" valueKey="count"
              />
            </div>
          </div>

          {data.insights.length > 0 && (
            <div className="analytics-card">
              <h3>Operational Insights</h3>
              {data.insights.slice(0, 3).map(i => (
                <InsightCard key={i.id} insight={i} navigate={navigate} organizationId={organizationId} />
              ))}
              {data.insights.length > 3 && (
                <button type="button" className="analytics-see-all" onClick={() => setTab("insights")}>
                  View all {data.insights.length} insights →
                </button>
              )}
            </div>
          )}
        </section>
      )}

      {/* ── Maintenance Tab ── */}
      {tab === "maintenance" && (
        <section className="analytics-section">
          <div className="analytics-kpi-grid">
            <KpiCard label="Total" value={fmtNum(s.total)} />
            <KpiCard label="Backlog" value={fmtNum(s.backlog)} />
            <KpiCard label="Completion Rate" value={fmtPct(data.completion_rate.rate)} />
            <KpiCard label="Avg Resolution" value={fmtHours(data.resolution_times.average_hours)} />
            <KpiCard label="Median Resolution" value={fmtHours(data.resolution_times.median_hours)} />
            <KpiCard label="Min / Max"
              value={`${fmtHours(data.resolution_times.min_hours)} / ${fmtHours(data.resolution_times.max_hours)}`} />
          </div>
          <div className="analytics-two-col">
            <div className="analytics-card">
              <h3>By Priority</h3>
              <BarChart
                data={Object.entries(data.by_priority).map(([k, v]) => ({ priority: k, count: v }))}
                labelKey="priority" valueKey="count"
              />
            </div>
            <div className="analytics-card">
              <h3>By Category</h3>
              <BarChart data={data.by_category} labelKey="category" valueKey="count" />
            </div>
          </div>
          <div className="analytics-card">
            <h3>Volume Over Time</h3>
            <Sparkline data={data.volume_over_time} />
          </div>

          {comp.previous && (
            <div className="analytics-card">
              <h3>Period Comparison</h3>
              <p className="analytics-comparison-note">
                Comparing current period with previous equivalent period.
              </p>
              <div className="analytics-comparison-table">
                <table>
                  <thead>
                    <tr><th>Metric</th><th>Current</th><th>Previous</th><th>Change</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>Total Requests</td>
                      <td>{fmtNum(comp.current.total)}</td>
                      <td>{fmtNum(comp.previous.total)}</td>
                      <td className={changeClass(changes?.total?.percentage)}>
                        {changeIndicator(changes?.total?.percentage)}
                      </td>
                    </tr>
                    <tr>
                      <td>Backlog</td>
                      <td>{fmtNum(comp.current.backlog)}</td>
                      <td>{fmtNum(comp.previous.backlog)}</td>
                      <td className={changeClass(changes?.backlog?.percentage, true)}>
                        {changeIndicator(changes?.backlog?.percentage)}
                      </td>
                    </tr>
                    <tr>
                      <td>Completed</td>
                      <td>{fmtNum(comp.current.completed)}</td>
                      <td>{fmtNum(comp.previous.completed)}</td>
                      <td className={changeClass(changes?.completed?.percentage)}>
                        {changeIndicator(changes?.completed?.percentage)}
                      </td>
                    </tr>
                    <tr>
                      <td>Completion Rate</td>
                      <td>{fmtPct(comp.current.completion_rate)}</td>
                      <td>{fmtPct(comp.previous.completion_rate)}</td>
                      <td>—</td>
                    </tr>
                    <tr>
                      <td>Avg Resolution</td>
                      <td>{fmtHours(comp.current.avg_resolution_hours)}</td>
                      <td>{fmtHours(comp.previous.avg_resolution_hours)}</td>
                      <td>—</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>
      )}

      {/* ── Staff Tab ── */}
      {tab === "staff" && (
        <section className="analytics-section">
          <div className="analytics-card">
            <h3>Staff Workload</h3>
            <p className="analytics-note">
              Assignment counts are operational indicators, not performance judgments.
              Different tasks may require different effort.
            </p>
            {data.staff_workload.length === 0 ? (
              <p className="analytics-empty">No staff assignments in this period.</p>
            ) : (
              <div className="analytics-table-wrapper">
                <table className="analytics-table">
                  <thead>
                    <tr>
                      <th>Staff Member</th>
                      <th>Total</th>
                      <th>Active</th>
                      <th>Completed</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.staff_workload.map(w => (
                      <tr key={w.membership_id}>
                        <td>{w.staff_name}</td>
                        <td>{w.total_assignments}</td>
                        <td><strong>{w.active_assignments}</strong></td>
                        <td>{w.completed_assignments}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>
      )}

      {/* ── Spaces Tab ── */}
      {tab === "spaces" && (
        <section className="analytics-section">
          <div className="analytics-kpi-grid">
            <KpiCard label="Total Spaces" value={fmtNum(data.spaces.total)} />
            <KpiCard label="Active" value={fmtNum(data.spaces.active)} />
            <KpiCard label="Inactive" value={fmtNum(data.spaces.inactive)} />
            <KpiCard label="Bookable" value={fmtNum(data.spaces.bookable)} />
          </div>
          <div className="analytics-two-col">
            <div className="analytics-card">
              <h3>Spaces by Type</h3>
              <BarChart
                data={Object.entries(data.spaces.by_type).map(([k, v]) => ({ type: k, count: v }))}
                labelKey="type" valueKey="count"
              />
            </div>
            <div className="analytics-card">
              <h3>Top Rooms by Maintenance Requests</h3>
              {data.spaces.top_maintenance_rooms.length === 0 ? (
                <p className="analytics-empty">No room-linked maintenance data.</p>
              ) : (
                <BarChart
                  data={data.spaces.top_maintenance_rooms.map(r => ({
                    room: r.room_name, count: r.request_count
                  }))}
                  labelKey="room" valueKey="count"
                />
              )}
            </div>
          </div>
        </section>
      )}

      {/* ── Insights Tab ── */}
      {tab === "insights" && (
        <section className="analytics-section">
          <div className="analytics-card">
            <h3>Operational Insights</h3>
            <p className="analytics-note">
              Rule-based, deterministic insights from actual data. No AI.
              Each insight explains the condition that triggered it.
            </p>
            {data.insights.length === 0 ? (
              <p className="analytics-empty">No actionable insights for this period. This means either data is insufficient for comparison or all operational indicators are within normal ranges.</p>
            ) : (
              data.insights.map(i => (
                <InsightCard key={i.id} insight={i} navigate={navigate} organizationId={organizationId} />
              ))
            )}
          </div>
        </section>
      )}

      {/* ── Reports Tab ── */}
      {tab === "reports" && (
        <section className="analytics-section">
          <div className="analytics-card">
            <h3>Reports & Export</h3>
            <p className="analytics-note">
              CSV exports include only records authorized for your role and matching the current filters.
              Exported data uses the same date range and filters displayed on screen.
            </p>
            <div className="analytics-report-list">
              <div className="analytics-report-item">
                <div>
                  <strong>Maintenance Summary</strong>
                  <p>All maintenance requests with status, priority, category, creator, room, and timestamps.</p>
                </div>
                <button
                  type="button"
                  className="button button-primary"
                  disabled={exporting}
                  onClick={handleExport}
                >
                  {exporting ? "Exporting…" : "Export CSV"}
                </button>
              </div>
            </div>
          </div>

          {/* Summary table preview */}
          <div className="analytics-card">
            <h3>Summary Preview</h3>
            <div className="analytics-table-wrapper">
              <table className="analytics-table">
                <thead>
                  <tr><th>Metric</th><th>Value</th><th>Definition</th></tr>
                </thead>
                <tbody>
                  <tr><td>Total Requests</td><td>{fmtNum(s.total)}</td><td>All requests created in period</td></tr>
                  <tr><td>Backlog</td><td>{fmtNum(s.backlog)}</td><td>Open + Assigned + In Progress + On Hold</td></tr>
                  <tr><td>Completed</td><td>{fmtNum(s.COMPLETED)}</td><td>Requests with COMPLETED status</td></tr>
                  <tr><td>Completion Rate</td><td>{fmtPct(data.completion_rate.rate)}</td><td>Completed / Total × 100</td></tr>
                  <tr><td>Avg Resolution</td><td>{fmtHours(data.resolution_times.average_hours)}</td><td>Mean of (completed_at − created_at)</td></tr>
                  <tr><td>Median Resolution</td><td>{fmtHours(data.resolution_times.median_hours)}</td><td>Middle value of sorted resolution times</td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}

      {error && <p className="analytics-inline-error" role="alert">{error}</p>}
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════
   PLATFORM ADMIN ANALYTICS
   ═══════════════════════════════════════════════════════════ */
function PlatformAdminAnalytics() {
  const { getAccessToken } = useAuth();
  const [data, setData] = useState<PlatformAnalytics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filters, setFilters] = useState<AnalyticsFilters>({ preset: "30d" });

  const load = useCallback(() => {
    const token = getAccessToken();
    if (!token) return;
    setLoading(true);
    setError("");
    const controller = new AbortController();
    getPlatformAnalytics(token, filters, controller.signal)
      .then(d => { setData(d); setLoading(false); })
      .catch(e => {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setError(e instanceof Error ? e.message : "Failed to load analytics");
        setLoading(false);
      });
    return () => controller.abort();
  }, [filters, getAccessToken]);

  useEffect(() => { const cleanup = load(); return cleanup; }, [load]);

  if (loading && !data) {
    return (
      <div className="analytics-center">
        <div className="analytics-loading" role="status">
          <div className="analytics-spinner" /><p>Loading platform analytics…</p>
        </div>
      </div>
    );
  }
  if (error && !data) {
    return (
      <div className="analytics-center">
        <div className="analytics-error" role="alert">
          <p>{error}</p>
          <button className="button button-primary" onClick={load}>Retry</button>
        </div>
      </div>
    );
  }
  if (!data) return null;

  return (
    <div className="analytics-center">
      <header className="analytics-header">
        <h1>Platform Analytics</h1>
        <p className="analytics-subtitle">Platform-wide operational intelligence across all organizations.</p>
      </header>

      <FilterBar filters={filters} onChange={setFilters}
        onReset={() => setFilters({ preset: "30d" })} />

      <div className="analytics-kpi-grid">
        <KpiCard label="Organizations" value={fmtNum(data.organizations.total)}
          sub={`${data.organizations.active} active · ${data.organizations.suspended} suspended`} />
        <KpiCard label="Users" value={fmtNum(data.users.total)}
          sub={`${data.users.active} active`} />
        <KpiCard label="Total Requests" value={fmtNum(data.maintenance.total_requests)} />
        <KpiCard label="Backlog" value={fmtNum(data.maintenance.backlog)} />
        <KpiCard label="Completed" value={fmtNum(data.maintenance.completed_requests)} />
        <KpiCard label="Completion Rate" value={fmtPct(data.maintenance.completion_rate)} />
      </div>

      <div className="analytics-two-col">
        <div className="analytics-card">
          <h3>Memberships by Role</h3>
          <BarChart
            data={Object.entries(data.memberships_by_role).map(([k, v]) => ({ role: k, count: v }))}
            labelKey="role" valueKey="count"
          />
        </div>
        <div className="analytics-card">
          <h3>Onboarding Trend</h3>
          {data.onboarding_trend.length === 0 ? (
            <p className="analytics-empty">No onboarding data.</p>
          ) : (
            <BarChart data={data.onboarding_trend} labelKey="month" valueKey="count" />
          )}
        </div>
      </div>

      <div className="analytics-card">
        <h3>Organization Comparison</h3>
        <p className="analytics-note">
          Metrics use consistent definitions. Completion rate = completed / total requests in period.
        </p>
        {data.organization_summaries.length === 0 ? (
          <p className="analytics-empty">No organizations found.</p>
        ) : (
          <div className="analytics-table-wrapper">
            <table className="analytics-table">
              <thead>
                <tr>
                  <th>Organization</th>
                  <th>Type</th>
                  <th>Status</th>
                  <th>Members</th>
                  <th>Rooms</th>
                  <th>Requests</th>
                  <th>Completed</th>
                  <th>Rate</th>
                </tr>
              </thead>
              <tbody>
                {data.organization_summaries.map(o => (
                  <tr key={o.organization_id}>
                    <td><strong>{o.name}</strong></td>
                    <td>{o.organization_type}</td>
                    <td>{o.is_active ? "Active" : "Suspended"}</td>
                    <td>{o.member_count}</td>
                    <td>{o.room_count}</td>
                    <td>{o.request_count}</td>
                    <td>{o.completed_count}</td>
                    <td>{fmtPct(o.completion_rate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════
   STAFF ANALYTICS
   ═══════════════════════════════════════════════════════════ */
function StaffAnalyticsView({ organizationId }: { organizationId: number }) {
  const { getAccessToken } = useAuth();
  const [data, setData] = useState<StaffAnalytics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filters, setFilters] = useState<AnalyticsFilters>({ preset: "30d" });

  const load = useCallback(() => {
    const token = getAccessToken();
    if (!token) return;
    setLoading(true);
    setError("");
    const controller = new AbortController();
    getStaffAnalytics(organizationId, token, filters, controller.signal)
      .then(d => { setData(d); setLoading(false); })
      .catch(e => {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setError(e instanceof Error ? e.message : "Failed to load analytics");
        setLoading(false);
      });
    return () => controller.abort();
  }, [organizationId, filters, getAccessToken]);

  useEffect(() => { const cleanup = load(); return cleanup; }, [load]);

  if (loading && !data) {
    return (
      <div className="analytics-center">
        <div className="analytics-loading" role="status">
          <div className="analytics-spinner" /><p>Loading your work summary…</p>
        </div>
      </div>
    );
  }
  if (error && !data) {
    return (
      <div className="analytics-center">
        <div className="analytics-error" role="alert">
          <p>{error}</p><button className="button button-primary" onClick={load}>Retry</button>
        </div>
      </div>
    );
  }
  if (!data) return null;

  const p = data.personal;
  return (
    <div className="analytics-center">
      <header className="analytics-header">
        <h1>My Work Summary</h1>
        <p className="analytics-subtitle">Your assignment and completion summary.</p>
      </header>
      <FilterBar filters={filters} onChange={setFilters}
        onReset={() => setFilters({ preset: "30d" })} />
      <div className="analytics-kpi-grid">
        <KpiCard label="Total Assignments" value={fmtNum(p.total_assignments)} />
        <KpiCard label="Active" value={fmtNum(p.active_assignments)} />
        <KpiCard label="Completed" value={fmtNum(p.completed_assignments)} />
        <KpiCard label="Avg Resolution" value={fmtHours(p.average_resolution_hours)}
          sub="For your completed requests" />
      </div>
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════
   RESIDENT ANALYTICS
   ═══════════════════════════════════════════════════════════ */
function ResidentAnalyticsView({ organizationId }: { organizationId: number }) {
  const { getAccessToken } = useAuth();
  const [data, setData] = useState<ResidentAnalytics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filters, setFilters] = useState<AnalyticsFilters>({ preset: "30d" });
  const [exporting, setExporting] = useState(false);

  const load = useCallback(() => {
    const token = getAccessToken();
    if (!token) return;
    setLoading(true);
    setError("");
    const controller = new AbortController();
    getResidentAnalytics(organizationId, token, filters, controller.signal)
      .then(d => { setData(d); setLoading(false); })
      .catch(e => {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setError(e instanceof Error ? e.message : "Failed to load history");
        setLoading(false);
      });
    return () => controller.abort();
  }, [organizationId, filters, getAccessToken]);

  useEffect(() => { const cleanup = load(); return cleanup; }, [load]);

  function handleExport() {
    const token = getAccessToken();
    if (!token) return;
    setExporting(true);
    exportResidentCsvFetch(organizationId, token, filters)
      .then(blob => downloadBlob(blob, `my_requests_${organizationId}.csv`))
      .catch(() => setError("Export failed."))
      .finally(() => setExporting(false));
  }

  if (loading && !data) {
    return (
      <div className="analytics-center">
        <div className="analytics-loading" role="status">
          <div className="analytics-spinner" /><p>Loading your request history…</p>
        </div>
      </div>
    );
  }
  if (error && !data) {
    return (
      <div className="analytics-center">
        <div className="analytics-error" role="alert">
          <p>{error}</p><button className="button button-primary" onClick={load}>Retry</button>
        </div>
      </div>
    );
  }
  if (!data) return null;

  const s = data.summary;
  return (
    <div className="analytics-center">
      <header className="analytics-header">
        <div>
          <h1>My Request History</h1>
          <p className="analytics-subtitle">Your personal maintenance request summary. Only your own requests are included.</p>
        </div>
        <button type="button" className="button button-primary" disabled={exporting} onClick={handleExport}>
          {exporting ? "Exporting…" : "Export my requests"}
        </button>
      </header>
      <FilterBar filters={filters} onChange={setFilters}
        onReset={() => setFilters({ preset: "30d" })} />
      <div className="analytics-kpi-grid">
        <KpiCard label="Total Submitted" value={fmtNum(s.total)} />
        <KpiCard label="Open" value={fmtNum(s.OPEN)} />
        <KpiCard label="In Progress" value={fmtNum(s.IN_PROGRESS + s.ASSIGNED)} />
        <KpiCard label="Completed" value={fmtNum(s.COMPLETED)} />
      </div>
      <div className="analytics-two-col">
        <div className="analytics-card">
          <h3>Status Distribution</h3>
          <BarChart
            data={[
              { status: "Open", count: s.OPEN },
              { status: "Assigned", count: s.ASSIGNED },
              { status: "In Progress", count: s.IN_PROGRESS },
              { status: "On Hold", count: s.ON_HOLD },
              { status: "Completed", count: s.COMPLETED },
              { status: "Cancelled", count: s.CANCELLED },
            ]}
            labelKey="status" valueKey="count"
          />
        </div>
        <div className="analytics-card">
          <h3>Submission History</h3>
          <Sparkline data={data.volume_over_time} />
        </div>
      </div>
      {data.resolution_times.count > 0 && (
        <div className="analytics-card">
          <h3>Resolution Times</h3>
          <p className="analytics-note">
            Time from submission to completion for your resolved requests.
          </p>
          <div className="analytics-kpi-grid">
            <KpiCard label="Average" value={fmtHours(data.resolution_times.average_hours)} />
            <KpiCard label="Median" value={fmtHours(data.resolution_times.median_hours)} />
            <KpiCard label="Fastest" value={fmtHours(data.resolution_times.min_hours)} />
            <KpiCard label="Slowest" value={fmtHours(data.resolution_times.max_hours)} />
          </div>
        </div>
      )}
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════
   ANALYTICS CENTER (entry point)
   ═══════════════════════════════════════════════════════════ */
export function AnalyticsCenter({
  organizationId,
  role,
  isPlatformAdmin,
  navigate,
  platformView,
}: {
  organizationId: number;
  role: "RESIDENT" | "STAFF" | "MANAGER";
  isPlatformAdmin: boolean;
  navigate: Navigate;
  platformView?: boolean;
}) {
  if (platformView && isPlatformAdmin) {
    return <PlatformAdminAnalytics />;
  }
  if (role === "MANAGER") {
    return <ManagerAnalytics organizationId={organizationId} navigate={navigate} />;
  }
  if (role === "STAFF") {
    return <StaffAnalyticsView organizationId={organizationId} />;
  }
  if (role === "RESIDENT") {
    return <ResidentAnalyticsView organizationId={organizationId} />;
  }
  return null;
}
