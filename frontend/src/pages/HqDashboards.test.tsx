import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DashboardSettingsPage } from "./DashboardSettingsPage";

const auth = vi.hoisted(() => ({
  getAccessToken: () => "hq-token",
  invalidateSession: () => undefined,
}));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
}

const sections = [
  { widget: "maintenance", visible: true, title: null, label: "Room issues", description: "", path: "/app", category: "HOME & SERVICES" },
  { widget: "announcements", visible: true, title: null, label: "Announcements", description: "", path: "/app/announcements", category: "HOME & SERVICES" },
];

function experience() {
  const layout = { draft: sections, published: sections, version: 1, published_at: null, has_unpublished_changes: false };
  return {
    organization_type: "RESIDENTIAL",
    preset: "residential",
    labels: {},
    preset_labels: {},
    disabled_features: [],
    layouts: { RESIDENT: layout, STAFF: layout, MANAGER: layout, ORGANIZATION_ADMIN: layout },
    catalog: { presets: [], widgets: [], label_keys: [] },
  };
}

afterEach(() => vi.restoreAllMocks());

describe("Harbour HQ dashboard editor", () => {
  it("loads and publishes through the HQ platform API, with no personal tab", async () => {
    const user = userEvent.setup();
    const calls: { path: string; method: string }[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const path = new URL(String(input)).pathname;
      calls.push({ path, method: init?.method ?? "GET" });
      return jsonResponse(experience());
    });

    render(<DashboardSettingsPage organizationId={10} role="MANAGER" onChanged={() => undefined} hq />);

    expect(await screen.findByRole("heading", { name: "Dashboard setup" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /my personal/i })).not.toBeInTheDocument();
    await waitFor(() => expect(calls[0]?.path).toBe("/api/v1/platform/organizations/10/experience"));

    const publish = await screen.findByRole("button", { name: "Publish to residents" });
    await user.click(publish);
    await waitFor(() =>
      expect(calls.some((c) => c.method === "POST" && c.path === "/api/v1/platform/organizations/10/experience/layouts/RESIDENT/publish")).toBe(true),
    );
    expect(calls.every((c) => c.path.startsWith("/api/v1/platform/"))).toBe(true);
  });
});
