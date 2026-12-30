import { describe, expect, it } from "vitest";
import type { AnalystState } from "../types";
import {
  addCheckpoint,
  createHistoryState,
  createWorkbenchState,
  MAX_CHECKPOINTS,
  MAX_UNDO_DEPTH,
  modelWorkbenchReducer,
  normalizeCheckpoints,
  pushHistory,
  removeCheckpoint,
  snapshotsEqual,
  stepRedo,
  stepUndo,
  type ModelSnapshot,
  type ModelSnapshotUpdater,
} from "./modelHistory";
import { DEFAULT_MODEL_ASSUMPTIONS, setAllDriverDelta, setCapexMode } from "./modelEngine";

const snap = (
  revAll = 0,
  overrides: Readonly<Record<string, number>> = {},
  cashSweep = false,
): ModelSnapshot => ({
  assumptions: {
    base:
      revAll === 0
        ? { ...DEFAULT_MODEL_ASSUMPTIONS.base, cashSweep }
        : {
            ...setAllDriverDelta(DEFAULT_MODEL_ASSUMPTIONS.base, "revenueGrowthPp", revAll, 3),
            cashSweep,
          },
    downside: DEFAULT_MODEL_ASSUMPTIONS.downside,
  },
  manualOverrides: overrides,
});

function baseAnalyst(extra: Partial<AnalystState> = {}): AnalystState {
  return {
    schema: "credit-snapshot-analyst/1",
    initialMode: "edit",
    thesis: "Existing thesis",
    analystName: "A. Analyst",
    reviewDate: "2026-12-15",
    portfolios: { clo: { view: "Modest OW", confirmed: true } },
    inputs: { figi: "BBG000" },
    evMultiple: 8.5,
    equityValue: null,
    assumptions: DEFAULT_MODEL_ASSUMPTIONS,
    manualOverrides: {},
    ...extra,
  };
}

