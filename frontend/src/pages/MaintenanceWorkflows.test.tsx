import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type {
  MaintenanceRequestDetails,
  OrganizationAccessMembership,
  OrganizationMember,
  RequestStatus,
  UserProfile,
} from "../types/api";

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const timestamp = "2026-02-01T10:00:00Z";

function makeProfile(role: "STAFF" | "MANAGER"): UserProfile {
  return {
    id: 7,
    full_name: "Alex Morgan",
    email: "alex@example.test",
    is_active: true,
    is_platform_admin: false,
    memberships: [{
      organization_id: 12,
      organization_name: "North House",
      role,
      status: "ACTIVE",
    }],
  };
}

function makeMembership(role: "STAFF" | "MANAGER"): OrganizationAccessMembership {
  return {
    organization_id: 12,
    organization_name: "North House",
    organization_slug: "north-house",
    organization_type: "RESIDENTIAL",
    organization_is_active: true,
    membership_id: role === "STAFF" ? 31 : 22,
    role,
    status: "ACTIVE",
  };
}

function makeMember(
  id: number,
  role: OrganizationMember["role"],
  status: OrganizationMember["status"],
  userIsActive = true,
): OrganizationMember {
  return {
    id,
    user_id: id + 100,
    full_name: role === "STAFF" ? `Staff ${id}` : `Resident ${id}`,
    email: `member-${id}@example.test`,
    user_is_active: userIsActive,
    role,
    status,
    created_at: timestamp,
    updated_at: timestamp,
  };
}

function makeDetails(
  status: RequestStatus = "OPEN",
  assigned = false,
): MaintenanceRequestDetails {
  const currentAssignment = assigned
    ? {
        id: 45,
        staff_membership_id: 31,
        staff_name: "Staff 31",
        assigned_at: timestamp,
        accepted_at: null,
      }
    : null;
  const statusHistory: MaintenanceRequestDetails["status_history"] = [
    {
      id: 1,
      previous_status: null,
      new_status: "OPEN",
      actor_user_id: 99,
      actor_name: "Requester",
      note: "Request created",
      created_at: timestamp,
    },
  ];
  if (assigned) {
    statusHistory.push({
      id: 2,
      previous_status: "OPEN",
      new_status: "ASSIGNED",
      actor_user_id: 7,
      actor_name: "Alex Morgan",
      note: null,
      created_at: timestamp,
    });
  }
  return {
    id: 84,
    organization_id: 12,
    created_by: 99,
    room_id: 6,
    asset_id: 14,
    title: "Leaking utility sink",
    description: "Water collects beneath the shared utility sink.",
    category: "Plumbing",
    priority: "HIGH",
    status,
    completed_at: null,
    created_at: timestamp,
    updated_at: timestamp,
    current_assignment: currentAssignment,
    assignment_history: assigned
      ? [{
          ...currentAssignment!,
          assigned_by_user_id: 7,
          assigned_by_name: "Alex Morgan",
          ended_at: null,
          status: "ACTIVE",
        }]
      : [],
    work_notes: [],
    status_history: statusHistory,
  };
}

