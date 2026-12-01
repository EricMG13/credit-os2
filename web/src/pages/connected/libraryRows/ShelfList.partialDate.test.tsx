// R18-7/R18-8: sort by next event places a month-, quarter- or year-precision date inside its span
// (the Calendar's from/to), and the cell draws a partial date in period notation.
// Answer keys (hand): each case lists the order the spans imply; labels are periodLabel's.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { groupIssuers } from "./group";
import { ShelfList } from "./ShelfList";
import type { LibraryIndex } from "../publishedReport";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
class Unseen {
  observe() {}
  disconnect() {}
}
const SHA = (c: string) => c.repeat(64);
const snap = (folder: string, date: string, name: string, c: string, precision = "day") => ({
  catalogue: { real: [] },
  workspace: {
    runs: {
      run: {
        folder,
        asOf: "2026-03-31",
        modules: { "CP-2D": { outputs: [folder + "/l"], default: folder + "/l" } },
      },
    },
    outputs: {
      [folder + "/l"]: {
        id: folder + "/l",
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
                    precision,
                    "2026-01-01",
                    name,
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
type Case = Record<string, [date: string, precision: string]>;
const library = (cases: Case): LibraryIndex => ({
  catalogue: { real: Object.keys(cases).map((n) => entry(`${n}-1`, n)) },
  workspace: {
    runs: Object.fromEntries(
      Object.keys(cases).map((n) => [
        n,
        { folder: `${n}-1`, issuerKey: n, pathway: "credit_snapshot" },
      ]),
    ),
  },
});
async function orderOf(cases: Case) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      const n = Object.keys(cases).find((k) => url.includes(`${k}-1`)) ?? "";
      const [date, precision] = cases[n] ?? ["", "day"];
      return Promise.resolve(
        Response.json(snap(`${n}-1`, date, `${n} event`, n[0] ?? "a", precision)),
      );
    }),
  );
  vi.stubGlobal("IntersectionObserver", Unseen);
  render(
    <ShelfList
      rows={groupIssuers(library(cases))}
      sort="next"
      groupBy="none"
      news={undefined}
      slots={new Map()}
      today="2026-03-31"
    />,
  );
  await waitFor(() => {
    for (const n of Object.keys(cases)) expect(screen.getByText(`${n} event`)).toBeTruthy();
  });
  return screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
}
const cell = (n: string) => screen.getByText(`${n} event`).previousElementSibling?.textContent;

it("a month-precision date sorts inside its month and draws as Dec-26", async () => {
  expect(
    await orderOf({
      alpha: ["2026-12", "month"],
      bravo: ["2027-07-31", "day"],
      charlie: ["2026-11-30", "day"],
    }),
  ).toEqual(["charlie", "alpha", "bravo"]);
  expect(cell("alpha")).toBe("Dec-26");
  expect(cell("bravo")).toBe("31 July 2027");
});

it("a quarter-precision date sorts from its first day, ahead of a later day inside it, and draws as Q4-26", async () => {
  expect(
    await orderOf({
      alpha: ["2026-Q4", "quarter"],
      bravo: ["2027-01-15", "day"],
      charlie: ["2026-09-30", "day"],
      delta: ["2026-10-15", "day"],
    }),
  ).toEqual(["charlie", "alpha", "delta", "bravo"]);
  expect(cell("alpha")).toBe("Q4-26");
});

it("a year-precision date sorts from 1 January, and draws as the year", async () => {
  expect(
    await orderOf({
      alpha: ["2027", "year"],
      bravo: ["2026-12-31", "day"],
      charlie: ["2027-06-30", "day"],
    }),
  ).toEqual(["bravo", "alpha", "charlie"]);
  expect(cell("alpha")).toBe("2027");
});
