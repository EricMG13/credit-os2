import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { entry, section, table } from "../overview/rows.fixture";
import { renderSnapshotPage, SNAPSHOT_SHA } from "./shortSnapshot.fixture";
import { readKeyFigures } from "./shortSnapshotData";

afterEach(cleanup);

const HEAD = ["Measure", "Value", "Period", "Source"];
const SOURCE = "Canonical data foundation (CP-1)";
const snapshot = (first: [string, string], second: [string, string]) =>
  entry(
    "CP-L10",
    [],
    [
      section(
        "Key figures",
        10,
        table(
          11,
          HEAD,
          [first, second].map(([value, period]) => ["Revenue", value, period, SOURCE]),
        ),
      ),
    ],
  );

function show(input: ReturnType<typeof snapshot>) {
  renderSnapshotPage(input);
  const tile = screen.getByRole("region", { name: "Key figures" });
  return within(tile).getByRole("list", { name: "Key figures" });
}

describe("Short Snapshot fidelity to the synthetic key-figure table", () => {
  it("keeps both stated dates and draws two figures across a 15-month interval", () => {
    const tile = show(
      snapshot(["USD 100m", "FY2024 / 2024-09-30"], ["USD 120m", "FY2025 / 2025-12-31"]),
    );
    // Reason (COMMON.md): outside Evidence a period is drawn compact (FY2024 / 2024-09-30 -> FY24) and money with its symbol (USD 100m -> $100m); the written value stays in the trace drawer.
    expect(within(tile).getByText("Revenue, FY24")).toBeVisible();
    expect(within(tile).getByText("Revenue, FY25")).toBeVisible();
    expect(within(tile).getByText("$100m")).toBeVisible();
    expect(within(tile).getByText("$120m")).toBeVisible();
    expect(tile.querySelector("[data-part=change]")).toBeNull();
    fireEvent.click(
      within(screen.getByRole("region", { name: "Key figures" })).getByRole("button", {
        name: "Table",
      }),
    );
    const readerTable = screen.getByRole("table", { name: "Key figures" });
    const rows = within(readerTable).getAllByRole("row").slice(1);
    expect(
      rows.map((row) =>
        within(row)
          .getAllByRole("cell")
          .map((cell) => cell.textContent)
          .slice(0, -1),
      ),
    ).toEqual([
      // Reason: compact period and $ symbol as above; the gap cells are the spec's `–`.
      ["FY24", "$100m", "–", "–", "–"],
      ["FY25", "$120m", "–", "–", "–"],
    ]);
  });

  it.each(["FY2025", "FY2025 / 2025-02-29"])(
    "withholds a comparison with one missing or invalid closing date in %s",
    (current) => {
      const read = readKeyFigures(
        snapshot(["USD 100m", "FY2024 / 2024-02-29"], ["USD 120m", current]),
      );
      if (read.state !== "ready") throw new Error(read.reason);
      expect(
        read.figures.map(({ current, change, marks }) => [current.period, change, marks]),
      ).toEqual([
        ["FY2024 / 2024-02-29", null, null],
        [current, null, null],
      ]);
    },
  );

  it.each([
    [" (Source 4)", " (Source 5)", ""],
    [" (per SEC filing)", " (per SEC filing)", ""],
    [" (issuer.pdf p. 2)", " (issuer.pdf p. 3)", ""],
    [' ("10K contracts")', ' ("10K contracts")', ' ("10K contracts")'],
    [" Annual p. 2", " Annual p. 3", ""],
    [" (restated per 10-K (p. 2))", " (restated per 10-K (p. 3))", " (restated)"],
    [" (Annual p. 2)", " (Annual p. 3)", ""],
    [".", ".", "."],
    [" ([E1])", " ([E2])", ""],
    [" (10K contracts)", " (10K contracts)", " (10K contracts)"],
    [" (restated; Annual p. 2)", " (restated per Annual p. 3)", " (restated)"],
  ])(
    "preserves the comparable dates and qualifications around %s and %s",
    (first, second, visible) => {
      const prior = `FY24${visible}`;
      const current = `FY25${visible}`;
      const tile = show(
        snapshot(
          ["USD 100m", `FY2024 / 2024-09-30${first}`],
          ["USD 120m", `FY2025 / 2025-09-30${second}`],
        ),
      );
      // Reason: the screen draws the compact period (FY24) and `$100m`; the drawer below still shows the written `FY2025 / ...` and `USD 120m`.
      expect(within(tile).getByText(`Revenue, ${current}`)).toBeVisible();
      expect(within(tile).getByText(`from $100m in ${prior}`, { exact: false })).toBeVisible();
      // Spec 1.2: a money change is drawn as growth (20 on a base of 100 is +20.0%), YoY for periods a year apart, never the amount (the amount stays in the pane). The word is the DESIGN.md direction table's (revenue: higher is better).
      expect(tile.querySelector("[data-part=change]")?.textContent).toBe("+20.0% YoY"); // G-7
      expect(tile.querySelector("[data-part=change] [role=img]")).toHaveAccessibleName(
        "rose 20.0% year on year, better",
      ); // G-7, C-S3-5
      expect(tile.textContent).not.toContain("Annual p.");
      expect(tile.textContent).not.toContain("10-K");
      fireEvent.click(
        within(tile).getByRole("button", { name: `Show sources for Revenue, ${current}` }),
      );
      const drawer = within(screen.getByRole("dialog"));
      expect(drawer.getByText(`FY2025 / 2025-09-30${second}`)).toBeVisible();
      expect(drawer.getByText("USD 120m")).toBeVisible();
      expect(drawer.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
        "href",
        `/report/run#evidence/run%2FCP-L10~${SNAPSHOT_SHA}-14`,
      );
      fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
      fireEvent.click(
        within(screen.getByRole("region", { name: "Key figures" })).getByRole("button", {
          name: "Table",
        }),
      );
      const readerTable = screen.getByRole("table", { name: "Key figures" });
      expect(
        within(readerTable)
          .getAllByRole("cell")
          .map((cell) => cell.textContent)
          .slice(0, -1),
      ).toEqual([current, "$120m", prior, "$100m", "+20.0% YoY"]); // spec 1.2: growth, not the amount (20 on 100)
    },
  );

  it("keeps restated and reported figures separate when the restatement names a filing", () => {
    const tile = show(
      snapshot(
        ["USD 100m", "FY2024 / 2024-09-30 (reported)"],
        ["USD 120m", "FY2025 / 2025-09-30 (restated per 10-K (p. 3))"],
      ),
    );
    expect(within(tile).getByText("Revenue, FY24 (reported)")).toBeVisible();
    expect(within(tile).getByText("Revenue, FY25 (restated)")).toBeVisible();
    expect(tile.querySelector("[data-part=change]")).toBeNull();
  });

  it("keeps the closing date without computing a change when a source tail may contain a basis", () => {
    const tile = show(
      snapshot(
        ["USD 100m", "FY2024 / 2024-09-30"],
        ["USD 120m", "FY2025 / 2025-09-30 53 weeks Annual p. 3"],
      ),
    );
    // Reason: compact period and `$` symbol on screen; written value kept in the drawer.
    expect(within(tile).getByText("Revenue, FY25")).toBeVisible();
    expect(within(tile).getByText("$120m")).toBeVisible();
    expect(tile.querySelector("[data-part=change]")).toBeNull();
    expect(tile.textContent).not.toContain("Annual p.");
  });

  it("compares two short fiscal years on the same stated restated basis", () => {
    const tile = show(
      snapshot(
        ["USD 100m", "FY24 / 2024-09-30 (restated)"],
        ["USD 120m", "FY25 / 2025-09-30 (restated per 10-K (p. 3))"],
      ),
    );
    expect(within(tile).getByText("Revenue, FY25 (restated)")).toBeVisible();
    // Spec 1.2: a money change is drawn as growth (20 on a base of 100 is +20.0%), YoY for periods a year apart, never the amount (the amount stays in the pane). The word is the DESIGN.md direction table's (revenue: higher is better).
    expect(tile.querySelector("[data-part=change]")?.textContent).toBe("+20.0% YoY"); // G-7
  });

  it("shows bare impossible calendar dates as written and withholds arithmetic", () => {
    const tile = show(snapshot(["USD 100m", "2024-02-30"], ["USD 120m", "2025-02-30"]));
    expect(tile.querySelector("[data-part=change]")).toBeNull();
    expect(within(tile).getByText("Revenue, 2024-02-30")).toBeVisible();
    expect(within(tile).getByText("Revenue, 2025-02-30")).toBeVisible();
  });

  it("keeps malformed grouping visible and withholds both the change and numeric marks", () => {
    const input = snapshot(["USD 100m", "FY2024"], ["USD 1,2m", "FY2025"]);
    const tile = show(input);
    expect(within(tile).getByText("USD 1,2m")).toBeVisible();
    const read = readKeyFigures(input);
    if (read.state !== "ready") throw new Error(read.reason);
    expect(read.figures[0]).toMatchObject({ change: null, marks: null });
    // Reason: compact period and `$` symbol on screen.
    expect(within(tile).getByText("from $100m in FY24")).toBeVisible();
    expect(tile.querySelector("[data-part=change]")).toBeNull();
  });

  it.each([
    ["FY2024", "FY2025"],
    ["FY2024 / 2024-09-30", "FY2025 / 2025-09-30"],
  ])("preserves valid grouping and compares comparable periods %s and %s", (prior, current) => {
    const tile = show(snapshot(["USD 1,000m", prior], ["USD 1,200m", current]));
    // Reason: compact period and `$` symbol (USD 1,200m -> $1,200m) on screen.
    expect(within(tile).getByText("Revenue, FY25")).toBeVisible();
    expect(within(tile).getByText("$1,200m")).toBeVisible();
    // Spec 1.2: growth, 200 on a base of 1,000 is +20.0% YoY; the amount stays in the pane.
    expect(tile.querySelector("[data-part=change]")?.textContent).toBe("+20.0% YoY"); // G-7
    expect(within(tile).getByText("from $1,000m in FY24", { exact: false })).toBeVisible();
  });
});
