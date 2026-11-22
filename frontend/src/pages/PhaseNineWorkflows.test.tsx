import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type {
  OrganizationAccessMembership,
  OrganizationInformation,
  Space,
  SpaceBooking,
  UserProfile,
} from "../types/api";

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const space: Space = {
  id: 31,
  organization_id: 12,
  name: "Garden Room",
  room_type: "COMMON",
  description: "A shared room for residents.",
  capacity: 12,
  amenities: ["Accessible entrance"],
  is_bookable: true,
  is_active: true,
  organization_timezone: "America/New_York",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const emptyProfile: OrganizationInformation["profile"] = {
  building_name: null,
  introduction: null,
  description: null,
  address: null,
  contact_email: null,
  contact_phone: null,
  website_url: null,
  office_hours: null,
  office_location: null,
  maintenance_contact: null,
  management_contact: null,
  support_contact: null,
  general_notices: null,
  accessibility_information: null,
  wifi_instructions: null,
  parking_information: null,
  visitor_policy: null,
  quiet_hours: null,
  shared_space_rules: null,
  waste_instructions: null,
  move_in_information: null,
  maintenance_instructions: null,
  emergency_procedures: null,
  is_published: false,
  updated_at: null,
};

const defaultInformation: OrganizationInformation = {
  organization_id: 12,
  organization_name: "North House",
  organization_type: "RESIDENTIAL",
  organization_timezone: "America/New_York",
  profile: emptyProfile,
  contacts: [],
  sections: [],
  resident_sections: [
    "overview",
    "contacts",
    "facilities",
    "policies",
    "resident_info",
    "faqs",
  ],
  manager_widgets: ["maintenance", "bookings", "spaces", "information"],
};

function installPhaseNineApi(
  role: "RESIDENT" | "STAFF" | "MANAGER",
  spaceItem: Space = space,
) {
  const profile: UserProfile = {
    id: 7,
    full_name: "Alex Morgan",
    email: "alex@example.test",
    is_active: true,
    is_platform_admin: false,
    memberships: [
      {
        organization_id: 12,
        organization_name: "North House",
        role,
        status: "ACTIVE",
      },
    ],
  };
  const membership: OrganizationAccessMembership = {
    organization_id: 12,
    organization_name: "North House",
    organization_slug: "north-house",
    organization_type: "RESIDENTIAL",
    organization_is_active: true,
    membership_id: 19,
    role,
    status: "ACTIVE",
  };
  let information = { ...defaultInformation };
  let bookings: SpaceBooking[] = [];
  const calls: { url: URL; method: string; body: unknown }[] = [];
  const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input));
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ url, method, body });
    if (url.pathname.endsWith("/auth/me")) return jsonResponse(profile);
    if (url.pathname.endsWith("/organizations/me")) return jsonResponse([membership]);
    if (url.pathname.endsWith("/spaces")) {
      return jsonResponse({ items: [spaceItem], total: 1, limit: 100, offset: 0 });
    }
    if (url.pathname.endsWith("/availability")) {
      return jsonResponse({
        available: true,
        organization_timezone: "America/New_York",
      });
    }
    if (url.pathname.endsWith("/bookings") && method === "GET") {
      return jsonResponse({ items: bookings, total: bookings.length, limit: 100, offset: 0 });
    }
    if (url.pathname.endsWith("/spaces/31/bookings") && method === "POST") {
      const payload = body as { start_local: string; end_local: string; purpose: string | null };
      const now = "2026-10-01T12:00:00Z";
      const created: SpaceBooking = {
        id: 41,
        organization_id: 12,
        room_id: 31,
        room_name: "Garden Room",
        room_type: "COMMON",
        room_is_active: true,
        room_is_bookable: true,
        booked_by_user_id: 7,
        booked_by_name: "Alex Morgan",
        start_at: new Date(`${payload.start_local}:00-04:00`).toISOString(),
        end_at: new Date(`${payload.end_local}:00-04:00`).toISOString(),
        purpose: payload.purpose,
        attendee_count: 4,
        status: "PENDING",
        reviewed_by_user_id: null,
        reviewed_at: null,
        decision_reason: null,
        organization_timezone: "America/New_York",
        created_at: now,
        updated_at: now,
        status_history: [],
      };
      bookings = [created];
      return jsonResponse(created, 201);
    }
    if (url.pathname.endsWith("/information/manage")) {
      return jsonResponse(information);
    }
    if (url.pathname.endsWith("/information/contacts") && method === "POST") {
      const payload = body as { display_name: string; category: string };
      const newContact = {
        id: information.contacts.length + 1,
        display_name: payload.display_name,
        category: payload.category,
        phone: null,
        email: null,
        availability: null,
        description: null,
        location: null,
        audience: "ALL",
        is_emergency: false,
        display_order: 0,
        is_published: false,
        is_archived: false,
        updated_at: new Date().toISOString(),
      };
      information = {
        ...information,
        contacts: [...information.contacts, newContact as unknown as OrganizationInformation["contacts"][number]],
      };
      return jsonResponse(newContact, 201);
    }
    if (url.pathname.includes("/information/contacts/") && method === "DELETE") {
      const id = Number(url.pathname.split("/").pop());
      information = {
        ...information,
        contacts: information.contacts.filter((c) => c.id !== id),
      };
      return jsonResponse(null, 204);
    }
    if (url.pathname.endsWith("/information/publish") && method === "POST") {
      information = {
        ...information,
        profile: { ...information.profile, is_published: true },
        contacts: information.contacts.map((c) => ({ ...c, is_published: true })),
        sections: information.sections.map((s) => ({ ...s, is_published: true })),
      };
      return jsonResponse(information);
    }
    if (url.pathname.endsWith("/information/unpublish") && method === "POST") {
      information = {
        ...information,
        profile: { ...information.profile, is_published: false },
      };
      return jsonResponse(information);
    }
    if (url.pathname.endsWith("/members") && method === "GET") {
      return jsonResponse([
        {
          id: 19,
          user_id: 7,
          full_name: "Alex Morgan",
          email: "alex@example.test",
          user_is_active: true,
          role: "MANAGER",
          status: "ACTIVE",
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        },
        {
          id: 20,
          user_id: 8,
          full_name: "Taylor Resident",
          email: "taylor@example.test",
          user_is_active: true,
          role: "RESIDENT",
          status: "ACTIVE",
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        },
      ]);
    }
    if (url.pathname.includes("/members/20") && method === "PATCH") {
      return jsonResponse({
        id: 20,
        user_id: 8,
        full_name: "Taylor Resident",
        email: "taylor@example.test",
        user_is_active: true,
        role: "MANAGER",
        status: "ACTIVE",
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      });
    }
    if (url.pathname.endsWith("/information/profile") && method === "PATCH") {
      information = {
        ...information,
        profile: { ...information.profile, ...(body as object) },
      };
      return jsonResponse(information.profile);
    }
    if (url.pathname.endsWith("/information/preferences") && method === "PATCH") {
      information = { ...information, ...(body as object) };
      return jsonResponse({
        manager_widgets: information.manager_widgets,
        resident_sections: information.resident_sections,
      });
    }
    if (url.pathname.endsWith("/information")) return jsonResponse(information);
    throw new Error(`Unexpected API request: ${method} ${url.pathname}`);
  });
  window.sessionStorage.setItem("harbour.access-token", "phase-nine-test-token");
  return { calls, fetchSpy };
}

