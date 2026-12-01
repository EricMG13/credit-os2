// R18-12: the next event is the earliest on or after today (the browser's date, injected here).
// Hand-written answer: with today = 2026-12-01, Zeta's 2026-11-30 event is past, so Zeta shows
// "No upcoming event" and sorts after Alpha (2027-02-01), though both are after the run's as-of date.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { groupIssuers } from "./group";
import { ShelfList } from "./ShelfList";
import type { LibraryIndex } from "../publishedReport";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
class Unseen {
  observe() {}
  disconnect() {}
}
const SHA = (c: string) => c.repeat(64);
const snap = (folder: string, date: string, name: string, c: string) => ({
  catalogue: { real: [] },
  workspace: {
    runs: {
      run: {
        folder,
        asOf: "2026-03-31",
        modules: { "CP-2D": { outputs: [`${folder}/l`], default: `${folder}/l` } },
      },
    },
    outputs: {
      [`${folder}/l`]: {
        id: `${folder}/l`,
        run: "run",
        module: "CP-2D",
        label: "Liquidity",
        href: "",
        sha256: SHA(c),
        events: [{ table: 20, lane: "Dated events" }],
      },
    },
    handoffs: {
      [SHA(c)]: [
        {
          heading: "Events: Dated events",
          line: 19,
          level: 3,
          blocks: [
            {
              type: "table",
              line: 20,
              headers: EVENT_HEADERS,
              rows: [
                {
                  line: 22,
                  cells: [
                    date,
                    "day",
                    "2026-01-01",
                    name,
                    "Scheduled — Contract",
                    "x",
                    "Refinancing",
                  ],
                },
              ],
            },
          ],
        },
      ],
    },
    models: [],
  },
  chips: {},
});
const entry = (id: string, name: string) => ({
  id,
  name,
  issuer: name,
  title: "Full credit assessment",
  date: "2026-03-31",
  sector: "X",
  period: "FY2025",
  metrics: {},
});
const library: LibraryIndex = {
  catalogue: { real: [entry("a-1", "Alpha"), entry("z-1", "Zeta")] },
  workspace: {
    runs: {
      a: { folder: "a-1", issuerKey: "alpha", pathway: "credit_snapshot" },
      z: { folder: "z-1", issuerKey: "zeta", pathway: "credit_snapshot" },
    },
  },
};

it("excludes an event before today, shows No upcoming event, and sorts that issuer last", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        Response.json(
          url.includes("z-1")
            ? snap("z-1", "2026-11-30", "Zeta note", "b")
            : snap("a-1", "2027-02-01", "Alpha bond", "a"),
        ),
      ),
    ),
  );
  vi.stubGlobal("IntersectionObserver", Unseen);
  render(
    <ShelfList
      rows={groupIssuers(library)}
      sort="next"
      groupBy="none"
      news={undefined}
      slots={new Map()}
      today="2026-12-01"
    />,
  );
  await waitFor(() => {
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual([
      "Alpha",
      "Zeta",
    ]);
  });
  const zeta = screen.getByRole("heading", { level: 3, name: "Zeta" }).closest("li");
  const alpha = screen.getByRole("heading", { level: 3, name: "Alpha" }).closest("li");
  await waitFor(() => {
    expect(within(zeta as HTMLElement).getByText("No upcoming event")).toBeInTheDocument();
  });
  expect(within(alpha as HTMLElement).getByText("1 February 2027")).toBeInTheDocument();
});
