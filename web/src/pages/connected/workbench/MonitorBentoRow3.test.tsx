import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { WorkbenchBentoCard, WorkbenchBentoRow } from "./WorkbenchBentoCard";
import type { QueryRow, QuerySpec } from "./workbenchTypes";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function Chart(props: Partial<React.ComponentProps<typeof WorkbenchBentoCard>>) {
  const [expanded, setExpanded] = useState(false);
  return (
    <WorkbenchBentoRow>
      <WorkbenchBentoCard
        title="Valuation"
        kind="chart"
        expanded={expanded}
        onToggleExpand={setExpanded.bind(null, !expanded)}
        {...props}
      >
        Plot
      </WorkbenchBentoCard>
      <div>Peer data</div>
    </WorkbenchBentoRow>
  );
}

it.each([
  { defaultSpan: 12 },
  { kind: "table" },
  { kind: "mixed", activeView: "table" },
  { kind: "chart", activeView: "table" },
] as const)("gates Expand for %j", (props) => {
  render(<Chart {...props} />);
  expect(screen.queryByRole("button", { name: /Expand/ })).toBeNull();
});

it("expands the chart and returns focus without scrolling on Escape", () => {
  render(<Chart />);
  const card = screen.getByRole("region", { name: "Valuation" });
  const trigger = screen.getByRole("button", { name: "Expand Valuation" });
  fireEvent.click(trigger);
  expect(card).toHaveClass("col-span-12");
  const focus = vi.spyOn(trigger, "focus");
  fireEvent.keyDown(document, { key: "Escape" });
  expect(card).toHaveClass("col-span-6");
  expect(trigger).toHaveFocus();
  expect(focus).toHaveBeenCalledWith({ preventScroll: true });
});

it("stacks at 459 px and restores half-width at 460 px", () => {
  let resize = () => {};
  let width = 459;
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(cb: () => void) {
        resize = cb;
      }
      observe(node: Element) {
        Object.defineProperty(node, "clientWidth", { get: () => width });
      }
      disconnect() {}
    },
  );
  render(<Chart />);
  act(resize);
  const card = screen.getByRole("region", { name: "Valuation" });
  expect(card).toHaveClass("col-span-12");
  expect(screen.queryByRole("button", { name: /Expand/ })).toBeNull();
  width = 460;
  act(resize);
  expect(card).toHaveClass("col-span-6");
});

const sample = [
  {
    key: "a",
    creditScore: 2,
    valuationScore: 1,
    factors: { Scale: 2, Liquidity: 1 },
    status: "proposed",
    rawCellRecommendation: "Strong OW",
    finalRecommendation: "MW",
  },
  { key: "b", creditScore: 2, valuationScore: 1, factors: { Scale: 3, Liquidity: 5 } },
  { key: "c", creditScore: 5, valuationScore: 5, capped: true, factors: { Scale: 5 } },
] as const satisfies readonly QueryRow[];

const zeros = { runStates: [], periods: [], portfolios: [], watchlists: [], runSectors: [] };
const emptyMeta = {
  ...zeros,
  taxonomy: { l1: [], l2: [], deskGroup: [] },
  recReferences: [{ kind: "standing", key: "ref", label: "Reference" }],
};

const reply = (data: object) =>
  Promise.resolve(Response.json({ schemaVersion: 2, snapshotRevision: "rev", warnings: [], data }));

function mount(rows: readonly QueryRow[]) {
  const specs: QuerySpec[] = [];
  vi.stubGlobal("fetch", (url: string, request?: RequestInit) => {
    if (url.startsWith("/connected/screens") || url === "/connected/watchlists")
      return Promise.resolve(new Response("{}", { status: 404 }));
    const spec = JSON.parse(typeof request?.body === "string" ? request.body : "{}") as QuerySpec;
    const meta = url.endsWith("/meta");
    if (!meta) specs.push(spec);
    const { filter, page: { limit = 200, offset = 0 } = {} } = spec;
    const selected = rows.filter(
      (r) =>
        filter?.op !== "and" ||
        filter.children.every(
          (c) =>
            c.op === "eq" &&
            c.value === (c.field === "rec.credit_score" ? r.creditScore : r.valuationScore),
        ),
    );
    return reply(
      meta
        ? { totalCount: rows.length, ...emptyMeta }
        : {
            rows: selected.slice(offset, offset + limit),
            totalCount: selected.length,
            excludedCounts: { unverified: 0, preview: 0, missing: 0 },
          },
    );
  });
  render(<CoverageWorkbench />);
  return specs;
}

async function selectRef() {
  fireEvent.click(await screen.findByRole("button", { name: /Recommendation reference/ }));
  fireEvent.click(await screen.findByRole("option", { name: "Standing · Reference" }));
}

