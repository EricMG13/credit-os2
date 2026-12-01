// Probe R18: sort by next event fetches every row's report once and orders rows by the read dates;
// with sort=issuer and no row in view, no report is read (lazy read kept).
// Answer key (hand): Zeta event 2026-12-10, Alpha event 2027-02-01 -> Zeta first under "next".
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
const snap = (folder: string, date: string, name: string, c: string) => ({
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
                    "day",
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
const library: LibraryIndex = {
  catalogue: { real: [entry("a-1", "Alpha"), entry("z-1", "Zeta")] },
  workspace: {
    runs: {
      a: { folder: "a-1", issuerKey: "alpha", pathway: "credit_snapshot" },
      z: { folder: "z-1", issuerKey: "zeta", pathway: "credit_snapshot" },
    },
  },
};
function serve() {
  const fetchMock = vi.fn((url: string) => {
    const folder =
      new URL(url, "http://x").searchParams.get("folder") ?? (url.includes("z-1") ? "z-1" : "a-1");
    return Promise.resolve(
      Response.json(
        folder === "z-1"
          ? snap("z-1", "2026-12-10", "Zeta note", "b")
          : snap("a-1", "2027-02-01", "Alpha bond", "a"),
      ),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("IntersectionObserver", Unseen);
  return fetchMock;
}
const names = () => screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);

it("sort=issuer with no row in view reads no report", async () => {
  const f = serve();
  render(
    <ShelfList
      rows={groupIssuers(library)}
      sort="issuer"
      groupBy="none"
      news={undefined}
      slots={new Map()}
    />,
  );
  await new Promise((r) => setTimeout(r, 50));
  expect(f).toHaveBeenCalledTimes(0);
});

it("sort=next reads each report once and puts the earlier next event first", async () => {
  const f = serve();
  render(
    <ShelfList
      rows={groupIssuers(library)}
      sort="next"
      groupBy="none"
      news={undefined}
      slots={new Map()}
    />,
  );
  await waitFor(() => {
    expect(names()).toEqual(["Zeta", "Alpha"]);
  });
  await new Promise((r) => setTimeout(r, 50));
  expect(f).toHaveBeenCalledTimes(2);
});

it("does not read a failed report again when the sort wants every row once more", async () => {
  const f = vi.fn(() => Promise.reject(new TypeError("Failed to fetch")));
  vi.stubGlobal("fetch", f);
  vi.stubGlobal("IntersectionObserver", Unseen);
  const rows = groupIssuers(library);
  const view = render(
    <ShelfList rows={rows} sort="next" groupBy="none" news={undefined} slots={new Map()} />,
  );
  await waitFor(() => {
    expect(screen.getAllByText("Dates unavailable")).toHaveLength(2);
  });
  const reads = f.mock.calls.length;
  view.rerender(
    <ShelfList rows={[...rows]} sort="next" groupBy="sector" news={undefined} slots={new Map()} />,
  );
  await new Promise((r) => setTimeout(r, 50));
  expect(f.mock.calls.length).toBe(reads);
});
