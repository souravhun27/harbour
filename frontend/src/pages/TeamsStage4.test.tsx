import type { ReactElement } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { MaintenanceWorkflows } from "./MaintenanceWorkflows";
import { TeamsPanel } from "./TeamsPanel";
import type { OrganizationAccessMembership } from "../types/api";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const ts = "2026-11-20T10:00:00Z";

const plumbing = {
  id: 3,
  name: "Plumbing",
  is_active: true,
  auto_assign: false,
  waiting_requests: 2,
  members: [{ membership_id: 41, full_name: "Ramesh Yadav", status: "ACTIVE" }],
  rules: [{ id: 9, category: "PLUMBING", building_id: null, building_name: null, priority: 100 }],
};

function request(overrides: Record<string, unknown> = {}) {
  return {
    id: 55, organization_id: 12, created_by: 8, source: "MEMBER", reporter_name: null, reporter_contact: null,
    room_id: null, asset_id: null, title: "Kitchen tap leaking", description: "Drips all night", category: "PLUMBING",
    priority: "MEDIUM", status: "OPEN", completed_at: null, created_at: ts, updated_at: ts,
    team_id: 3, team_name: "Plumbing", current_assignment: null, issue_count: 0, resolved_issue_count: 0,
    ...overrides,
  };
}

function details(overrides: Record<string, unknown> = {}) {
  return { ...request(overrides), assignment_history: [], work_notes: [], status_history: [], issues: [] };
}

function membership(role: "STAFF" | "MANAGER"): OrganizationAccessMembership {
  return {
    organization_id: 12, organization_name: "North House", organization_slug: "north-house", organization_type: "RESIDENTIAL",
    organization_is_active: true, membership_id: role === "STAFF" ? 41 : 22, role, status: "ACTIVE",
  };
}

function install() {
  window.sessionStorage.setItem("harbour.access-token", "t");
  let current = details();
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input), "http://localhost");
    const path = url.pathname;
    const method = init?.method ?? "GET";
    if (path.endsWith("/auth/me")) return json({ id: 7, full_name: "Me", email: "me@x.test", is_active: true, is_platform_admin: false, memberships: [] });
    if (path.endsWith("/organizations/12/teams") && method === "GET") {
      return json({ teams: [plumbing, { ...plumbing, id: 4, name: "Electrical", members: [], rules: [] }], manager_queue_waiting: 1, template_teams_missing: ["Security", "Cleaning"] });
    }
    if (path.endsWith("/organizations/12/teams/template")) return json({ teams: [plumbing], manager_queue_waiting: 1, template_teams_missing: [] });
    if (path.endsWith("/organizations/12/teams/route-waiting")) {
      return json({ teams: [plumbing], manager_queue_waiting: 1, template_teams_missing: [], checked: 3, routed: 2, auto_assigned: 1, still_in_manager_queue: 1 });
    }
    if (path.endsWith("/organizations/12/teams") && method === "POST") return json({ ...plumbing, id: 5, name: "Lifts" }, 201);
    if (path.endsWith("/organizations/12/teams/3/rules")) return json(plumbing, 201);
    if (path.endsWith("/organizations/12/teams/3/members/41")) return json({ ...plumbing, members: [], jobs_returned_to_team_queue: [55] });
    if (path.endsWith("/organizations/12/buildings")) return json([{ id: 1, name: "Tower A" }]);
    if (path.endsWith("/members/directory")) {
      return json({ items: [{ id: 41, user_id: 141, full_name: "Ramesh Yadav", email: "r@x.test", user_is_active: true, role: "STAFF", status: "ACTIVE", created_at: ts, updated_at: ts }, { id: 42, user_id: 142, full_name: "Suresh Patil", email: "s@x.test", user_is_active: true, role: "STAFF", status: "ACTIVE", created_at: ts, updated_at: ts }], total: 2, page: 1, page_size: 100 });
    }
    if (path.endsWith("/maintenance-requests/55/claim")) {
      current = details({ status: "ASSIGNED", current_assignment: { id: 1, staff_membership_id: 41, staff_name: "You", assigned_at: ts, accepted_at: null } });
      return json(current);
    }
    if (path.endsWith("/maintenance-requests/55/team")) {
      const body = JSON.parse(String(init?.body));
      current = details({ team_id: body.team_id, team_name: body.team_id === 4 ? "Electrical" : null });
      return json(current);
    }
    if (path.endsWith("/maintenance-requests/55")) return json(current);
    if (path.endsWith("/maintenance-requests")) return json({ items: [request()], total: 1, limit: 15, offset: 0 });
    if (path.includes("/attachments")) return json({ items: [] });
    if (path.endsWith("/members")) return json([]);
    return json({ detail: "Not found" }, 404);
  });
}

