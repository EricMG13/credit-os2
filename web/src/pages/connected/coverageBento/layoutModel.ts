export type PanelId = "scatter" | "sectorAverages" | "indexStatistics" | "issuer" | "trend";
export type PanelDepth = "compact" | "detailed";

/** The side stack, top to bottom. Titles are the BentoCard titles ("Expand <title>"). */
export const COVERAGE_PANELS: readonly { id: PanelId; title: string }[] = [
  { id: "scatter", title: "Scatter against DM" },
  { id: "sectorAverages", title: "Sector averages" },
  { id: "indexStatistics", title: "Index statistics" },
  { id: "issuer", title: "Quartiles and peers" },
  { id: "trend", title: "Trend" },
];

export interface LayoutState {
  readonly expanded: PanelId | null;
  readonly depth: Readonly<Record<PanelId, PanelDepth>>;
}

export type LayoutAction =
  | { type: "expand"; panel: PanelId }
  | { type: "collapse" }
  | { type: "setDepth"; panel: PanelId; depth: PanelDepth };

export interface LayoutSpans {
  strip: 12;
  grid: 8;
  panels: Readonly<Record<PanelId, 4 | 12>>;
}

export function initialLayout(): LayoutState {
  return {
    expanded: null,
    depth: {
      scatter: "compact",
      sectorAverages: "compact",
      indexStatistics: "compact",
      issuer: "compact",
      trend: "compact",
    },
  };
}

export function layoutReducer(state: LayoutState, action: LayoutAction): LayoutState {
  switch (action.type) {
    case "expand":
      return state.expanded === action.panel ? state : { ...state, expanded: action.panel };
    case "collapse":
      return state.expanded === null ? state : { ...state, expanded: null };
    case "setDepth":
      return { ...state, depth: { ...state.depth, [action.panel]: action.depth } };
  }
}

export function layoutSpans(state: LayoutState): LayoutSpans {
  const panels = Object.fromEntries(
    COVERAGE_PANELS.map(({ id }) => [id, id === state.expanded ? 12 : 4]),
  ) as Record<PanelId, 4 | 12>;
  return { strip: 12, grid: 8, panels };
}

/** Card order in source (and focus) order; the same in every state. */
// The order is fixed by design, so the state is accepted for the plan's API and not read.
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function layoutOrder(_state: LayoutState): readonly ("strip" | "grid" | PanelId)[] {
  return ["strip", "grid", ...COVERAGE_PANELS.map(({ id }) => id)];
}
