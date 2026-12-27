// Signal in the connected app: the rail item and the page at /signal exist only where the server
// hosts Signal, and never in a read-only preview.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import sample from "../signal/live/snapshot.sample.json";
import { ConnectedApp, preloadPage } from "./ConnectedApp";
import { routeOf } from "./connectedRoutes";

function serve() {
  const fetch = vi.fn<(address: string, init?: RequestInit) => Promise<Response>>((address) =>
    Promise.resolve(
      Response.json(
        address === "/signal/api/snapshot?format=2"
          ? sample
          : address === "/connected/signal-linked"
            ? { linked: [] }
            : { catalogue: { real: [] }, workspace: { runs: {} } },
      ),
    ),
  );
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const rail = () => within(screen.getByRole("navigation", { name: "Areas" }));
const areas = () =>
  rail()
    .getAllByRole("link")
    .map((link) => [link.textContent, link.getAttribute("href")]);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
  document.title = "Credit OS";
});

describe("where the server hosts Signal", () => {
  it.each(["/signal", "/signal/"])("draws %s edge to edge", { timeout: 10_000 }, async (path) => {
    const fetch = serve();
    // As connected-main starts the app: the page's file is asked for before the app is drawn.
    await preloadPage(path, false, true);
    render(<ConnectedApp path={path} mode="live" signal />);
    expect(await screen.findByRole("heading", { level: 1, name: "For you" })).toBeVisible();
    expect(document.title).toBe("Signal — Credit OS");
    expect(areas()).toEqual([
      ["Credit OS", "/coverage"], // Q3
      ["Coverage", "/coverage"],
      ["Library", "/"],
      ["Signal", "/signal"],
      ["Runs", "/runs"],
      ["Research Notes", "/iq"],
      ["Account & settings", "/settings"],
      ["Help", "/help"],
    ]);
    expect(rail().getByRole("link", { name: "Signal" })).toHaveAttribute("aria-current", "page");
    expect(rail().getByRole("link", { name: "Library" })).not.toHaveAttribute("aria-current");
    // The frame fills the page region: CleanShell bleed leaves padding out, and SignalLive reads the library bridge once.
    expect(screen.getByRole("main")).toHaveClass("cs-main", "cs-main-bleed");
    expect(screen.getByRole("main").className).not.toMatch(/\bp-\d/);
    expect(fetch.mock.calls.map(([address]) => address)).toEqual([
      "/connected/library",
      "/connected/signal-linked", // the bridge's links (R17-13), read beside the library once
      "/signal/api/snapshot?format=2",
      "/connected/watchlists",
      "/connected/signal/run-changes",
    ]);
  });

  it("lists Signal on the other pages, where it is not the current area", async () => {
    serve();
    await preloadPage("/", false, true);
    render(<ConnectedApp path="/" mode="live" signal />);
    await screen.findByText("No reports yet");
    expect(rail().getByRole("link", { name: "Signal" })).toHaveAttribute("href", "/signal");
    expect(rail().getByRole("link", { name: "Signal" })).not.toHaveAttribute("aria-current");
    expect(rail().getByRole("link", { name: "Library" })).toHaveAttribute("aria-current", "page");
    expect(rail().getByRole("link", { name: "Help" })).toHaveAttribute("href", "/help");
    expect(rail().getByRole("link", { name: "Account & settings" })).toHaveAttribute(
      "href",
      "/settings",
    );
    expect(screen.getByRole("main")).toHaveClass("cs-main");
    expect(screen.getByRole("main")).not.toHaveClass("cs-main-bleed");
  });

  it("asks ahead for the page's file only: the snapshot is read by the page", async () => {
    const fetch = serve();
    await preloadPage("/signal", false, true);
    expect(fetch).not.toHaveBeenCalled();
    render(<ConnectedApp path="/signal" mode="live" signal />);
    expect(screen.queryByRole("status", { name: "Loading this page" })).toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "Signal" })).toBeVisible();
  });
});

