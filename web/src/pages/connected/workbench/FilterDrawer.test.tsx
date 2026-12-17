import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MotionGlobalConfig } from "motion/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { FilterDrawer, NO_FILTERS } from "./FilterDrawer";
import { FilterDrawerTabs, type FilterSet } from "./FilterDrawerTabs";
import { DEFAULT_SELECTION, ScopeBar, type Selection } from "./ScopeBar";
import type { MetaPayload, QuerySpec } from "./workbenchTypes";

const sector = { op: "in", field: "run.sector", values: ["Industrials"] };
const flags = [
  { op: "eq", field: "completeness.forecast", value: true },
  { op: "eq", field: "completeness.covenants", value: true },
];
const meta: MetaPayload = {
  totalCount: 1,
  rvLoaded: false,
  taxonomy: { l1: ["Corporate"], l2: ["Industrial"], l3: [], subGroup: [], deskGroup: [] },
  runSectors: ["Industrials"],
  runStates: ["Delivered", "Partial"],
  pathways: ["credit_snapshot"],
  currencies: ["USD"],
  instrumentCurrencies: [],
  ratingBuckets: ["B"],
  portfolios: [],
  recReferences: [],
  watchlists: [],
  periods: [],
  signalState: "disconnected",
};

function renderWorkbench(rvLoaded = false) {
  const queries: QuerySpec[] = [];
  const fetcher: typeof fetch = (url, init) => {
    const envelope = (data: object) =>
      Promise.resolve(
        Response.json({ schemaVersion: 2, snapshotRevision: "one", warnings: [], data }),
      );
    if (url === "/connected/coverage/meta") return envelope({ ...meta, rvLoaded });
    if (
      typeof url === "string" &&
      (url.startsWith("/connected/screens") || url === "/connected/watchlists")
    )
      return Promise.resolve(new Response("{}", { status: 404 }));
    if (url !== "/connected/coverage/query" || typeof init?.body !== "string")
      throw new Error("Expected a Coverage query");
    queries.push(JSON.parse(init.body) as QuerySpec);
    return envelope({
      rows: [],
      totalCount: 1,
      excludedCounts: { unverified: 0, preview: 0, missing: 0 },
    });
  };
  vi.stubGlobal("fetch", fetcher);
  render(<CoverageWorkbench />);
  return queries;
}

afterEach(() => {
  cleanup();
  MotionGlobalConfig.skipAnimations = true;
  vi.unstubAllGlobals();
});

async function open() {
  const trigger = await screen.findByRole("button", { name: /^Filters/ });
  act(trigger.focus.bind(trigger));
  fireEvent.click(trigger);
  return screen.findByRole("dialog", { name: "Filters" });
}

async function choose(dialog: HTMLElement, label: string, option: string) {
  fireEvent.click(within(dialog).getByRole("button", { name: new RegExp(`${label}\\*?$`) }));
  fireEvent.click(await screen.findByRole("option", { name: option }));
}

async function submit(dialog: HTMLElement) {
  fireEvent.click(within(dialog).getByRole("button", { name: "Apply" }));
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
}

function expectFilter(queries: QuerySpec[], filter: unknown) {
  return waitFor(() => {
    expect(queries.at(-1)?.filter).toEqual(filter);
  });
}

it("switches all four tabs and returns focus on Escape", async () => {
  renderWorkbench(true);
  const dialog = await open();
  const drawer = within(dialog);
  expect(drawer.getByRole("tabpanel", { name: "Quick & Scope" })).toBeVisible();
  expect(drawer.getByRole("button", { name: /Sector level 1/ })).toBeVisible();
  expect(drawer.getByRole("button", { name: /Sector level 2/ })).toBeVisible();
  for (const name of ["Financials", "Scorecard", "Market & Risk"]) {
    fireEvent.click(drawer.getByRole("tab", { name }));
    expect(drawer.getByRole("tabpanel", { name })).toBeVisible();
    if (name === "Scorecard") await choose(dialog, "Composite rating", "SD/RD");
  }
  fireEvent.keyDown(drawer.getByRole("tab", { name: "Market & Risk" }), { key: "Escape" });
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
  await waitFor(() => expect(screen.getByRole("button", { name: "Filters" })).toHaveFocus());
});

