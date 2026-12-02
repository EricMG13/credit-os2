// G-5 item U, C-S3-13 items 1 and 3: the module header counts the same gaps Evidence > What's
// missing lists for that module. Two cases: a CP-1 whose only gauge-family figure is Overview's
// Undrawn facilities (the module card draws none of its own), and a CP-4 with no covenant headroom
// table (its tests slot and Overview's Covenant test figure are two facts, both listed).
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { EvidenceGaps } from "./EvidenceGaps";
import { markdownHandoff } from "./leads/lead.fixture";
import { Modules } from "./Modules";

afterEach(cleanup);

const run = { folder: "r", issuer: "Issuer", asOf: "2026-10-31" } as PublishedRun;
const snapshot = { chips: {} } as Snapshot;

const UNDRAWN_ONLY = [
  "### Coverage data",
  "",
  "| Field | Period | Value | Unit | Basis |",
  "| --- | --- | --- | --- | --- |",
  "| undrawn committed facilities | FY2024 | 500 | USD millions | Liquidity table |",
  "",
].join("\n");
const CP4 = "### Bottom line\n\nThe covenant package is read.\n";

/** The module header's own Sources button: the first on the page. */
const headerButton = (name: string) => {
  const [first] = within(screen.getByRole("region", { name })).getAllByRole("button", {
    name: /^Sources · \d+ gaps?/,
  });
  if (!first) throw new Error(`no Sources button in ${name}`);
  return first;
};

/** The module page for a one-output run, and what Evidence > What's missing lists for it. */
function bothCounts(module: string, name: string, markdown: string) {
  const entry = markdownHandoff(module, markdown);
  const view = {
    entries: [entry],
    modules: [{ id: module, name, state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  render(<Modules view={view} run={run} snapshot={snapshot} />);
  const page = {
    cardDrawn: screen.queryByRole("region", { name: "Credit gauges" }) !== null,
    header: Number(
      /^Sources · (\d+) gap/.exec(headerButton(name).getAttribute("aria-label") ?? "")?.[1],
    ),
  };
  fireEvent.click(headerButton(name));
  const pane = within(screen.getByRole("dialog")).queryByText(/^Credit gauges: /) !== null;
  cleanup();
  render(
    <EvidenceGaps run={run} entries={[entry]} module={module} view={view} snapshot={snapshot} />,
  );
  const figures = screen.queryByRole("region", { name: "Figures not drawn" });
  const evidence =
    // The ledger table's rows less its header row, and the "Figures not drawn" list items.
    within(screen.getByRole("table", { name: "Recorded gaps" })).queryAllByRole("row").length -
    1 +
    (figures ? within(figures).queryAllByRole("listitem").length : 0);
  return { ...page, paneRow: pane, evidence };
}

it("an Undrawn-only CP-1 draws no Credit gauges card or row and counts what Evidence lists", () => {
  const got = bothCounts("CP-1", "Financial foundation", UNDRAWN_ONLY);
  expect(got.cardDrawn).toBe(false);
  expect(got.paneRow).toBe(false);
  expect(got.header).toBe(got.evidence);
});

it("pins CP-4's header count to Evidence's for a handoff with no covenant headroom table", () => {
  const got = bothCounts("CP-4", "Legal & covenants", CP4);
  expect(got.header).toBe(6);
  expect(got.evidence).toBe(6);
});
