import {
  COVERAGE_PANELS,
  initialLayout,
  layoutOrder,
  layoutReducer,
  layoutSpans,
} from "./layoutModel";
import type { LayoutAction, LayoutSpans, LayoutState, PanelDepth, PanelId } from "./layoutModel";

describe("layoutModel", () => {
  it("setDepth on a state with a panel expanded keeps expanded unchanged", () => {
    const panel: PanelId = "issuer";
    const depth: PanelDepth = "detailed";
    const expanded: LayoutState = layoutReducer(initialLayout(), { type: "expand", panel });
    const action: LayoutAction = { type: "setDepth", panel: "trend", depth };
    const next = layoutReducer(expanded, action);
    expect(next.expanded).toBe("issuer");
    expect(next.depth.trend).toBe("detailed");
    expect(next.depth.issuer).toBe("compact");
    const spans: LayoutSpans = layoutSpans(next);
    expect(spans.panels.issuer).toBe(12);
    expect(spans.grid).toBe(8);
  });

  it("setDepth back to compact restores the initial depth and leaves the input alone", () => {
    const start = initialLayout();
    const detailed = layoutReducer(start, {
      type: "setDepth",
      panel: "scatter",
      depth: "detailed",
    });
    expect(start.depth.scatter).toBe("compact");
    const back = layoutReducer(detailed, { type: "setDepth", panel: "scatter", depth: "compact" });
    expect(back).toEqual(start);
  });

  it("expands only one panel at a time and draws it under the strip (S6-Q2)", () => {
    const fixed = ["strip", "grid", ...COVERAGE_PANELS.map(({ id }) => id)];
    expect(layoutOrder(initialLayout())).toEqual(fixed);
    for (const { id } of COVERAGE_PANELS) {
      const state = layoutReducer(initialLayout(), { type: "expand", panel: id });
      const twelve = Object.entries(layoutSpans(state).panels).filter(([, s]) => s === 12);
      expect(twelve).toEqual([[id, 12]]);
      const others = COVERAGE_PANELS.map((p) => p.id).filter((p) => p !== id);
      expect(layoutOrder(state)).toEqual(["strip", id, "grid", ...others]);
      expect(layoutOrder(layoutReducer(state, { type: "collapse" }))).toEqual(fixed);
    }
  });
});