function installApi({
  role,
  initialStatus = "OPEN",
  assigned = role === "STAFF",
  emptyQueue = false,
  emptyStaff = false,
  failAssignment = false,
  deferAssignment = false,
}: {
  role: "STAFF" | "MANAGER";
  initialStatus?: RequestStatus;
  assigned?: boolean;
  emptyQueue?: boolean;
  emptyStaff?: boolean;
  failAssignment?: boolean;
  deferAssignment?: boolean;
}) {
  window.sessionStorage.setItem("harbour.access-token", "maintenance-test-token");
  let current = makeDetails(initialStatus, assigned);
  let attachments: {
    id: number;
    original_filename: string;
    mime_type: string;
    size_bytes: number;
    uploaded_by_name: string;
    created_at: string;
    content_url: string;
  }[] = [];
  let qrCodes: {
    id: number;
    target_type: "ROOM" | "ASSET";
    target_id: number;
    target_label: string;
    is_active: boolean;
    created_at: string;
    revoked_at: string | null;
    image_available: boolean;
  }[] = [];
  let assignmentError = failAssignment;
  let releaseAssignment: (() => void) | undefined;
  const staffMembers = [
    makeMember(31, "STAFF", "ACTIVE"),
    makeMember(35, "STAFF", "ACTIVE"),
    makeMember(32, "STAFF", "ACTIVE", false),
    makeMember(33, "STAFF", "INACTIVE"),
    makeMember(34, "RESIDENT", "ACTIVE"),
  ];
  const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input));
    if (url.pathname.endsWith("/auth/me")) return jsonResponse(makeProfile(role));
    if (url.pathname.endsWith("/organizations/me")) {
      return jsonResponse([makeMembership(role)]);
    }
    if (url.pathname.endsWith("/members")) {
      return jsonResponse(emptyStaff ? [] : staffMembers);
    }
    if (url.pathname.endsWith("/information/manage")) {
      return jsonResponse({
        manager_widgets: ["maintenance", "bookings", "spaces", "information"],
      });
    }
    if (url.pathname.endsWith("/qr/resources")) {
      return jsonResponse({
        items: [{
          target_type: "ROOM",
          target_id: 6,
          label: "Laundry room",
          detail: "Laundry",
          is_active: true,
        }],
        total: 1,
        limit: 200,
        offset: 0,
      });
    }
    if (url.pathname.endsWith("/qr-codes")) {
      if (init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as {
          target_type: "ROOM" | "ASSET";
          target_id: number;
        };
        const created = {
          id: 62,
          target_type: body.target_type,
          target_id: body.target_id,
          target_label: "Laundry room",
          is_active: true,
          created_at: timestamp,
          revoked_at: null,
          image_available: true,
        };
        qrCodes = [...qrCodes, created];
        return jsonResponse(created, 201);
      }
      return jsonResponse({
        items: qrCodes,
        total: qrCodes.length,
        limit: 100,
        offset: 0,
      });
    }
    if (/\/qr-codes\/\d+\/revoke$/.test(url.pathname)) {
      qrCodes = qrCodes.map((item) => ({ ...item, is_active: false, image_available: false }));
      return jsonResponse(qrCodes[0]);
    }
    if (url.pathname.endsWith("/attachments")) {
      if (init?.method === "POST") {
        const form = init.body as FormData;
        const file = form.get("file") as File;
        const created = {
          id: attachments.length + 1,
          original_filename: file.name,
          mime_type: file.type,
          size_bytes: file.size,
          uploaded_by_name: "Alex Morgan",
          created_at: timestamp,
          content_url: `/api/v1/organizations/12/files/${attachments.length + 1}/content`,
        };
        attachments = [created, ...attachments];
        return jsonResponse(created, 201);
      }
      return jsonResponse({
        items: attachments,
        total: attachments.length,
        limit: 50,
        offset: 0,
        max_per_request: 10,
        max_file_bytes: 10 * 1024 * 1024,
      });
    }

    if (url.pathname.endsWith("/maintenance-requests")) {
      return jsonResponse({
        items: emptyQueue ? [] : [{
          id: current.id,
          organization_id: current.organization_id,
          created_by: current.created_by,
          room_id: current.room_id,
          asset_id: current.asset_id,
          title: current.title,
          description: current.description,
          category: current.category,
          priority: current.priority,
          status: current.status,
          completed_at: current.completed_at,
          created_at: current.created_at,
          updated_at: current.updated_at,
          current_assignment: current.current_assignment,
        }],
        total: emptyQueue ? 0 : 1,
        limit: Number(url.searchParams.get("limit") ?? 15),
        offset: Number(url.searchParams.get("offset") ?? 0),
      });
    }

    const match = /\/maintenance-requests\/(\d+)(?:\/(.*))?$/.exec(url.pathname);
    if (!match) throw new Error(`Unexpected API request: ${url.pathname}`);
    const action = match[2];
    if (!action && init?.method !== "POST") return jsonResponse(current);

    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : {};
    if (action === "assignments") {
      if (deferAssignment) {
        await new Promise<void>((resolve) => {
          releaseAssignment = resolve;
        });
      }
      if (assignmentError) {
        assignmentError = false;
        return jsonResponse({ detail: "The maintenance operation conflicts with the current state" }, 409);
      }
      const memberId = Number(body.staff_membership_id);
      const member = staffMembers.find((item) => item.id === memberId);
      if (!member || !member.user_is_active || member.status !== "ACTIVE") {
        return jsonResponse({ detail: "Insufficient permissions" }, 404);
      }
      current = {
        ...current,
        status: current.status === "OPEN" ? "ASSIGNED" : current.status,
        current_assignment: {
          id: 45 + current.assignment_history.length,
          staff_membership_id: member.id,
          staff_name: member.full_name,
          assigned_at: timestamp,
          accepted_at: null,
        },
        assignment_history: [
          ...current.assignment_history.map((item) => ({ ...item, ended_at: timestamp, status: "ENDED" as const })),
          {
            id: 45 + current.assignment_history.length,
            staff_membership_id: member.id,
            staff_name: member.full_name,
            assigned_at: timestamp,
            accepted_at: null,
            assigned_by_user_id: 7,
            assigned_by_name: "Alex Morgan",
            ended_at: null,
            status: "ACTIVE",
          },
        ],
        status_history: current.status === "OPEN"
          ? [...current.status_history, {
              id: current.status_history.length + 1,
              previous_status: "OPEN",
              new_status: "ASSIGNED",
              actor_user_id: 7,
              actor_name: "Alex Morgan",
              note: null,
              created_at: timestamp,
            }]
          : current.status_history,
      };
      return jsonResponse(current);
    }
    if (action === "unassign") {
      current = { ...current, status: "OPEN", current_assignment: null };
      return jsonResponse(current);
    }
    if (action === "notes") {
      const note = {
        id: current.work_notes.length + 10,
        author_user_id: 7,
        author_name: "Alex Morgan",
        note: String(body.note),
        created_at: timestamp,
      };
      current = { ...current, work_notes: [...current.work_notes, note] };
      return jsonResponse(note, 201);
    }
    if (action && ["start", "hold", "resume", "complete", "cancel"].includes(action)) {
      const transitions: Record<"start" | "hold" | "resume" | "complete" | "cancel", RequestStatus> = {
        start: "IN_PROGRESS",
        hold: "ON_HOLD",
        resume: "IN_PROGRESS",
        complete: "COMPLETED",
        cancel: "CANCELLED",
      };
      const newStatus = transitions[action as keyof typeof transitions];
      const note = typeof body.note === "string" ? body.note : null;
      current = {
        ...current,
        status: newStatus,
        completed_at: newStatus === "COMPLETED" ? timestamp : current.completed_at,
        status_history: [...current.status_history, {
          id: current.status_history.length + 1,
          previous_status: current.status,
          new_status: newStatus,
          actor_user_id: 7,
          actor_name: "Alex Morgan",
          note,
          created_at: timestamp,
        }],
        work_notes: note
          ? [...current.work_notes, {
              id: current.work_notes.length + 10,
              author_user_id: 7,
              author_name: "Alex Morgan",
              note,
              created_at: timestamp,
            }]
          : current.work_notes,
      };
      return jsonResponse(current);
    }
    throw new Error(`Unexpected maintenance action: ${action}`);
  });
  return {
    fetchSpy,
    staffMembers,
    releaseAssignment: () => releaseAssignment?.(),
  };
}

