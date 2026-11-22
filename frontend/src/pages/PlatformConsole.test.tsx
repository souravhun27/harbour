import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function profile(isPlatformAdmin: boolean) {
  return {
    id: 1,
    full_name: "Pat Admin",
    email: "admin@harbour.test",
    is_active: true,
    is_platform_admin: isPlatformAdmin,
    // v2: the HQ console needs a session opened at /hq with the second step.
    hq_session: isPlatformAdmin,
    memberships: [],
  };
}

const stats = {
  organizations: { total: 3, active: 2, suspended: 1 },
  users: { total: 9, active: 8, suspended: 1 },
  memberships: { active_by_role: { MANAGER: 2, RESIDENT: 5 }, active_total: 7 },
  pending_invitations: 4,
  recent_organizations: [
    { id: 5, name: "Lakeside Hostel", organization_type: "HOSTEL", is_active: true, created_at: "2026-01-01T00:00:00Z" },
  ],
  recent_activity: [],
  warnings: [],
};

const orgDetail = {
  id: 5,
  name: "Lakeside Hostel",
  slug: "lakeside-hostel",
  organization_type: "HOSTEL",
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
  member_count: 1,
  // v2 privacy wall: HQ gets counts per role, never names or emails.
  members_by_role: { OWNER: 1 },
  has_owner: true,
  admin_count: 1,
  plan: "TRIAL",
  subscription_status: "TRIAL",
  deletion_requested_at: null,
  disabled_features: [],
  settings: {},
  experience: { preset: "STANDARD", disabled_features: [] },
  dashboard_layouts: [],
  pending_invitations: 0,
  support_access: { active: false, expires_at: null },
};

function install(isAdmin: boolean) {
  // v2: HQ keeps its own session apart from workspace sign-ins.
  window.sessionStorage.setItem(isAdmin ? "harbour.hq-token" : "harbour.access-token", "platform-token");
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input));
    const path = url.pathname;
    if (path.endsWith("/auth/me")) return json(profile(isAdmin));
    if (path.endsWith("/organizations/me")) return json([]);
    if (path.endsWith("/platform/stats")) return json(stats);
    if (path.endsWith("/platform/operations")) {
      return json({
        checked_at: "2026-10-15T00:00:00Z",
        database: { status: "ok", detail: "Query succeeded" },
        configuration: [{ name: "JWT secret", status: "ok", detail: "Configured" }],
        warnings: [],
        application_errors: { captured: false, detail: "Harbour does not persist application error logs." },
        email_delivery: { captured: false, detail: "Email delivery is not implemented." },
      });
    }
    if (path.endsWith("/platform/organizations/5/status") && init?.method === "POST") {
      return json({ ...orgDetail, is_active: false });
    }
    if (path.endsWith("/platform/organizations/5")) return json(orgDetail);
    if (path.endsWith("/platform/organizations")) {
      return json({ items: [], total: 0, limit: 20, offset: 0 });
    }
    if (path.endsWith("/platform/plans")) {
      return json({ plans: [{ key: "TRIAL", label: "Free trial", price_inr_month: 0, seats: 25, buildings: 2 }, { key: "GROWTH", label: "Growth", price_inr_month: 7999, seats: 250, buildings: 15 }], trial_days: 14 });
    }
    if (path.endsWith("/platform/organizations/5/subscription") && init?.method === "PATCH") {
      return json({ ...orgDetail, plan: "GROWTH" });
    }
    if (path.endsWith("/platform/audit-logs")) {
      return json({ items: [], total: 0, limit: 15, offset: 0 });
    }
    return json({ detail: "Not found" }, 404);
  });
}

function open(path: string) {
  window.history.replaceState({}, "", path);
  return render(<App />);
}

