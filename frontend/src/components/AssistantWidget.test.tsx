import { render, screen, waitFor } from "@testing-library/react";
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
  it("opens, offers role starters, answers and links to the right page", async () => {
    const user = userEvent.setup();
    const navigate = vi.fn();
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = new URL(String(input));
      expect(url.pathname).toMatch(/\/organizations\/7\/assistant$/);
      if (init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        expect(body.question).toBe("How do I report a leak?");
        return jsonResponse({
          answer: "Open Room issues and fill in the form.",
          mode: "guide",
          suggestions: [{ title: "Report a problem", link: "/app" }],
        });
      }
      return jsonResponse({ ai_enabled: false, starters: ["How do I report a leak?"] });
    });

    render(<AssistantWidget organizationId={7} organizationName="Green Valley" navigate={navigate} />);
    await user.click(screen.getByRole("button", { name: "Open Harbour Assistant" }));
    expect(screen.getByRole("dialog", { name: /Harbour Assistant/ })).toBeInTheDocument();

    await user.click(await screen.findByRole("button", { name: "How do I report a leak?" }));
    expect(await screen.findByText("Open Room issues and fill in the form.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Open Report a problem/ }));
    expect(navigate).toHaveBeenCalledWith("/app");

    const post = fetchSpy.mock.calls.find(([, init]) => init?.method === "POST");
    expect((post?.[1]?.headers as Record<string, string>).Authorization).toBe("Bearer assistant-test-token");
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
