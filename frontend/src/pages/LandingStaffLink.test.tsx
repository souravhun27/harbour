import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { LandingPage } from "./LandingPage";

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ status: "anonymous", user: null }),
}));

describe("start page footer", () => {
  it("has a small Harbour staff link to the HQ door", () => {
    render(<LandingPage navigate={vi.fn()} />);
    const link = screen.getByRole("link", { name: "Harbour staff" });
    expect(link.getAttribute("href")).toBe("/hq");
  });
});