function openPage(path: string) {
  window.history.replaceState({}, "", path);
  return render(<App />);
}

describe("Phase 9 shared spaces and information", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("checks availability before creating a resident booking", async () => {
    const user = userEvent.setup();
    const { calls } = installPhaseNineApi("RESIDENT");
    openPage("/app/spaces");

    expect(await screen.findByRole("heading", { name: "Spaces to share." })).toBeInTheDocument();
    expect(await screen.findByText("Garden Room")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Request a time" }));
    await user.click(screen.getByRole("button", { name: "Check availability" }));
    expect(await screen.findByRole("status")).toHaveTextContent("This space is available");
    await user.click(screen.getByRole("button", { name: "Request booking" }));

    expect(await screen.findByText("Your booking request was sent to the manager.")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "My bookings" })).toBeInTheDocument();
    expect(screen.getByText("Pending")).toBeInTheDocument();
    const availabilityCall = calls.find((call) => call.url.pathname.endsWith("/availability"));
    const bookingCall = calls.find((call) => call.url.pathname.endsWith("/spaces/31/bookings") && call.method === "POST");
    expect(availabilityCall?.url.searchParams.get("start_local")).toMatch(/T10:00$/);
    expect(bookingCall?.body).toMatchObject({
      purpose: null,
      attendee_count: null,
    });
    expect(bookingCall?.body).not.toHaveProperty("timezone");
  });

  it("saves organization profile and immediately applies manager widget preferences", async () => {
    const user = userEvent.setup();
    const { calls } = installPhaseNineApi("MANAGER");
    openPage("/app/information");

    expect(await screen.findByRole("heading", { name: "Building profile" })).toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: "Building name" }), "North House");
    await user.click(screen.getByRole("checkbox", { name: "Publish the profile to active organization members" }));
    await user.click(screen.getByRole("button", { name: "Save profile" }));
    expect(await screen.findByText("Building information saved.")).toBeInTheDocument();

    const savedProfile = calls.find((call) => call.url.pathname.endsWith("/information/profile") && call.method === "PATCH");
    expect(savedProfile?.body).toMatchObject({
      building_name: "North House",
      is_published: true,
    });

    await user.click(screen.getByRole("checkbox", { name: "Maintenance" }));
    await user.click(screen.getByRole("button", { name: "Save preferences" }));
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Operations" })).not.toBeInTheDocument();
    });
    expect(calls.some((call) => call.url.pathname.endsWith("/information/preferences") && call.method === "PATCH")).toBe(true);
  });

  it("shows staff active spaces without allowing them to request a booking", async () => {
    const { calls } = installPhaseNineApi("STAFF");
    openPage("/app/spaces");

    expect(await screen.findByRole("heading", { name: "Spaces to share." })).toBeInTheDocument();
    expect(await screen.findByText("Garden Room")).toBeInTheDocument();
    expect(screen.getByText("View only")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Request a time" })).not.toBeInTheDocument();
    expect(calls.some((call) => call.url.pathname.endsWith("/bookings"))).toBe(false);
  });

  it("shows residents a non-bookable space without offering a booking request", async () => {
    installPhaseNineApi("RESIDENT", { ...space, is_bookable: false });
    openPage("/app/spaces");

    expect(await screen.findByText("Garden Room")).toBeInTheDocument();
    expect(screen.getByText("Not bookable")).toBeInTheDocument();
    expect(screen.getByText("Not open for booking")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Request a time" })).not.toBeInTheDocument();
  });

  it("preserves unsaved profile edits when adding a contact without data loss", async () => {
    const user = userEvent.setup();
    installPhaseNineApi("MANAGER");
    openPage("/app/information");

    expect(await screen.findByRole("heading", { name: "Building profile" })).toBeInTheDocument();
    const buildingNameInput = screen.getByRole("textbox", { name: "Building name" });
    await user.type(buildingNameInput, "Unsaved Ocean Tower");
    expect(buildingNameInput).toHaveValue("Unsaved Ocean Tower");

    // Switch to Contacts tab
    await user.click(screen.getByRole("tab", { name: /Contacts/i }));
    expect(await screen.findByRole("heading", { name: "Directory and emergency contacts" })).toBeInTheDocument();

    // Add a contact
    await user.type(screen.getByRole("textbox", { name: "Contact name" }), "Night Desk");
    await user.click(screen.getByRole("button", { name: "Add contact" }));

    // Switch back to Building Profile tab
    await user.click(screen.getByRole("tab", { name: "Building Profile" }));

    // Verify unsaved building profile text was NOT wiped out!
    expect(screen.getByRole("textbox", { name: "Building name" })).toHaveValue("Unsaved Ocean Tower");
  });

  it("supports Publish All with confirmation modal", async () => {
    const user = userEvent.setup();
    const { calls } = installPhaseNineApi("MANAGER");
    openPage("/app/information");

    expect(await screen.findByRole("heading", { name: "Building profile" })).toBeInTheDocument();
    // Click Publish All
    await user.click(screen.getByRole("button", { name: "Publish All" }));

    // Modal appears
    expect(await screen.findByRole("heading", { name: "Publish building information?" })).toBeInTheDocument();
    // Click confirm in modal
    const modal = screen.getByRole("dialog");
    await user.click(within(modal).getByRole("button", { name: "Publish All" }));

    await waitFor(() => {
      expect(calls.some((c) => c.url.pathname.endsWith("/information/publish") && c.method === "POST")).toBe(true);
    });
  });

  it("does not let managers promote members (that is an Organization Admin task)", async () => {
    installPhaseNineApi("MANAGER");
    openPage("/app/information");

    expect(await screen.findByRole("heading", { name: "Building profile" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Org Admin" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Promote to Manager" })).not.toBeInTheDocument();
  });
});
