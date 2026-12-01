import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("connected account controls", () => {
  it("makes no auth request and adds no control without the sign-in meta", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<ConnectedApp path="/missing" search="" mode="synthetic" />);
    expect(screen.queryByRole("button", { name: "Account" })).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each([
    ["synthetic mode", { signIn: true, mode: "synthetic" as const }],
    ["read-only mode", { signIn: true, mode: "live" as const, readOnly: true }],
  ])("keeps account controls off in %s", (_name, props) => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<ConnectedApp path="/missing" search="" {...props} />);
    expect(screen.queryByRole("button", { name: "Account" })).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows the actual account from /auth/me only when sign-in is enabled", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL): Promise<Response> => {
      expect(
        typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url,
      ).toBe("/auth/me");
      return Promise.resolve(
        Response.json({
          account: { id: 743811, display_name: "Ada L", profile_type: "reader" },
        }),
      );
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<ConnectedApp path="/missing" search="" mode="live" signIn />);
    // One role check at mount; the account popover loads a fresh profile on first open.
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledOnce();
    });
    fireEvent.click(screen.getByRole("button", { name: "Account menu" }));
    const accountButton = await screen.findByRole("button", { name: "Ada L · Reader" });
    expect(accountButton).toHaveAttribute("aria-controls", "account-controls");
    expect(document.getElementById("account-controls")).toHaveAttribute("hidden");
    fireEvent.click(accountButton);
    expect(screen.getByText("Ada L")).toBeInTheDocument();
    expect(screen.getByText("Reader profile")).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent("743811");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

describe("signed-in workspace", () => {
  it.each([true, false])("links to available destinations with hosted Signal %s", (signal) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ account: null })));
    render(<ConnectedApp path="/workspace" mode="live" signIn signal={signal} />);
    const destinations = within(screen.getByRole("navigation", { name: "Workspace destinations" }));
    expect(screen.getByRole("heading", { name: "Workspace" })).toBeVisible();
    expect(destinations.getByRole("link", { name: "Library" })).toHaveAttribute("href", "/");
    const start = destinations.getByRole("link", { name: "Start a run" });
    expect(start).toHaveAttribute("href", "/start");
    expect(start).toHaveAccessibleDescription(/Analysts and Admins can prepare and submit/);
    if (signal)
      expect(destinations.getByRole("link", { name: "Signal" })).toHaveAttribute("href", "/signal");
    else expect(destinations.queryByRole("link", { name: "Signal" })).toBeNull();
  });

  it.each([
    { mode: "synthetic" as const, signIn: true },
    { mode: "live" as const, signIn: false },
    { mode: "live" as const, signIn: true, readOnly: true },
  ])("requires a live sign-in runtime %j", (props) => {
    render(<ConnectedApp path="/workspace" {...props} />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeVisible();
  });
});
