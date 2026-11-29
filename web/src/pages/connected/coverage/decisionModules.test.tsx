import { afterEach, expect, it, vi } from "vitest";
// Regression test (from the confidence-loop probe).
import { createElement } from "react";
import { cleanup, render, screen, within } from "@testing-library/react";
import { Coverage as CoveragePage } from "../Coverage";
import type { Coverage } from "../coverageData";
import { IssuerDetail } from "./IssuerDetail";
import { FindView } from "./Find";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
});

const SHA = "a".repeat(64);
const COMMITTEE = "Final Action Bias: Add Exposure; size at 2 percent of the portfolio.";
const CREDIT = "Leverage is moderate and covenants have headroom.";
const issuer = {
  key: "a",
  name: "Alpha plc",
  sector: null,
  runs: [
    {
      key: "a1",
      folder: "a-run",
      asOf: "2026-03-31",
      pathway: "credit_snapshot",
      pathwayTitle: "Full credit assessment",
      cells: { "CP-2": { state: "assessed" as const }, "CP-6": { state: "assessed" as const } },
      other: [],
    },
  ],
};
const bottom = (module: string, text: string, line: number) => ({
  field: `${module.toLowerCase()}/reader-summary/bottomline`,
  issuer: "a",
  run: "a1",
  period: null,
  row: null,
  text,
  at: null,
  line,
  output: `a-run/${module}.md`,
  sha256: SHA,
});
const data: Coverage = {
  columns: [
    { code: "CP-2", title: "Fundamental credit synthesizer" },
    { code: "CP-6", title: "Committee decision" },
  ],
  issuers: [issuer],
  fields: ["CP-2", "CP-6"].map((module) => ({
    id: `${module.toLowerCase()}/reader-summary/bottomline`,
    module,
    group: "Findings",
    label: "Bottom line",
    kind: "text" as const,
  })),
  facts: [bottom("CP-2", CREDIT, 5), bottom("CP-6", COMMITTEE, 6)],
};

it("draws the credit module's bottom line and withholds the committee module's", () => {
  render(createElement(IssuerDetail, { data, issuer }));
  expect(screen.getByText(CREDIT)).toBeTruthy();
  expect(screen.queryByText(COMMITTEE)).toBeNull();
});

it("Find draws the credit module's passage and withholds the committee module's", () => {
  const texts = {
    ...data,
    fields: data.fields.map((item) => ({ ...item, id: item.id.replace("bottomline", "finding"), label: "Finding" })),
    facts: data.facts.map((item) => ({ ...item, field: item.field.replace("bottomline", "finding") })),
  };
  render(createElement(FindView, { data: texts, issuers: [issuer], query: "", titles: new Map() }));
  expect(screen.getByText(CREDIT)).toBeTruthy();
  expect(screen.queryByText(COMMITTEE)).toBeNull();
});

it("Coverage excludes CP-6 number and choice fields from selectors while keeping CP-2", async () => {
  const coverageData: Coverage = {
    columns: [
      { code: "CP-2", title: "Fundamental credit synthesizer" },
      { code: "CP-6", title: "Committee decision" },
    ],
    issuers: [issuer],
    fields: [
      {
        id: "cp-2/credit/lev",
        module: "CP-2",
        group: "Credit",
        label: "Net leverage",
        kind: "number",
        series: "period",
      },
      {
        id: "cp-6/committee/size-num",
        module: "CP-6",
        group: "Committee",
        label: "Proposed size",
        kind: "number",
        series: "period",
      },
      {
        id: "cp-2/credit/stance",
        module: "CP-2",
        group: "Credit",
        label: "Credit stance",
        kind: "choice",
      },
      {
        id: "cp-6/committee/action",
        module: "CP-6",
        group: "Committee",
        label: "Action bias",
        kind: "choice",
      },
    ],
    facts: [
      {
        field: "cp-2/credit/lev",
        issuer: "a",
        run: "a1",
        period: "FY2025",
        row: null,
        text: "3.1",
        at: 3.1,
        unit: "x",
        basis: "Reported.",
        line: 10,
        output: "a-run/CP-2.md",
        sha256: SHA,
      },
    ],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(new Response(JSON.stringify(coverageData), { status: 200 }))),
  );
  window.history.replaceState(null, "", "/coverage?view=rank");
  render(createElement(CoveragePage));
  const figureSelect = await screen.findByRole("combobox", { name: "Figure" });
  expect(within(figureSelect).getByRole("option", { name: /Net leverage/ })).toBeInTheDocument();
  expect(within(figureSelect).queryByRole("option", { name: /Proposed size/ })).toBeNull();
  const choiceSelect = screen.getByRole("combobox", { name: "Group by" });
  expect(within(choiceSelect).getByRole("option", { name: /Credit stance/ })).toBeInTheDocument();
  expect(within(choiceSelect).queryByRole("option", { name: /Action bias/ })).toBeNull();
});
