// G-5 / §1.9.6 rule 3: a gauge with no figure draws no tile; it is counted on the module's source
// icon and listed in Evidence > What's missing, with the reason as written.
import { cleanup, configure, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { gaugeCharts, northbridge, openSnapshot } from "./fixtures/headlineFigures";

configure({ asyncUtilTimeout: 5000 });
const READER = { timeout: 30000 };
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
  return northbridge(
    [],
    [periodTable, ...gaugeCharts(periods, cash), ...(typed ? [coverage(typed)] : [])],
  );
}

function open(hash: string, variant?: Variant) {
  openSnapshot(snapshot(variant), hash);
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
      // Total leverage, Net leverage, Interest cover and Cash (unordered), and Undrawn facilities (not in this run): one row each. Plus the six unfilled slots (margins, earnings-debt, cash-conversion, debt-stack, maturities and findings), each counted once (C-S3-13).
      fireEvent.click(header.getByRole("button", { name: "Sources · 11 gaps" }));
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
      // The Cash figure is not drawn; the Undrawn facilities chart is not in the fixture. Plus the six unfilled slots (margins, earnings-debt, cash-conversion, debt-stack, maturities and findings) (C-S3-13).
      fireEvent.click(header.getByRole("button", { name: "Sources · 8 gaps" }));
      expect(within(screen.getByRole("dialog")).getByText(`Cash: ${CASH_GAP}`)).toBeVisible();
    },
  );

  it("keeps the row reference off the module page: reasons only", READER, async () => {
    open("modules/CP-1", { cash: CASH_GAP });
    const header = within(
      await screen.findByRole("region", { name: "Financial foundation" }, READER),
    );
    // Two gauge rows plus the six unfilled slots (margins, earnings-debt, cash-conversion, debt-stack, maturities and findings) (C-S3-13).
    fireEvent.click(header.getByRole("button", { name: "Sources · 8 gaps" }));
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
      // Two gauge rows plus the six unfilled slots (margins, earnings-debt, cash-conversion, debt-stack, maturities and findings) (C-S3-13).
      fireEvent.click(header.getByRole("button", { name: "Sources · 8 gaps" }));
      expect(
        within(screen.getByRole("dialog")).getByText(`Net leverage: ${NET_GAP}`),
      ).toBeVisible();
    },
  );
});
