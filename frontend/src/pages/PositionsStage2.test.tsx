import type { ReactElement } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { MembersPage } from "./MembersPage";
import { PositionsPanel } from "./PositionsPanel";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const tech = ["requests.report", "requests.view", "requests.work", "requests.close", "bookings.request"];
const positions = {
  template: { key: "residential", label: "Residential / apartments", description: "", member_label: "Resident", default_teams: ["Plumbing", "Electrical"], is_default: true },
  positions: [
    { key: "owner", label: "Owner", base_role: "OWNER", description: "", assignable: false, permissions: [], member_count: 1 },
    { key: "co_admin", label: "Co-admin", base_role: "ORGANIZATION_ADMIN", description: "", assignable: false, permissions: [], member_count: 0 },
    { key: "society_manager", label: "Society manager", base_role: "MANAGER", description: "Runs the society.", assignable: true, permissions: ["requests.assign"], member_count: 0 },
    { key: "manager", label: "Manager", base_role: "MANAGER", description: "", assignable: true, permissions: ["requests.assign"], member_count: 1 },
    { key: "caretaker", label: "Caretaker", base_role: "STAFF", description: "", assignable: true, permissions: tech, member_count: 0 },
    { key: "technician", label: "Technician", base_role: "STAFF", description: "", assignable: true, permissions: tech, member_count: 1 },
    { key: "member", label: "Resident", base_role: "RESIDENT", description: "", assignable: true, permissions: ["requests.report"], member_count: 1 },
  ],
  available_templates: [
    { key: "residential", label: "Residential / apartments", description: "" },
    { key: "hostel", label: "Student hostel", description: "" },
  ],
  permissions: [
    { key: "requests.assign", label: "Assign requests" },
    { key: "requests.work", label: "Work on requests" },
  ],
};

const members = {
  items: [
    { id: 21, user_id: 2, full_name: "Ramesh Yadav", email: "ramesh@s.test", user_is_active: true, role: "STAFF", status: "ACTIVE", created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", position_key: "technician", position_label: "Technician" },
    { id: 22, user_id: 3, full_name: "Priya Nair", email: "priya@s.test", user_is_active: true, role: "MANAGER", status: "ACTIVE", created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", position_key: "manager", position_label: "Manager" },
  ],
  total: 2,
  page: 1,
  page_size: 10,
};

function install() {
  window.sessionStorage.setItem("harbour.access-token", "t");
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const path = new URL(String(input), "http://localhost").pathname;
    const method = init?.method ?? "GET";
    if (path.endsWith("/auth/me")) return json({ id: 1, full_name: "Me", email: "me@s.test", is_active: true, is_platform_admin: false, memberships: [] });
    if (path.endsWith("/organizations/7/positions")) return json(positions);
    if (path.endsWith("/organizations/7/template") && method === "PUT") {
      return json({ ...positions, template: { ...positions.template, key: "hostel", label: "Student hostel" } });
    }
    if (path.endsWith("/organizations/7/members/21/position") && method === "PUT") {
      return json({ id: 21, user_id: 2, role: "STAFF", status: "ACTIVE", position_key: "caretaker", position_label: "Caretaker" });
    }
    if (path.endsWith("/organizations/7/invitations") && method === "POST") {
      return json({ invitation: { id: 5, email: "new@s.test", role: "STAFF", status: "PENDING", invited_by_name: "Me", expires_at: "2026-12-01T00:00:00Z", accepted_at: null, revoked_at: null, created_at: "2026-11-22T00:00:00Z", position_label: "Caretaker" }, invite_path: "/invite/x", invite_url: "http://x/invite/x", email_delivery: "NOT_CONFIGURED", notice: "Share it." }, 201);
    }
    if (path.endsWith("/organizations/7/invitations")) return json({ items: [], total: 0, page: 1, page_size: 10 });
    if (path.includes("/organizations/7/members")) return json(members);
    return json({ detail: "Not found" }, 404);
  });
}

function withAuth(node: ReactElement) {
  return render(<AuthProvider>{node}</AuthProvider>);
}

describe("v2 positions", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it("invites by position and sends the position's level and key", async () => {
    const fetchSpy = install();
    const user = userEvent.setup();
    withAuth(<MembersPage organizationId={7} currentUserId={1} viewerRole="MANAGER" />);
    const select = await screen.findByRole("combobox", { name: "Position" });
    expect(within(select).queryByRole("option", { name: "Society manager" })).not.toBeInTheDocument();
    await user.selectOptions(select, "caretaker");
    await user.type(screen.getByLabelText("Email address"), "new@s.test");
    await user.click(screen.getByRole("button", { name: "Create invitation" }));
    await vi.waitFor(() => {
      const post = fetchSpy.mock.calls.find(([input, init]) => String(input).endsWith("/organizations/7/invitations") && init?.method === "POST");
      expect(post && JSON.parse(String(post[1]?.body))).toEqual({ email: "new@s.test", role: "STAFF", position_key: "caretaker" });
    });
  });

  it("lets a manager move staff between staff positions only, after confirming", async () => {
    const fetchSpy = install();
    const user = userEvent.setup();
    withAuth(<MembersPage organizationId={7} currentUserId={1} viewerRole="MANAGER" />);
    const picker = await screen.findByRole("combobox", { name: "Position for Ramesh Yadav" });
    expect(within(picker).getAllByRole("option").map((o) => o.textContent)).toEqual(["Caretaker", "Technician"]);
    expect(screen.queryByRole("combobox", { name: "Position for Priya Nair" })).not.toBeInTheDocument();
    const priyaRow = screen.getByText("Priya Nair").closest("tr");
    expect(priyaRow).toHaveTextContent("Manager");
    await user.selectOptions(picker, "caretaker");
    await user.click(await screen.findByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("Ramesh Yadav is now Caretaker.")).toBeInTheDocument();
    expect(
      fetchSpy.mock.calls.some(([input, init]) => String(input).endsWith("/members/21/position") && init?.method === "PUT"),
    ).toBe(true);
  });

  it("offers co-admins level changes with a clear label", async () => {
    install();
    withAuth(<MembersPage organizationId={7} currentUserId={1} viewerRole="ORGANIZATION_ADMIN" />);
    const picker = await screen.findByRole("combobox", { name: "Position for Ramesh Yadav" });
    expect(within(picker).getByRole("option", { name: "Society manager (manager level)" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Position for Priya Nair" })).toBeInTheDocument();
  });

  it("shows positions with permissions and switches template", async () => {
    const fetchSpy = install();
    const user = userEvent.setup();
    withAuth(<PositionsPanel organizationId={7} canChangeTemplate />);
    const list = await screen.findByRole("list", { name: "Positions" });
    expect(within(list).getByText("Society manager")).toBeInTheDocument();
    expect(screen.getByLabelText("Caretaker permissions")).toHaveTextContent("Work on requests");
    expect(screen.getByText("Plumbing")).toBeInTheDocument();
    await user.selectOptions(screen.getByRole("combobox", { name: "Template" }), "hostel");
    await user.click(screen.getByRole("button", { name: "Use this template" }));
    expect(await screen.findByText(/Template changed to Student hostel/)).toBeInTheDocument();
    const put = fetchSpy.mock.calls.find(([input, init]) => String(input).endsWith("/organizations/7/template") && init?.method === "PUT");
    expect(put && JSON.parse(String(put[1]?.body))).toEqual({ template_key: "hostel" });
  });
});
