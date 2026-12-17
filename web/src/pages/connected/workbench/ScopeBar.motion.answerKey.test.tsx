import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MotionGlobalConfig, type IProjectionNode, visualElementStore } from "motion/react";
import { useState } from "react";
import { FilterDrawer } from "./FilterDrawer";
import { FilterDrawerTabs, type FilterSet } from "./FilterDrawerTabs";
import { ScopeBar, type Selection } from "./ScopeBar";
import type { MetaPayload, SavedViewV2 } from "./workbenchTypes";

const meta: MetaPayload = {
  totalCount: 3,
  rvLoaded: false,
  taxonomy: { l1: [], l2: [], l3: [], subGroup: [], deskGroup: [] },
  runSectors: ["Industrials", "Telecoms", "Utilities"],
  runStates: ["Delivered", "Partial"],
  pathways: [],
  currencies: [],
  instrumentCurrencies: [],
  ratingBuckets: [],
  portfolios: [],
  recReferences: [],
  watchlists: [],
  periods: ["FY:2025-Q4"],
  signalState: "disconnected",
};
const noFilters: FilterSet = { leaves: [], completeness: "and" };
const defaults: Selection = {
  scope: { label: "All Coverage", selector: { kind: "all" } },
  reference: { label: "None", selector: { kind: "none" } },
  period: { label: "Latest", selector: { kind: "latest" } },
  filters: noFilters,
};
const scope: Selection["scope"] = {
  label: "Sector · Telecoms",
  selector: { kind: "sector", values: ["Telecoms"] },
};
const period: Selection["period"] = {
  label: "Q4 2025 · FY",
  selector: { kind: "group", key: "FY:2025-Q4" },
};
const heatmap = { credit: 2, valuation: 3 };
const withHeatmap = { ...noFilters, heatmap };
const heatmapName = "Remove filter Credit score 2 · Valuation 3";

afterEach(() => {
  cleanup();
  MotionGlobalConfig.skipAnimations = true;
  vi.restoreAllMocks();
});

function Bar({ record }: { record?: (selection: Selection) => void }) {
  const [selection, setSelection] = useState(defaults);
  const [lens, setLens] = useState<SavedViewV2["lens"]>("monitor");
  return (
    <>
      <button
        type="button"
        onClick={() => {
          setSelection({ ...selection, filters: withHeatmap });
        }}
      >
        Select heatmap cell
      </button>
      <button
        type="button"
        onClick={() => {
          setSelection({ ...selection, scope, period });
        }}
      >
        Select scope and period
      </button>
      <ScopeBar
        meta={meta}
        lens={lens}
        onLensChange={setLens}
        selection={selection}
        onChange={(next) => {
          record?.(next);
          setSelection(next);
        }}
      />
    </>
  );
}

function lensMarker(nav: HTMLElement, current: HTMLElement) {
  const markers = nav.querySelectorAll<HTMLElement>("[data-motion]");
  expect(markers, "the current lens owns the only marker").toHaveLength(1);
  const marker = markers.item(0);
  expect(current).toContainElement(marker);
  expect(marker).toHaveAttribute("aria-hidden", "true");
  expect(marker.tabIndex).toBe(-1);
  const visual = visualElementStore.get(marker);
  const id = (visual?.projection as IProjectionNode | undefined)?.options.layoutId;
  expect(id).toMatch(/\S/u);
  const transition = visual?.getProps().transition;
  const layoutTransition = transition && "layout" in transition ? transition.layout : undefined;
  const defaultTransition = transition && "default" in transition ? transition.default : undefined;
  expect(layoutTransition ?? defaultTransition ?? transition).toMatchObject({
    type: "spring",
    duration: 0.5,
    bounce: 0.2,
  });
  return id;
}

it("keeps Coverage lens navigation native and scopes spring markers to their own controls", () => {
  MotionGlobalConfig.skipAnimations = false;
  render(
    <>
      <Bar />
      <Bar />
    </>,
  );
  const [first, second] = screen.getAllByRole("navigation", { name: "Coverage lenses" });
  expect(first).toBeDefined();
  if (!first) throw new Error("Missing first Coverage lenses navigation");
  expect(second).toBeDefined();
  if (!second) throw new Error("Missing second Coverage lenses navigation");
  expect(first.tagName).toBe("NAV");
  const lenses = within(first);
  const monitor = lenses.getByRole("button", { name: "Monitor", current: "page" });
  const screener = lenses.getByRole("button", { name: "Screener" });
  expect(lenses.getAllByRole("button").map((button) => button.textContent)).toEqual([
    "Monitor",
    "Screener",
    "Charts & compare",
    "Credit risk",
    "Qualitative",
  ]);
  expect(lenses.getAllByRole("button").every((button) => button.tabIndex === 0)).toBe(true);
  const id = lensMarker(first, monitor);
  const otherMonitor = within(second).getByRole("button", { name: "Monitor", current: "page" });
  const otherId = lensMarker(second, otherMonitor);
  expect(otherId).not.toBe(id);

  screener.focus();
  fireEvent.click(screener);
  expect(screener).toHaveFocus();
  expect(screener).toHaveAttribute("aria-current", "page");
  expect(monitor).not.toHaveAttribute("aria-current");
  expect(lensMarker(first, screener)).toBe(id);
  expect(lensMarker(second, otherMonitor)).toBe(otherId);
});

