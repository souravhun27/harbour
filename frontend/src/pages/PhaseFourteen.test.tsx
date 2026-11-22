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

const sections = [
  { widget: "maintenance", visible: true, title: "Requests", label: "Maintenance", description: "", path: "/app" },
  { widget: "conversations", visible: true, title: "Messages", label: "Conversations", description: "", path: "/app/messages" },
  { widget: "announcements", visible: true, title: "Announcements", label: "Announcements", description: "", path: "/app/announcements" },
];

function install(role: "RESIDENT" | "MANAGER" | "STAFF") {
  const calls: { path: string; method: string; body: unknown }[] = [];
  const summary = {
    id: 5,
    subject: "Heating",
    status: "OPEN",
    unread: false,
    resident_name: "Alex Morgan",
    last_message_at: "2026-01-01T00:00:00Z",
    last_message_preview: "It is cold",
    message_count: 1,
  };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input));
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ path: url.pathname, method, body });
    const p = url.pathname;
    if (p.endsWith("/auth/me")) {
      return jsonResponse({
        id: 7, full_name: "Alex Morgan", email: "alex@example.test", is_active: true, is_platform_admin: false,
        memberships: [{ organization_id: 12, organization_name: "North House", role, status: "ACTIVE" }],
      });
    }
    if (p.endsWith("/organizations/me")) {
      return jsonResponse([{
        organization_id: 12, organization_name: "North House", organization_slug: "north-house",
        organization_type: "RESIDENTIAL", organization_is_active: true, membership_id: 19, role, status: "ACTIVE",
      }]);
    }
    if (p.endsWith("/dashboard/preferences")) return jsonResponse({ organization_id: 12, role, preset: "residential", labels: {}, sections, organization_sections: sections, has_personal_preferences: method === "PUT" });
    if (p.endsWith("/dashboard")) return jsonResponse({ organization_id: 12, role, preset: "residential", labels: {}, sections, organization_sections: sections, has_personal_preferences: false });
    if (p.endsWith("/conversations/unread-count")) return jsonResponse({ unread_count: 2 });
    if (p.endsWith("/conversations/5/messages")) {
      return jsonResponse({ ...summary, messages: [] }, 201);
    }
    if (p.endsWith("/conversations/5")) {
      return jsonResponse({
        ...summary,
        messages: [{ id: 1, body: "It is cold", from_resident: true, sender_name: "Alex Morgan", is_mine: role === "RESIDENT", created_at: "2026-01-01T00:00:00Z" }],
      });
    }
    if (p.endsWith("/conversations") && method === "POST") return jsonResponse({ ...summary, messages: [] }, 201);
    if (p.endsWith("/conversations")) return jsonResponse({ items: [summary], total: 1, unread_count: 2 });
    if (p.endsWith("/information/fields")) return jsonResponse([]);
    if (p.endsWith("/information/manage")) return jsonResponse({ manager_widgets: ["maintenance"] });
    return jsonResponse({ detail: "unmocked" }, 404);
  });
  window.sessionStorage.setItem("harbour.access-token", "phase-fourteen-token");
  return calls;
}

function open(path: string) {
  window.history.replaceState({}, "", path);
  return render(<App />);
}

describe("Phase 14 conversations and dashboard settings", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("lets a resident start a conversation", async () => {
    const user = userEvent.setup();
    const calls = install("RESIDENT");
    open("/app/messages");

    await user.type(await screen.findByLabelText("Subject"), "Heating");
    await user.type(screen.getByLabelText("Message"), "It is cold");
    const form = screen.getByRole("form", { name: "Start a conversation" });
    await user.click(within(form).getByRole("button"));

    await vi.waitFor(() => {
      const post = calls.find((c) => c.method === "POST" && c.path.endsWith("/conversations"));
      expect(post?.body).toEqual({ subject: "Heating", body: "It is cold" });
    });
  });

  it("lets a manager open a thread and reply", async () => {
    const user = userEvent.setup();
    const calls = install("MANAGER");
    open("/app/messages/5");

    expect(await screen.findByRole("heading", { name: "Heating" })).toBeInTheDocument();
    await user.type(screen.getByLabelText("Reply"), "On it");
    await user.click(screen.getByRole("button", { name: "Send reply" }));
    await vi.waitFor(() => {
      const post = calls.find((c) => c.path.endsWith("/conversations/5/messages"));
      expect(post?.body).toEqual({ body: "On it" });
    });
  });

  it("denies staff access to messages", async () => {
    install("STAFF");
    open("/app/messages");
    await screen.findByText(/don.t have access|not available|access/i);
    expect(screen.queryByLabelText("Subject")).not.toBeInTheDocument();
  });

  it("saves a personal dashboard layout", async () => {
    const user = userEvent.setup();
    const calls = install("RESIDENT");
    open("/app/settings/dashboard");

    await user.click(await screen.findByRole("button", { name: "Move Maintenance down" }));
    await user.click(screen.getByRole("button", { name: "Save my layout" }));
    await vi.waitFor(() => {
      const put = calls.find((c) => c.method === "PUT" && c.path.endsWith("/dashboard/preferences"));
      expect(put).toBeTruthy();
    });
  });
});
