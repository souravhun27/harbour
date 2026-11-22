import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { RoomOnCallPage } from "./RoomOnCallPage";
import type { RoomOnCallView } from "../types/api";

const { getAccessToken, invalidateSession } = vi.hoisted(() => ({
  getAccessToken: vi.fn(() => "test-jwt-token"),
  invalidateSession: vi.fn(),
}));

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({
    getAccessToken,
    invalidateSession,
  }),
}));

function mockRoomData(): RoomOnCallView {
  return {
    room_id: 101,
    organization_id: 1,
    name: "Room 305",
    room_type: "ACCOMMODATION",
    description: "Executive double studio room",
    capacity: 2,
    is_active: true,
    is_bookable: true,
    amenities: ["Air Conditioning", "WiFi", "Ensuite Bathroom"],
    hierarchy: {
      building_id: 10,
      building_name: "Tower A",
      block_id: 20,
      block_name: "North Wing",
      floor_id: 30,
      floor_number: 3,
      floor_label: "Floor 3",
      path: "Tower A → North Wing → Floor 3 → Room 305",
    },
    open_complaints: [
      {
        id: 501,
        organization_id: 1,
        created_by: 2,
        room_id: 101,
        asset_id: null,
        title: "Room 305 Maintenance",
        description: "Multiple issues reported by resident.",
        category: "GENERAL",
        priority: "HIGH",
        status: "IN_PROGRESS",
        completed_at: null,
        created_at: "2026-11-01T10:00:00Z",
        updated_at: "2026-11-01T11:00:00Z",
        current_assignment: {
          id: 1,
          staff_membership_id: 5,
          staff_name: "Alex Staff",
          assigned_at: "2026-11-01T10:30:00Z",
          accepted_at: null,
        },
        issue_count: 2,
        resolved_issue_count: 0,
        assignment_history: [],
        work_notes: [],
        status_history: [],
        issues: [
          {
            id: 1001,
            maintenance_request_id: 501,
            title: "Ceiling light is not working",
            description: "Main fixture blinks and turns off",
            category: "ELECTRICAL",
            priority: "HIGH",
            status: "OPEN",
            resolved_at: null,
            resolved_by_user_id: null,
            resolved_by_name: null,
            resolution_notes: null,
            created_at: "2026-11-01T10:00:00Z",
            updated_at: "2026-11-01T10:00:00Z",
          },
          {
            id: 1002,
            maintenance_request_id: 501,
            title: "Water tap is leaking",
            description: "Bathroom sink tap dripping constantly",
            category: "PLUMBING",
            priority: "MEDIUM",
            status: "OPEN",
            resolved_at: null,
            resolved_by_user_id: null,
            resolved_by_name: null,
            resolution_notes: null,
            created_at: "2026-11-01T10:00:00Z",
            updated_at: "2026-11-01T10:00:00Z",
          },
        ],
      },
    ],
    complaint_history: [
      {
        id: 401,
        organization_id: 1,
        created_by: 2,
        room_id: 101,
        asset_id: null,
        title: "Door lock damaged",
        description: "Keycard reader was uncalibrated",
        category: "SECURITY",
        priority: "MEDIUM",
        status: "COMPLETED",
        completed_at: "2026-10-25T14:00:00Z",
        created_at: "2026-10-25T09:00:00Z",
        updated_at: "2026-10-25T14:00:00Z",
        current_assignment: null,
        issue_count: 1,
        resolved_issue_count: 1,
        assignment_history: [],
        work_notes: [],
        status_history: [],
        issues: [
          {
            id: 901,
            maintenance_request_id: 401,
            title: "Card reader battery dead",
            description: "Replace lithium cells",
            category: "SECURITY",
            priority: "MEDIUM",
            status: "COMPLETED",
            resolved_at: "2026-10-25T14:00:00Z",
            resolved_by_user_id: 3,
            resolved_by_name: "Sam Tech",
            resolution_notes: "Replaced CR123A battery pack",
            created_at: "2026-10-25T09:00:00Z",
            updated_at: "2026-10-25T14:00:00Z",
          },
        ],
      },
    ],
    assigned_staff_names: ["Alex Staff"],
  };
}

describe("RoomOnCallPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders room details, hierarchy breadcrumbs, and open complaints", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (info) => {
      const url = String(info);
      if (url.includes("/rooms/101/on-call")) {
        return new Response(JSON.stringify(mockRoomData()), { status: 200 });
      }
      return new Response("Not Found", { status: 404 });
    });

    render(<RoomOnCallPage organizationId={1} roomId={101} role="STAFF" />);

    expect(screen.getByText("Loading room on-call information...")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });

    expect(screen.getByText("Tower A → North Wing → Floor 3 → Room 305")).toBeInTheDocument();
    expect(screen.getByText("OPERATIONAL")).toBeInTheDocument();
    expect(screen.getByText("Alex Staff")).toBeInTheDocument();
    expect(screen.getByText("Ceiling light is not working")).toBeInTheDocument();
    expect(screen.getByText("Water tap is leaking")).toBeInTheDocument();
  });

  it("allows switching to complaint history tab", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (info) => {
      const url = String(info);
      if (url.includes("/rooms/101/on-call")) {
        return new Response(JSON.stringify(mockRoomData()), { status: 200 });
      }
      return new Response("Not Found", { status: 404 });
    });

    const user = userEvent.setup();
    render(<RoomOnCallPage organizationId={1} roomId={101} role="MANAGER" />);

    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });

    const historyTab = screen.getByRole("button", { name: /Complaint History/i });
    await user.click(historyTab);

    expect(screen.getByText("Door lock damaged")).toBeInTheDocument();
    expect(screen.getByText("Card reader battery dead")).toBeInTheDocument();
    expect(screen.getByText(/Replaced CR123A battery pack/i)).toBeInTheDocument();
  });

  it("allows staff to resolve an open issue with notes", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (info) => {
      const url = String(info);
      if (url.includes("/rooms/101/on-call")) {
        return new Response(JSON.stringify(mockRoomData()), { status: 200 });
      }
      if (url.includes("/issues/1001/resolve")) {
        return new Response(
          JSON.stringify({
            id: 1001,
            maintenance_request_id: 501,
            title: "Ceiling light is not working",
            description: "Main fixture blinks and turns off",
            category: "ELECTRICAL",
            priority: "HIGH",
            status: "COMPLETED",
            resolved_at: "2026-11-02T12:00:00Z",
            resolved_by_user_id: 3,
            resolved_by_name: "Alex Staff",
            resolution_notes: "Replaced LED driver ballast",
            created_at: "2026-11-01T10:00:00Z",
            updated_at: "2026-11-02T12:00:00Z",
          }),
          { status: 200 }
        );
      }
      return new Response("Not Found", { status: 404 });
    });

    const user = userEvent.setup();
    render(<RoomOnCallPage organizationId={1} roomId={101} role="STAFF" />);

    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });

    const markFixedButtons = screen.getAllByRole("button", { name: /Mark Fixed/i });
    expect(markFixedButtons.length).toBeGreaterThan(0);
    await user.click(markFixedButtons[0]!);

    expect(screen.getByText("Confirm Issue Resolution")).toBeInTheDocument();

    const notesInput = screen.getByPlaceholderText(/Describe how the problem was resolved/i);
    await user.type(notesInput, "Replaced LED driver ballast");

    const confirmButton = screen.getByRole("button", { name: /Confirm Fixed/i });
    await user.click(confirmButton);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/issues/1001/resolve"),
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ resolution_notes: "Replaced LED driver ballast" }),
        })
      );
    });
  });
});
