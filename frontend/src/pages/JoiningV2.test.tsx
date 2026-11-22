import type { ReactElement } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { AuthProvider } from "../auth/AuthContext";
import { MembersPage } from "./MembersPage";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const positions = {
  template: { key: "residential", label: "Residential", description: "", member_label: "Resident", default_teams: [], is_default: true },
  positions: [
    { key: "manager", label: "Manager", base_role: "MANAGER", description: "", assignable: true, permissions: [], member_count: 1 },
    { key: "plumber", label: "Plumber", base_role: "STAFF", description: "", assignable: true, permissions: [], member_count: 0 },
    { key: "member", label: "Resident", base_role: "RESIDENT", description: "", assignable: true, permissions: [], member_count: 1 },
  ],
  available_templates: [],
  permissions: [],
};

const residents = {
  items: [
    { id: 31, user_id: 9, full_name: "Ananya Gupta", email: "ananya@s.test", user_is_active: true, role: "RESIDENT", status: "ACTIVE", created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", home_room_id: null, home_label: null },
  ],
  total: 1,
  page: 1,
  page_size: 10,
};

function installMembers() {
  window.sessionStorage.setItem("harbour.access-token", "t");
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const path = new URL(String(input), "http://localhost").pathname;
    const method = init?.method ?? "GET";
    if (path.endsWith("/auth/me")) return json({ id: 1, full_name: "Me", email: "me@s.test", is_active: true, is_platform_admin: false, memberships: [] });
    if (path.endsWith("/organizations/7/positions")) return json(positions);
    if (path.endsWith("/organizations/7/flat-options")) return json({ items: [{ id: 101, label: "A-101 · Tower A" }, { id: 102, label: "A-102 · Tower A" }] });
    if (path.endsWith("/organizations/7/teams")) return json({ teams: [{ id: 4, name: "Plumbing", is_active: true, auto_assign: true, waiting_requests: 0, members: [], rules: [] }], manager_queue_waiting: 0, template_teams_missing: [] });
    if (path.endsWith("/organizations/7/area-options")) return json({ can_give_whole_organization: false, can_give_common_areas: false, buildings: [{ id: 1, name: "Tower A", selectable: true, floors: [] }] });
    if (path.endsWith("/organizations/7/my-area")) return json({ membership_id: 2, role: "MANAGER", scoped: true, whole_organization: false, common_areas: false, building_ids: [1], floor_ids: [], label: "Tower A" });
    if (path.endsWith("/organizations/7/join-requests")) {
      return json({ items: [{ id: 8, organization_id: 7, organization_name: "Sunrise", status: "PENDING", room_id: 102, room_label: "A-102 · Tower A", note: "Moved in last week", full_name: "Kiran Rao", email: "kiran@s.test", created_at: "2026-11-20T00:00:00Z", decided_at: null }] });
    }
    if (path.endsWith("/organizations/7/join-requests/8/approve") && method === "POST") {
      return json({ id: 8, status: "APPROVED", full_name: "Kiran Rao", room_label: "A-102 · Tower A" });
    }
    if (path.endsWith("/organizations/7/join-codes") && method === "GET") return json({ items: [] });
    if (path.endsWith("/organizations/7/join-codes") && method === "POST") {
      return json({ id: 3, code: "ABCD-2345", building_id: 1, building_name: "Tower A", is_active: true, expired: false, expires_at: null, uses: 0, created_at: "2026-11-22T00:00:00Z" }, 201);
    }
    if (path.endsWith("/organizations/7/members/31/home") && method === "PUT") {
      return json({ membership_id: 31, home_room_id: 101, home_label: "A-101 · Tower A" });
    }
    if (path.endsWith("/organizations/7/invitations") && method === "POST") {
      return json({ invitation: { id: 5, email: "new@s.test", role: "RESIDENT", status: "PENDING", invited_by_name: "Me", expires_at: "2026-12-01T00:00:00Z", accepted_at: null, revoked_at: null, created_at: "2026-11-22T00:00:00Z", full_name: "Meera", room_label: "A-101 · Tower A", position_label: "Resident" }, invite_path: "/invite/x", invite_url: "http://x/invite/x", email_delivery: "NOT_CONFIGURED", notice: "Share it." }, 201);
    }
    if (path.endsWith("/organizations/7/invitations")) return json({ items: [], total: 0, page: 1, page_size: 10 });
    if (path.includes("/organizations/7/members")) return json(residents);
    return json({ detail: "Not found" }, 404);
  });
}

function withAuth(node: ReactElement) {
  return render(<AuthProvider>{node}</AuthProvider>);
}

function bodyOf(fetchSpy: ReturnType<typeof installMembers>, suffix: string, method = "POST") {
  const call = fetchSpy.mock.calls.find(([input, init]) => String(input).endsWith(suffix) && init?.method === method);
  return call ? JSON.parse(String(call[1]?.body ?? "null")) : undefined;
}

