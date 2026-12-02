// G-5 / §1.9.6 rule 3: a gauge with no figure draws no tile; it is counted on the module's source
// icon and listed in Evidence > What's missing, with the reason as written.
import { cleanup, configure, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../ConnectedApp";
import type { Snapshot } from "../publishedReport";

configure({ asyncUtilTimeout: 5000 });
const READER = { timeout: 30000 };
const SHA = "e".repeat(64);
const EVIDENCE = {
  sources: [],
  unused: [],
  unrecorded: [],
  noSourcesModules: [],
  handoffs: [],
  zip: null,
  downloads: [],
  record: { hashes: [], instructions: [], calls: [], cap: null },
};

const chart = (title: string, line: number, headers: string[], rows: [number, ...string[]][]) => ({
  heading: `Chart data: ${title}`,
  level: 3,
  line,
  blocks: [
    {
      type: "table",
      line: line + 2,
      headers: ["Period", ...headers, "Reporting unit", "Basis and limitation"],
      rows: rows.map(([at, ...cells]) => ({ line: at, cells })),
    },
  ],
});

const periodTable = {
  heading: "Period table",
  level: 3,
  line: 10,
  blocks: [
    {
      type: "table",
      line: 12,
      headers: ["Period", "Start", "End"],
      rows: [
        { line: 14, cells: ["FY2023", "2023-01-01", "2023-12-31"] },
        { line: 15, cells: ["FY2024", "2024-01-01", "2024-12-31"] },
      ],
    },
  ],
};

const coverage = (rows: [number, ...string[]][]) => ({
  heading: "Coverage data",
  level: 3,
  line: 60,
  blocks: [
    {
      type: "table",
      line: 62,
      headers: ["Field", "Period", "Value", "Unit", "Basis"],
      rows: rows.map(([at, ...cells]) => ({ line: at, cells })),
    },
  ],
});

type Variant = {
  periods?: [string, string];
  cash?: string;
  coverage?: [number, ...string[]][];
};

function snapshot({ periods = ["FY2023", "FY2024"], cash = "275", coverage: typed }: Variant = {}) {
  const id = "northbridge-2026/outputs/CP-1.md";
  return {
    catalogue: { real: [] },
    workspace: {
      runs: {
        north: {
          folder: "northbridge-2026",
          issuer: "Northbridge",
          issuerKey: "northbridge-2026",
          title: "Full credit assessment",
          period: "FY2024",
          asOf: "2025-03-31",
          pathway: "credit_snapshot",
          modules: { "CP-1": { outputs: [id], default: id } },
          changes: { first_run: true },
          evidence: EVIDENCE,
        },
      },
      outputs: {
        [id]: {
          id,
          run: "north",
          module: "CP-1",
          label: "Financial foundation",
          href: id,
          sha256: SHA,
          state: { established: true, declared: null },
        },
      },
      handoffs: {
        [SHA]: [
          periodTable,
          chart(
            "leverage",
            20,
            ["Total debt / EBITDA", "Net debt / EBITDA"],
            [
              [24, periods[0], "3.75", "3.00", "x", "Synthetic."],
              [25, periods[1], "2.80", "2.25", "x", "Synthetic."],
            ],
          ),
          chart(
            "interest cover",
            30,
            ["EBITDA / cash interest"],
            [
              [34, periods[0], "3.20", "x", "Synthetic."],
              [35, periods[1], "4.00", "x", "Synthetic."],
            ],
          ),
          chart(
            "liquidity",
            40,
            ["Cash"],
            [
              [44, periods[0], "300", "US$m", "Synthetic."],
              [45, periods[1], cash, "US$m", "Synthetic."],
            ],
          ),
          ...(typed ? [coverage(typed)] : []),
        ],
      },
      models: [],
    },
    chips: {},
  } as unknown as Snapshot;
}

function open(hash: string, variant?: Variant) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(snapshot(variant)))),
  );
  window.history.replaceState(null, "", `/report/northbridge-2026#${hash}`);
  render(<ConnectedApp path="/report/northbridge-2026" mode="synthetic" />);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

const UNORDERED = "The reported periods could not be ordered.";
const CASH_GAP = "Not supplied: not stated in northbridge-filing.txt page 4 [E3]";

/** The unordered periods hide Total leverage, Net leverage, Interest cover and Cash (and no
 * Undrawn facilities column exists): each is a gap row; the reason is the module page reader's own. */