describe("modelHistory primitives", () => {
  it("exposes MAX_UNDO_DEPTH = 100 and MAX_CHECKPOINTS = 10", () => {
    expect(MAX_UNDO_DEPTH).toBe(100);
    expect(MAX_CHECKPOINTS).toBe(10);
    expect(createHistoryState()).toEqual({ past: [], future: [] });
  });

  it("compares snapshots structurally across assumptions and manualOverrides", () => {
    expect(snapshotsEqual(snap(0), snap(0))).toBe(true);
    expect(
      snapshotsEqual(
        {
          assumptions: {
            base: { deltas: {}, allDeltas: undefined, cashSweep: false },
            downside: DEFAULT_MODEL_ASSUMPTIONS.downside,
          },
          manualOverrides: { a: -0 },
        },
        {
          assumptions: DEFAULT_MODEL_ASSUMPTIONS,
          manualOverrides: { a: 0 },
        },
      ),
    ).toBe(true);
    expect(snapshotsEqual(snap(2), snap(2.5))).toBe(false);
    expect(snapshotsEqual(snap(0, {}, false), snap(0, {}, true))).toBe(false);
    expect(snapshotsEqual(snap(0, { "r:p": 100 }), snap(0, { "r:p": 101 }))).toBe(false);
    expect(
      snapshotsEqual(
        {
          assumptions: {
            base: {
              deltas: { revenueGrowthPp: [2, 2] },
              yearOverrides: { revenueGrowthPp: { 0: 2 } },
              cashSweep: false,
            },
            downside: DEFAULT_MODEL_ASSUMPTIONS.downside,
          },
          manualOverrides: {},
        },
        {
          assumptions: {
            base: {
              deltas: { revenueGrowthPp: [2, 2] },
              yearOverrides: { revenueGrowthPp: { 1: 2 } },
              cashSweep: false,
            },
            downside: DEFAULT_MODEL_ASSUMPTIONS.downside,
          },
          manualOverrides: {},
        },
      ),
    ).toBe(false);
  });

  it("skips no-op pushes without clearing future and caps depth at 100", () => {
    const s0 = snap(0);
    const s1 = snap(1);
    const s2 = snap(2);
    const withFuture = { past: [s0], future: [s2] };
    expect(pushHistory(withFuture, s1, snap(1))).toBe(withFuture);

    let history = createHistoryState();
    for (let i = 0; i < 105; i += 1) {
      history = pushHistory(history, snap(0, { "r:p": i }), snap(0, { "r:p": i + 1 }));
    }
    expect(history.past).toHaveLength(100);
    expect(history.past[0]).toEqual(snap(0, { "r:p": 5 }));
    expect(history.past.at(-1)).toEqual(snap(0, { "r:p": 104 }));
    expect(history.future).toEqual([]);
  });

  it("records Capex mode changes and preserves the mode and amount in checkpoints", () => {
    const initial = snap();
    const percent = setAllDriverDelta(initial.assumptions.base, "capexPctRevenuePp", 1, 3);
    const absolute = setCapexMode(percent, "absolute", 3);
    expect(absolute.deltas).toEqual({});
    const modeOnly = { ...initial, assumptions: { ...initial.assumptions, base: absolute } };
    expect(snapshotsEqual(initial, modeOnly)).toBe(false);
    const base = setAllDriverDelta(absolute, "capexAmount", 10, 3);
    const edited = { ...initial, assumptions: { ...initial.assumptions, base } };
    const history = pushHistory(createHistoryState(), modeOnly, edited);
    expect(stepUndo(history, edited)?.snapshot).toEqual(modeOnly);
    expect(addCheckpoint(undefined, "Capex stress", edited)[0]?.assumptions.base).toEqual(base);
  });

  it("steps undo and redo cleanly in chronological timeline order", () => {
    const s0 = snap(0);
    const s1 = snap(1);
    const s2 = snap(2);
    expect(stepUndo(createHistoryState(), s0)).toBeNull();
    expect(stepRedo(createHistoryState(), s0)).toBeNull();

    let h = pushHistory(createHistoryState(), s0, s1);
    h = pushHistory(h, s1, s2);
    const u1 = stepUndo(h, s2);
    expect(u1?.snapshot).toEqual(s1);
    const u2 = stepUndo(u1?.history ?? h, s1);
    expect(u2?.snapshot).toEqual(s0);
    expect(stepUndo(u2?.history ?? h, s0)).toBeNull();

    const r1 = stepRedo(u2?.history ?? h, s0);
    expect(r1?.snapshot).toEqual(s1);
    const r2 = stepRedo(r1?.history ?? h, s1);
    expect(r2?.snapshot).toEqual(s2);
    expect(stepRedo(r2?.history ?? h, s2)).toBeNull();
  });

  it("manages checkpoints: blank guard, 120-char cap, max-10 FIFO eviction, canonical undefined", () => {
    expect(normalizeCheckpoints([])).toBeUndefined();
    expect(addCheckpoint(undefined, "   ", snap(1))).toEqual([]);

    let list = addCheckpoint(undefined, `  ${"x".repeat(130)}  `, snap(1), "2026-12-15T10:00:00Z");
    expect(list).toHaveLength(1);
    expect(list[0]?.name).toHaveLength(120);
    expect(list[0]?.at).toBe("2026-12-15T10:00:00Z");

    for (let i = 2; i <= 11; i += 1) {
      list = addCheckpoint(list, `CP ${String(i)}`, snap(i), `2026-12-15T10:0${String(i)}:00Z`);
    }
    expect(list).toHaveLength(10);
    expect(list.some((c) => c.name === "x".repeat(120))).toBe(false);
    expect(list.some((c) => c.name === "CP 11")).toBe(true);

    let trimmed: readonly (typeof list)[number][] | undefined = list;
    for (const item of list) {
      trimmed = removeCheckpoint(trimmed, item.id);
    }
    expect(trimmed).toBeUndefined();
  });
});