describe("v2 joining on the Members page", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it("adds a resident with their name and flat", async () => {
    const fetchSpy = installMembers();
    const user = userEvent.setup();
    withAuth(<MembersPage organizationId={7} currentUserId={1} viewerRole="MANAGER" />);
    await user.click(await screen.findByRole("button", { name: "+ Add a resident" }));
    await user.type(screen.getByLabelText("Their name (optional)"), "Meera");
    await user.type(screen.getByLabelText("Email address"), "new@s.test");
    await user.selectOptions(await screen.findByRole("combobox", { name: "Flat" }), "101");
    await user.click(screen.getByRole("button", { name: "Create invitation" }));
    await vi.waitFor(() => {
      expect(bodyOf(fetchSpy, "/organizations/7/invitations")).toEqual({
        email: "new@s.test", role: "RESIDENT", position_key: "member", full_name: "Meera", room_id: 101,
      });
    });
    expect(await screen.findByText(/Resident · A-101 · Tower A/)).toBeInTheDocument();
  });

  it("invites staff with a post, a building and a team; managers can't invite managers", async () => {
    const fetchSpy = installMembers();
    const user = userEvent.setup();
    withAuth(<MembersPage organizationId={7} currentUserId={1} viewerRole="MANAGER" />);
    const post = await screen.findByRole("combobox", { name: "Position" });
    expect(within(post).queryByRole("option", { name: "Manager" })).not.toBeInTheDocument();
    await user.selectOptions(post, "plumber");
    await user.selectOptions(await screen.findByRole("combobox", { name: "Working area" }), "1");
    await user.selectOptions(await screen.findByRole("combobox", { name: "Team" }), "4");
    await user.type(screen.getByLabelText("Email address"), "ramu@s.test");
    await user.click(screen.getByRole("button", { name: "Create invitation" }));
    await vi.waitFor(() => {
      expect(bodyOf(fetchSpy, "/organizations/7/invitations")).toEqual({
        email: "ramu@s.test", role: "STAFF", position_key: "plumber", area: { building_ids: [1] }, team_id: 4,
      });
    });
  });

  it("owners and co-admins can invite managers", async () => {
    installMembers();
    withAuth(<MembersPage organizationId={7} currentUserId={1} viewerRole="ORGANIZATION_ADMIN" />);
    const post = await screen.findByRole("combobox", { name: "Position" });
    expect(within(post).getByRole("option", { name: "Manager" })).toBeInTheDocument();
  });

  it("approves a join request and creates join codes", async () => {
    const fetchSpy = installMembers();
    const user = userEvent.setup();
    withAuth(<MembersPage organizationId={7} currentUserId={1} viewerRole="MANAGER" />);
    const panel = (await screen.findByRole("heading", { name: /Waiting for your approval/ })).closest("div") as HTMLElement;
    expect(within(panel).getByText("Kiran Rao")).toBeInTheDocument();
    expect(within(panel).getByText("“Moved in last week”")).toBeInTheDocument();
    await user.click(within(panel).getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("Kiran Rao can now sign in (A-102 · Tower A).")).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Create join code" }));
    await vi.waitFor(() => expect(bodyOf(fetchSpy, "/organizations/7/join-codes")).toEqual({ building_id: 1, expires_in_days: 30 }));
  });

  it("links an existing resident to a flat", async () => {
    const fetchSpy = installMembers();
    const user = userEvent.setup();
    withAuth(<MembersPage organizationId={7} currentUserId={1} viewerRole="MANAGER" />);
    await user.click(await screen.findByRole("button", { name: "Change flat for Ananya Gupta" }));
    await user.selectOptions(screen.getByRole("combobox", { name: "Flat for Ananya Gupta" }), "101");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await vi.waitFor(() => expect(bodyOf(fetchSpy, "/organizations/7/members/31/home", "PUT")).toEqual({ room_id: 101 }));
    expect(await screen.findByText("Ananya Gupta now lives in A-101 · Tower A.")).toBeInTheDocument();
  });
});

