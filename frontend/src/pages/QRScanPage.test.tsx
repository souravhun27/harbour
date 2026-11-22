import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { QRScanPage } from "./QRScanPage";

const TOKEN = "a".repeat(43);
const TARGET = {
  organization_name: "Demo Harbour House",
  location_label: "Laundry room",
  location_detail: "Laundry",
  categories: ["GENERAL", "PLUMBING", "ELECTRICAL"],
};

function installFetch(handler?: (url: URL, init?: RequestInit) => Response | undefined) {
  const calls: { url: URL; init?: RequestInit }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    calls.push({ url, init });
    const custom = handler?.(url, init);
    if (custom) return custom;
    if (url.pathname.endsWith(`/public/qr/${TOKEN}`)) {
      return new Response(JSON.stringify(TARGET), { status: 200 });
    }
    if (url.pathname.endsWith(`/public/qr/${TOKEN}/reports`)) {
      return new Response(
        JSON.stringify({ reference: "HR-00042", organization_name: TARGET.organization_name, location_label: "Laundry room" }),
        { status: 201 },
      );
    }
    return new Response(JSON.stringify({ detail: "Not Found" }), { status: 404 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

describe("public QR complaint form", () => {
  it("opens without signing in and shows the scanned location", async () => {
    const calls = installFetch();
    render(<QRScanPage token={TOKEN} navigate={vi.fn()} />);

    expect(await screen.findByRole("heading", { name: "Report a problem" })).toBeInTheDocument();
    expect(screen.getByText("Laundry room")).toBeInTheDocument();
    expect(screen.getByText("Demo Harbour House")).toBeInTheDocument();
    const headers = (calls[0]?.init?.headers ?? {}) as Record<string, string>;
    expect(headers.Authorization).toBeUndefined();
  });

  it("validates required fields before sending", async () => {
    const user = userEvent.setup();
    const calls = installFetch();
    render(<QRScanPage token={TOKEN} navigate={vi.fn()} />);
    await screen.findByRole("heading", { name: "Report a problem" });

    await user.click(screen.getByRole("button", { name: "Send report" }));

    expect(screen.getByText("Enter your name.")).toBeInTheDocument();
    expect(screen.getByText(/phone number or email/i)).toBeInTheDocument();
    expect(calls.some((call) => call.url.pathname.endsWith("/reports"))).toBe(false);
  });

  it("submits the report and shows a reference number", async () => {
    const user = userEvent.setup();
    const calls = installFetch();
    render(<QRScanPage token={TOKEN} navigate={vi.fn()} />);
    await screen.findByRole("heading", { name: "Report a problem" });

    await user.selectOptions(screen.getByLabelText("Type of problem"), "PLUMBING");
    await user.type(screen.getByLabelText("What’s wrong?"), "Washing machine leaking");
    await user.type(screen.getByLabelText("Details"), "Water under machine 2");
    await user.type(screen.getByLabelText("Your name"), "Priya Sharma");
    await user.type(screen.getByLabelText("Phone or email"), "+91 98765 43210");
    await user.click(screen.getByRole("button", { name: "Send report" }));

    expect(await screen.findByRole("heading", { name: "Report sent" })).toBeInTheDocument();
    expect(screen.getByText("HR-00042")).toBeInTheDocument();
    const post = calls.find((call) => call.url.pathname.endsWith("/reports"));
    expect(post?.init?.method).toBe("POST");
    const body = post?.init?.body as FormData;
    expect(body.get("category")).toBe("PLUMBING");
    expect(body.get("reporter_contact")).toBe("+91 98765 43210");
    expect(body.get("website")).toBe("");
  });

  it("explains when a code has been revoked", async () => {
    installFetch((url) =>
      url.pathname.endsWith(`/public/qr/${TOKEN}`)
        ? new Response(JSON.stringify({ detail: "inactive" }), { status: 404 })
        : undefined,
    );
    render(<QRScanPage token={TOKEN} navigate={vi.fn()} />);

    expect(await screen.findByRole("heading", { name: "QR code not available" })).toBeInTheDocument();
    expect(screen.getByText(/no longer active/i)).toBeInTheDocument();
  });

  it("shows server-side field errors", async () => {
    const user = userEvent.setup();
    installFetch((url) =>
      url.pathname.endsWith("/reports")
        ? new Response(
            JSON.stringify({ detail: [{ loc: ["body", "reporter_contact"], msg: "Enter a valid phone number or email address.", type: "value_error" }] }),
            { status: 422 },
          )
        : undefined,
    );
    render(<QRScanPage token={TOKEN} navigate={vi.fn()} />);
    await screen.findByRole("heading", { name: "Report a problem" });
    await user.type(screen.getByLabelText("What’s wrong?"), "Broken light");
    await user.type(screen.getByLabelText("Details"), "Corridor light");
    await user.type(screen.getByLabelText("Your name"), "Sam");
    await user.type(screen.getByLabelText("Phone or email"), "sam@example.test");
    await user.click(screen.getByRole("button", { name: "Send report" }));

    await waitFor(() => expect(screen.getByText("Enter a valid phone number or email address.")).toBeInTheDocument());
  });
});