describe("without one", () => {
  it.each([
    ["no service is set", "live", { signal: false, readOnly: false }],
    ["the app is a read-only preview", "live", { signal: true, readOnly: true }],
    ["the app is synthetic", "synthetic", { signal: true, readOnly: false }],
  ] as const)("has no rail item and no page at /signal when %s", async (_, mode, flags) => {
    const fetch = serve();
    await preloadPage("/signal", flags.readOnly, flags.signal);
    render(<ConnectedApp path="/signal" mode={mode} {...flags} />);
    expect(screen.getByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
    expect(rail().queryByRole("link", { name: "Signal" })).toBeNull();
    if (flags.readOnly) expect(screen.queryByRole("link", { name: "Start run" })).toBeNull();
    expect(screen.getByRole("main")).toHaveClass("cs-main");
    expect(screen.getByRole("main")).not.toHaveClass("cs-main-bleed");
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe("Admin navigation", () => {
  it.each([
    ["/admin", "overview"],
    ["/admin/overview", "overview"],
    ["/admin/spend", "spend"],
    ["/admin/analytics", "analytics"],
    ["/admin/users", "users"],
    ["/admin/data", "data"],
    ["/admin/maintenance/", "maintenance"],
  ])("parses %s as its Admin tab", (path, tab) => {
    expect(routeOf(path, false)).toEqual({ kind: "admin", tab });
  });

  it.each(["/admin/unknown", "/admin/spend/extra", "/admin//"])("leaves %s unmatched", (path) => {
    expect(routeOf(path, false)).toEqual({ kind: "missing" });
  });

  it("opens the Admin workspace at /admin/spend for a verified Admin", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((address: string) => {
        if (address === "/auth/me")
          return Promise.resolve(
            Response.json({ account: { id: 7, display_name: "Ada", profile_type: "admin" } }),
          );
        if (address === "/connected/context")
          return Promise.resolve(
            Response.json({ run_access: { can_prepare: true, analyst_name: "Ada" } }),
          );
        return Promise.resolve(new Response(null, { status: 404 }));
      }),
    );
    render(<ConnectedApp path="/admin/spend" mode="live" signIn />);
    expect(await screen.findByRole("heading", { name: "Admin console" })).toBeVisible();
    expect(rail().getByRole("link", { name: "Admin" })).toHaveAttribute("aria-current", "page");
  });

  it.each(["analyst", "admin"] as const)(
    "offers Admin only to the verified %s role",
    async (role) => {
      vi.stubGlobal(
        "fetch",
        vi.fn((address: string) => {
          if (address === "/auth/me")
            return Promise.resolve(
              Response.json({ account: { id: 7, display_name: "Ada", profile_type: role } }),
            );
          return Promise.resolve(
            Response.json({ catalogue: { real: [] }, workspace: { runs: {} } }),
          );
        }),
      );
      await preloadPage("/", false);
      render(<ConnectedApp path="/" mode="live" signIn />);
      await screen.findByText("No reports yet");
      if (role === "admin") {
        expect(await rail().findByRole("link", { name: "Admin" })).toHaveAttribute(
          "href",
          "/admin",
        );
      } else {
        expect(rail().queryByRole("link", { name: "Admin" })).toBeNull();
        fireEvent.click(
          screen.getByRole("button", {
            name: "Search, open command palette",
          }),
        );
        fireEvent.change(screen.getByRole("combobox"), { target: { value: "admin" } });
        expect(screen.queryByRole("option", { name: "Admin" })).toBeNull();
      }
    },
  );
});

describe("utility pages in a read-only connected preview", () => {
  it.each([
    ["/help/", "Help"],
    ["/settings/", "Account & settings"],
  ])("opens %s directly and marks its navigation link current", async (path, title) => {
    const fetch = serve();
    await preloadPage(path, true);
    render(<ConnectedApp path={path} mode="live" readOnly signal />);
    expect(await screen.findByRole("heading", { level: 1, name: title })).toBeVisible();
    expect(document.title).toBe(`${title} — Credit OS`);
    expect(rail().getByRole("link", { name: title })).toHaveAttribute("aria-current", "page");
    expect(rail().queryByRole("link", { name: "Signal" })).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("hides the Admin link on page restore until the profile is rechecked", async () => {
    let profile = "admin";
    const read = vi.fn((address: string) =>
      Promise.resolve(
        address === "/auth/me"
          ? Response.json({ account: { id: 7, display_name: "Ada", profile_type: profile } })
          : Response.json({ catalogue: { real: [] }, workspace: { runs: {} } }),
      ),
    );
    vi.stubGlobal("fetch", read);
    render(<ConnectedApp path="/" mode="live" signIn />);
    await rail().findByRole("link", { name: "Admin" });
    const before = read.mock.calls.filter(([address]) => address === "/auth/me").length;
    profile = "analyst";
    fireEvent(window, new PageTransitionEvent("pageshow", { persisted: true }));
    expect(rail().queryByRole("link", { name: "Admin" })).toBeNull();
    expect(read.mock.calls.filter(([address]) => address === "/auth/me")).toHaveLength(before + 1);
    await screen.findByText("No reports yet");
    expect(rail().queryByRole("link", { name: "Admin" })).toBeNull();
  });
});
