// D216: the pages draw no closing Bloomberg code; the trace drawer keeps the written cell.
// Synthetic handoffs, and the retained CP-2H TDG replay for the comma form.
import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { outputEntries, type PublishedRun, type Snapshot } from "../publishedReport";
import { markdownHandoff } from "./leads/lead.fixture";
import { sectionsOf } from "./leads/markdown.fixture";
import { securityPage } from "./leads/security.fixture";
import { instrumentMatrix } from "./leads/securityMatrix";
import { entry, section, table } from "./overview/rows.fixture";
import { regionNamed } from "./regionQueries";

afterEach(cleanup);

/** Every string a page holds: its text and its attributes (names, labels, titles, chart points). */
const drawnPage = () => document.body.innerHTML;
const CODE = /\b(?:BL\d{4,}|I\d{4,}US)\b/;

const comparator = (name: string, kind: string, dm: string) =>
  `| ${name} | ${kind} | Reference loan / BL9999999 | First lien | B1 | B+ | – | 2031-12-31 | 525 | EUR million | 5.91 | ${dm} | 0 | 2025-03-31 | Test quote, line 7 |`;
const COMPARISONS = `## Findings

### Bottom line

Requires more work.

### Descriptive peer and benchmark evidence

| Comparator | Kind | Reference | Rank | Moody's | S&P | Fitch | Mat | Size | Size unit | YTM | 3Y DM | Δ vs reference | Quote date | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
${comparator("Reference loan / BL9999999", "Issuer", "260")}
${comparator("Peer loan / BL1111111", "Peer", "260")}
${comparator("Peer loan / BL2222222", "Peer", "260")}

### Instrument data

| Instrument | Period | DM | DM tenor | Quote date | Basis | Maturity |
|---|---|---|---|---|---|---|
| Reference loan / BL9999999 | 2025-03-31 | 260 | 3Y | 2025-03-31 | Bid | 2031-12-31 |
`;

it("draws typed comparables without codes, two alike names told apart on rows and chart", () => {
  render(
    securityPage(
      markdownHandoff("CP-3", COMPARISONS, { sha256: "a".repeat(64) }),
      "2025-03-31",
      true,
    ),
  );
  const table = screen.getByRole("table", { name: /issuer reference minus comparator/ });
  expect(within(table).getByRole("rowheader", { name: /^Peer loan(?! ·)/ })).toBeInTheDocument();
  expect(within(table).getByRole("rowheader", { name: /^Peer loan · 2/ })).toBeInTheDocument();
  const figure = screen.getByRole("figure", { name: "3Y DM against maturity" });
  fireEvent.click(within(figure).getByRole("button", { name: "Table" }));
  expect(within(figure).getAllByRole("row")).toHaveLength(4);
  expect(drawnPage()).not.toMatch(CODE);
  fireEvent.click(within(table).getByRole("button", { name: /Show sources for Peer loan · 2/ }));
  expect(screen.getByRole("dialog")).toHaveTextContent("Peer loan / BL2222222");
});

it("serves the report's pages the drawn names from the stored handoff", () => {
  const sections = sectionsOf(
    readFileSync(
      path.resolve(import.meta.dirname, "leads", "fixtures", "cp2h_tdg_replay.md"),
      "utf8",
    ),
  );
  const [served] = outputEntries(
    {
      workspace: {
        outputs: { "run/CP-2H": { id: "run/CP-2H", module: "CP-2H", sha256: "h" } },
        handoffs: { h: sections },
      },
    } as unknown as Snapshot,
    {
      modules: { "CP-2H": { outputs: ["run/CP-2H"], default: "run/CP-2H" } },
    } as unknown as PublishedRun,
    "run",
  );
  const text = JSON.stringify(served?.sections);
  expect(text).toContain("TransDigm label; Tranche J");
  expect(text).not.toContain("Tranche J, BL466719");
});

it("keeps the module records free of codes", () => {
  const text = `## Findings

### Bottom line

Requires more work.

### Debt instruments

| Instrument | Principal |
|---|---|
| Term loan K / BL522943 Corp | 1,699 |
| Term loan L, BL475283 Corp | 1,500 |
`;
  render(securityPage(markdownHandoff("CP-3", text, { sha256: "a".repeat(64) })));
  fireEvent.click(
    within(regionNamed("Statements and records")).getByRole("button", { name: "Show records" }),
  );
  expect(document.body).toHaveTextContent("Term loan K");
  expect(document.body).toHaveTextContent("1,699");
  expect(drawnPage()).not.toMatch(CODE);
});

it("strips closing Bloomberg codes when instrumentMatrix is called directly on typed Instrument data", () => {
  const headers = [
    "Instrument",
    "Fundamental",
    "RV",
    "Structural",
    "Bucket",
    "Rationale",
    "Rank",
    "Coupon",
    "Margin",
    "Margin index",
    "Maturity",
    "Size",
    "Size unit",
    "Price",
    "Price basis",
    "Yield",
    "Yield basis",
    "DM",
    "DM tenor",
    "Spread",
    "Spread basis",
    "Quote date",
    "Moody's",
    "S&P",
    "Fitch",
  ];
  const row = [
    "Reference loan / BL9999999",
    "Supportive",
    "Fair",
    "Senior",
    "Neutral",
    "Carry matches.",
    "1L",
    "–",
    "250",
    "SOFR",
    "2031-12-31",
    "500",
    "USD million",
    "99.5",
    "Bid",
    "6.0",
    "YTM",
    "260",
    "3Y",
    "250",
    "OAS",
    "2025-03-31",
    "B1",
    "B+",
    "–",
  ];
  const raw = entry("CP-3", [], [section("Instrument data", 10, table(11, headers, [row]))]);
  expect(instrumentMatrix(raw, null)?.rows[0]?.name).toBe("Reference loan");
});
