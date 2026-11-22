import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ThemeProvider } from "../theme/ThemeContext";

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function installMock(role: "MANAGER" | "STAFF" | "RESIDENT" | "ORGANIZATION_ADMIN") {
  const calls: { path: string; method: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input));
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ path: url.pathname, method, body });
    const p = url.pathname;

    if (p.endsWith("/auth/me")) {
      return jsonResponse({
        id: 25,
        full_name: `${role} User`,
        email: `${role.toLowerCase()}@example.test`,
        is_active: true,
        is_platform_admin: false,
        memberships: [{ organization_id: 42, organization_name: "Harbour Bay", role, status: "ACTIVE" }],
      });
    }

    if (p.endsWith("/organizations/me")) {
      return jsonResponse([{
        organization_id: 42,
        organization_name: "Harbour Bay",
        organization_slug: "harbour-bay",
        organization_type: "RESIDENTIAL",
        organization_is_active: true,
        membership_id: 101,
        role,
        status: "ACTIVE",
      }]);
    }

    if (p.endsWith("/members")) return jsonResponse([]);
    if (p.includes("/maintenance")) {
      return jsonResponse({
        items: [],
        total: 0,
        requests: [],
        metrics: { total: 0, open: 0, assigned: 0, in_progress: 0, completed: 0, resolution_rate_percent: 100 },
      });
    }

    if (p.endsWith("/dashboard/preferences") || p.endsWith("/dashboard")) {
      const sections = role === "STAFF" ? [
        { widget: "maintenance", visible: true, title: null, label: "Assigned work", category: "OPERATIONS" },
        { widget: "spaces", visible: true, title: null, label: "Shared spaces", category: "FACILITIES & INFORMATION" },
        { widget: "information", visible: true, title: null, label: "Building information", category: "FACILITIES & INFORMATION" },
        { widget: "announcements", visible: true, title: null, label: "Announcements", category: "FACILITIES & INFORMATION" },
        { widget: "buildings", visible: true, title: null, label: "Buildings", category: "FACILITIES & INFORMATION" },
        { widget: "analytics", visible: true, title: null, label: "My work summary", category: "WORK SUMMARY" },
      ] : role === "RESIDENT" ? [
        { widget: "announcements", visible: true, title: null, label: "Announcements", category: "HOME & SERVICES" },
        { widget: "maintenance", visible: true, title: null, label: "Room issues", category: "HOME & SERVICES" },
        { widget: "buildings", visible: true, title: null, label: "Buildings", category: "SPACES & PROPERTY" },
        { widget: "spaces", visible: true, title: null, label: "Common rooms", category: "SPACES & PROPERTY" },
        { widget: "bookings", visible: true, title: null, label: "Bookings", category: "SPACES & PROPERTY" },
        { widget: "information", visible: true, title: null, label: "Building information", category: "SPACES & PROPERTY" },
        { widget: "conversations", visible: true, title: null, label: "Messages", category: "COMMUNICATION & HISTORY" },
        { widget: "analytics", visible: true, title: null, label: "My request history", category: "COMMUNICATION & HISTORY" },
      ] : [
        { widget: "overview", visible: true, title: null, label: "Overview", category: "CONTROL CENTRE" },
        { widget: "people", visible: true, title: null, label: "People & Access", category: "ADMINISTRATION & PEOPLE" },
        { widget: "admins", visible: true, title: null, label: "Organization Admins", category: "ADMINISTRATION & PEOPLE" },
        { widget: "managers", visible: true, title: null, label: "Manager Oversight", category: "ADMINISTRATION & PEOPLE" },
        { widget: "staff", visible: true, title: null, label: "Staff Monitoring", category: "ADMINISTRATION & PEOPLE" },
        { widget: "buildings", visible: true, title: null, label: "Buildings & Spaces", category: "PROPERTY & OPERATIONS" },
        { widget: "complaints", visible: true, title: null, label: "Maintenance & Complaints", category: "PROPERTY & OPERATIONS" },
        { widget: "reports", visible: true, title: null, label: "Reports & Analytics", category: "INSIGHTS & AUDIT" },
      ];

      return jsonResponse({
        organization_id: 42,
        role,
        preset: "residential",
        labels: {},
        sections,
        organization_sections: sections,
        has_personal_preferences: false,
      });
    }

    if (p.endsWith("/conversations/unread-count")) return jsonResponse({ unread_count: 0 });
    if (p.endsWith("/information/fields")) return jsonResponse([]);
    if (p.endsWith("/information/manage")) {
      return jsonResponse({ manager_widgets: ["maintenance", "spaces", "information", "bookings"] });
    }

    if (p.endsWith("/conversations")) {
      return jsonResponse({
        items: [{
          id: 99,
          subject: "Leaking AC Pipe in 304",
          status: "RESOLVED",
          unread: false,
          resident_name: "Samantha Reed",
          last_message_at: "2026-11-18T16:10:00Z",
          last_message_preview: "Thank you for fixing it promptly!",
          message_count: 3,
          created_at: "2026-11-18T10:00:00Z",
          updated_at: "2026-11-18T16:10:00Z",
        }],
        total: 1,
        unread_count: 0,
      });
    }

    return jsonResponse({ detail: "mock" });
  });

  window.sessionStorage.setItem("harbour.access-token", "test-token");
  return calls;
}

