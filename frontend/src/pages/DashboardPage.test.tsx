import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type {
  MaintenanceRequestSummary,
  OrganizationAccessMembership,
  OrganizationSummary,
  RequestStatus,
  UserProfile,
} from "../types/api";

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeMembership(
  role: OrganizationAccessMembership["role"],
  organizationId = 12,
  organizationName = "North House",
): OrganizationAccessMembership {
  return {
    organization_id: organizationId,
    organization_name: organizationName,
    organization_slug: organizationName.toLowerCase().replaceAll(" ", "-"),
    organization_type: "HOSTEL",
    organization_is_active: true,
    membership_id: organizationId + 10,
    role,
    status: "ACTIVE",
  };
}

function makeProfile(
  role: OrganizationAccessMembership["role"] | null,
  isPlatformAdmin = false,
): UserProfile {
  return {
    id: 7,
    full_name: "Alex Morgan",
    email: "alex@example.test",
    is_active: true,
    is_platform_admin: isPlatformAdmin,
    memberships: role
      ? [{
          organization_id: 12,
          organization_name: "North House",
          role,
          status: "ACTIVE",
        }]
      : [],
  };
}

function makeRequest(organizationId: number): MaintenanceRequestSummary {
  return {
    id: organizationId * 100,
    organization_id: organizationId,
    created_by: 7,
    room_id: 4,
    asset_id: null,
    title: `Request for organization ${organizationId}`,
    description: "A development fixture request.",
    category: "PLUMBING",
    priority: "MEDIUM",
    status: "OPEN",
    completed_at: null,
    created_at: "2026-02-01T10:00:00Z",
    updated_at: "2026-02-01T10:00:00Z",
    current_assignment: null,
  };
}

const statusTotals: Record<RequestStatus, number> = {
  OPEN: 2,
  ASSIGNED: 1,
  IN_PROGRESS: 3,
  ON_HOLD: 1,
  COMPLETED: 4,
  CANCELLED: 1,
};

function organization(id: number): OrganizationSummary {
  return {
    id,
    name: `Harbour organization ${id}`,
    slug: `harbour-organization-${id}`,
    organization_type: "RESIDENTIAL",
    is_active: id % 2 === 0,
    settings: {
      timezone: "UTC",
      default_language: "en",
      contact_email: null,
    },
    member_count: id + 2,
    active_manager_count: 1,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
}

function installApi({
  profile,
  memberships,
  emptyRequests = false,
  failFirstOpen = false,
  expireOnRequests = false,
}: {
  profile: UserProfile;
  memberships: OrganizationAccessMembership[];
  emptyRequests?: boolean;
  failFirstOpen?: boolean;
  expireOnRequests?: boolean;
}) {
  window.sessionStorage.setItem("harbour.access-token", "dashboard-test-token");
  let shouldFailOpen = failFirstOpen;
  let shouldExpire = expireOnRequests;
  const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = new URL(String(input));
    if (url.pathname.endsWith("/auth/me")) return jsonResponse(profile);
    if (url.pathname.endsWith("/organizations/me")) return jsonResponse(memberships);
    if (url.pathname.endsWith("/members")) {
      return jsonResponse([{
        id: 31,
        user_id: 32,
        full_name: "Morgan Staff",
        email: "morgan@example.test",
        user_is_active: true,
        role: "STAFF",
        status: "ACTIVE",
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      }]);
    }
    if (url.pathname.endsWith("/admin/organizations")) {
      const offset = Number(url.searchParams.get("offset") ?? 0);
      const items = offset === 0
        ? Array.from({ length: 20 }, (_, index) => organization(index + 1))
        : [organization(21)];
      return jsonResponse({
        items,
        total: 21,
        limit: 20,
        offset,
      });
    }
    if (url.pathname.includes("/qr-codes/resolve/")) {
      return jsonResponse({
        organization_id: 12,
        organization_name: "North House",
        target_type: "ROOM",
        target_id: 4,
        label: "Laundry room",
        detail: "Laundry",
      });
    }
    if (url.pathname.endsWith("/attachments")) {
      return jsonResponse({
        items: [],
        total: 0,
        limit: 50,
        offset: 0,
        max_per_request: 10,
        max_file_bytes: 10 * 1024 * 1024,
      });
    }
    if (url.pathname.includes("/maintenance-requests")) {
      if (shouldExpire) {
        shouldExpire = false;
        return jsonResponse({ detail: "Unauthorized" }, 401);
      }
      if (shouldFailOpen) {
        shouldFailOpen = false;
        return jsonResponse({ detail: "Temporary request failure" }, 503);
      }
      const organizationId = Number(url.pathname.split("/")[4]);
      const status = url.searchParams.get("status") as RequestStatus | null;
      const priority = url.searchParams.get("priority");
      const emptyItems = emptyRequests ? [] : [makeRequest(organizationId)];
      return jsonResponse({
        items: ["8", "10", "15"].includes(url.searchParams.get("limit") ?? "") ? emptyItems : [],
        total: emptyRequests
          ? 0
          : status
            ? statusTotals[status]
            : priority === "HIGH"
              ? 2
              : priority === "URGENT"
                ? 1
                : 12,
        limit: Number(url.searchParams.get("limit") ?? 10),
        offset: Number(url.searchParams.get("offset") ?? 0),
      });
    }
    throw new Error(`Unexpected API request: ${url.pathname}`);
  });

  return fetchSpy;
}