describe("v2 doors", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  function open(path: string) {
    window.history.replaceState({}, "", path);
    return render(<App />);
  }

  it("shows the four doors on the start page", () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => json({ detail: "x" }, 404));
    open("/");
    const doors = screen.getByRole("heading", { name: "Who are you?" }).closest("section") as HTMLElement;
    for (const name of ["I run an organization", "I work at one", "I live or stay here", "Report a problem"]) {
      expect(within(doors).getByRole("heading", { name })).toBeInTheDocument();
    }
  });

  it("joins with a code as a new person", async () => {
    const calls: { path: string; body: unknown }[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const path = new URL(String(input)).pathname;
      calls.push({ path, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
      if (path.endsWith("/public/join/ABCD-2345") && init?.method === "POST") {
        return json({ id: 1, organization_id: 7, organization_name: "Sunrise", status: "PENDING", room_id: 102, room_label: "A-102 · Tower A", note: null, created_at: "2026-11-22T00:00:00Z", decided_at: null }, 201);
      }
      if (path.endsWith("/public/join/ABCD-2345")) {
        return json({ code: "ABCD-2345", organization_name: "Sunrise", organization_slug: "sunrise", building_name: "Tower A", flats: [{ id: 102, label: "A-102 · Tower A" }] });
      }
      return json({ detail: "Not found" }, 404);
    });
    const user = userEvent.setup();
    open("/join/ABCD-2345");
    expect(await screen.findByRole("heading", { name: "Join Sunrise" })).toBeInTheDocument();
    await user.selectOptions(screen.getByRole("combobox", { name: "Your flat" }), "102");
    await user.type(screen.getByLabelText("Your full name"), "Kiran Rao");
    await user.type(screen.getByLabelText("Email address"), "kiran@s.test");
    await user.type(screen.getByLabelText("Choose a password"), "a-long-password-1");
    await user.click(screen.getByRole("button", { name: "Send join request" }));
    expect(await screen.findByRole("heading", { name: "Request sent" })).toBeInTheDocument();
    expect(calls.find((c) => c.path.endsWith("/public/join/ABCD-2345") && c.body)?.body).toEqual({
      full_name: "Kiran Rao", email: "kiran@s.test", password: "a-long-password-1", room_id: 102, note: null,
    });
  });

  it("brands the workspace sign-in and refuses accounts from elsewhere", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const path = new URL(String(input)).pathname;
      if (path.endsWith("/public/workspaces/sunrise")) return json({ name: "Sunrise Heights", slug: "sunrise", organization_type: "RESIDENTIAL" });
      if (path.endsWith("/auth/login")) return json({ access_token: "tok", token_type: "bearer", expires_in: 1800 });
      if (path.endsWith("/auth/me")) {
        return json({ id: 3, full_name: "Other", email: "o@x.test", is_active: true, is_platform_admin: false, memberships: [{ organization_id: 9, organization_name: "Elsewhere", organization_slug: "elsewhere", role: "RESIDENT", status: "ACTIVE" }] });
      }
      if (path.endsWith("/auth/logout")) return new Response(null, { status: 204 });
      return json({ detail: "Not found" }, 404);
    });
    const user = userEvent.setup();
    open("/w/sunrise");
    expect(await screen.findByRole("heading", { name: "Sign in to Sunrise Heights" })).toBeInTheDocument();
    await user.type(screen.getByLabelText("Email address"), "o@x.test");
    await user.type(screen.getByLabelText("Password"), "long-example-password");
    await user.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByText(/This account isn’t part of Sunrise Heights/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem("harbour.access-token")).toBeNull();
  });

  it("tracks a QR report by its ticket number", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const path = new URL(String(input)).pathname;
      if (path.endsWith("/public/track/K7P2Q-X9MAB")) {
        return json({ ticket: "K7P2Q-X9MAB", title: "Gym light flickers", status: "IN_PROGRESS", status_text: "Being worked on", organization_name: "Sunrise", location_label: "Gym", reported_at: "2026-11-20T10:00:00Z", updated_at: "2026-11-21T10:00:00Z", completed_at: null });
      }
      return json({ detail: "Not found" }, 404);
    });
    open("/track/K7P2Q-X9MAB");
    expect(await screen.findByText("Being worked on")).toBeInTheDocument();
    expect(screen.getByText("Gym light flickers")).toBeInTheDocument();
  });

  it("offers a workspace picker after signing in to several workspaces", async () => {
    window.sessionStorage.setItem("harbour.access-token", "tok");
    window.sessionStorage.setItem("harbour.pick-workspace", "1");
    const membership = (id: number, name: string, role: string) => ({
      organization_id: id, organization_name: name, organization_slug: name.toLowerCase(), organization_type: "RESIDENTIAL",
      organization_is_active: true, membership_id: id * 10, role, status: "ACTIVE",
    });
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const path = new URL(String(input)).pathname;
      if (path.endsWith("/auth/me")) return json({ id: 1, full_name: "Asha", email: "a@s.test", is_active: true, is_platform_admin: false, memberships: [] });
      if (path.endsWith("/organizations/me")) return json([membership(7, "Sunrise", "MANAGER"), membership(8, "Lakeview", "RESIDENT")]);
      return json({ detail: "Not found" }, 404);
    });
    open("/app");
    expect(await screen.findByRole("heading", { name: "Where do you want to go?" })).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: /Lakeview/ }));
    expect(screen.queryByRole("heading", { name: "Where do you want to go?" })).not.toBeInTheDocument();
    expect(window.sessionStorage.getItem("harbour.active-organization")).toBe("8");
  });
});