it("groups both covenant headroom ranges under Market & Risk", async () => {
  renderWorkbench(true);
  const drawer = within(await open());
  fireEvent.click(drawer.getByRole("tab", { name: "Market & Risk" }));
  const covenants = within(drawer.getByRole("group", { name: "Covenant tests" }));
  for (const unit of ["×", "pp"]) {
    const bound = within(covenants.getByRole("group", { name: `Covenant headroom (${unit})` }));
    expect(bound.getByRole("textbox", { name: /minimum/ })).toBeVisible();
    expect(bound.getByRole("textbox", { name: /maximum/ })).toBeVisible();
  }
});

it("uses run sector without the RV Book and commits completeness AND and OR", async () => {
  const queries = renderWorkbench();
  const expected = (op: string) => ({ op: "and", children: [sector, { op, children: flags }] });
  let dialog = await open();
  expect(within(dialog).getByText("Run sector — RV Book not loaded")).toBeVisible();
  await choose(dialog, "Run sector", "Industrials");
  fireEvent.click(within(dialog).getByRole("checkbox", { name: "Has Forecast" }));
  fireEvent.click(within(dialog).getByRole("checkbox", { name: "Has Covenants" }));
  expect(queries.at(-1)?.filter).toBeNull();
  await submit(dialog);
  await expectFilter(queries, expected("and"));
  dialog = await open();
  fireEvent.click(within(dialog).getByRole("button", { name: "OR" }));
  await submit(dialog);
  await expectFilter(queries, expected("or"));
});

it("preserves exact decimal bounds, removes a chip and clears remaining predicates", async () => {
  const queries = renderWorkbench();
  let dialog = await open();
  await choose(dialog, "Run state", "Delivered");
  await choose(dialog, "Run state", "Partial");
  fireEvent.click(within(dialog).getByRole("tab", { name: "Financials" }));
  const range = within(within(dialog).getByRole("group", { name: "Net leverage (×)" }));
  const min = range.getByRole("textbox", { name: /minimum/ });
  const exact = `5.${"0".repeat(37)}1`;
  for (const value of [exact + "1", `.1${"0".repeat(38)}`]) {
    fireEvent.change(min, { target: { value } });
    expect(within(dialog).getByRole("button", { name: "Apply" })).toBeDisabled();
  }
  expect(min).toHaveAttribute("maxlength", "40");
  fireEvent.change(min, { target: { value: exact } });
  expect(within(dialog).getByRole("button", { name: "Apply" })).toBeEnabled();
  const max = range.getByRole("textbox", { name: /maximum/ });
  fireEvent.change(max, { target: { value: "5" } });
  expect(within(dialog).getByRole("button", { name: "Apply" })).toBeDisabled();
  fireEvent.change(max, { target: { value: "7.50" } });
  fireEvent.click(range.getByRole("checkbox", { name: "Include missing" }));
  await submit(dialog);
  const states = { op: "in", field: "run.state", values: ["Delivered", "Partial"] };
  await expectFilter(queries, {
    op: "and",
    children: [
      states,
      {
        op: "between",
        field: "cp1.ratio.net_lev",
        min: exact,
        max: "7.50",
        includeMissing: true,
      },
    ],
  });
  expect(await screen.findByRole("button", { name: "Filters 2" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /Remove filter Net leverage/ }));
  await expectFilter(queries, states);
  dialog = await open();
  expect(
    within(dialog).getByText("Clears applied filters and draft edits immediately."),
  ).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Clear all" }));
  await expectFilter(queries, null);
  expect(within(dialog).queryByRole("group", { name: "Applied filters" })).not.toBeInTheDocument();
});

