import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AnnouncementWorkspace } from "./AnnouncementWorkspace";
import type { Announcement } from "../types/api";

const { getAccessToken, invalidateSession } = vi.hoisted(() => ({
  getAccessToken: vi.fn(() => "announcement-test-token"),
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

function announcement(overrides: Partial<Announcement> = {}): Announcement {
  return {
    id: 14,
    organization_id: 12,
    title: "Community garden update",
    body: "The garden opens this weekend.",
    category: "EVENT",
    audience: "ALL",
    status: "DRAFT",
    is_pinned: false,
    created_by_name: "Morgan Manager",
    created_at: "2026-10-20T12:00:00Z",
    updated_at: "2026-10-20T12:00:00Z",
    published_at: null,
    expires_at: null,
    ...overrides,
  };
}

function announcementList(items: Announcement[]) {
  return { items, total: items.length, limit: 20, offset: 0 };
}

describe("AnnouncementWorkspace", () => {
  beforeEach(() => {
    invalidateSession.mockClear();
  });

  it("creates and previews a manager draft using the API", async () => {
    const user = userEvent.setup();
    let items: Announcement[] = [];
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = new URL(String(input));
      if (url.pathname.endsWith("/announcements/manage") && init?.method !== "POST") {
        return jsonResponse(announcementList(items));
      }
      if (url.pathname.endsWith("/announcements") && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as Partial<Announcement>;
        const created = announcement({
          title: body.title,
          body: body.body,
          audience: body.audience,
          category: body.category,
          is_pinned: body.is_pinned,
        });
        items = [created];
        return jsonResponse(created, 201);
      }
      return jsonResponse({ detail: "Unexpected request" }, 404);
    });
    render(
      <AnnouncementWorkspace
        organizationId={12}
        role="MANAGER"
        mode="manage"
        navigate={vi.fn()}
      />,
    );

    await screen.findByText("No announcements yet");
    await user.type(screen.getByLabelText("Title"), "Community garden update");
    await user.type(screen.getByLabelText("Message"), "The garden opens this weekend.");
    await user.click(screen.getByRole("button", { name: "Preview" }));
    expect(screen.getByRole("article").querySelector("p")).toHaveTextContent("The garden opens this weekend.");
    await user.click(screen.getByRole("button", { name: "Save draft" }));

    await screen.findByText("Draft saved.");
    expect(screen.getByText("Your announcements")).toBeInTheDocument();
    expect(screen.getByText("Community garden update")).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/organizations/12/announcements"),
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({
          Authorization: "Bearer announcement-test-token",
        }),
      }),
    );
  });

  it("shows empty, error, and manager-only states", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = new URL(String(input));
      if (url.pathname.endsWith("/announcements")) {
        if (url.searchParams.get("category") === "SAFETY") {
          return jsonResponse({ detail: "Temporary failure" }, 503);
        }
        return jsonResponse(announcementList([]));
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    const view = render(
      <AnnouncementWorkspace
        organizationId={12}
        role="RESIDENT"
        mode="feed"
        navigate={vi.fn()}
      />,
    );
    await screen.findByText("You’re all caught up");
    await userEvent.setup().selectOptions(screen.getByLabelText("Category"), "SAFETY");
    await screen.findByText("Announcements could not be loaded");
    expect(screen.getByText("Harbour couldn’t respond just now. Please try again shortly.")).toBeInTheDocument();
    view.unmount();

    render(
      <AnnouncementWorkspace
        organizationId={12}
        role="RESIDENT"
        mode="manage"
        navigate={vi.fn()}
      />,
    );
    expect(screen.getByText("Manager access required")).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it("loads and displays a published announcement detail", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse(announcement({ status: "PUBLISHED", published_at: "2026-10-20T12:00:00Z" })),
    );
    render(
      <AnnouncementWorkspace
        organizationId={12}
        role="RESIDENT"
        mode="detail"
        announcementId={14}
        navigate={vi.fn()}
      />,
    );
    expect(await screen.findByRole("heading", { name: "Community garden update" })).toBeInTheDocument();
    expect(screen.getByText("Posted by Morgan Manager")).toBeInTheDocument();
  });
});
