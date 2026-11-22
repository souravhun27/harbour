import type { ReactElement } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { OwnerArea, SupportAccessPanel } from "./OwnerArea";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const coAdmin = { membership_id: 12, user_id: 4, full_name: "Priya Nair", email: "priya@sunrise.test", role: "ORGANIZATION_ADMIN" };

function overview(backup: typeof coAdmin | null) {
  return {
    organization_id: 7,
    organization_name: "Sunrise Residency",
    backup_owner: backup,
    co_admins: [coAdmin],
    billing: { plan: "TRIAL", subscription_status: "TRIAL", trial_ends_at: null, billing_contact_email: null, payments_enabled: false },
    deletion: { requested_at: null, purge_after: null, grace_days: 30 },
    support_access: { active_grant: null, grants: [] },
    warnings: backup ? [] : ["No backup owner is set. Choose a co-admin as backup owner before you can transfer ownership or delete this workspace."],
  };
}

function install(backup: typeof coAdmin | null) {
  window.sessionStorage.setItem("harbour.access-token", "owner-token");
  let current = overview(backup);
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const path = new URL(String(input), "http://localhost").pathname;
    const method = init?.method ?? "GET";
    if (path.endsWith("/auth/me")) return json({ id: 1, full_name: "Rajesh", email: "r@s.test", is_active: true, is_platform_admin: false, memberships: [] });
    if (path.endsWith("/organizations/7/owner")) return json(current);
    if (path.endsWith("/organizations/7/backup-owner") && method === "PUT") {
      current = overview(coAdmin);
      return json(current);
    }
    if (path.endsWith("/organizations/7/support-access") && method === "POST") {
      return json({ id: 3, reason: "Login help", created_at: null, expires_at: null, revoked_at: null, active: true }, 201);
    }
    if (path.endsWith("/organizations/7/support-access")) {
      return json({
        active_grant: null,
        grants: [{ id: 3, reason: "Login help", created_at: "2026-11-01T10:00:00Z", expires_at: "2026-11-02T10:00:00Z", revoked_at: null, active: false }],
        events: [
          { id: 1, grant_id: 3, method: "GET", path: "/api/v1/platform/organizations/7/support/overview", status_code: 200, created_at: "2026-11-01T11:00:00Z" },
          { id: 2, grant_id: 3, method: "POST", path: "/api/v1/platform/organizations/7/support/members", status_code: 403, created_at: "2026-11-01T11:05:00Z" },
        ],
      });
    }
    return json({ detail: "Not found" }, 404);
  });
}

function renderWithAuth(node: ReactElement) {
  return render(<AuthProvider>{node}</AuthProvider>);
}

describe("owner area", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it("warns and blocks transfer and deletion until a backup owner is set", async () => {
    install(null);
    renderWithAuth(<OwnerArea organizationId={7} />);
    expect(await screen.findByText(/No backup owner is set/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Transfer ownership" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Delete workspace" })).toBeDisabled();
    expect(screen.getAllByText("Set a backup owner first.")).toHaveLength(2);
  });

  it("saves a co-admin as backup owner through the owner API", async () => {
    const fetchSpy = install(null);
    const user = userEvent.setup();
    renderWithAuth(<OwnerArea organizationId={7} />);
    const select = await screen.findByRole("combobox", { name: "Co-admin" });
    await user.selectOptions(select, "12");
    await user.click(screen.getByRole("button", { name: "Save backup owner" }));
    expect(await screen.findByText("Backup owner saved.")).toBeInTheDocument();
    const put = fetchSpy.mock.calls.find(([input, init]) => String(input).endsWith("/organizations/7/backup-owner") && init?.method === "PUT");
    expect(put && JSON.parse(String(put[1]?.body))).toEqual({ membership_id: 12 });
    expect(screen.queryByText(/No backup owner is set/)).not.toBeInTheDocument();
  });

  it("opens time-limited support access with a reason", async () => {
    const fetchSpy = install(coAdmin);
    const user = userEvent.setup();
    renderWithAuth(<OwnerArea organizationId={7} />);
    await user.type(await screen.findByRole("textbox", { name: "Reason" }), "Login help");
    await user.click(screen.getByRole("button", { name: "Open support access" }));
    await vi.waitFor(() => {
      const post = fetchSpy.mock.calls.find(([input, init]) => String(input).endsWith("/organizations/7/support-access") && init?.method === "POST");
      expect(post && JSON.parse(String(post[1]?.body))).toEqual({ hours: 24, reason: "Login help" });
    });
  });

  it("shows co-admins what Harbour staff looked at, including refused writes", async () => {
    install(coAdmin);
    renderWithAuth(<SupportAccessPanel organizationId={7} />);
    expect(await screen.findByText("Login help")).toBeInTheDocument();
    const log = screen.getByRole("list", { name: "Support access log" });
    expect(log).toHaveTextContent("Viewed");
    expect(log).toHaveTextContent("Refused");
  });
});
