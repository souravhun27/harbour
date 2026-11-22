import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NotificationCenter } from "./NotificationCenter";

const { getAccessToken, invalidateSession } = vi.hoisted(() => ({
  getAccessToken: vi.fn(() => "notification-test-token"),
  invalidateSession: vi.fn(),
}));
vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({
    getAccessToken,
    invalidateSession,
  }),
}));

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function notification(overrides: Record<string, unknown> = {}) {
  return {
    id: 91,
    notification_type: "ANNOUNCEMENT_PUBLISHED",
    title: "New announcement",
    message: "Water service update",
    read_at: null,
    created_at: "2026-10-20T12:00:00Z",
    resource_type: "ANNOUNCEMENT",
    resource_id: 14,
    destination: "/app/announcements/14",
    ...overrides,
  };
}

describe("NotificationCenter", () => {
  beforeEach(() => invalidateSession.mockClear());

  it("shows the backend unread count and marks all notifications read", async () => {
    const user = userEvent.setup();
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = new URL(String(input));
      if (url.pathname.endsWith("/unread-count")) {
        return jsonResponse({ unread_count: 2 });
      }
      if (url.pathname.endsWith("/notifications/read-all")) {
        return jsonResponse({ updated_count: 2 });
      }
      if (url.pathname.endsWith("/notifications")) {
        return jsonResponse({
          items: [
            notification(),
            notification({ id: 92, title: "Maintenance update", message: "Check the notice board" }),
          ],
          total: 2,
          limit: 8,
          offset: 0,
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    });
    render(<NotificationCenter organizationId={12} navigate={vi.fn()} />);

    const trigger = await screen.findByRole("button", {
      name: "Notifications, 2 unread",
    });
    await user.click(trigger);
    expect(await screen.findByText("Water service update")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Mark all as read" }));
    expect(await screen.findByText("0 unread")).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/organizations/12/notifications/read-all"),
      expect.objectContaining({ method: "POST" }),
    );
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Notification center" })).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("marks one item read and navigates only to its safe internal route", async () => {
    const user = userEvent.setup();
    const navigate = vi.fn();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = new URL(String(input));
      if (url.pathname.endsWith("/unread-count")) {
        return jsonResponse({ unread_count: 1 });
      }
      if (url.pathname.endsWith("/notifications/91/read")) {
        return jsonResponse(notification({ read_at: "2026-10-20T12:05:00Z" }));
      }
      if (url.pathname.endsWith("/notifications")) {
        return jsonResponse({
          items: [notification()],
          total: 1,
          limit: 8,
          offset: 0,
        });
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    });
    render(<NotificationCenter organizationId={12} navigate={navigate} />);
    await user.click(await screen.findByRole("button", { name: "Notifications, 1 unread" }));
    await user.click(await screen.findByRole("button", { name: /New announcement/ }));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/app/announcements/14"));
  });

  it("shows an error when the backend notification feed is unavailable", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = new URL(String(input));
      if (url.pathname.endsWith("/unread-count")) {
        return jsonResponse({ unread_count: 0 });
      }
      if (url.pathname.endsWith("/notifications")) {
        return jsonResponse({ detail: "Temporary failure" }, 503);
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    });
    render(<NotificationCenter organizationId={12} navigate={vi.fn()} />);
    await user.click(await screen.findByRole("button", { name: "Notifications, 0 unread" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Harbour couldn’t respond just now.");
  });
});
