import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const managerSections = [
  { widget: "maintenance", visible: true, title: null, label: "Operations", description: "Review, assign, and track maintenance work orders across the property.", path: "/app", category: "OVERVIEW & OPERATIONS" },
  { widget: "buildings", visible: true, title: null, label: "Buildings", description: "Manage property buildings, blocks, floors, and room inventory.", path: "/app/buildings", category: "PROPERTY & SPACES" },
  { widget: "spaces", visible: true, title: null, label: "Spaces & bookings", description: "Manage shared facilities, common areas, amenity bookings, and reservations.", path: "/app/spaces", category: "PROPERTY & SPACES" },
  { widget: "information", visible: true, title: null, label: "Building information", description: "Configure building profile, emergency contacts, policies, and information hub.", path: "/app/information", category: "PROPERTY & SPACES" },
  { widget: "announcements", visible: true, title: null, label: "Announcements", description: "View published broadcast notices and official community announcements.", path: "/app/announcements", category: "COMMUNICATION" },
  { widget: "announcements_manage", visible: true, title: null, label: "Manage announcements", description: "Create, publish, pin, and broadcast notices to residents and staff.", path: "/app/announcements/manage", category: "COMMUNICATION" },
  { widget: "conversations", visible: true, title: null, label: "Messages", description: "Direct messaging inquiries and conversations with residents.", path: "/app/messages", category: "COMMUNICATION" },
  { widget: "members", visible: true, title: null, label: "Members and invitations", description: "Manage member directory, invitations, roles, and user onboarding.", path: "/app/members", category: "PEOPLE & ACCESS" },
  { widget: "qr_codes", visible: true, title: null, label: "Room and asset QR codes", description: "Generate, inspect, and print QR codes for rooms, assets, and quick reporting.", path: "/app/qr-codes", category: "PEOPLE & ACCESS" },
  { widget: "dashboard_settings", visible: true, title: null, label: "Dashboard & Experience", description: "Configure resident experience, dashboard layouts, presets, and personal view.", path: "/app/settings/dashboard", category: "CONFIGURATION & CUSTOMIZATION" },
  { widget: "analytics", visible: true, title: null, label: "Analytics", description: "Track maintenance volume, resolution speeds, space occupancy, and operational metrics.", path: "/app/analytics", category: "CONFIGURATION & CUSTOMIZATION" },
];

function installManagerMock() {
  const calls: { path: string; method: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input));
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ path: url.pathname, method, body });
    const p = url.pathname;
    if (p.endsWith("/auth/me")) {
      return jsonResponse({
        id: 14,
        full_name: "Manager User",
        email: "manager@example.test",
        is_active: true,
        is_platform_admin: false,
        memberships: [{ organization_id: 10, organization_name: "Factory", role: "MANAGER", status: "ACTIVE" }],
      });
    }
    if (p.endsWith("/organizations/me")) {
      return jsonResponse([{
        organization_id: 10,
        organization_name: "Factory",
        organization_slug: "factory",
        organization_type: "RESIDENTIAL",
        organization_is_active: true,
        membership_id: 20,
        role: "MANAGER",
        status: "ACTIVE",
      }]);
    }
    if (p.endsWith("/dashboard/preferences")) {
      return jsonResponse({
        organization_id: 10,
        role: "MANAGER",
        preset: "residential",
        labels: {},
        sections: managerSections,
        organization_sections: managerSections,
        has_personal_preferences: method === "PUT",
      });
    }
    if (p.endsWith("/dashboard")) {
      return jsonResponse({
        organization_id: 10,
        role: "MANAGER",
        preset: "residential",
        labels: {},
        sections: managerSections,
        organization_sections: managerSections,
        has_personal_preferences: false,
      });
    }
    if (p.endsWith("/experience")) {
      const emptyLayout = {
        role: "RESIDENT" as const,
        draft: managerSections,
        published: managerSections,
        version: 1,
        published_at: null,
        has_unpublished_changes: false,
      };
      return jsonResponse({
        organization_type: "RESIDENTIAL",
        preset: "residential",
        labels: {},
        preset_labels: {},
        disabled_features: [],
        layouts: {
          RESIDENT: { ...emptyLayout, role: "RESIDENT" },
          STAFF: { ...emptyLayout, role: "STAFF" },
          MANAGER: { ...emptyLayout, role: "MANAGER" },
        },
        catalog: { presets: [], widgets: [], label_keys: [] },
      });
    }
    if (p.endsWith("/conversations/unread-count")) return jsonResponse({ unread_count: 0 });
    if (p.endsWith("/information/fields")) return jsonResponse([]);
    if (p.endsWith("/information/manage")) {
      return jsonResponse({ manager_widgets: ["maintenance", "spaces", "information", "bookings"] });
    }
    return jsonResponse({ detail: "unmocked" }, 404);
  });
  window.sessionStorage.setItem("harbour.access-token", "manager-dnd-token");
  return calls;
}

describe("Dashboards are managed by Harbour HQ, not by workspace members", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("shows managers an explanation instead of the editor and saves nothing", async () => {
    const calls = installManagerMock();
    window.history.replaceState({}, "", "/app/settings/dashboard");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Dashboards are set up by Harbour" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /my personal/i })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Section-wise personal navigation manager")).not.toBeInTheDocument();
    expect(calls.some((c) => c.method !== "GET" && /experience|preferences/.test(c.path))).toBe(false);
  });

  it("removes the Dashboard & Experience item from the manager menu", async () => {
    installManagerMock();
    window.history.replaceState({}, "", "/app");
    render(<App />);

    const nav = await screen.findByRole("navigation", { name: "Workspace navigation" });
    expect(await within(nav).findByRole("button", { name: /Analytics/ })).toBeInTheDocument();
    expect(within(nav).queryByRole("button", { name: /Dashboard & Experience/ })).not.toBeInTheDocument();
    expect(within(nav).queryByRole("button", { name: /Customize dashboard/ })).not.toBeInTheDocument();
  });

  it("takes people back to their dashboard", async () => {
    const user = userEvent.setup();
    installManagerMock();
    window.history.replaceState({}, "", "/app/settings/dashboard");
    render(<App />);

    await user.click(await screen.findByRole("button", { name: "Back to dashboard" }));
    expect(window.location.pathname).toBe("/app");
  });
});
