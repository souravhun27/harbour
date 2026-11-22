import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const counts = {
  OPEN: 3, ASSIGNED: 1, IN_PROGRESS: 2, ON_HOLD: 0, COMPLETED: 4, CANCELLED: 0,
  total: 10, backlog: 6,
};

const analytics = {
  period: { start: null, end: null },
  summary: counts,
  by_priority: { LOW: 1, MEDIUM: 5, HIGH: 3, URGENT: 1 },
  by_category: [{ category: "Plumbing", count: 6 }],
  completion_rate: { completed: 4, total: 10, rate: 40 },
  resolution_times: { count: 4, average_hours: 12, median_hours: 10, min_hours: 2, max_hours: 30 },
  volume_over_time: [{ date: "2026-01-01", count: 10 }],
  comparison: {
    current_period: { start: null, end: null },
    current: { total: 10, backlog: 6, completed: 4, completion_rate: 40, avg_resolution_hours: 12 },
    previous_period: null,
    previous: null,
    changes: null,
  },
  staff_workload: [],
  spaces: { total: 2, active: 2, inactive: 0, bookable: 1, by_type: {}, top_maintenance_rooms: [] },
  insights: [],
};

function install(role: "MANAGER" | "RESIDENT", failAnalytics = false) {
  window.sessionStorage.setItem("harbour.access-token", "token");
  const membership = {
    organization_id: 12,
    organization_name: "North House",
    organization_slug: "north-house",
    organization_type: "RESIDENTIAL",
    organization_is_active: true,
    membership_id: 19,
    role,
    status: "ACTIVE",
  };
  const urls: URL[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = new URL(String(input));
    urls.push(url);
    if (url.pathname.endsWith("/auth/me")) {
      return json({
        id: 7, full_name: "Alex", email: "a@example.test", is_active: true,
        is_platform_admin: false,
        memberships: [{ organization_id: 12, organization_name: "North House", role, status: "ACTIVE" }],
      });
    }
    if (url.pathname.endsWith("/organizations/me")) return json([membership]);
    if (url.pathname.endsWith("/organizations/12/analytics")) {
      return failAnalytics ? json({ detail: "Unknown date preset." }, 422) : json(analytics);
    }
    if (url.pathname.endsWith("/analytics/resident")) {
      return json({
        period: { start: null, end: null },
        summary: counts,
        volume_over_time: [],
        resolution_times: analytics.resolution_times,
      });
    }
    return json({ detail: "Not found" }, 404);
  });
  return urls;
}

function open(path: string) {
  window.history.replaceState({}, "", path);
  return render(<App />);
}

describe("analytics center", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it("shows real manager metrics and refetches when the date range changes", async () => {
    const urls = install("MANAGER");
    open("/app/analytics");
    expect(await screen.findByText("Total Requests")).toBeInTheDocument();
    expect(urls.every((u) => !u.pathname.includes("/api/v1/api/v1"))).toBe(true);
    expect(screen.getByText("40.0%")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Last 7 days" }));
    await vi.waitFor(() => {
      const last = urls.filter((u) => u.pathname.endsWith("/organizations/12/analytics")).at(-1);
      expect(last?.searchParams.get("preset")).toBe("7d");
    });
  });

  it("shows an actionable error when analytics cannot load", async () => {
    install("MANAGER", true);
    open("/app/analytics");
    expect(await screen.findByRole("alert")).toHaveTextContent("try again");
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("gives residents only their own history, never the manager endpoint", async () => {
    const urls = install("RESIDENT");
    open("/app/analytics");
    await vi.waitFor(() =>
      expect(urls.some((u) => u.pathname.endsWith("/analytics/resident"))).toBe(true),
    );
    expect(urls.some((u) => u.pathname.endsWith("/organizations/12/analytics"))).toBe(false);
  });
});
