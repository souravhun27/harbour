import type { ReactElement } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { MembersPage } from "./MembersPage";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const member = (id: number, name: string, role: string, area: string | null) => ({
  id, user_id: id + 100, full_name: name, email: `${id}@s.test`, user_is_active: true, role, status: "ACTIVE",
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", position_key: null, position_label: null, area_label: area,
});

const members = {
  items: [
    member(21, "Ramesh Yadav", "STAFF", "Whole organization"),
    member(22, "Priya Nair", "MANAGER", "Tower A"),
    member(23, "Ananya Gupta", "RESIDENT", null),
  ],
  total: 3, page: 1, page_size: 10,
};

function install(myArea = { scoped: true, whole_organization: false, label: "Tower A" }) {
  window.sessionStorage.setItem("harbour.access-token", "t");
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const path = new URL(String(input), "http://localhost").pathname;
    const method = init?.method ?? "GET";
    if (path.endsWith("/auth/me")) return json({ id: 1, full_name: "Me", email: "me@s.test", is_active: true, is_platform_admin: false, memberships: [] });
    if (path.endsWith("/organizations/7/my-area")) return json({ membership_id: 1, role: "MANAGER", building_ids: [], floor_ids: [], common_areas: false, ...myArea });
    if (path.endsWith("/organizations/7/area-options")) {
      return json({
        can_give_whole_organization: false,
        can_give_common_areas: false,
        buildings: [{ id: 5, name: "Tower A", selectable: true, floors: [{ id: 51, label: "Floor 1" }, { id: 52, label: "Floor 2" }] }],
      });
    }
    if (path.endsWith("/organizations/7/members/21/area") && method === "PUT") {
      return json({ membership_id: 21, role: "STAFF", scoped: true, whole_organization: false, common_areas: false, building_ids: [], floor_ids: [52], label: "Tower A · Floor 2", jobs_returned_to_queue: [9, 10] });
    }
    if (path.endsWith("/organizations/7/members/21/area")) {
      return json({ membership_id: 21, role: "STAFF", scoped: true, whole_organization: true, common_areas: false, building_ids: [], floor_ids: [], label: "Whole organization" });
    }
    if (path.endsWith("/organizations/7/positions")) return json({ detail: "no" }, 403);
    if (path.endsWith("/organizations/7/invitations")) return json({ items: [], total: 0, page: 1, page_size: 10 });
    if (path.includes("/organizations/7/members")) return json(members);
    return json({ detail: "Not found" }, 404);
  });
}

function withAuth(node: ReactElement) {
  return render(<AuthProvider>{node}</AuthProvider>);
}

describe("v2 working areas", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it("shows areas and the manager's own area; managers can change staff areas only", async () => {
    install();
    withAuth(<MembersPage organizationId={7} currentUserId={1} viewerRole="MANAGER" />);
    expect(await screen.findByText("Tower A", { selector: "strong" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Change area for Ramesh Yadav" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change area for Priya Nair" })).not.toBeInTheDocument();
    const residentRow = screen.getByText("Ananya Gupta").closest("tr");
    expect(within(residentRow as HTMLElement).getByLabelText("Not area-limited")).toBeInTheDocument();
  });

  it("only offers the editor's own area and reports jobs returned to the queue", async () => {
    const fetchSpy = install();
    const user = userEvent.setup();
    withAuth(<MembersPage organizationId={7} currentUserId={1} viewerRole="MANAGER" />);
    await user.click(await screen.findByRole("button", { name: "Change area for Ramesh Yadav" }));
    const dialog = await screen.findByRole("dialog", { name: "Working area for Ramesh Yadav" });
    expect(within(dialog).queryByText("Whole organization")).not.toBeInTheDocument();
    expect(within(dialog).queryByText(/Common areas/)).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole("checkbox", { name: "Floor 2" }));
    await user.click(within(dialog).getByRole("button", { name: "Save area" }));
    expect(await screen.findByText(/now works on: Tower A · Floor 2\. 2 open jobs/)).toBeInTheDocument();
    const put = fetchSpy.mock.calls.find(([input, init]) => String(input).endsWith("/members/21/area") && init?.method === "PUT");
    expect(put && JSON.parse(String(put[1]?.body))).toEqual({ whole_organization: false, common_areas: false, building_ids: [], floor_ids: [52] });
  });

  it("lets co-admins change a manager's area", async () => {
    install({ scoped: false, whole_organization: true, label: "Whole organization" });
    withAuth(<MembersPage organizationId={7} currentUserId={1} viewerRole="ORGANIZATION_ADMIN" />);
    expect(await screen.findByRole("button", { name: "Change area for Priya Nair" })).toBeInTheDocument();
    expect(screen.queryByText(/Your working area/)).not.toBeInTheDocument();
  });
});
