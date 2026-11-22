import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const profile = {
  id: 7,
  full_name: "Alex Morgan",
  email: "alex@example.test",
  is_active: true,
  is_platform_admin: false,
  memberships: [
    {
      organization_id: 12,
      organization_name: "North House",
      role: "MANAGER",
      status: "ACTIVE",
    },
  ],
};

const organizations = [
  {
    organization_id: 12,
    organization_name: "North House",
    organization_slug: "north-house",
    organization_type: "HOSTEL",
    organization_is_active: true,
    membership_id: 22,
    role: "MANAGER",
    status: "ACTIVE",
  },
];

describe("Harbour entry and authentication", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("renders the public landing page and opens the mobile navigation", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(
      screen.getByRole("heading", { name: /every space\./i }),
    ).toBeInTheDocument();
    expect(screen.getByText(/illustrative harbour view/i)).toBeInTheDocument();

    const menu = screen.getByRole("button", { name: "Open navigation menu" });
    await user.click(menu);

    expect(menu).toHaveAttribute("aria-expanded", "true");
    expect(
      within(screen.getByRole("navigation", { name: "Main navigation" })).getByRole("link", {
        name: "How it works",
      }),
    ).toHaveAttribute("href", "#workflow");
    await user.keyboard("{Escape}");
    expect(menu).toHaveAttribute("aria-expanded", "false");
    expect(menu).toHaveFocus();
  });

  it("keeps protected workspace content hidden until the saved session is verified", async () => {
    window.history.replaceState({}, "", "/app");
    window.sessionStorage.setItem("harbour.access-token", "test-token");
    let resolveProfile!: (response: Response) => void;
    vi.spyOn(globalThis, "fetch").mockImplementation(
      (input) => {
        if (String(input).endsWith("/organizations/me")) {
          return Promise.resolve(jsonResponse(organizations));
        }
        return new Promise<Response>((resolve) => {
          resolveProfile = resolve;
        });
      },
    );

    render(<App />);

    expect(
      screen.getByRole("heading", { name: "Opening your workspace" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("North House")).not.toBeInTheDocument();

    resolveProfile(jsonResponse(profile));

    expect(
      await screen.findByRole("heading", { name: "Maintenance work, in focus." }),
    ).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Active organization" })).toHaveValue("12");
  });

  it("routes organization members to announcements and exposes manager controls", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/app/announcements");
    window.sessionStorage.setItem("harbour.access-token", "test-token");
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = new URL(String(input));
      if (url.pathname.endsWith("/auth/me")) return jsonResponse(profile);
      if (url.pathname.endsWith("/organizations/me")) return jsonResponse(organizations);
      if (url.pathname.endsWith("/notifications/unread-count")) {
        return jsonResponse({ unread_count: 0 });
      }
      if (url.pathname.endsWith("/information/manage")) {
        return jsonResponse({ manager_widgets: ["maintenance", "bookings", "spaces", "information"] });
      }
      if (url.pathname.endsWith("/announcements/manage") || url.pathname.endsWith("/announcements")) {
        return jsonResponse({ items: [], total: 0, limit: 20, offset: 0 });
      }
      throw new Error(`Unexpected API request: ${String(input)}`);
    });

    render(<App />);

    expect(await screen.findByRole("heading", { name: "Announcements" })).toBeInTheDocument();
    expect(await screen.findByText("You’re all caught up")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Manage announcements" }));
    expect(await screen.findByRole("heading", { name: "Manage announcements" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Create a draft" })).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/organizations/12/announcements/manage"),
      expect.any(Object),
    );
  });

  it("clears an unauthorized saved session and recovers from a temporary verification failure", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/app");
    window.sessionStorage.setItem("harbour.access-token", "expired-token");
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockRejectedValueOnce(new TypeError("offline"))
      .mockResolvedValueOnce(jsonResponse({ detail: "Unauthorized" }, 401));

    render(<App />);

    expect(
      await screen.findByRole("heading", {
        name: "We couldn’t verify your session",
      }),
    ).toBeInTheDocument();
    expect(window.sessionStorage.getItem("harbour.access-token")).toBe("expired-token");
    expect(screen.queryByText("North House")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByRole("heading", { name: /your work,/i })).toBeInTheDocument();
    expect(window.sessionStorage.getItem("harbour.access-token")).toBeNull();
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it("signs in through the API and shows only the authenticated profile", async () => {
    const user = userEvent.setup();
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (String(input).endsWith("/auth/login")) {
        expect(JSON.parse(String(init?.body))).toEqual({
          email: "alex@example.test",
          password: "long-example-password",
        });
        return jsonResponse({
          access_token: "new-test-token",
          token_type: "bearer",
          expires_in: 1800,
        });
      }
      if (String(input).endsWith("/auth/me")) {
        expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer new-test-token");
        return jsonResponse(profile);
      }
      if (String(input).endsWith("/organizations/me")) {
        return jsonResponse(organizations);
      }
      if (String(input).endsWith("/auth/logout")) {
        return new Response(null, { status: 204 });
      }
      throw new Error(`Unexpected API request: ${String(input)}`);
    });

    window.history.replaceState({}, "", "/login");
    render(<App />);

    await user.type(screen.getByLabelText("Email address"), "alex@example.test");
    await user.type(screen.getByLabelText("Password"), "long-example-password");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    expect(
      await screen.findByRole("heading", { name: "Maintenance work, in focus." }),
    ).toBeInTheDocument();
    expect(screen.getByText("Alex Morgan")).toBeInTheDocument();
    expect(window.sessionStorage.getItem("harbour.access-token")).toBe("new-test-token");
    await user.click(screen.getByRole("button", { name: "My account" }));
    const accountView = screen.getByRole("region", { name: "My account" });
    expect(within(accountView).getByRole("heading", { name: "My account" })).toBeInTheDocument();
    expect(within(accountView).getByText("alex@example.test")).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "Sign out" })[0]!);
    expect(await screen.findByRole("heading", { name: "Sign in to Harbour" })).toBeInTheDocument();
    expect(window.sessionStorage.getItem("harbour.access-token")).toBeNull();
    expect(
      fetchSpy.mock.calls.some(([input]) => String(input).endsWith("/auth/logout")),
    ).toBe(true);
  });

  it("validates registration and submits a manager-created organization", async () => {
    const user = userEvent.setup();
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({
        id: 7,
        full_name: "Alex Morgan",
        email: "alex@example.test",
        organization: {
          id: 12,
          name: "North House",
          role: "MANAGER",
          status: "ACTIVE",
        },
      }, 201),
    );

    window.history.replaceState({}, "", "/register");
    render(<App />);

    await user.click(screen.getByRole("button", { name: /create workspace/i }));
    expect(screen.getByText("Use a password between 12 and 128 characters.")).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText("Your full name"), "Alex Morgan");
    await user.type(screen.getByLabelText("Work email"), "alex@example.test");
    await user.type(screen.getByLabelText("Password"), "long-example-password");
    await user.type(screen.getByLabelText("Organization name"), "North House");
    await user.click(screen.getByRole("button", { name: /create workspace/i }));

    expect(await screen.findByRole("heading", { name: /a good place/i })).toBeInTheDocument();
    expect(screen.getByText("North House", { selector: "strong" })).toBeInTheDocument();
    const [requestUrl, requestOptions] = fetchSpy.mock.calls[0]!;
    expect(String(requestUrl)).toMatch(/\/auth\/register$/);
    expect(JSON.parse(String(requestOptions?.body))).toMatchObject({
      full_name: "Alex Morgan",
      email: "alex@example.test",
      organization_name: "North House",
      organization_type: "HOSTEL",
    });
    // The registrant becomes the Organization Admin; no role is sent.
    expect(JSON.parse(String(requestOptions?.body)).membership_role).toBeUndefined();
    expect(JSON.parse(String(requestOptions?.body)).password).toBe("long-example-password");
    expect(window.sessionStorage.getItem("harbour.access-token")).toBeNull();
  });

  it("keeps login errors visible without clearing entered fields", async () => {
    const user = userEvent.setup();
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({ detail: "Invalid credentials" }, 401),
    );
    window.history.replaceState({}, "", "/login");
    render(<App />);

    const email = screen.getByLabelText("Email address");
    await user.click(screen.getByRole("button", { name: /sign in/i }));
    expect(screen.getByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();

    await user.type(email, "alex@example.test");
    await user.type(screen.getByLabelText("Password"), "wrong-password");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "That email and password combination wasn’t recognized.",
    );
    expect(email).toHaveValue("alex@example.test");
    await waitFor(() => expect(screen.getByRole("button", { name: /sign in/i })).toBeEnabled());
  });
});
