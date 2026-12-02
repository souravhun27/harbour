import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AssistantWidget } from "./AssistantWidget";
import { PublicTopBar } from "./Brand";

const { getAccessToken, invalidateSession } = vi.hoisted(() => ({
  getAccessToken: vi.fn(() => "assistant-test-token"),
  invalidateSession: vi.fn(),
}));
vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ getAccessToken, invalidateSession }),
}));

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => vi.restoreAllMocks());

describe("AssistantWidget", () => {
  it("knows the page, answers with steps and guides you there", async () => {
    const user = userEvent.setup();
    const navigate = vi.fn();
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = new URL(String(input));
      expect(url.pathname).toMatch(/\/organizations\/7\/assistant$/);
      if (init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        expect(body).toMatchObject({ question: "How do I report a leak?", page: "/app/spaces" });
        return jsonResponse({
          answer: "Here's how to report a problem:",
          mode: "guide",
          steps: ["Open **Room issues** in the menu.", "Click **New maintenance request**.", "Click **Submit request**."],
          title: "Report a problem",
          link: "/app/resident",
          suggestions: [],
        });
      }
      expect(url.searchParams.get("page")).toBe("/app/spaces");
      return jsonResponse({
        ai_enabled: false,
        starters: ["How do I report a leak?"],
        page: { title: "Spaces & bookings", tip: "Book the clubhouse here." },
      });
    });

    render(<AssistantWidget organizationId={7} organizationName="Green Valley" navigate={navigate} page="/app/spaces" />);
    await user.click(screen.getByRole("button", { name: "Open Harbour Assistant" }));
    expect(await screen.findByText("Spaces & bookings")).toBeInTheDocument();

    await user.click(await screen.findByRole("button", { name: "How do I report a leak?" }));
    expect(await screen.findByText("Here's how to report a problem:")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Room issues" }).length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: /Guide me there/ }));
    expect(navigate).toHaveBeenCalledWith("/app/resident");
    const steps = screen.getByRole("region", { name: "Steps: Report a problem" });
    // "Open Room issues" is already done by taking them there.
    expect(within(steps).getByText("1 of 3 done")).toBeInTheDocument();
    await user.click(within(steps).getByRole("button", { name: "Mark step 2 done" }));
    expect(within(steps).getByText("2 of 3 done")).toBeInTheDocument();

    // Closing keeps the guide: the launcher shows where you are.
    await user.click(screen.getByRole("button", { name: "Close assistant" }));
    expect(screen.getByRole("button", { name: /Open your steps: Report a problem/ })).toHaveTextContent("Step 3 of 3");

    const post = fetchSpy.mock.calls.find(([, init]) => init?.method === "POST");
    expect((post?.[1]?.headers as Record<string, string>).Authorization).toBe("Bearer assistant-test-token");
  });

  it("points at a menu item or button named in an answer", async () => {
    const user = userEvent.setup();
    const openMembers = vi.fn();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) =>
      init?.method === "POST"
        ? jsonResponse({
            answer: "Open **Members and invitations**, then click **Create invitation**.",
            mode: "ai",
            steps: [],
            suggestions: [],
          })
        : jsonResponse({ ai_enabled: true, provider: "Google Gemini", starters: [] }),
    );
    render(
      <>
        <nav aria-label="Workspace navigation">
          <button type="button" onClick={openMembers}>Members and invitations</button>
        </nav>
        <main id="workspace-main">
          <button type="button">Create invitation</button>
        </main>
        <AssistantWidget organizationId={7} organizationName="Green Valley" navigate={vi.fn()} />
      </>,
    );
    Element.prototype.scrollIntoView = vi.fn();
    await user.click(screen.getByRole("button", { name: "Open Harbour Assistant" }));
    expect(await screen.findByText(/AI by Google Gemini/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Your question"), "invite?{Enter}");

    const chips = await screen.findAllByTitle(/Show me/);
    await user.click(chips[0]!);
    expect(openMembers).toHaveBeenCalled();
    await user.click(chips[1]!);
    expect(screen.getAllByRole("button", { name: "Create invitation" })[0]).toHaveClass("assistant-spotlight");
  });

  it("shows an error it can recover from and closes with Escape", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) =>
      init?.method === "POST"
        ? jsonResponse({ detail: "Too many requests. Please try again later." }, 429)
        : jsonResponse({ ai_enabled: true, starters: [] }),
    );
    render(<AssistantWidget organizationId={7} organizationName="Green Valley" navigate={vi.fn()} />);
    await user.click(screen.getByRole("button", { name: "Open Harbour Assistant" }));
    await user.type(screen.getByLabelText("Your question"), "hello{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("Too many requests");

    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Open Harbour Assistant" })).toBeInTheDocument();
  });
});

describe("PublicTopBar", () => {
  it("always offers a visible way home", async () => {
    const user = userEvent.setup();
    const navigate = vi.fn();
    render(<PublicTopBar navigate={navigate} />);
    await user.click(screen.getByRole("link", { name: /Home/ }));
    expect(navigate).toHaveBeenCalledWith("/");
  });
});