it("keeps the full 5×5 cohort available while applying and clearing the cell conjunction", async () => {
  const specs = mount(sample);
  expect(await screen.findByText(/Select a recommendation reference/)).toBeVisible();
  expect(screen.queryByRole("table", { name: "Credit Score × Valuation" })).toBeNull();
  await selectRef();
  expect(await screen.findByRole("region", { name: "Fundamental credit" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Expand Credit Score × Valuation" })).toBeVisible();
  expect(screen.getByText("Valuation score (1–5)")).toBeVisible();
  const table = within(await screen.findByRole("table", { name: "Credit Score × Valuation" }));
  expect(table.getAllByRole("cell")).toHaveLength(25);
  expect(table.getAllByText("0")).toHaveLength(23);
  expect(table.getAllByText("Capped")).toHaveLength(2);
  const cell = table.getByRole("button", {
    name: "Credit score 2, valuation 1, 2 issuers, capped recommendation",
  });
  fireEvent.click(cell);
  expect(await screen.findByText("2 issuers in scope")).toBeVisible();
  expect(cell).toHaveAttribute("aria-pressed", "true");
  expect(specs.at(-1)?.filter).toEqual({
    op: "and",
    children: [
      { op: "eq", field: "rec.credit_score", value: 2 },
      { op: "eq", field: "rec.valuation_score", value: 1 },
    ],
  });
  expect(table.getByRole("button", { name: /Credit score 5, valuation 5/ })).toBeVisible();
  fireEvent.click(cell);
  expect(await screen.findByText("3 issuers in scope")).toBeVisible();
  expect(cell).toHaveAttribute("aria-pressed", "false");
  expect(specs.at(-1)?.filter).toBeNull();
});

it("gives the heatmap the whole row when the scorecard is suppressed", async () => {
  mount([{ ...sample[0], factors: {} }]);
  await selectRef();
  const card = await screen.findByRole("region", { name: "Credit Score × Valuation" });
  expect(card.parentElement).toHaveClass("grid-cols-1");
  expect(screen.queryByRole("region", { name: "Fundamental credit" })).toBeNull();
  expect(screen.getByRole("button", { name: "Expand Credit Score × Valuation" })).toBeVisible();
});

it("uses every query page, shows the 17 factors and withholds means below three scores", async () => {
  const bulk = Array.from({ length: 198 }, (_, i) => ({
    key: String(i),
    factors: { Technology: i < 7 ? 3 : i < 40 ? 2 : null },
  }));
  const specs = mount(
    [...sample.slice(0, 2), ...bulk, sample[2]].map((row) => ({ ...row, runSector: "Technology" })),
  );
  const card = await screen.findByRole("region", { name: "Fundamental credit" });
  expect(within(card).getByText("n = 201")).toBeVisible();
  expect(within(card).getAllByRole("listitem")).toHaveLength(6);
  expect(within(card).queryByText(/computed/i)).toBeNull();
  fireEvent.click(within(card).getByRole("button", { name: "Expand Fundamental credit" }));
  const factors = within(card).getAllByRole("listitem");
  expect(factors).toHaveLength(17);
  expect(factors[0]).toHaveTextContent("Scale2–53.333 / 201");
  expect(factors[3]).toHaveTextContent("Technology2–32.1840 / 201");
  expect(factors[7]).toHaveTextContent("Liquidity1–5–2 / 201");
  expect(specs[1]).toMatchObject({ snapshotRevision: "rev", page: { offset: 200, limit: 200 } });
});

it("counts a missing scorecard only if every canonical factor is unsupplied", async () => {
  mount([{ key: "a", factors: { Scale: null, Technology: 0, Other: 4 } }]);
  fireEvent.click(await screen.findByText("What's missing · 1"));
  expect(screen.getByText("Fundamental credit")).toBeVisible();
  expect(screen.queryByRole("region", { name: "Fundamental credit" })).toBeNull();
});

it("excludes Unverified and Test preview runs from sector means and denominator", async () => {
  const states = ["Delivered", "Delivered", "Unverified", "Test preview"];
  mount(states.map((runState, i) => ({ key: String(i), runState, factors: { Scale: i + 1 } })));
  const card = await screen.findByRole("region", { name: "Fundamental credit" });
  expect(within(card).getByText("n = 2")).toBeVisible();
  expect(within(card).getAllByRole("listitem")[0]).toHaveTextContent("Scale–");
});

it("keeps an expanded card open on Escape while a dialog without aria-modal is open", () => {
  render(<Chart />);
  render(<div role="dialog" />);
  fireEvent.click(screen.getByRole("button", { name: "Expand Valuation" }));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByRole("region", { name: "Valuation" })).toHaveClass("col-span-12");
});

it("keeps Fundamental credit visible when a selected cell lacks factors", async () => {
  mount([
    { key: "a", creditScore: 2, valuationScore: 1, factors: { Scale: 3 } },
    { key: "b", creditScore: 5, valuationScore: 5, factors: { Scale: null } },
  ]);
  await selectRef();
  fireEvent.click(await screen.findByRole("button", { name: /Credit score 5, valuation 5/ }));
  expect(await screen.findByRole("region", { name: "Fundamental credit" })).toBeVisible();
  expect(screen.queryByText(/What's missing/)).toBeNull();
});
