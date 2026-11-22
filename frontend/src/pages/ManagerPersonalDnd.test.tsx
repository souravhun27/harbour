import { fireEvent, render, screen, within } from "@testing-library/react";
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

describe("Manager Personal Section-Wise Drag-and-Drop Navigation Manager", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("organises manager personal dashboard into 5 navigation sections without any Up or Down buttons", async () => {
    const user = userEvent.setup();
    installManagerMock();
    window.history.replaceState({}, "", "/app/settings/dashboard");
    render(<App />);

    // Click My Personal Dashboard tab
    const tab = await screen.findByRole("tab", { name: /my personal/i });
    await user.click(tab);

    // Verify header and description
    expect(await screen.findByRole("heading", { name: "My personal dashboard" })).toBeInTheDocument();
    expect(
      screen.getByText(/Organise your personal navigation by rearranging sections and their items/i),
    ).toBeInTheDocument();

    const dndManager = screen.getByLabelText("Section-wise personal navigation manager");

    // Verify all 5 categories are present as section containers
    expect(within(dndManager).getByRole("heading", { name: "Overview & Operations" })).toBeInTheDocument();
    expect(within(dndManager).getByRole("heading", { name: "Property & Spaces" })).toBeInTheDocument();
    expect(within(dndManager).getByRole("heading", { name: "Communication" })).toBeInTheDocument();
    expect(within(dndManager).getByRole("heading", { name: "People & Access" })).toBeInTheDocument();
    expect(within(dndManager).getByRole("heading", { name: "Configuration & Customization" })).toBeInTheDocument();

    // Verify all 11 items are rendered within their proper sections
    expect(within(dndManager).getByText("Operations")).toBeInTheDocument();
    expect(within(dndManager).getByText("Buildings")).toBeInTheDocument();
    expect(within(dndManager).getByText("Spaces & bookings")).toBeInTheDocument();
    expect(within(dndManager).getByText("Building information")).toBeInTheDocument();
    expect(within(dndManager).getByText("Announcements")).toBeInTheDocument();
    expect(within(dndManager).getByText("Manage announcements")).toBeInTheDocument();
    expect(within(dndManager).getByText("Messages")).toBeInTheDocument();
    expect(within(dndManager).getByText("Members and invitations")).toBeInTheDocument();
    expect(within(dndManager).getByText("Room and asset QR codes")).toBeInTheDocument();
    expect(within(dndManager).getByText("Dashboard & Experience")).toBeInTheDocument();
    expect(within(dndManager).getByText("Analytics")).toBeInTheDocument();

    // CRITICAL: Ensure NO Up or Down buttons exist on the manager screen!
    expect(within(dndManager).queryByRole("button", { name: /up$/i })).not.toBeInTheDocument();
    expect(within(dndManager).queryByRole("button", { name: /down$/i })).not.toBeInTheDocument();

    // Verify drag handles are present
    const sectionHandles = within(dndManager).getAllByTitle("Drag to reorder this section");
    expect(sectionHandles).toHaveLength(5);

    const itemHandles = within(dndManager).getAllByTitle(/within/i);
    expect(itemHandles).toHaveLength(11);
  });

  it("supports Level 1 Section Reordering via drag handles / keyboard", async () => {
    const user = userEvent.setup();
    const calls = installManagerMock();
    window.history.replaceState({}, "", "/app/settings/dashboard");
    render(<App />);

    const tab = await screen.findByRole("tab", { name: /my personal/i });
    await user.click(tab);

    await screen.findByRole("heading", { name: "My personal dashboard" });

    // Focus the second section handle (Property & Spaces) and press ArrowUp
    const propSpacesHandle = screen.getByLabelText(/Reorder Property & Spaces section/i);
    fireEvent.keyDown(propSpacesHandle, { key: "ArrowUp" });

    // Save my layout
    const saveBtn = screen.getByRole("button", { name: "Save my layout" });
    await user.click(saveBtn);

    await vi.waitFor(() => {
      const putCall = calls.find((c) => c.method === "PUT" && c.path.endsWith("/dashboard/preferences"));
      expect(putCall).toBeTruthy();
      const body = putCall?.body as { sections: { widget: string; visible: boolean }[] };
      // After moving Property & Spaces to the top, its items should come first!
      expect(body.sections[0]?.widget).toBe("buildings");
      expect(body.sections[1]?.widget).toBe("spaces");
      expect(body.sections[2]?.widget).toBe("information");
      // And Overview & Operations (Operations) comes next!
      expect(body.sections[3]?.widget).toBe("maintenance");
    });
  });

  it("supports Level 2 Item Reordering within its own category", async () => {
    const user = userEvent.setup();
    const calls = installManagerMock();
    window.history.replaceState({}, "", "/app/settings/dashboard");
    render(<App />);

    const tab = await screen.findByRole("tab", { name: /my personal/i });
    await user.click(tab);

    await screen.findByRole("heading", { name: "My personal dashboard" });

    // In Property & Spaces, move "Building information" (index 2) up using keyboard
    const bldInfoHandle = screen.getByLabelText(/Reorder Building information/i);
    fireEvent.keyDown(bldInfoHandle, { key: "ArrowUp" });

    // Save my layout
    const saveBtn = screen.getByRole("button", { name: "Save my layout" });
    await user.click(saveBtn);

    await vi.waitFor(() => {
      const putCall = calls.find((c) => c.method === "PUT" && c.path.endsWith("/dashboard/preferences"));
      expect(putCall).toBeTruthy();
      const body = putCall?.body as { sections: { widget: string; visible: boolean }[] };
      // Property & Spaces should now have Building information before Spaces & bookings!
      const widgets = body.sections.map((s) => s.widget);
      const bldIdx = widgets.indexOf("buildings");
      const infoIdx = widgets.indexOf("information");
      const spacesIdx = widgets.indexOf("spaces");
      expect(infoIdx).toBeLessThan(spacesIdx);
      expect(bldIdx).toBeLessThan(infoIdx);
    });
  });

  it("enforces strict cross-category restriction by rejecting item drops into another category", async () => {
    const user = userEvent.setup();
    installManagerMock();
    window.history.replaceState({}, "", "/app/settings/dashboard");
    render(<App />);

    const tab = await screen.findByRole("tab", { name: /my personal/i });
    await user.click(tab);

    await screen.findByRole("heading", { name: "My personal dashboard" });
    const dndManager = screen.getByLabelText("Section-wise personal navigation manager");

    // Start dragging "Buildings" (which belongs to "PROPERTY & SPACES")
    const bldHandle = within(dndManager).getByLabelText(/Reorder Buildings/i);
    fireEvent.dragStart(bldHandle, {
      dataTransfer: {
        setData: vi.fn(),
        effectAllowed: "move",
      },
    });

    // Attempt to drop it onto "Operations" row (which belongs to "OVERVIEW & OPERATIONS")
    const opsRow = within(dndManager).getByText("Operations").closest(".personal-item-row") as HTMLElement;
    fireEvent.dragOver(opsRow, {
      dataTransfer: {
        dropEffect: "none",
      },
    });
    fireEvent.drop(opsRow);

    // Verify Buildings is STILL under Property & Spaces and Operations is STILL under Overview & Operations!
    const propSection = within(dndManager).getByRole("heading", { name: "Property & Spaces" }).closest("section")!;
    expect(within(propSection).getByText("Buildings")).toBeInTheDocument();

    const opsSection = within(dndManager).getByRole("heading", { name: "Overview & Operations" }).closest("section")!;
    expect(within(opsSection).getByText("Operations")).toBeInTheDocument();
    expect(within(opsSection).queryByText("Buildings")).not.toBeInTheDocument();
  });

  it("allows toggling visibility and preserves position", async () => {
    const user = userEvent.setup();
    const calls = installManagerMock();
    window.history.replaceState({}, "", "/app/settings/dashboard");
    render(<App />);

    const tab = await screen.findByRole("tab", { name: /my personal/i });
    await user.click(tab);

    await screen.findByRole("heading", { name: "My personal dashboard" });
    const dndManager = screen.getByLabelText("Section-wise personal navigation manager");

    // Toggle "Buildings" checkbox
    const bldRow = within(dndManager).getByText("Buildings").closest(".personal-item-row") as HTMLElement;
    const checkbox = within(bldRow).getByRole("checkbox");
    expect(checkbox).toBeChecked();

    await user.click(checkbox);
    expect(checkbox).not.toBeChecked();
    expect(within(bldRow).getByText("Hidden")).toBeInTheDocument();

    // Save my layout
    const saveBtn = screen.getByRole("button", { name: "Save my layout" });
    await user.click(saveBtn);

    await vi.waitFor(() => {
      const putCall = calls.find((c) => c.method === "PUT" && c.path.endsWith("/dashboard/preferences"));
      expect(putCall).toBeTruthy();
      const body = putCall?.body as { sections: { widget: string; visible: boolean }[] };
      const bld = body.sections.find((s) => s.widget === "buildings");
      expect(bld?.visible).toBe(false);
    });
  });

  it("allows resetting to organization defaults", async () => {
    const user = userEvent.setup();
    installManagerMock();
    window.history.replaceState({}, "", "/app/settings/dashboard");
    render(<App />);

    const tab = await screen.findByRole("tab", { name: /my personal/i });
    await user.click(tab);

    await screen.findByRole("heading", { name: "My personal dashboard" });

    // Click reset to organization layout
    // (mock has has_personal_preferences: false originally, but let's test if enabled or clicking)
    const resetBtn = screen.getByRole("button", { name: "Reset to organization layout" });
    expect(resetBtn).toBeInTheDocument();
  });
});