function openWorkspace(role: "STAFF" | "MANAGER") {
  window.history.replaceState({}, "", `/app/${role.toLowerCase()}`);
  return render(<App />);
}

describe("Phase 8 maintenance work management", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("uses the manager-scoped member API and excludes residents and inactive staff", async () => {
    const { fetchSpy } = installApi({ role: "MANAGER" });
    openWorkspace("MANAGER");

    expect(await screen.findByRole("heading", { name: "Maintenance queue" })).toBeInTheDocument();
    await userEvent.setup().selectOptions(
      screen.getByRole("combobox", { name: "Filter by assigned staff" }),
      "31",
    );
    await userEvent.setup().type(screen.getByLabelText("Category"), "Plumbing");
    await userEvent.setup().click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() => {
      const filteredCall = fetchSpy.mock.calls
        .map(([input]) => new URL(String(input)))
        .find((url) => url.searchParams.has("category"));
      expect(filteredCall?.searchParams.get("category")).toBe("Plumbing");
      expect(filteredCall?.searchParams.get("assigned_staff_id")).toBe("31");
    });
    await userEvent.setup().click(screen.getByRole("button", { name: "Open" }));
    const staffSelect = await screen.findByRole("combobox", { name: "Eligible maintenance staff" });
    expect(within(staffSelect).getByRole("option", { name: "Staff 31" })).toBeInTheDocument();
    expect(within(staffSelect).queryByRole("option", { name: "Staff 32" })).not.toBeInTheDocument();
    expect(within(staffSelect).queryByRole("option", { name: "Staff 33" })).not.toBeInTheDocument();
    expect(within(staffSelect).queryByRole("option", { name: "Resident 34" })).not.toBeInTheDocument();
    const memberCall = fetchSpy.mock.calls.find(([input]) => String(input).endsWith("/organizations/12/members"));
    expect(memberCall).toBeDefined();
  });

  it("confirms assignment before posting and shows the server-confirmed status", async () => {
    const user = userEvent.setup();
    const { fetchSpy } = installApi({ role: "MANAGER" });
    openWorkspace("MANAGER");
    await user.click(await screen.findByRole("button", { name: "Open" }));

    await user.selectOptions(
      await screen.findByRole("combobox", { name: "Eligible maintenance staff" }),
      "31",
    );
    await user.click(screen.getByRole("button", { name: "Review assignment" }));
    expect(await screen.findByRole("dialog", { name: "Confirm assignment" })).toBeInTheDocument();
    expect(screen.getByText(/will be assigned to Staff 31/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm" }));

    expect(await screen.findByText("Assignment saved.")).toBeInTheDocument();
    expect(screen.getByText("Assigned", { selector: "span.status-label" })).toBeInTheDocument();
    expect(screen.getAllByText("Staff 31").length).toBeGreaterThan(0);
    const post = fetchSpy.mock.calls.find(([input, init]) =>
      String(input).endsWith("/maintenance-requests/84/assignments") && init?.method === "POST",
    );
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ staff_membership_id: 31 });
    expect(fetchSpy.mock.calls.filter(([input]) =>
      new URL(String(input)).pathname.endsWith("/maintenance-requests"),
    ).length).toBeGreaterThan(1);
  });

  it("keeps the request unassigned and reports a conflict when assignment fails", async () => {
    const user = userEvent.setup();
    installApi({ role: "MANAGER", failAssignment: true });
    openWorkspace("MANAGER");
    await user.click(await screen.findByRole("button", { name: "Open" }));
    await user.selectOptions(
      await screen.findByRole("combobox", { name: "Eligible maintenance staff" }),
      "31",
    );
    await user.click(screen.getByRole("button", { name: "Review assignment" }));
    await user.click(await screen.findByRole("button", { name: "Confirm" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/request changed or this action is no longer available/i);
    expect(screen.getByText("Open", { selector: "span.status-label" })).toBeInTheDocument();
    expect(screen.getByText("No staff member is assigned.")).toBeInTheDocument();
  });

  it("uploads and lists a private maintenance attachment from the request detail", async () => {
    const user = userEvent.setup();
    installApi({ role: "MANAGER" });
    openWorkspace("MANAGER");
    await user.click(await screen.findByRole("button", { name: "Open" }));
    expect(await screen.findByRole("heading", { name: "Attachments" })).toBeInTheDocument();

    const evidence = new File([new Uint8Array([1, 2, 3])], "laundry-proof.png", {
      type: "image/png",
    });
    await user.upload(screen.getByLabelText("Add an attachment"), evidence);
    expect(await screen.findByText("laundry-proof.png")).toBeInTheDocument();
    expect(screen.getByText("Attachment added to this request.")).toBeInTheDocument();
  });

  it("lets a manager generate QR codes for eligible resources", async () => {
    const user = userEvent.setup();
    const { fetchSpy } = installApi({ role: "MANAGER" });
    window.history.replaceState({}, "", "/app/qr-codes");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Room and asset QR codes" })).toBeInTheDocument();
    expect(await screen.findByRole("option", { name: /Laundry room/ })).toBeInTheDocument();
    await user.selectOptions(
      screen.getByRole("combobox", { name: "Room or asset" }),
      "ROOM:6",
    );
    await user.click(screen.getByRole("button", { name: "Generate QR code" }));
    expect(await screen.findByText("A QR code was created for Laundry room.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Laundry room" })).toBeInTheDocument();
    expect(fetchSpy.mock.calls.some(([input, init]) =>
      String(input).endsWith("/organizations/12/qr-codes") && init?.method === "POST",
    )).toBe(true);
  });

  it("prevents duplicate assignment submissions while the API is pending", async () => {
    const user = userEvent.setup();
    const { fetchSpy, releaseAssignment } = installApi({
      role: "MANAGER",
      deferAssignment: true,
    });
    openWorkspace("MANAGER");
    await user.click(await screen.findByRole("button", { name: "Open" }));
    await user.selectOptions(
      await screen.findByRole("combobox", { name: "Eligible maintenance staff" }),
      "31",
    );
    await user.click(screen.getByRole("button", { name: "Review assignment" }));
    await user.click(await screen.findByRole("button", { name: "Confirm" }));
    const confirmButton = screen.getByRole("button", { name: "Saving…" });
    expect(confirmButton).toBeDisabled();
    await user.click(confirmButton);
    expect(fetchSpy.mock.calls.filter(([input, init]) =>
      String(input).endsWith("/assignments") && init?.method === "POST",
    )).toHaveLength(1);

    releaseAssignment();
    expect(await screen.findByText("Assignment saved.")).toBeInTheDocument();
  });

  it("preserves assignment history through reassignment and unassignment", async () => {
    const user = userEvent.setup();
    const { fetchSpy } = installApi({
      role: "MANAGER",
      initialStatus: "ASSIGNED",
      assigned: true,
    });
    openWorkspace("MANAGER");
    await user.click(await screen.findByRole("button", { name: "Open" }));
    await user.selectOptions(
      await screen.findByRole("combobox", { name: "Eligible maintenance staff" }),
      "35",
    );
    await user.click(screen.getByRole("button", { name: "Review reassignment" }));
    await user.click(await screen.findByRole("button", { name: "Confirm" }));

    expect(await screen.findByText("Assignment saved.")).toBeInTheDocument();
    expect(screen.getAllByText("Staff 35").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Staff 31").length).toBeGreaterThan(0);
    expect(fetchSpy.mock.calls.some(([input, init]) =>
      String(input).endsWith("/maintenance-requests/84/assignments") && init?.method === "POST",
    )).toBe(true);

    await user.click(screen.getByRole("button", { name: "Unassign request" }));
    expect(await screen.findByRole("dialog", { name: "Remove this assignment?" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("Request returned to the open queue.")).toBeInTheDocument();
    expect(screen.getByText("No staff member is assigned.")).toBeInTheDocument();
    expect(fetchSpy.mock.calls.some(([input, init]) =>
      String(input).endsWith("/maintenance-requests/84/unassign") && init?.method === "POST",
    )).toBe(true);
  });

  it("explains when the organization has no eligible maintenance staff", async () => {
    const user = userEvent.setup();
    installApi({ role: "MANAGER", emptyStaff: true });
    openWorkspace("MANAGER");
    await user.click(await screen.findByRole("button", { name: "Open" }));
    expect(await screen.findByText("No active staff members are available in this organization.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Review assignment" })).toBeDisabled();
  });

  it("supports the staff lifecycle, required hold reason, notes, and server history", async () => {
    const user = userEvent.setup();
    const { fetchSpy } = installApi({
      role: "STAFF",
      initialStatus: "ASSIGNED",
      assigned: true,
    });
    openWorkspace("STAFF");
    await user.click(await screen.findByRole("button", { name: "Open" }));
    expect(await screen.findByRole("heading", { name: "Leaking utility sink" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start work" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Start work" }));
    expect(await screen.findByText("In progress", { selector: "span.status-label" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Put on hold" }));
    const holdReason = screen.getByLabelText(/Reason for hold/);
    await user.type(holdReason, "Waiting for replacement parts");
    await user.click(screen.getByRole("button", { name: "Save hold" }));
    expect(await screen.findByText("On hold", { selector: "span.status-label" })).toBeInTheDocument();
    expect(screen.getAllByText("Waiting for replacement parts").length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: "Resume work" }));
    expect(await screen.findByText("In progress", { selector: "span.status-label" })).toBeInTheDocument();

    const noteInput = screen.getByLabelText(/Add a work note/);
    const addNoteButton = screen.getByRole("button", { name: "Add note" });
    expect(addNoteButton).toBeDisabled();
    await user.type(noteInput, "   ");
    expect(addNoteButton).toBeDisabled();
    await user.clear(noteInput);
    await user.type(noteInput, "Valve isolated; replacement ordered.");
    await user.click(addNoteButton);
    expect((await screen.findAllByText("Valve isolated; replacement ordered.")).length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Complete work" }));
    expect(await screen.findByRole("dialog", { name: "Complete this work?" })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Completion note/), "Seal replaced and tested.");
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("Completed", { selector: "span.status-label" })).toBeInTheDocument();
    expect(screen.getAllByText("Seal replaced and tested.").length).toBeGreaterThan(0);
    expect(screen.getByText("Completed", { selector: "dt" })).toBeInTheDocument();

    const actions = fetchSpy.mock.calls
      .filter(([input, init]) => init?.method === "POST" && /\/(start|hold|resume|complete)$/.test(String(input)))
      .map(([input]) => String(input).split("/").pop());
    expect(actions).toEqual(["start", "hold", "resume", "complete"]);
    const holdCall = fetchSpy.mock.calls.find(([input]) => String(input).endsWith("/hold"));
    expect(JSON.parse(String(holdCall?.[1]?.body))).toEqual({ note: "Waiting for replacement parts" });
  });

  it("prevents empty notes and does not expose staff actions to managers", async () => {
    const user = userEvent.setup();
    installApi({ role: "MANAGER", initialStatus: "ASSIGNED", assigned: true });
    openWorkspace("MANAGER");
    await user.click(await screen.findByRole("button", { name: "Open" }));
    await screen.findByRole("heading", { name: "Leaking utility sink" });
    expect(screen.queryByRole("heading", { name: "Work actions" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start work" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add note" })).not.toBeInTheDocument();
  });

  it("shows an honest empty staff queue and applies server-side queue filters", async () => {
    const { fetchSpy } = installApi({ role: "STAFF", emptyQueue: true });
    openWorkspace("STAFF");
    expect(await screen.findByText("No work is assigned to you")).toBeInTheDocument();
    expect(screen.getByText("0 requests match these filters")).toBeInTheDocument();
    const statusFilter = screen.getByRole("combobox", { name: "Status" });
    await userEvent.setup().selectOptions(statusFilter, "ON_HOLD");
    await waitFor(() => {
      expect(fetchSpy.mock.calls.some(([input]) =>
        new URL(String(input)).searchParams.get("status") === "ON_HOLD",
      )).toBe(true);
    });
  });

  it("loads staff assignment history with server filters and read-only details", async () => {
    const user = userEvent.setup();
    const { fetchSpy } = installApi({
      role: "STAFF",
      initialStatus: "COMPLETED",
      assigned: false,
    });
    openWorkspace("STAFF");

    await user.click(await screen.findByRole("button", { name: "Completed history" }));
    await waitFor(() => {
      expect(fetchSpy.mock.calls.some(([input]) =>
        new URL(String(input)).searchParams.get("assignment_scope") === "history",
      )).toBe(true);
    });
    await user.selectOptions(screen.getByRole("combobox", { name: "Status" }), "COMPLETED");
    await waitFor(() => {
      expect(fetchSpy.mock.calls.some(([input]) => {
        const params = new URL(String(input)).searchParams;
        return params.get("assignment_scope") === "history" &&
          params.get("status_group") === "completed";
      })).toBe(true);
    });

    await user.click(await screen.findByRole("button", { name: "Open" }));
    expect(await screen.findByRole("heading", { name: "Leaking utility sink" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Request timeline" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Work actions" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add note" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start work" })).not.toBeInTheDocument();
  });

  it("does not request another organization's work when the active membership does not match the route", async () => {
    const { fetchSpy } = installApi({ role: "STAFF" });
    window.history.replaceState({}, "", "/app/manager");
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent(/isn’t available to this account/i);
    expect(fetchSpy.mock.calls.some(([input]) => String(input).includes("/maintenance-requests"))).toBe(false);
    expect(fetchSpy.mock.calls.some(([input]) => String(input).endsWith("/members"))).toBe(false);
  });

  it("shows cancellation only for an assigned staff member and confirms it", async () => {
    const user = userEvent.setup();
    const { fetchSpy } = installApi({
      role: "STAFF",
      initialStatus: "ASSIGNED",
      assigned: true,
    });
    openWorkspace("STAFF");
    await user.click(await screen.findByRole("button", { name: "Open" }));
    expect(await screen.findByRole("button", { name: "Cancel request" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel request" }));
    expect(await screen.findByRole("dialog", { name: "Cancel this request?" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("Cancelled", { selector: "span.status-label" })).toBeInTheDocument();
    expect(fetchSpy.mock.calls.some(([input, init]) =>
      String(input).endsWith("/maintenance-requests/84/cancel") && init?.method === "POST",
    )).toBe(true);
    expect(screen.queryByRole("button", { name: "Start work" })).not.toBeInTheDocument();
  });
});