it("mounts the heatmap chip immediately and retains its identity as preceding chips are inserted", () => {
  const errors = vi.spyOn(console, "error");
  render(<Bar />);
  fireEvent.click(screen.getByRole("button", { name: "Select heatmap cell" }));
  const group = within(screen.getByRole("group", { name: "Active filters" }));
  const heat = group.getByRole("button", { name: heatmapName });

  fireEvent.click(screen.getByRole("button", { name: "Select scope and period" }));
  expect(group.getAllByRole("button")).toEqual([
    group.getByRole("button", { name: "Remove filter Scope · Sector · Telecoms" }),
    group.getByRole("button", { name: "Remove filter Q4 2025 · FY" }),
    heat,
    group.getByRole("button", { name: "Clear all" }),
  ]);
  expect(errors.mock.calls.filter(([message]) => /\bkey\b/iu.test(String(message)))).toEqual([]);
});

it("applies each removal in the click and focuses the next chip, previous chip, then Filters", async () => {
  const record = vi.fn<(selection: Selection) => void>();
  render(<Bar record={record} />);
  fireEvent.click(screen.getByRole("button", { name: "Select heatmap cell" }));
  fireEvent.click(screen.getByRole("button", { name: "Select scope and period" }));
  const group = within(screen.getByRole("group", { name: "Active filters" }));
  const scopeChip = group.getByRole("button", { name: "Remove filter Scope · Sector · Telecoms" });
  const periodChip = group.getByRole("button", { name: "Remove filter Q4 2025 · FY" });
  const heatChip = group.getByRole("button", { name: heatmapName });

  const steps = [
    [periodChip, { ...defaults, scope, filters: withHeatmap }, heatChip],
    [heatChip, { ...defaults, scope }, scopeChip],
    [scopeChip, defaults, screen.getByRole("button", { name: "Filters 1" })],
  ] as const;
  for (const [index, [chip, next, focus]] of steps.entries()) {
    chip.focus();
    fireEvent.click(chip);
    expect(record).toHaveBeenCalledTimes(index + 1);
    expect(record).toHaveBeenLastCalledWith(next);
    await waitFor(() => {
      expect(chip).not.toBeInTheDocument();
      expect(focus).toHaveFocus();
    });
  }
  expect(screen.queryByRole("group", { name: "Active filters" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Filters" })).toHaveFocus();
});

function AppliedDrawer({ applied }: { applied: (filters: FilterSet) => void }) {
  const [filters, setFilters] = useState<FilterSet>(withHeatmap);
  return (
    <FilterDrawer
      meta={meta}
      filters={filters}
      onApply={(next) => {
        applied(next);
        setFilters(next);
      }}
    />
  );
}

it("keeps focus on an enabled control inside Filters when its last applied chip leaves", async () => {
  const applied = vi.fn();
  render(<AppliedDrawer applied={applied} />);
  fireEvent.click(screen.getByRole("button", { name: "Filters 1" }));
  const dialog = await screen.findByRole("dialog", { name: "Filters" });
  const drawer = within(dialog);
  const group = within(drawer.getByRole("group", { name: "Applied filters" }));
  const chip = group.getByRole("button", { name: heatmapName });
  chip.focus();
  fireEvent.click(chip);
  expect(applied).toHaveBeenCalledExactlyOnceWith(noFilters);
  await waitFor(() => {
    expect(chip).not.toBeInTheDocument();
    const focused = document.activeElement;
    if (!(focused instanceof HTMLElement)) throw new Error("Expected a focused HTML control");
    expect(dialog).toContainElement(focused);
    expect(focused).not.toBe(dialog);
    expect(focused).toBeEnabled();
    expect(focused).not.toHaveAttribute("aria-disabled", "true");
    expect(focused.closest("[inert]")).toBeNull();
    expect(drawer.getByRole("button", { name: "Clear all" })).toBeDisabled();
  });
});

function ChoiceFilters() {
  const [filters, setFilters] = useState<FilterSet>({
    ...noFilters,
    leaves: [{ op: "in", field: "run.sector", values: meta.runSectors }],
  });
  return <FilterDrawerTabs meta={meta} filters={filters} onChange={setFilters} />;
}

it("moves focus between draft choices and returns to their field after the last removal", async () => {
  render(<ChoiceFilters />);
  const panel = within(screen.getByRole("tabpanel", { name: "Quick & Scope" }));
  const chip = (name: string) => panel.getByRole("button", { name: `Remove filter ${name}` });
  const field = panel.getByRole("button", { name: /Run sector\*?$/u });
  for (const [removed, target] of [
    [chip("Telecoms"), chip("Utilities")],
    [chip("Utilities"), chip("Industrials")],
    [chip("Industrials"), field],
  ]) {
    expect(removed).toBeDefined();
    if (!removed) throw new Error("Missing draft choice removal button");
    removed.focus();
    fireEvent.click(removed);
    await waitFor(() => {
      expect(removed).not.toBeInTheDocument();
      expect(target).toHaveFocus();
    });
  }
});