it("U13-C02 keeps exact draft bounds visibly labelled until Apply", async () => {
  const queries = renderWorkbench();
  let dialog = await open();
  await expectFilter(queries, null);
  const bounds = () => {
    const drawer = within(dialog);
    fireEvent.click(drawer.getByRole("tab", { name: "Financials" }));
    return within(drawer.getByRole("group", { name: "Net leverage (×)" }));
  };
  let range = bounds();
  const min = range.getByRole("textbox", { name: /min(?:imum)?\b/iu });
  const max = range.getByRole("textbox", { name: /max(?:imum)?\b/iu });
  const exact = "5." + "0".repeat(37) + "1";
  fireEvent.change(min, { target: { value: exact } });
  fireEvent.change(max, { target: { value: "7.50" } });
  act(() => {
    fireEvent.click(range.getByRole("checkbox", { name: "Include missing" }));
  });
  expect(min).toHaveValue(exact);
  expect(max).toHaveValue("7.50");
  expect(queries.at(-1)?.filter).toBeNull();
  expect(range.getByText(/^min(?:imum)?\b/iu)).toBeVisible();
  expect(range.getByText(/^max(?:imum)?\b/iu)).toBeVisible();

  const applied = {
    op: "between",
    field: "cp1.ratio.net_lev",
    min: exact,
    max: "7.50",
    includeMissing: true,
  };
  await submit(dialog);
  await expectFilter(queries, applied);

  dialog = await open();
  range = bounds();
  const edited = range.getByRole("textbox", { name: /min(?:imum)?\b/iu });
  act(() => {
    fireEvent.change(edited, { target: { value: "6.25" } });
  });
  expect(edited).toHaveValue("6.25");
  expect(queries.at(-1)?.filter).toEqual(applied);
  fireEvent.click(within(dialog).getByRole("button", { name: /^Clear all\b/iu }));
  await expectFilter(queries, null);
  expect(range.getByRole("textbox", { name: /min(?:imum)?\b/iu })).toHaveValue("");
  expect(range.getByRole("textbox", { name: /max(?:imum)?\b/iu })).toHaveValue("");
  expect(range.getByRole("checkbox", { name: "Include missing" })).not.toBeChecked();
});

async function assertRailHoldsDuringExit(
  chipName: string,
  extraInFlow: string[] = [],
  extraCollapsed: string[] = [],
) {
  const chip = screen.getByRole("button", { name: chipName });
  const rail = chip.closest("div");
  if (!rail) throw new Error(`Expected rail for ${chipName}`);
  fireEvent.click(chip);
  expect(rail).toHaveClass("relative", ...extraInFlow);
  expect(rail).not.toHaveClass("absolute", ...extraCollapsed);
  expect(rail.querySelector('[data-motion="leaving"]')).not.toBeNull();
  await waitFor(() => {
    expect(rail.querySelector('[data-motion="leaving"]')).toBeNull();
    expect(rail).toHaveClass("absolute", ...extraCollapsed);
  });
}

it("keeps ScopeBar, FilterDrawer, and FilterDrawerTabs rails in-flow during exit", async () => {
  MotionGlobalConfig.skipAnimations = false;
  function ScopeScene() {
    const [sel, setSel] = useState<Selection>({
      ...DEFAULT_SELECTION,
      period: { label: "Q4 2025 · FY", selector: { kind: "group", key: "FY:2025-Q4" } },
    });
    return <ScopeBar meta={meta} selection={sel} onChange={setSel} />;
  }
  function FilterScene({ drawer }: { drawer?: boolean }) {
    const [filters, setFilters] = useState<FilterSet>({
      ...NO_FILTERS,
      leaves: [
        drawer
          ? { op: "eq", field: "completeness.forecast", value: true }
          : { op: "in", field: "run.sector", values: ["Industrials"] },
      ],
    });
    return drawer ? (
      <FilterDrawer meta={meta} filters={filters} onApply={setFilters} />
    ) : (
      <FilterDrawerTabs meta={meta} filters={filters} onChange={setFilters} />
    );
  }
  render(<ScopeScene />);
  await assertRailHoldsDuringExit("Remove filter Q4 2025 · FY");
  cleanup();
  render(<FilterScene drawer />);
  fireEvent.click(screen.getByRole("button", { name: "Filters 1" }));
  await screen.findByRole("dialog", { name: "Filters" });
  await assertRailHoldsDuringExit("Remove filter Has Forecast", ["overflow-y-auto"], ["bottom-3"]);
  cleanup();
  render(<FilterScene />);
  await assertRailHoldsDuringExit("Remove filter Industrials");
});
