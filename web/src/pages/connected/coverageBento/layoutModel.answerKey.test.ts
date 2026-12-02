import {
  COVERAGE_PANELS,
  initialLayout,
  layoutOrder,
  layoutReducer,
  layoutSpans,
} from "./layoutModel";
import type { LayoutAction, LayoutState, PanelId } from "./layoutModel";

const IDS: PanelId[] = ["scatter", "sectorAverages", "indexStatistics", "issuer", "trend"];
const ORDER = ["strip", "grid", "scatter", "sectorAverages", "indexStatistics", "issuer", "trend"];

function spansWith(expanded: PanelId | null) {
  return Object.fromEntries(IDS.map((id) => [id, id === expanded ? 12 : 4]));
}

function deepFreeze(state: LayoutState): LayoutState {
  Object.freeze(state.depth);
  return Object.freeze(state);
}

describe("layoutModel answer key", () => {
  it("1. starts with nothing expanded, every depth compact, and the default spans", () => {
    const state = initialLayout();
    expect(state.expanded).toBeNull();
    expect(state.depth).toEqual({
      scatter: "compact",
      sectorAverages: "compact",
      indexStatistics: "compact",
      issuer: "compact",
      trend: "compact",
    });
    expect(layoutSpans(state)).toEqual({ strip: 12, grid: 8, panels: spansWith(null) });
  });

  it("2. lists the five panels with their titles in order", () => {
    expect(COVERAGE_PANELS).toEqual([
      { id: "scatter", title: "Scatter against DM" },
      { id: "sectorAverages", title: "Sector averages" },
      { id: "indexStatistics", title: "Index statistics" },
      { id: "issuer", title: "Quartiles and peers" },
      { id: "trend", title: "Trend" },
    ]);
  });

  it("3 to 8. expands one panel at a time under the strip, collapses, keeps depth", () => {
    const initial = initialLayout();
    expect(layoutOrder(initial)).toEqual(ORDER);

    const first = layoutReducer(initial, { type: "expand", panel: "sectorAverages" });
    expect(layoutSpans(first)).toEqual({ strip: 12, grid: 8, panels: spansWith("sectorAverages") });
    // S6-Q2 (lead coordinator, 2026-12-02): the expanded panel is drawn just under the top strip; the grid and the other panels keep their order beneath it.
    expect(layoutOrder(first)).toEqual([
      "strip",
      "sectorAverages",
      "grid",
      "scatter",
      "indexStatistics",
      "issuer",
      "trend",
    ]);

    const second = layoutReducer(first, { type: "expand", panel: "indexStatistics" });
    expect(layoutSpans(second)).toEqual({
      strip: 12,
      grid: 8,
      panels: spansWith("indexStatistics"),
    });
    expect(layoutOrder(second)).toEqual([
      "strip",
      "indexStatistics",
      "grid",
      "scatter",
      "sectorAverages",
      "issuer",
      "trend",
    ]);

    const collapsed = layoutReducer(second, { type: "collapse" });
    expect(collapsed).toEqual(initialLayout());
    expect(layoutOrder(collapsed)).toEqual(ORDER);

    const deeper = layoutReducer(initial, {
      type: "setDepth",
      panel: "indexStatistics",
      depth: "detailed",
    });
    expect(deeper.depth).toEqual({
      scatter: "compact",
      sectorAverages: "compact",
      indexStatistics: "detailed",
      issuer: "compact",
      trend: "compact",
    });
    expect(deeper.expanded).toBe(initial.expanded);
    expect(layoutSpans(deeper)).toEqual(layoutSpans(initial));
    expect(layoutOrder(deeper)).toEqual(ORDER);

    const kept = layoutReducer(initial, { type: "setDepth", panel: "scatter", depth: "detailed" });
    const keptExpanded = layoutReducer(kept, { type: "expand", panel: "trend" });
    expect(keptExpanded.depth.scatter).toBe("detailed");
    expect(layoutOrder(keptExpanded)).toEqual([
      "strip",
      "trend",
      "grid",
      "scatter",
      "sectorAverages",
      "indexStatistics",
      "issuer",
    ]);
    const keptCollapsed = layoutReducer(keptExpanded, { type: "collapse" });
    expect(keptCollapsed.depth.scatter).toBe("detailed");
    expect(keptCollapsed.expanded).toBeNull();
    expect(layoutOrder(keptCollapsed)).toEqual(ORDER);
  });

  it("9. does not mutate its input and touches no storage", () => {
    const actions: LayoutAction[] = [
      { type: "expand", panel: "sectorAverages" },
      { type: "expand", panel: "indexStatistics" },
      { type: "collapse" },
      { type: "setDepth", panel: "indexStatistics", depth: "detailed" },
      { type: "setDepth", panel: "scatter", depth: "detailed" },
      { type: "expand", panel: "trend" },
      { type: "collapse" },
    ];
    let state = initialLayout();
    for (const action of actions) {
      const frozen = deepFreeze(state);
      const before = JSON.stringify(frozen);
      state = layoutReducer(frozen, action);
      expect(JSON.stringify(frozen)).toBe(before);
    }
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("10. takes no saved screen", () => {
    expect(initialLayout.length).toBe(0);
  });

  it("11. returns an equal state for an expand of the expanded panel and a collapse of none", () => {
    const expanded = layoutReducer(initialLayout(), { type: "expand", panel: "issuer" });
    expect(layoutReducer(expanded, { type: "expand", panel: "issuer" })).toEqual(expanded);
    const initial = initialLayout();
    expect(layoutReducer(initial, { type: "collapse" })).toEqual(initial);
  });
});