describe("a gauge with no figure keeps its gap reason", () => {
  it(
    "draws no gauge, and Evidence > What's missing lists the reason under the module",
    READER,
    async () => {
      open("overview", { periods: ["First half", "Second half"] });
      const strip = within(await screen.findByRole("region", { name: "Credit gauges" }, READER));
      expect(strip.queryByText("Gross leverage")).toBeNull();
      cleanup();
      open("evidence/missing", { periods: ["First half", "Second half"] });
      const missing = await screen.findByRole("region", { name: "Figures not drawn" }, READER);
      expect(within(missing).getByText("Financial foundation")).toBeVisible();
      expect(within(missing).getByText(`Total leverage: ${UNORDERED}`)).toBeVisible(); // G-5: labelled as the module page's tile
      expect(within(missing).getByText(`Cash: ${UNORDERED}`)).toBeVisible(); // G-5: labelled as the module page's tile
    },
  );

  it(
    "counts them once on the module's source icon and lists the reasons in its pane",
    READER,
    async () => {
      open("modules/CP-1", { periods: ["First half", "Second half"] });
      const header = within(
        await screen.findByRole("region", { name: "Financial foundation" }, READER),
      );
      // Total leverage, Net leverage, Interest cover and Cash (unordered), and Undrawn facilities (not in this run): one row each.
      fireEvent.click(header.getByRole("button", { name: "Sources · 5 gaps" }));
      const pane = within(screen.getByRole("dialog"));
      expect(pane.getByText(`Total leverage: ${UNORDERED}`)).toBeVisible(); // G-5: labelled as the module page's tile
      expect(pane.getByText(`Cash: ${UNORDERED}`)).toBeVisible(); // G-5: labelled as the module page's tile
    },
  );

  it(
    "keeps the written Cash gap with its file name and row in What's missing",
    READER,
    async () => {
      open("evidence/missing", { cash: CASH_GAP });
      const missing = await screen.findByRole("region", { name: "Figures not drawn" }, READER);
      expect(within(missing).getByText(`Cash: ${CASH_GAP}`)).toBeVisible(); // G-5: labelled as the module page's tile
      fireEvent.click(within(missing).getByRole("button", { name: "Show sources for Cash" }));
      expect(screen.getByRole("dialog")).toHaveTextContent("Source table row 45");
    },
  );

  it(
    "counts the written Cash gap on the module header and lists it in the pane",
    READER,
    async () => {
      open("modules/CP-1", { cash: CASH_GAP });
      const header = within(
        await screen.findByRole("region", { name: "Financial foundation" }, READER),
      );
      // The Cash figure is not drawn; the Undrawn facilities chart is not in the fixture.
      fireEvent.click(header.getByRole("button", { name: "Sources · 2 gaps" }));
      expect(within(screen.getByRole("dialog")).getByText(`Cash: ${CASH_GAP}`)).toBeVisible();
    },
  );

  it("keeps the row reference off the module page: reasons only", READER, async () => {
    open("modules/CP-1", { cash: CASH_GAP });
    const header = within(
      await screen.findByRole("region", { name: "Financial foundation" }, READER),
    );
    fireEvent.click(header.getByRole("button", { name: "Sources · 2 gaps" }));
    const pane = within(screen.getByRole("dialog"));
    expect(pane.getByText(`Cash: ${CASH_GAP}`)).toBeVisible();
    expect(pane.getByText("Undrawn facilities: not in this run")).toBeVisible();
    expect(screen.getByRole("dialog")).not.toHaveTextContent(/Source table row|Handoff line/i);
    expect(pane.queryByRole("link", { name: /Open handoff line|Show sources for/i })).toBeNull();
    expect(pane.queryByRole("button", { name: /Open handoff line|Show sources for/i })).toBeNull();
  });

  it(
    "counts a typed Net leverage written as not supplied, and draws no tile for it",
    READER,
    async () => {
      const NET_GAP = "Not supplied: net leverage is not stated for FY2024";
      open("modules/CP-1", {
        coverage: [
          [64, "net leverage", "FY2023", "3.00", "x", "Leverage table"],
          [65, "net leverage", "FY2024", NET_GAP, "x", "Leverage table"],
        ],
      });
      const header = within(
        await screen.findByRole("region", { name: "Financial foundation" }, READER),
      );
      const strip = within(screen.getByRole("region", { name: "Credit gauges" }));
      expect(strip.queryByText("Net leverage")).toBeNull();
      fireEvent.click(header.getByRole("button", { name: "Sources · 2 gaps" }));
      expect(
        within(screen.getByRole("dialog")).getByText(`Net leverage: ${NET_GAP}`),
      ).toBeVisible();
    },
  );
});
