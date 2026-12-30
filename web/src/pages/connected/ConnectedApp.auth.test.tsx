import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeDeferred } from "../iq/iqTestHelpers";
import { ConnectedApp } from "./ConnectedApp";

vi.mock("../iq/IqChat", () => ({
  IqChat: ({ sessionId }: { sessionId?: string }) => <h1>{sessionId ? "IQ session" : "IQ"}</h1>,
}));
vi.mock("../iq/Memory", () => ({ Memory: () => <h1>IQ Memory</h1> }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const iqRail = () => within(screen.getByRole("navigation", { name: "Areas" }));

function serveAnalyst(capabilities?: unknown) {
  const fetchMock = vi.fn((path: string) =>
    Promise.resolve(
      path === "/auth/me"
        ? Response.json({
            account: { id: 7, display_name: "Ada", profile_type: "analyst", capabilities },
          })
        : path === "/connected/iq/workspace-flags"
          ? Response.json({
              workspacePreview: false,
              previewSendEnabled: false,
              selectionWritesEnabled: false,
            })
          : new Response(null, { status: 404 }),
    ),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("signed-in IQ access", () => {
  it.each([
    ["/iq", "IQ"],
    ["/iq/s/0123456789abcdef0123456789abcdef", "IQ session"],
  ])("opens %s for an Analyst with the IQ capability", async (path, heading) => {
    serveAnalyst({ iq_access: true });
    render(<ConnectedApp path={path} mode="live" signIn />);
    expect(await screen.findByRole("heading", { name: heading })).toBeVisible();
    expect(iqRail().getByRole("link", { name: "Research Notes" })).toHaveAttribute("href", "/iq");
    expect(iqRail().queryByRole("link", { name: "Admin" })).toBeNull();
  });

  it.each(["/admin", "/admin/spend", "/iq/admin", "/iq/memory"])(
    "keeps %s Admin-only for an Analyst with the IQ capability",
    async (path) => {
      const fetchMock = serveAnalyst({ iq_access: true });
      render(<ConnectedApp path={path} mode="live" signIn />);
      expect(await screen.findByRole("heading", { name: "Page not found" })).toBeVisible();
      expect(iqRail().getByRole("link", { name: "Research Notes" })).toBeVisible();
      expect(iqRail().queryByRole("link", { name: "Admin" })).toBeNull();
      expect(fetchMock).not.toHaveBeenCalledWith("/connected/context", expect.anything());
      expect(fetchMock).not.toHaveBeenCalledWith("/connected/iq/admin/stops", expect.anything());
    },
  );

  it("opens /iq/memory for a signed-in Admin", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) =>
        Promise.resolve(
          path === "/auth/me"
            ? Response.json({ account: { id: 7, display_name: "Ada", profile_type: "admin" } })
            : new Response(null, { status: 404 }),
        ),
      ),
    );
    render(<ConnectedApp path="/iq/memory" mode="live" signIn />);
    expect(await screen.findByRole("heading", { name: "IQ Memory" })).toBeVisible();
  });

  it.each([undefined, null, {}, { iq_access: false }, { iq_access: "true" }])(
    "refuses /iq for an Analyst with capabilities %j",
    async (capabilities) => {
      serveAnalyst(capabilities);
      render(<ConnectedApp path="/iq" mode="live" signIn />);
      expect(await screen.findByRole("heading", { name: "Page not found" })).toBeVisible();
      expect(iqRail().queryByRole("link", { name: "Research Notes" })).toBeNull();
    },
  );

  it("withholds a restored Analyst's IQ access while the grant is rechecked", async () => {
    serveAnalyst({ iq_access: true });
    render(<ConnectedApp path="/iq" mode="live" signIn />);
    await screen.findByRole("heading", { name: "IQ" });
    const profile = makeDeferred();
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) =>
        path === "/auth/me"
          ? profile.promise
          : Promise.resolve(new Response(null, { status: 404 })),
      ),
    );
    fireEvent(window, new PageTransitionEvent("pageshow", { persisted: true }));
    expect(screen.getByRole("status", { name: "Loading this page" })).toBeVisible();
    expect(iqRail().queryByRole("link", { name: "Research Notes" })).toBeNull();
    await act(async () => {
      profile.resolve(
        Response.json({ account: { id: 7, display_name: "Ada", profile_type: "analyst" } }),
      );
      await profile.promise;
    });
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeVisible();
  });

  it.each(["/iq", "/iq/admin", "/admin/spend"])(
    "withholds %s and its rail links in a read-only preview",
    (path) => {
      const fetchMock = serveAnalyst({ iq_access: true });
      render(<ConnectedApp path={path} mode="live" readOnly signIn />);
      expect(screen.getByRole("heading", { name: "Page not found" })).toBeVisible();
      expect(iqRail().queryByRole("link", { name: "Research Notes" })).toBeNull();
      expect(iqRail().queryByRole("link", { name: "Admin" })).toBeNull();
      expect(fetchMock).not.toHaveBeenCalledWith("/auth/me", expect.anything());
    },
  );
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
    // The signed-in bell reads its unread count (R17-32): those two routes answer 404 here, as a
    // service with no saved screens and no runs would, and are counted apart from /auth/me.
    const pathOf = (input: RequestInfo | URL) =>
      typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
    const fetchMock = vi.fn((input: RequestInfo | URL): Promise<Response> => {
      if (["/connected/notifications", "/connected/activity"].includes(pathOf(input)))
        return Promise.resolve(new Response(null, { status: 404 }));
      expect(pathOf(input)).toBe("/auth/me");
      return Promise.resolve(
        Response.json({
          account: { id: 743811, display_name: "Ada L", profile_type: "reader" },
        }),
      );
    });
    const meReads = () =>
      fetchMock.mock.calls.filter(([input]) => pathOf(input) === "/auth/me").length;
    vi.stubGlobal("fetch", fetchMock);
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    render(<ConnectedApp path="/missing" search="" mode="live" signIn />);
    // One role check at mount; the account popover loads a fresh profile on first open.
    await waitFor(() => {
      expect(meReads()).toBe(1);
    });
    fireEvent.click(screen.getByRole("button", { name: "Account menu" }));
    const accountButton = await screen.findByRole("button", { name: "Ada L · Reader" });
    expect(accountButton).toHaveAttribute("aria-controls", "account-controls");
    expect(document.getElementById("account-controls")).toHaveAttribute("hidden");
    fireEvent.click(accountButton);
    expect(screen.getByText("Ada L")).toBeInTheDocument();
    expect(screen.getByText("Reader profile")).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent("743811");
    expect(meReads()).toBe(2);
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
