import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const TOKEN = "A".repeat(43);

function openPage(path: string) {
  window.history.replaceState({}, "", path);
  return render(<App />);
}

function preview(overrides: Record<string, unknown> = {}) {
  return {
    status: "PENDING",
    organization_name: "North House",
    role: "RESIDENT",
    email: "new@example.test",
    expires_at: "2030-01-01T00:00:00Z",
    account_exists: false,
    ...overrides,
  };
}

function installApi(options: {
  invitation?: Record<string, unknown> | null;
  profile?: Record<string, unknown>;
  memberships?: Record<string, unknown>[];
  members?: Record<string, unknown>[];
  failMembers?: boolean;
}) {
  const calls: { path: string; method: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input));
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ path: url.pathname, method, body });
    if (url.pathname.endsWith("/invitations/validate")) {
      return options.invitation === null
        ? jsonResponse({ detail: "Not found" }, 404)
        : jsonResponse(options.invitation ?? preview());
    }
    if (url.pathname.endsWith("/invitations/accept-new")) {
      return jsonResponse(
        { organization_id: 12, organization_name: "North House", role: "RESIDENT", status: "ACTIVE", email: "new@example.test" },
        201,
      );
    }
    if (url.pathname.endsWith("/auth/login")) {
      return jsonResponse({ access_token: "tok", token_type: "bearer" });
    }
    if (url.pathname.endsWith("/auth/me")) return jsonResponse(options.profile);
    if (url.pathname.endsWith("/organizations/me")) return jsonResponse(options.memberships ?? []);
    if (url.pathname.endsWith("/members/directory")) {
      if (options.failMembers) return jsonResponse({ detail: "boom" }, 500);
      const items = options.members ?? [];
      return jsonResponse({ items, total: items.length, page: 1, page_size: 10 });
    }
    if (url.pathname.endsWith("/invitations")) {
      return jsonResponse({ items: [], total: 0, page: 1, page_size: 10 });
    }
    throw new Error(`Unexpected API request: ${method} ${url.pathname}`);
  });
  return calls;
}

function managerProfile(role: "MANAGER" | "RESIDENT") {
  return {
    profile: {
      id: 7,
      full_name: "Alex Morgan",
      email: "alex@example.test",
      is_active: true,
      is_platform_admin: false,
      memberships: [{ organization_id: 12, organization_name: "North House", role, status: "ACTIVE" }],
    },
    memberships: [
      {
        organization_id: 12,
        organization_name: "North House",
        organization_slug: "north-house",
        organization_type: "RESIDENTIAL",
        organization_is_active: true,
        membership_id: 19,
        role,
        status: "ACTIVE",
      },
    ],
  };
}

describe("Phase 13 invitations and members", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("lets an invited person create an account and join", async () => {
    const user = userEvent.setup();
    const calls = installApi({
      ...{ profile: managerProfile("RESIDENT").profile, memberships: managerProfile("RESIDENT").memberships },
    });
    openPage(`/invite/${TOKEN}`);

    expect(await screen.findByRole("heading", { name: "Join North House" })).toBeInTheDocument();
    expect(screen.getByDisplayValue("new@example.test")).toHaveAttribute("readonly");
    await user.type(screen.getByLabelText("Your full name"), "New Person");
    await user.type(screen.getByLabelText("Password"), "a-long-password-1");
    await user.click(screen.getByRole("button", { name: "Create account and join" }));

    await vi.waitFor(() => expect(window.location.pathname).toBe("/app"));
    expect(window.location.search).toBe("?organization_id=12");
    const accept = calls.find((call) => call.path.endsWith("/accept-new"));
    expect(accept?.body).toEqual({ token: TOKEN, full_name: "New Person", password: "a-long-password-1" });
  });

  it.each([
    ["EXPIRED", "This invitation has expired"],
    ["REVOKED", "This invitation was withdrawn"],
    ["ACCEPTED", "This invitation was already used"],
  ])("explains a %s invitation", async (status, title) => {
    installApi({ invitation: { status, organization_name: null, role: null, email: null } });
    openPage(`/invite/${TOKEN}`);
    expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
  });

  it("shows a safe message for an unknown link", async () => {
    installApi({ invitation: null });
    openPage(`/invite/${TOKEN}`);
    expect(await screen.findByRole("heading", { name: "This invitation link isn’t valid" })).toBeInTheDocument();
  });

  it("blocks a signed-in user whose email does not match", async () => {
    const { profile, memberships } = managerProfile("RESIDENT");
    installApi({ profile, memberships });
    window.sessionStorage.setItem("harbour.access-token", "tok");
    openPage(`/invite/${TOKEN}`);
    expect(await screen.findByText(/signed in as alex@example.test/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Join as/ })).not.toBeInTheDocument();
  });

  it("shows the member directory empty state to managers", async () => {
    const { profile, memberships } = managerProfile("MANAGER");
    installApi({ profile, memberships });
    window.sessionStorage.setItem("harbour.access-token", "tok");
    openPage("/app/members");
    expect(await screen.findByRole("heading", { name: "Members and invitations" })).toBeInTheDocument();
    expect(await screen.findByText("No members match these filters.")).toBeInTheDocument();
    expect(screen.getByText("No invitations yet.")).toBeInTheDocument();
  });

  it("shows managers a read-only directory: role changes and deactivation belong to the Org Admin", async () => {
    const { profile, memberships } = managerProfile("MANAGER");
    installApi({
      profile,
      memberships,
      members: [
        {
          id: 19, user_id: 7, full_name: "Alex Morgan", email: "alex@example.test",
          user_is_active: true, role: "MANAGER", status: "ACTIVE",
          created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
        },
        {
          id: 20, user_id: 8, full_name: "Demo Resident", email: "resident@example.test",
          user_is_active: true, role: "RESIDENT", status: "ACTIVE",
          created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
        },
      ],
    });
    window.sessionStorage.setItem("harbour.access-token", "tok");
    openPage("/app/members");

    const selfRow = (await screen.findByText("Alex Morgan (you)")).closest("tr");
    const residentRow = screen.getByText("Demo Resident").closest("tr");
    expect(selfRow).not.toBeNull();
    expect(residentRow).not.toBeNull();
    expect(selfRow?.lastElementChild?.tagName).toBe("TD");
    expect(residentRow).toHaveTextContent("Resident");
    expect(screen.queryByRole("button", { name: "Deactivate" })).not.toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: /Role for/ })).not.toBeInTheDocument();
  });

  it("reports a failed directory request", async () => {
    const { profile, memberships } = managerProfile("MANAGER");
    installApi({ profile, memberships, failMembers: true });
    window.sessionStorage.setItem("harbour.access-token", "tok");
    openPage("/app/members");
    expect(await screen.findAllByRole("alert")).not.toHaveLength(0);
  });

  it("denies the members page to non-managers", async () => {
    const { profile, memberships } = managerProfile("RESIDENT");
    installApi({ profile, memberships });
    window.sessionStorage.setItem("harbour.access-token", "tok");
    openPage("/app/members");
    await vi.waitFor(() =>
      expect(screen.queryByRole("heading", { name: "Members and invitations" })).not.toBeInTheDocument(),
    );
    expect(screen.queryByText("Create invitation")).not.toBeInTheDocument();
  });
});