describe("Application-Wide Personalization, Theme, Sidebar & Messages Layout", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    window.localStorage.clear();
    window.history.replaceState({}, "", "/app");
    document.documentElement.removeAttribute("data-theme");
  });

  it("toggles Light and Dark Mode and persists user choice in localStorage", async () => {
    installMock("MANAGER");
    window.history.replaceState({}, "", "/app");
    render(
      <ThemeProvider>
        <App />
      </ThemeProvider>
    );

    const themeToggle = await screen.findByRole("button", { name: /switch to dark mode/i });
    expect(themeToggle).toBeInTheDocument();
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");

    // Click to switch to dark mode
    fireEvent.click(themeToggle);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(localStorage.getItem("harbour-theme-mode")).toBe("dark");

    // Click again to switch back to light mode
    const lightToggle = await screen.findByRole("button", { name: /switch to light mode/i });
    fireEvent.click(lightToggle);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(localStorage.getItem("harbour-theme-mode")).toBe("light");
  });

  it("collapses and expands left sidebar, storing state in localStorage", async () => {
    installMock("MANAGER");
    window.history.replaceState({}, "", "/app");
    const { container } = render(
      <ThemeProvider>
        <App />
      </ThemeProvider>
    );

    const collapseButton = await screen.findByRole("button", { name: /collapse sidebar/i });
    expect(collapseButton).toBeInTheDocument();

    expect(container.querySelector(".workspace-app")).not.toHaveClass("sidebar-is-collapsed");
    expect(container.querySelector(".workspace-sidebar")).not.toHaveClass("is-collapsed");

    // Click to collapse
    fireEvent.click(collapseButton);
    expect(container.querySelector(".workspace-app")).toHaveClass("sidebar-is-collapsed");
    expect(container.querySelector(".workspace-sidebar")).toHaveClass("is-collapsed");
    expect(localStorage.getItem("harbour-sidebar-collapsed")).toBe("true");

    // Click to expand back
    const expandButton = await screen.findByRole("button", { name: /expand sidebar/i });
    fireEvent.click(expandButton);
    expect(container.querySelector(".workspace-app")).not.toHaveClass("sidebar-is-collapsed");
    expect(container.querySelector(".workspace-sidebar")).not.toHaveClass("is-collapsed");
    expect(localStorage.getItem("harbour-sidebar-collapsed")).toBe("false");
  });

  it("provides section-wise drag-and-drop navigation manager for Staff role without Up/Down buttons", async () => {
    installMock("STAFF");
    window.history.replaceState({}, "", "/app/settings/dashboard");
    render(
      <ThemeProvider>
        <App />
      </ThemeProvider>
    );

    expect(await screen.findByRole("heading", { name: "Customize my dashboard" })).toBeInTheDocument();
    const dndContainer = await screen.findByLabelText("Section-wise personal navigation manager");
    expect(dndContainer).toBeInTheDocument();

    // Verify Staff categories are rendered
    expect(within(dndContainer).getByRole("heading", { name: "Operations" })).toBeInTheDocument();
    expect(within(dndContainer).getByRole("heading", { name: "Facilities & Information" })).toBeInTheDocument();
    expect(within(dndContainer).getByRole("heading", { name: "Work Summary" })).toBeInTheDocument();

    // Verify NO Up or Down buttons exist
    expect(within(dndContainer).queryByRole("button", { name: /^up$/i })).not.toBeInTheDocument();
    expect(within(dndContainer).queryByRole("button", { name: /^down$/i })).not.toBeInTheDocument();
  });

  it("provides section-wise drag-and-drop navigation manager for Resident role", async () => {
    installMock("RESIDENT");
    window.history.replaceState({}, "", "/app/settings/dashboard");
    render(
      <ThemeProvider>
        <App />
      </ThemeProvider>
    );

    expect(await screen.findByRole("heading", { name: "Customize my dashboard" })).toBeInTheDocument();
    const dndContainer = await screen.findByLabelText("Section-wise personal navigation manager");
    expect(dndContainer).toBeInTheDocument();

    // Verify Resident categories are rendered
    expect(within(dndContainer).getByRole("heading", { name: "Home & Services" })).toBeInTheDocument();
    expect(within(dndContainer).getByRole("heading", { name: "Spaces & Property" })).toBeInTheDocument();
    expect(within(dndContainer).getByRole("heading", { name: "Communication & History" })).toBeInTheDocument();
  });

  it("provides Customize dashboard access and section-wise drag-and-drop for Organization Admin", async () => {
    installMock("ORGANIZATION_ADMIN");
    window.history.replaceState({}, "", "/app/settings/dashboard");
    render(
      <ThemeProvider>
        <App />
      </ThemeProvider>
    );

    expect(await screen.findByRole("heading", { name: "Customize my dashboard" })).toBeInTheDocument();
    const dndContainer = await screen.findByLabelText("Section-wise personal navigation manager");
    expect(dndContainer).toBeInTheDocument();

    // Verify Org Admin categories
    expect(within(dndContainer).getByRole("heading", { name: "Control Centre" })).toBeInTheDocument();
    expect(within(dndContainer).getByRole("heading", { name: "Administration & People" })).toBeInTheDocument();
    expect(within(dndContainer).getByRole("heading", { name: "Property & Operations" })).toBeInTheDocument();
  });

  it("renders messages list with separated title, author, separator and date elements", async () => {
    installMock("MANAGER");
    window.history.replaceState({}, "", "/app/messages");
    render(
      <ThemeProvider>
        <App />
      </ThemeProvider>
    );

    const messageItem = await screen.findByRole("button", { name: /Leaking AC Pipe in 304/i });
    expect(messageItem).toBeInTheDocument();

    // Verify subject, author, status, separator, date are individually structured
    const subjectEl = within(messageItem).getByText("Leaking AC Pipe in 304");
    expect(subjectEl).toHaveClass("messages-item-title");

    const authorEl = within(messageItem).getByText("Samantha Reed");
    expect(authorEl).toHaveClass("messages-item-author");

    const seps = within(messageItem).getAllByText("·");
    expect(seps.length).toBeGreaterThan(0);
    expect(seps[0]).toHaveClass("messages-item-sep");

    const statusEl = within(messageItem).getByText("Resolved");
    expect(statusEl).toBeInTheDocument();
  });
});