function withAuth(node: ReactElement) {
  return render(<AuthProvider>{node}</AuthProvider>);
}

describe("v2 teams and routing", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it("lets owners add template teams, create teams and add rules", async () => {
    const fetchSpy = install();
    const user = userEvent.setup();
    withAuth(<TeamsPanel organizationId={12} canManageTeams />);
    expect(await screen.findByText(/waits in the manager queue — 1 right now/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add template teams (Security, Cleaning)" }));
    expect(await screen.findByText("Template teams added.")).toBeInTheDocument();
    await user.type(screen.getByPlaceholderText("e.g. Lift maintenance"), "Lifts");
    await user.click(screen.getByRole("button", { name: "Create team" }));
    expect(await screen.findByText("Team “Lifts” created.")).toBeInTheDocument();
    const card = screen.getByRole("listitem", { name: "Team Plumbing" });
    await user.selectOptions(within(card).getByRole("combobox", { name: "Rule building for Plumbing" }), "1");
    await user.click(within(card).getByRole("button", { name: "Add rule" }));
    await vi.waitFor(() => {
      const post = fetchSpy.mock.calls.find(([input, init]) => String(input).endsWith("/teams/3/rules") && init?.method === "POST");
      expect(post && JSON.parse(String(post[1]?.body))).toEqual({ category: "PLUMBING", building_id: 1, priority: 100 });
    });
  });

  it("routes the waiting backlog on request", async () => {
    install();
    const user = userEvent.setup();
    withAuth(<TeamsPanel organizationId={12} canManageTeams />);
    await user.click(await screen.findByRole("button", { name: "Route waiting requests now" }));
    expect(await screen.findByText("Checked 3 waiting requests: 2 sent to a team (1 auto-assigned), 1 still need a manager.")).toBeInTheDocument();
  });

  it("gives managers member controls only and reports jobs returned to the queue", async () => {
    install();
    const user = userEvent.setup();
    withAuth(<TeamsPanel organizationId={12} canManageTeams={false} />);
    const card = await screen.findByRole("listitem", { name: "Team Plumbing" });
    expect(screen.queryByRole("button", { name: "Create team" })).not.toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "Add rule" })).not.toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "Close team" })).not.toBeInTheDocument();
    expect(within(card).getByRole("combobox", { name: "Add staff to Plumbing" })).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Remove" }));
    expect(await screen.findByText(/Ramesh Yadav removed from Plumbing\. 1 open job went back to the team queue\./)).toBeInTheDocument();
  });

  it("shows staff their team queue and lets them claim a job", async () => {
    const fetchSpy = install();
    const user = userEvent.setup();
    withAuth(<MaintenanceWorkflows role="STAFF" membership={membership("STAFF")} />);
    await user.click(await screen.findByRole("button", { name: "Team queue" }));
    await vi.waitFor(() => {
      expect(fetchSpy.mock.calls.some(([input]) => String(input).includes("assignment_scope=team"))).toBe(true);
    });
    expect(await screen.findByRole("heading", { name: "Waiting in your team queue" })).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: /^Open/ }));
    await user.click(await screen.findByRole("button", { name: "Claim this job" }));
    expect(await screen.findByText("You've taken this job. It's now in your active work.")).toBeInTheDocument();
  });

  it("lets managers filter by team and move a request", async () => {
    const fetchSpy = install();
    const user = userEvent.setup();
    withAuth(<MaintenanceWorkflows role="MANAGER" membership={membership("MANAGER")} />);
    const filter = await screen.findByRole("combobox", { name: "Filter by team" });
    await within(filter).findByRole("option", { name: "Plumbing" });
    await user.selectOptions(filter, "none");
    await vi.waitFor(() => {
      expect(fetchSpy.mock.calls.some(([input]) => String(input).includes("unrouted=true"))).toBe(true);
    });
    await user.click(await screen.findByRole("button", { name: /^Open/ }));
    const team = await screen.findByRole("combobox", { name: "Team for this request" });
    await user.selectOptions(team, "4");
    await user.click(screen.getByRole("button", { name: "Move request" }));
    expect(await screen.findByText("Moved to the Electrical team.")).toBeInTheDocument();
  });
});
