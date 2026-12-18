import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";
import { EVENT_HEADERS } from "../visuals/EventLane";

// The Library index omits per-cell trace icons (AGENTS.md; DESIGN.md). The one trace control the
// grid may carry is the next-event one, "Show source for the next event, <issuer>", in the Next
// event cell. Whatever its label, no other cell may hold a "Show source(s) for" control.
const SHA = "d".repeat(64);
const TRACE = /^Show sources? for/i;

const entry = (id: string, name: string) => ({
  id,
  name,
  issuer: name,
  title: "Full credit assessment",
  date: "2026-03-31",
  sector: "",
  period: "FY25",
  metrics: {
    net_leverage: { value: "3.00", unit: "x", period: "FY25" },
    interest_cover: { value: "4.00", unit: "x", period: "FY25" },
  },
});

const calendar = {
  folder: "acme-2026",
  asOf: "2026-03-31",
  pathway: "credit_snapshot",
  modules: { "CP-2D": { outputs: ["acme-2026/liquidity"], default: "acme-2026/liquidity" } },
  outputs: {
    "acme-2026/liquidity": {
      id: "acme-2026/liquidity",
      module: "CP-2D",
      sha256: SHA,
      state: { established: true },
      events: [{ table: 20, lane: "Dated events", gap: null }],
    },
  },
  handoffs: {
    [SHA]: [
      {
        heading: "Events: Dated events",
        level: 3,
        line: 19,
        blocks: [
          {
            type: "table",
            line: 20,
            headers: EVENT_HEADERS,
            rows: [
              {
                line: 22,
                cells: [
                  "2026-09-15",
                  "day",
                  "2026-01-01",
                  "Notes call date",
                  "Scheduled — Contract",
                  "Not a file",
                  "Refinancing",
                ],
              },
            ],
          },
        ],
      },
    ],
  },
};

const library = () => ({
  catalogue: { real: [entry("acme-2026", "Acme Corp"), entry("quiet-2026", "Quiet Issuer")] },
  workspace: {
    runs: {
      a: { folder: "acme-2026", issuerKey: "acme", pathway: "credit_snapshot", calendar },
      q: { folder: "quiet-2026", issuerKey: "quiet", pathway: "credit_snapshot" },
    },
  },
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** Every trace control in the row's cells outside the Next event column, and those inside it. */
function traceControls(row: HTMLElement, nextEventAt: number) {
  const cells = Array.from(
    row.querySelectorAll<HTMLElement>('[role="gridcell"],[role="rowheader"]'),
  );
  const split = { outside: [] as HTMLElement[], inNextEvent: [] as HTMLElement[] };
  cells.forEach((cell, at) => {
    const found = within(cell).queryAllByRole("button", { name: TRACE });
    (at === nextEventAt ? split.inNextEvent : split.outside).push(...found);
  });
  return split;
}

async function open(view: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(library()))),
  );
  render(<ReportLibrary />);
  fireEvent.click(await screen.findByRole("button", { name: view }));
  const grid = screen.getByRole("grid", { name: "Library" });
  const headers = within(grid)
    .getAllByRole("columnheader")
    .map((header) => header.textContent);
  const rows = ["Acme Corp", "Quiet Issuer"].map((name) =>
    screen.getByRole("row", { name: new RegExp(name) }),
  );
  return { headers, rows, nextEventAt: headers.findIndex((text) => /Next event/.test(text)) };
}

describe("the Library index grid carries no per-cell trace control", () => {
  it("Credit metrics view: no metric cell has a trace control of either label", async () => {
    const { rows, headers } = await open("Credit metrics");
    // Not vacuous: the metric figures are drawn, and Acme has a next event with an address.
    expect(headers).toEqual(expect.arrayContaining([expect.stringMatching(/Net lev/)]));
    expect(within(rows[0] as HTMLElement).getByText("3.00x")).toBeVisible();
    for (const row of rows) {
      expect(traceControls(row, -1).outside).toHaveLength(0);
    }
    expect(screen.queryAllByRole("button", { name: TRACE })).toHaveLength(0);
  });

  it("Status & schedule view: only the Next event cell carries one, once, and only for a row with an event", async () => {
    const { rows, nextEventAt } = await open("Status & schedule");
    expect(nextEventAt).toBeGreaterThanOrEqual(0);
    const [acme, quiet] = rows.map((row) => traceControls(row, nextEventAt));
    expect(acme?.outside).toHaveLength(0);
    expect(quiet?.outside).toHaveLength(0);
    expect(acme?.inNextEvent.map((button) => button.getAttribute("aria-label"))).toEqual([
      "Show source for the next event, Acme Corp",
    ]);
    expect(quiet?.inNextEvent).toHaveLength(0);
    expect(screen.queryAllByRole("button", { name: TRACE })).toHaveLength(1);
  });
});
