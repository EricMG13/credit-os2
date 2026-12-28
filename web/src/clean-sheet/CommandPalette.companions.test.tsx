import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { sessionEndedStore, watchSessionEnd } from "../pages/connected/api";
import { ConnectedApp } from "../pages/connected/ConnectedApp";

afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
  sessionEndedStore.reset();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const LIBRARY_EMPTY = { catalogue: { real: [] }, workspace: { runs: {} } };
const TRIGGER_NAME = "Search, open command palette";
const LOAD_TIMEOUT = { timeout: 5000 };

function urlOf(input: RequestInfo | URL): string {
  if (typeof input === "string") return input;
  return input instanceof URL ? input.pathname + input.search : input.url;
}

function stubFetch(routes: Record<string, () => Response>) {
  const spy = vi.fn((input: RequestInfo | URL) => {
    const url = urlOf(input);
    const handler = routes[url] ?? routes[url.split("?")[0] ?? url];
    return Promise.resolve(handler ? handler() : new Response(null, { status: 404 }));
  });
  vi.stubGlobal("fetch", spy);
  return spy;
}

describe("Wave 6 PR 6D Global Shell & CommandPalette companions", () => {
  it.each(["/?tab=evidence", "/"])(
    "loads Evidence Hub issuers from %s",
    async (path) => {
      window.history.replaceState(null, "", path);
      const run = {
        id: "ridge",
        issuer: "ridge",
        name: "Kestrel Ridge",
        period: "FY26",
        title: "Full",
        date: "2026-11-20",
        metrics: {},
      };
      const library = vi.fn(() => Response.json({ ...LIBRARY_EMPTY, catalogue: { real: [run] } }));
      stubFetch({ "/connected/library": library });
      render(<ConnectedApp path="/" mode="live" />);
      const tab = await screen.findByRole("tab", { name: "Evidence Hub" }, LOAD_TIMEOUT);
      const trigger = await screen.findByRole("button", { name: TRIGGER_NAME });
      const findIssuer = () => screen.findByRole("option", { name: /Kestrel Ridge/ }, LOAD_TIMEOUT);
      if (path === "/") {
        fireEvent.click(trigger);
        expect(await findIssuer()).toBeVisible();
        expect(library).toHaveBeenCalledTimes(1);
        fireEvent.click(screen.getByRole("button", { name: "Close command palette" }));
        fireEvent.click(tab);
        expect(window.location.search).toBe("?tab=evidence");
      }
      fireEvent.click(trigger);
      expect(await findIssuer()).toBeVisible();
      expect(library).toHaveBeenCalledTimes(path === "/" ? 2 : 1);
    },
    15_000,
  );

  it("shows a status when the watchlists read returns 500", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    stubFetch({ "/connected/watchlists": () => new Response(null, { status: 500 }) });
    render(<ConnectedApp path="/help" mode="live" />);
    fireEvent.click(screen.getByRole("button", { name: TRIGGER_NAME }));
    const dialog = within(screen.getByRole("dialog", { name: "Command palette" }));
    expect(await dialog.findByRole("status")).toHaveTextContent(
      "Some search results could not be loaded (watchlists).",
    );
  });

  it("ends the session on a Signal snapshot GET 401", async () => {
    stubFetch({ "/signal/api/snapshot?format=2": () => Response.json({}, { status: 401 }) });
    watchSessionEnd();
    const snapshot = "/signal/api/snapshot?format=2";
    expect((await fetch(snapshot, { method: "POST" })).status).toBe(401);
    expect(sessionEndedStore.snapshot()).toBe(false);
    expect((await fetch(snapshot)).status).toBe(401);
    expect(sessionEndedStore.snapshot()).toBe(true);
  });

  it("opens via top-bar trigger and Cmd+K with zero disabled AI controls", async () => {
    stubFetch({
      "/connected/watchlists": () => Response.json({ watchlists: [], revision: "r1" }),
    });
    render(<ConnectedApp path="/help" mode="live" />);
    const trigger = screen.getByRole("button", { name: TRIGGER_NAME });
    expect(trigger).toHaveTextContent(/^Search, open command palette/);
    expect(trigger).toHaveAttribute("title", "Open command palette");
    expect(screen.queryByRole("button", { name: /Ask (Coverage|AI)/i })).toBeNull();
    fireEvent.keyDown(window, { key: "k", metaKey: true });
    const dialog = screen.getByRole("dialog", { name: "Command palette" });
    expect(dialog).toHaveAttribute("open");
    expect(within(dialog).queryByRole("button", { name: /Ask (Coverage|AI)/i })).toBeNull();
    for (const btn of within(dialog).getAllByRole("button")) expect(btn).toBeEnabled();
    expect(
      await within(dialog).findByRole("option", { name: /Search sources & filings/ }),
    ).toBeVisible();
  }, 15000);

  it("routes filing search strictly to /?tab=evidence and Wave 5 presets/metrics to /coverage", async () => {
    const watchlist = {
      id: "wl-eu",
      name: "EU Packaging Focus",
      kind: "issuers",
      items: ["corvane", "northbridge"],
      shared: true,
    };
    stubFetch({
      "/connected/screens?schema=2": () =>
        Response.json({ screens: [{ id: "v/2", name: "Desk view" }] }),
      "/connected/watchlists": () => Response.json({ watchlists: [watchlist], revision: "r1" }),
    });
    render(<ConnectedApp path="/help" mode="live" />);
    fireEvent.click(screen.getByRole("button", { name: TRIGGER_NAME }));
    const dialog = screen.getByRole("dialog", { name: "Command palette" });
    const combobox = within(dialog).getByRole("combobox");

    const wl = await within(dialog).findByRole(
      "option",
      { name: /EU Packaging Focus/ },
      LOAD_TIMEOUT,
    );
    expect(wl).toHaveAttribute("href", "/coverage?watchlist=wl-eu");

    const saved = await within(dialog).findByRole("option", { name: /Desk view/ }, LOAD_TIMEOUT);
    expect(saved).toHaveAttribute("href", "/coverage?view=v%2F2");
    expect(combobox).toHaveAccessibleName("Search destinations, watchlists, saved views and more");
    expect(combobox).toHaveAttribute(
      "placeholder",
      "Search destinations, watchlists, saved views and more",
    );
    expect(combobox).toHaveAccessibleDescription("Also search Coverage tools.");

    fireEvent.change(combobox, { target: { value: "filing" } });
    const evidence = within(dialog).getByRole("option", { name: /Search sources & filings/ });
    expect(evidence).toHaveAttribute("href", "/?tab=evidence");

    fireEvent.change(combobox, { target: { value: "Credit Scorecard" } });
    const preset = within(dialog).getByRole("option", { name: /Credit Scorecard/ });
    expect(preset).toHaveAttribute("href", "/coverage?pack=credit_scorecard");

    fireEvent.change(combobox, { target: { value: "Net leverage" } });
    const metric = within(dialog).getByRole("option", { name: /Net leverage/ });
    expect(metric).toHaveAttribute("href", "/coverage?metric=cp1.ratio.net_lev");
  }, 15000);

  it("skips /connected/watchlists and Signal headlines in readOnly and Preview modes", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const spy = stubFetch({
      "/connected/library": () =>
        Response.json({
          ...LIBRARY_EMPTY,
          preview: { reason: "Retained test preview" },
        }),
    });
    const first = render(<ConnectedApp path="/" mode="live" readOnly signal />);
    await screen.findByText("No reports yet", {}, LOAD_TIMEOUT);
    fireEvent.click(screen.getByRole("button", { name: TRIGGER_NAME }));
    expect(
      screen.getByRole("combobox", { name: "Search destinations and Coverage tools" }),
    ).toHaveAttribute("placeholder", "Search destinations and Coverage tools");
    expect(screen.getByRole("option", { name: /Search sources & filings/ })).toHaveAttribute(
      "href",
      "/?tab=evidence",
    );
    expect(spy.mock.calls.some(([u]) => urlOf(u).includes("/connected/watchlists"))).toBe(false);
    expect(spy.mock.calls.some(([u]) => urlOf(u).includes("/signal/api/snapshot"))).toBe(false);
    first.unmount();

    spy.mockClear();
    render(<ConnectedApp path="/" mode="live" signal={false} />);
    await screen.findByText("Retained test preview", {}, LOAD_TIMEOUT);
    fireEvent.click(screen.getByRole("button", { name: TRIGGER_NAME }));
    expect(spy.mock.calls.some(([u]) => urlOf(u).includes("/connected/watchlists"))).toBe(false);
    expect(spy.mock.calls.some(([u]) => urlOf(u).includes("/signal/api/snapshot"))).toBe(false);
    expect(warn).not.toHaveBeenCalled();
  }, 15000);

  it("tolerates /connected/watchlists 404 silently and loads Signal headlines only when hasSignal && !readOnly", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const story = {
      id: "st-42",
      kindLabel: "News",
      headline: "Tessaly Telecom agrees the sale of its towers",
      source: { name: "Harbour Wire" },
      time: "40 min ago",
      issuers: [{ id: "tessaly", name: "Tessaly Telecom" }],
    };
    stubFetch({
      "/connected/watchlists": () => new Response(null, { status: 404 }),
      "/signal/api/snapshot?format=2": () =>
        Response.json({ scenes: [{ id: "main", snapshot: { feed: { stories: [story] } } }] }),
    });
    render(<ConnectedApp path="/help" mode="live" signal />);
    fireEvent.click(screen.getByRole("button", { name: TRIGGER_NAME }));
    const dialog = screen.getByRole("dialog", { name: "Command palette" });
    const headline = await within(dialog).findByRole(
      "option",
      { name: /Tessaly Telecom agrees the sale of its towers/ },
      LOAD_TIMEOUT,
    );
    expect(headline).toHaveAttribute("href", "/signal#/signal/main/issuer/tessaly");
    expect(warn).not.toHaveBeenCalled();
  }, 15000);
});