function openDashboard(path: string) {
  window.history.replaceState({}, "", path);
  return render(<App />);
}

describe("role-based dashboards", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it.each([
    ["resident", "RESIDENT", "/app/resident", "Your home, in view.", "Your maintenance requests"],
    ["staff", "STAFF", "/app/staff", "Your work, in view.", "Work assigned to you"],
  ] as const)("loads the %s dashboard from organization-scoped data", async (
    _name,
    role,
    path,
    heading,
    panelTitle,
  ) => {
    const fetchSpy = installApi({
      profile: makeProfile(role),
      memberships: [makeMembership(role)],
    });
    openDashboard(path);

    expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: panelTitle })).toBeInTheDocument();
    expect(screen.getByText("Request for organization 12")).toBeInTheDocument();
    const requestCalls = fetchSpy.mock.calls
      .map(([input]) => new URL(String(input)))
      .filter((url) => url.pathname.includes("/maintenance-requests"));
    expect(requestCalls.length).toBeGreaterThan(0);
    expect(requestCalls.every((url) => url.pathname.startsWith("/api/v1/organizations/12/"))).toBe(true);
    if (role === "STAFF") {
      expect(screen.getByText(/restricted to your staff membership/i)).toBeInTheDocument();
      expect(requestCalls.every((url) => url.searchParams.get("limit") === "15")).toBe(true);
      expect(requestCalls.some((url) => url.searchParams.has("status"))).toBe(false);
      expect(requestCalls.some((url) => url.searchParams.get("assignment_scope") === "active")).toBe(true);
    }
  });

  it("loads and retries the manager maintenance queue", async () => {
    const user = userEvent.setup();
    const fetchSpy = installApi({
      profile: makeProfile("MANAGER"),
      memberships: [makeMembership("MANAGER")],
      failFirstOpen: true,
    });
    openDashboard("/app/manager");

    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn’t load this work queue.");
    await user.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("heading", { name: "Maintenance work, in focus." })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Maintenance queue" })).toBeInTheDocument();
    expect(screen.getByText("12 requests match these filters")).toBeInTheDocument();
    expect(fetchSpy.mock.calls.some(([input]) => String(input).endsWith("/members"))).toBe(true);
  });

  it("changes organization and discards the previous organization's dashboard data", async () => {
    const user = userEvent.setup();
    installApi({
      profile: makeProfile("MANAGER"),
      memberships: [
        makeMembership("MANAGER", 12, "North House"),
        makeMembership("MANAGER", 18, "South House"),
      ],
    });
    openDashboard("/app");

    expect(await screen.findByText("Request for organization 12")).toBeInTheDocument();
    await user.selectOptions(screen.getByRole("combobox", { name: "Active organization" }), "18");

    expect(await screen.findByText("Request for organization 18")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("Request for organization 12")).not.toBeInTheDocument());
    expect(screen.getByRole("heading", { name: "Maintenance work, in focus." })).toBeInTheDocument();
  });

  it("renders an honest empty state when the API returns no requests", async () => {
    const user = userEvent.setup();
    installApi({
      profile: makeProfile("RESIDENT"),
      memberships: [makeMembership("RESIDENT")],
      emptyRequests: true,
    });
    openDashboard("/app/resident");

    expect(await screen.findByText("Nothing to follow just yet")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "New maintenance request" }));
    expect(screen.getByRole("heading", { name: "Report a maintenance issue" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit request" })).toBeInTheDocument();
  });

  it("does not call the platform admin API for an organization manager", async () => {
    const fetchSpy = installApi({
      profile: makeProfile("MANAGER"),
      memberships: [makeMembership("MANAGER")],
    });
    openDashboard("/app/platform");

    expect(await screen.findByRole("alert")).toHaveTextContent("This dashboard isn’t available to this account");
    expect(fetchSpy.mock.calls.some(([input]) => String(input).includes("/admin/organizations"))).toBe(false);
  });

  it("denies a role route that does not match the active organization membership", async () => {
    const fetchSpy = installApi({
      profile: makeProfile("RESIDENT"),
      memberships: [makeMembership("RESIDENT")],
    });
    openDashboard("/app/manager");

    expect(await screen.findByRole("alert")).toHaveTextContent("This dashboard isn’t available to this account");
    expect(fetchSpy.mock.calls.some(([input]) => String(input).includes("/maintenance-requests"))).toBe(false);
  });

  it("expires a session after an API 401 instead of keeping protected dashboard data", async () => {
    installApi({
      profile: makeProfile("RESIDENT"),
      memberships: [makeMembership("RESIDENT")],
      expireOnRequests: true,
    });
    openDashboard("/app/resident");

    expect(await screen.findByRole("heading", { name: "Sign in to Harbour" })).toBeInTheDocument();
    expect(window.sessionStorage.getItem("harbour.access-token")).toBeNull();
    expect(screen.queryByText("Request for organization 12")).not.toBeInTheDocument();
  });
});