describe("modelWorkbenchReducer", () => {
  it("coalesces preview drags into one undo entry and ignores zero-net drags", () => {
    let state = createWorkbenchState(baseAnalyst());

    // Simulate 10 live drag frames followed by commitDrag.
    for (let step = 1; step <= 10; step += 1) {
      state = modelWorkbenchReducer(state, { type: "preview", next: snap(step * 0.5) });
    }
    expect(state.analyst.assumptions.base.allDeltas?.revenueGrowthPp).toBe(5);
    expect(state.history.past).toHaveLength(0);

    state = modelWorkbenchReducer(state, { type: "commitDrag" });
    expect(state.history.past).toHaveLength(1);
    expect(state.dragStart).toBeNull();

    // Drag back to 5 then cancel back to 5: zero net change -> no new undo entry.
    state = modelWorkbenchReducer(state, { type: "preview", next: snap(2) });
    state = modelWorkbenchReducer(state, { type: "preview", next: snap(5) });
    state = modelWorkbenchReducer(state, { type: "commitDrag" });
    expect(state.history.past).toHaveLength(1);

    // Undo restores baseline directly (skipping intermediate drag frames).
    state = modelWorkbenchReducer(state, { type: "undo" });
    expect(state.analyst.assumptions).toEqual(DEFAULT_MODEL_ASSUMPTIONS);
    expect(state.history.future).toHaveLength(1);
    expect(state.analyst.thesis).toBe("Existing thesis");
    expect(state.analyst.evMultiple).toBe(8.5);
    expect(state.analyst.portfolios).toEqual({ clo: { view: "Modest OW", confirmed: true } });

    state = modelWorkbenchReducer(state, { type: "redo" });
    expect(state.analyst.assumptions.base.allDeltas?.revenueGrowthPp).toBe(5);
  });

  it("saves, restores (undoable), and deletes checkpoints canonically while preserving non-model edits", () => {
    const start = baseAnalyst();
    let state = createWorkbenchState(start);
    state = modelWorkbenchReducer(state, { type: "commit", next: snap(2, { "r:p": 100 }) });
    state = modelWorkbenchReducer(state, {
      type: "saveCheckpoint",
      name: "Upside draft",
      nowIso: "2026-12-15T12:00:00Z",
    });
    const cpId = state.analyst.checkpoints?.[0]?.id ?? "";
    expect(cpId).not.toBe("");

    state = modelWorkbenchReducer(state, { type: "commit", next: snap(0, {}) });
    expect(state.analyst.assumptions).toEqual(DEFAULT_MODEL_ASSUMPTIONS);

    // Restoring checkpoint is itself undoable and preserves non-model fields.
    state = modelWorkbenchReducer(state, { type: "restoreCheckpoint", id: cpId });
    expect(state.analyst.assumptions.base.allDeltas?.revenueGrowthPp).toBe(2);
    expect(state.analyst.manualOverrides).toEqual({ "r:p": 100 });
    expect(state.analyst.thesis).toBe("Existing thesis");

    state = modelWorkbenchReducer(state, { type: "undo" });
    expect(state.analyst.assumptions).toEqual(DEFAULT_MODEL_ASSUMPTIONS);
    expect(state.analyst.checkpoints).toHaveLength(1);

    // Non-model patch leaves history intact.
    state = modelWorkbenchReducer(state, {
      type: "patchAnalyst",
      patch: (prev) => ({ ...prev, thesis: "Updated thesis" }),
    });
    expect(state.analyst.thesis).toBe("Updated thesis");
    expect(state.history.past).toHaveLength(2);

    // Deleting the last checkpoint removes `checkpoints` property canonically.
    state = modelWorkbenchReducer(state, { type: "deleteCheckpoint", id: cpId });
    expect("checkpoints" in state.analyst).toBe(false);
    expect(JSON.stringify(state.analyst)).toBe(
      JSON.stringify({ ...start, thesis: "Updated thesis" }),
    );
  });

  it("is pure under StrictMode double-invocation for every action", () => {
    const initial = createWorkbenchState(baseAnalyst());
    const p1 = modelWorkbenchReducer(initial, { type: "preview", next: snap(1.5) });
    const p2 = modelWorkbenchReducer(initial, { type: "preview", next: snap(1.5) });
    expect(p1).toEqual(p2);

    const c1 = modelWorkbenchReducer(p1, { type: "commitDrag" });
    const c2 = modelWorkbenchReducer(p1, { type: "commitDrag" });
    expect(c1).toEqual(c2);
  });

  it("settles an unfinished preview drag on undo and preserves A -> B -> C timeline", () => {
    let state = createWorkbenchState(baseAnalyst());
    const stateA = {
      assumptions: state.analyst.assumptions,
      manualOverrides: state.analyst.manualOverrides,
    };

    state = modelWorkbenchReducer(state, { type: "commit", next: snap(1) });
    expect(state.history.past).toHaveLength(1);
    expect(state.analyst.assumptions.base.allDeltas?.revenueGrowthPp).toBe(1);

    // Unfinished drag preview to C (dragStart holds B).
    state = modelWorkbenchReducer(state, { type: "preview", next: snap(2) });
    expect(state.analyst.assumptions.base.allDeltas?.revenueGrowthPp).toBe(2);
    expect(state.dragStart?.assumptions.base.allDeltas?.revenueGrowthPp).toBe(1);

    // Undo must settle dragStart (B) first and restore B, putting C in future.
    state = modelWorkbenchReducer(state, { type: "undo" });
    expect(state.dragStart).toBeNull();
    expect(state.analyst.assumptions.base.allDeltas?.revenueGrowthPp).toBe(1);
    expect(state.history.past).toEqual([stateA]);
    expect(state.history.future).toHaveLength(1);
    expect(state.history.future[0]?.assumptions.base.allDeltas?.revenueGrowthPp).toBe(2);

    // Second undo reaches A; two redos restore B then C.
    state = modelWorkbenchReducer(state, { type: "undo" });
    expect(state.analyst.assumptions).toEqual(DEFAULT_MODEL_ASSUMPTIONS);
    expect(state.history.past).toHaveLength(0);
    expect(state.history.future).toHaveLength(2);

    state = modelWorkbenchReducer(state, { type: "redo" });
    expect(state.analyst.assumptions.base.allDeltas?.revenueGrowthPp).toBe(1);

    state = modelWorkbenchReducer(state, { type: "redo" });
    expect(state.analyst.assumptions.base.allDeltas?.revenueGrowthPp).toBe(2);
    expect(state.history.future).toHaveLength(0);
  });

  it("settles an unfinished preview drag on redo (clearing future when moved, stepping redo when zero-net)", () => {
    let state = createWorkbenchState(baseAnalyst());
    state = modelWorkbenchReducer(state, { type: "commit", next: snap(1) });
    state = modelWorkbenchReducer(state, { type: "undo" });
    expect(state.history.future).toHaveLength(1);

    // Active drag away from A -> redo settles A onto past, clears stale future, keeps C.
    state = modelWorkbenchReducer(state, { type: "preview", next: snap(2) });
    state = modelWorkbenchReducer(state, { type: "redo" });
    expect(state.dragStart).toBeNull();
    expect(state.analyst.assumptions.base.allDeltas?.revenueGrowthPp).toBe(2);
    expect(state.history.future).toHaveLength(0);
    expect(state.history.past).toHaveLength(1);
    expect(state.history.past[0]?.assumptions).toEqual(DEFAULT_MODEL_ASSUMPTIONS);

    // Undo brings back A with C in future; zero-net drag on A then redo restores C.
    state = modelWorkbenchReducer(state, { type: "undo" });
    expect(state.analyst.assumptions).toEqual(DEFAULT_MODEL_ASSUMPTIONS);
    state = modelWorkbenchReducer(state, { type: "preview", next: snap(3) });
    state = modelWorkbenchReducer(state, { type: "preview", next: snap(0) });
    state = modelWorkbenchReducer(state, { type: "redo" });
    expect(state.dragStart).toBeNull();
    expect(state.analyst.assumptions.base.allDeltas?.revenueGrowthPp).toBe(2);
  });

  it("resolves functional ModelSnapshotUpdater callbacks for commit and preview without stale state", () => {
    const bumpOverride: ModelSnapshotUpdater = (current) => ({
      ...current,
      manualOverrides: {
        ...current.manualOverrides,
        "r:p": (current.manualOverrides["r:p"] ?? 0) + 10,
      },
    });
    const identity: ModelSnapshotUpdater = (current) => current;

    let state = createWorkbenchState(baseAnalyst());
    state = modelWorkbenchReducer(state, { type: "commit", next: bumpOverride });
    state = modelWorkbenchReducer(state, { type: "commit", next: bumpOverride });
    expect(state.analyst.manualOverrides["r:p"]).toBe(20);
    expect(state.history.past).toHaveLength(2);

    expect(modelWorkbenchReducer(state, { type: "commit", next: identity })).toBe(state);

    state = modelWorkbenchReducer(state, { type: "preview", next: bumpOverride });
    expect(modelWorkbenchReducer(state, { type: "preview", next: identity })).toBe(state);
    state = modelWorkbenchReducer(state, { type: "preview", next: bumpOverride });
    expect(state.analyst.manualOverrides["r:p"]).toBe(40);
    expect(state.history.past).toHaveLength(2);

    state = modelWorkbenchReducer(state, { type: "commitDrag" });
    expect(state.analyst.manualOverrides["r:p"]).toBe(40);
    expect(state.history.past).toHaveLength(3);
    expect(state.dragStart).toBeNull();

    state = modelWorkbenchReducer(state, { type: "undo" });
    expect(state.analyst.manualOverrides["r:p"]).toBe(20);
    expect(state.history.past).toHaveLength(2);
  });
});
