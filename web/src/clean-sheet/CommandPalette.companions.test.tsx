import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../pages/connected/ConnectedApp";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const LIBRARY_EMPTY = { catalogue: { real: [] }, workspace: { runs: {} } };
const TRIGGER_NAME = "Search issuers, watchlists, or metrics…, open command palette";
const LOAD_TIMEOUT = { timeout: 5000 };

function urlOf(input: RequestInfo | URL): string {
  return typeof input === "string"
    ? input
    : input instanceof URL
      ? input.pathname + input.search
      : input.url;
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
  it("opens via top-bar trigger and Cmd+K with zero disabled AI controls", async () => {
    stubFetch({
      "/connected/watchlists": () => Response.json({ watchlists: [], revision: "r1" }),
    });
    render(<ConnectedApp path="/help" mode="live" />);
    const trigger = screen.getByRole("button", { name: TRIGGER_NAME });
    expect(trigger).toHaveTextContent(/Search issuers, watchlists, or metrics…/);
    expect(screen.queryByRole("button", { name: /Ask (Coverage|AI)/i })).toBeNull();
    fireEvent.keyDown(window, { key: "k", metaKey: true });
    const dialog = screen.getByRole("dialog", { name: "Command palette" });
    expect(dialog).toHaveAttribute("open");
    expect(within(dialog).queryByRole("button", { name: /Ask (Coverage|AI)/i })).toBeNull();
    for (const btn of within(dialog).getAllByRole("button")) expect(btn).toBeEnabled();
    await waitFor(() => {
      expect(
        within(dialog).getByRole("option", { name: /Search sources & filings/ }),
      ).toBeVisible();
    });
  }, 15000);

  it("routes filing search strictly to /?tab=evidence and Wave 5 presets/metrics to /coverage", async () => {
    stubFetch({
      "/connected/screens?schema=2": () =>
        Response.json({ screens: [{ id: "v/2", name: "Desk view" }] }),
      "/connected/watchlists": () =>
        Response.json({
          watchlists: [
            {
              id: "wl-eu",
              name: "EU Packaging Focus",
              kind: "issuers",
              items: ["corvane", "northbridge"],
              shared: true,
            },
          ],
          revision: "r1",
        }),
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
    stubFetch({
      "/connected/watchlists": () => new Response(null, { status: 404 }),
      "/signal/api/snapshot?format=2": () =>
        Response.json({
          scenes: [
            {
              id: "main",
              snapshot: {
                feed: {
                  stories: [
                    {
                      id: "st-42",
                      kindLabel: "News",
                      headline: "Tessaly Telecom agrees the sale of its towers",
                      source: { name: "Harbour Wire" },
                      time: "40 min ago",
                      issuers: [{ id: "tessaly", name: "Tessaly Telecom" }],
                    },
                  ],
                },
              },
            },
          ],
        }),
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