describe("platform console", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it("shows real platform metrics to a platform administrator", async () => {
    install(true);
    open("/hq");
    expect(await screen.findByText("2 active · 1 suspended")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Lakeside Hostel" })).toBeInTheDocument();
  });

  it("shows an empty state for an empty organization directory", async () => {
    install(true);
    open("/hq/organizations");
    expect(await screen.findByRole("navigation", { name: "Platform administration sections" })).toBeInTheDocument();
    expect(await screen.findByText(/no organizations/i)).toBeInTheDocument();
  });

  it("separates operation labels from their descriptions", async () => {
    install(true);
    open("/hq/operations");
    const label = await screen.findByText("Application errors");
    expect(label.tagName).toBe("STRONG");
    expect(label.closest("ul")).toHaveClass("platform-ops-list");
    expect(screen.getByText("Harbour does not persist application error logs.")).toBeInTheDocument();
    expect(screen.getByText("Email delivery is not implemented.")).toBeInTheDocument();
  });

  it("shows HQ only counts for a workspace and no people directory", async () => {
    install(true);
    open("/hq/organizations/5");
    const heading = await screen.findByRole("heading", { name: "Members by role" });
    expect(screen.getByText(/Only the workspace owner can open support access/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Users" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Org Admins" })).not.toBeInTheDocument();
    const detail = heading.closest(".platform-stack");
    expect(detail).not.toBeNull();
    expect(detail?.textContent ?? "").not.toContain("@");
  });

  it("requires confirmation before suspending an organization", async () => {
    const fetchSpy = install(true);
    const user = userEvent.setup();
    open("/hq/organizations/5");
    await user.click(await screen.findByRole("button", { name: "Suspend organization" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(
      fetchSpy.mock.calls.some(([input, init]) => String(input).endsWith("/status") && init?.method === "POST"),
    ).toBe(false);
    await user.click(within(dialog).getByRole("button", { name: /suspend/i }));
    await vi.waitFor(() => {
      expect(
        fetchSpy.mock.calls.some(([input, init]) => String(input).endsWith("/organizations/5/status") && init?.method === "POST"),
      ).toBe(true);
    });
  });

  it("sends explicit audit filters to the server", async () => {
    const fetchSpy = install(true);
    const user = userEvent.setup();
    open("/hq/audit");
    await screen.findByRole("navigation", { name: "Platform administration sections" });
    await user.type(screen.getByRole("spinbutton", { name: "Actor user ID" }), "11");
    await user.type(screen.getByRole("spinbutton", { name: "Target organization ID" }), "22");
    await user.type(screen.getByRole("spinbutton", { name: "Target user ID" }), "33");

    await vi.waitFor(() => {
      const auditCall = fetchSpy.mock.calls
        .map(([input]) => new URL(String(input)))
        .filter((url) => url.pathname.endsWith("/platform/audit-logs"))
        .at(-1);
      expect(auditCall?.searchParams.get("actor_user_id")).toBe("11");
      expect(auditCall?.searchParams.get("organization_id")).toBe("22");
      expect(auditCall?.searchParams.get("user_id")).toBe("33");
    });
  });

  it("denies platform routes to non-administrators without calling the platform API", async () => {
    const fetchSpy = install(false);
    open("/app/platform");
    await vi.waitFor(() => {
      expect(screen.queryByText("Lakeside Hostel")).not.toBeInTheDocument();
    });
    expect(fetchSpy.mock.calls.some(([input]) => String(input).includes("/platform/"))).toBe(false);
  });

  it("keeps HQ out of the workspace app even for an HQ account", async () => {
    window.sessionStorage.setItem("harbour.access-token", "workspace-token");
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const path = new URL(String(input)).pathname;
      if (path.endsWith("/auth/me")) return json({ ...profile(true), hq_session: false });
      if (path.endsWith("/organizations/me")) return json([]);
      if (path.endsWith("/me/join-requests")) return json({ items: [] });
      return json({ detail: "Not found" }, 404);
    });
    open("/app/platform");
    expect(await screen.findByRole("heading", { name: "You’re not in a workspace yet" })).toBeInTheDocument();
    expect(fetchSpy.mock.calls.some(([input]) => String(input).includes("/platform/"))).toBe(false);
  });

  it("signs in to HQ in two steps and shows the authenticator setup", async () => {
    const calls: { path: string; body: unknown }[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const path = new URL(String(input)).pathname;
      calls.push({ path, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
      if (path.endsWith("/auth/hq/login")) {
        return json({ challenge: "c".repeat(40), setup_required: true, secret: "ABCDEFGHIJKLMNOP", otpauth_uri: "otpauth://totp/x", qr_svg: null });
      }
      if (path.endsWith("/auth/hq/verify")) return json({ access_token: "hq-token", token_type: "bearer", expires_in: 1800 });
      if (path.endsWith("/auth/me")) return json(profile(true));
      if (path.endsWith("/platform/stats")) return json(stats);
      return json({ detail: "Not found" }, 404);
    });
    const user = userEvent.setup();
    open("/hq");
    await user.type(await screen.findByLabelText("Email address"), "admin@harbour.test");
    await user.type(screen.getByLabelText("Password"), "long-hq-password");
    await user.click(screen.getByRole("button", { name: /continue/i }));
    expect(await screen.findByRole("heading", { name: "Set up two-step sign-in" })).toBeInTheDocument();
    expect(screen.getByText("ABCD EFGH IJKL MNOP")).toBeInTheDocument();
    await user.type(screen.getByLabelText("6-digit code"), "123456");
    await user.click(screen.getByRole("button", { name: "Turn on and sign in" }));
    expect(await screen.findByText("2 active · 1 suspended")).toBeInTheDocument();
    expect(calls.find((c) => c.path.endsWith("/auth/hq/verify"))?.body).toEqual({ challenge: "c".repeat(40), code: "123456" });
    expect(window.sessionStorage.getItem("harbour.hq-token")).toBe("hq-token");
    expect(window.sessionStorage.getItem("harbour.access-token")).toBeNull();
  });

  it("lets HQ change a workspace plan by hand", async () => {
    const fetchSpy = install(true);
    fetchSpy.mockImplementation(async (input, init) => {
      const path = new URL(String(input)).pathname;
      if (path.endsWith("/auth/me")) return json(profile(true));
      if (path.endsWith("/platform/plans")) {
        return json({ plans: [{ key: "TRIAL", label: "Free trial", price_inr_month: 0, seats: 25, buildings: 2 }, { key: "GROWTH", label: "Growth", price_inr_month: 7999, seats: 250, buildings: 15 }], trial_days: 14 });
      }
      if (path.endsWith("/platform/organizations/5/subscription") && init?.method === "PATCH") return json({ ...orgDetail, plan: "GROWTH" });
      if (path.endsWith("/platform/organizations")) return json({ items: [orgDetail], total: 1, limit: 15, offset: 0 });
      return json({ detail: "Not found" }, 404);
    });
    const user = userEvent.setup();
    open("/hq/plans");
    const select = await screen.findByRole("combobox", { name: "Plan for Lakeside Hostel" });
    await user.selectOptions(select, "GROWTH");
    expect(await screen.findByText("Lakeside Hostel: plan set to Growth.")).toBeInTheDocument();
    const patch = fetchSpy.mock.calls.find(([input, init]) => String(input).endsWith("/subscription") && init?.method === "PATCH");
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ plan: "GROWTH" });
  });

  it("signs straight in to HQ when two-step is switched off on this server", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const path = new URL(String(input)).pathname;
      if (path.endsWith("/auth/hq/login")) return json({ access_token: "hq-token", token_type: "bearer", expires_in: 1800, two_step: false });
      if (path.endsWith("/auth/me")) return json(profile(true));
      if (path.endsWith("/platform/stats")) return json(stats);
      return json({ detail: "Not found" }, 404);
    });
    const user = userEvent.setup();
    open("/hq");
    await user.type(await screen.findByLabelText("Email address"), "hq@harbour.test");
    await user.type(screen.getByLabelText("Password"), "long-hq-password");
    await user.click(screen.getByRole("button", { name: /continue/i }));
    expect(await screen.findByText("2 active · 1 suspended")).toBeInTheDocument();
    expect(window.sessionStorage.getItem("harbour.hq-token")).toBe("hq-token");
  });
});
