// Pure model undo/redo history, named checkpoints (capped at 10), and atomic workbench reducer.
// Manages { analyst, history, dragStart } inside one React useReducer so StrictMode double
// invocations and rapid pointer drags never create stale closures or drop non-model edits.
import type { SetStateAction } from "react";
import type {
  AnalystState,
  CaseAssumptions,
  ModelAssumptionsState,
  ModelCheckpoint,
} from "../types";

export const MAX_UNDO_DEPTH = 100;
export const MAX_CHECKPOINTS = 10;
const MAX_CHECKPOINT_NAME = 120;

export interface ModelSnapshot {
  assumptions: ModelAssumptionsState;
  manualOverrides: Readonly<Record<string, number>>;
}

export interface ModelHistoryState {
  past: readonly ModelSnapshot[];
  future: readonly ModelSnapshot[];
}

export interface ModelWorkbenchState {
  analyst: AnalystState;
  history: ModelHistoryState;
  dragStart: ModelSnapshot | null;
}

export type ModelSnapshotUpdater = ModelSnapshot | ((current: ModelSnapshot) => ModelSnapshot);

export type ModelWorkbenchAction =
  | { type: "commit"; next: ModelSnapshotUpdater }
  | { type: "preview"; next: ModelSnapshotUpdater }
  | { type: "commitDrag" }
  | { type: "undo" }
  | { type: "redo" }
  | { type: "saveCheckpoint"; name: string; nowIso?: string }
  | { type: "restoreCheckpoint"; id: string }
  | { type: "deleteCheckpoint"; id: string }
  | { type: "patchAnalyst"; patch: SetStateAction<AnalystState> };

let fallbackSequence = 0;

function nextCheckpointId(): string {
  if (
    typeof globalThis.crypto !== "undefined" &&
    typeof globalThis.crypto.randomUUID === "function"
  ) {
    return globalThis.crypto.randomUUID();
  }
  fallbackSequence += 1;
  return `cp-${String(Date.now())}-${String(fallbackSequence)}`;
}

function numberRecordsEqual(
  a: Readonly<Record<string, number | undefined>> | undefined,
  b: Readonly<Record<string, number | undefined>> | undefined,
): boolean {
  const entriesA = a === undefined ? [] : Object.entries(a).filter(([, v]) => v !== undefined);
  const entriesB = b === undefined ? [] : Object.entries(b).filter(([, v]) => v !== undefined);
  if (entriesA.length !== entriesB.length) return false;
  if (b === undefined) return true;
  return entriesA.every(([key, val]) => Object.hasOwn(b, key) && b[key] === val);
}

function deltaListsEqual(a: CaseAssumptions["deltas"], b: CaseAssumptions["deltas"]): boolean {
  const entriesA = Object.entries(a) as [string, readonly number[] | undefined][];
  const entriesB = Object.entries(b) as [string, readonly number[] | undefined][];
  const definedA = entriesA.filter(([, list]) => list !== undefined);
  const definedB = entriesB.filter(([, list]) => list !== undefined);
  if (definedA.length !== definedB.length) return false;
  return definedA.every(([driver, listA]) => {
    if (!Object.hasOwn(b, driver)) return false;
    const listB = (b as Record<string, readonly number[] | undefined>)[driver];
    if (listA === undefined || listB === undefined || listA.length !== listB.length) return false;
    return listA.every((value, idx) => value === listB[idx]);
  });
}

function yearOverridesEqual(
  a: CaseAssumptions["yearOverrides"],
  b: CaseAssumptions["yearOverrides"],
): boolean {
  const entriesA = (a === undefined ? [] : Object.entries(a)) as [
    string,
    Readonly<Record<number, number>> | undefined,
  ][];
  const entriesB = (b === undefined ? [] : Object.entries(b)) as [
    string,
    Readonly<Record<number, number>> | undefined,
  ][];
  const definedA = entriesA.filter(([, v]) => v !== undefined && Object.keys(v).length > 0);
  const definedB = entriesB.filter(([, v]) => v !== undefined && Object.keys(v).length > 0);
  if (definedA.length !== definedB.length) return false;
  if (b === undefined) return true;
  return definedA.every(([driver, mapA]) => {
    if (!Object.hasOwn(b, driver)) return false;
    const mapB = (b as Record<string, Readonly<Record<number, number>> | undefined>)[driver];
    return numberRecordsEqual(mapA, mapB);
  });
}

function caseEqual(a: CaseAssumptions, b: CaseAssumptions): boolean {
  return (
    a.cashSweep === b.cashSweep &&
    (a.capexMode ?? "percent") === (b.capexMode ?? "percent") &&
    deltaListsEqual(a.deltas, b.deltas) &&
    numberRecordsEqual(a.allDeltas, b.allDeltas) &&
    yearOverridesEqual(a.yearOverrides, b.yearOverrides)
  );
}

export function snapshotsEqual(a: ModelSnapshot, b: ModelSnapshot): boolean {
  return (
    caseEqual(a.assumptions.base, b.assumptions.base) &&
    caseEqual(a.assumptions.downside, b.assumptions.downside) &&
    numberRecordsEqual(a.manualOverrides, b.manualOverrides)
  );
}

export function createHistoryState(): ModelHistoryState {
  return { past: [], future: [] };
}

export function pushHistory(
  history: ModelHistoryState,
  previous: ModelSnapshot,
  next: ModelSnapshot,
): ModelHistoryState {
  if (snapshotsEqual(previous, next)) return history;
  return {
    past: [...history.past, previous].slice(-MAX_UNDO_DEPTH),
    future: [],
  };
}

export function stepUndo(
  history: ModelHistoryState,
  current: ModelSnapshot,
): { history: ModelHistoryState; snapshot: ModelSnapshot } | null {
  const previous = history.past.at(-1);
  if (previous === undefined) return null;
  return {
    history: {
      past: history.past.slice(0, -1),
      future: [current, ...history.future].slice(0, MAX_UNDO_DEPTH),
    },
    snapshot: previous,
  };
}

export function stepRedo(
  history: ModelHistoryState,
  current: ModelSnapshot,
): { history: ModelHistoryState; snapshot: ModelSnapshot } | null {
  const [next, ...restFuture] = history.future;
  if (next === undefined) return null;
  return {
    history: {
      past: [...history.past, current].slice(-MAX_UNDO_DEPTH),
      future: restFuture,
    },
    snapshot: next,
  };
}

export function normalizeCheckpoints(
  list: readonly ModelCheckpoint[],
): readonly ModelCheckpoint[] | undefined {
  return list.length === 0 ? undefined : list;
}

function cloneCase(side: CaseAssumptions): CaseAssumptions {
  const deltaEntries = Object.entries(side.deltas) as [string, readonly number[] | undefined][];
  const yearEntries = (
    side.yearOverrides === undefined ? [] : Object.entries(side.yearOverrides)
  ) as [string, Readonly<Record<number, number>> | undefined][];
  return {
    ...(side.capexMode === undefined ? {} : { capexMode: side.capexMode }),
    deltas: Object.fromEntries(
      deltaEntries
        .filter((pair): pair is [string, readonly number[]] => pair[1] !== undefined)
        .map(([driver, list]) => [driver, [...list]]),
    ),
    ...(side.allDeltas !== undefined ? { allDeltas: { ...side.allDeltas } } : {}),
    ...(side.yearOverrides !== undefined
      ? {
          yearOverrides: Object.fromEntries(
            yearEntries
              .filter(
                (pair): pair is [string, Readonly<Record<number, number>>] => pair[1] !== undefined,
              )
              .map(([driver, map]) => [driver, { ...map }]),
          ),
        }
      : {}),
    cashSweep: side.cashSweep,
  };
}

function cloneSnapshot(snapshot: ModelSnapshot): ModelSnapshot {
  return {
    assumptions: {
      base: cloneCase(snapshot.assumptions.base),
      downside: cloneCase(snapshot.assumptions.downside),
    },
    manualOverrides: { ...snapshot.manualOverrides },
  };
}

export function addCheckpoint(
  checkpoints: readonly ModelCheckpoint[] | undefined,
  name: string,
  current: ModelSnapshot,
  nowIso?: string,
): readonly ModelCheckpoint[] {
  const existing = checkpoints ?? [];
  const trimmed = name.trim().slice(0, MAX_CHECKPOINT_NAME);
  if (trimmed.length === 0) return existing;
  const cloned = cloneSnapshot(current);
  const entry: ModelCheckpoint = {
    id: nextCheckpointId(),
    name: trimmed,
    at: nowIso ?? new Date().toISOString(),
    assumptions: cloned.assumptions,
    manualOverrides: cloned.manualOverrides,
  };
  return [entry, ...existing].slice(0, MAX_CHECKPOINTS);
}

export function removeCheckpoint(
  checkpoints: readonly ModelCheckpoint[] | undefined,
  id: string,
): readonly ModelCheckpoint[] | undefined {
  if (checkpoints === undefined) return undefined;
  return normalizeCheckpoints(checkpoints.filter((cp) => cp.id !== id));
}

function snapshotOf(analyst: AnalystState): ModelSnapshot {
  return {
    assumptions: analyst.assumptions,
    manualOverrides: analyst.manualOverrides,
  };
}

function withSnapshot(analyst: AnalystState, snapshot: ModelSnapshot): AnalystState {
  return {
    ...analyst,
    assumptions: snapshot.assumptions,
    manualOverrides: snapshot.manualOverrides,
  };
}

function resolveSnapshot(updater: ModelSnapshotUpdater, current: ModelSnapshot): ModelSnapshot {
  return typeof updater === "function" ? updater(current) : updater;
}

function stepHistory(state: ModelWorkbenchState, stepper: typeof stepUndo): ModelWorkbenchState {
  const current = snapshotOf(state.analyst);
  const settled =
    state.dragStart === null ? state.history : pushHistory(state.history, state.dragStart, current);
  const stepped = stepper(settled, current);
  if (stepped === null) {
    return state.dragStart === null ? state : { ...state, history: settled, dragStart: null };
  }
  return {
    analyst: withSnapshot(state.analyst, stepped.snapshot),
    history: stepped.history,
    dragStart: null,
  };
}

export function createWorkbenchState(analyst: AnalystState): ModelWorkbenchState {
  return {
    analyst,
    history: createHistoryState(),
    dragStart: null,
  };
}

export function modelWorkbenchReducer(
  state: ModelWorkbenchState,
  action: ModelWorkbenchAction,
): ModelWorkbenchState {
  switch (action.type) {
    case "commit": {
      const current = snapshotOf(state.analyst);
      const next = resolveSnapshot(action.next, current);
      const base = state.dragStart ?? current;
      if (snapshotsEqual(base, next)) {
        if (state.dragStart === null && snapshotsEqual(current, next)) return state;
        return { ...state, analyst: withSnapshot(state.analyst, next), dragStart: null };
      }
      return {
        analyst: withSnapshot(state.analyst, next),
        history: pushHistory(state.history, base, next),
        dragStart: null,
      };
    }
    case "preview": {
      const current = snapshotOf(state.analyst);
      const next = resolveSnapshot(action.next, current);
      const dragStart = state.dragStart ?? current;
      if (state.dragStart !== null && snapshotsEqual(current, next)) return state;
      return {
        analyst: withSnapshot(state.analyst, next),
        history: state.history,
        dragStart,
      };
    }
    case "commitDrag": {
      if (state.dragStart === null) return state;
      const current = snapshotOf(state.analyst);
      return {
        analyst: state.analyst,
        history: pushHistory(state.history, state.dragStart, current),
        dragStart: null,
      };
    }
    case "undo":
      return stepHistory(state, stepUndo);
    case "redo":
      return stepHistory(state, stepRedo);
    case "saveCheckpoint": {
      const nextList = addCheckpoint(
        state.analyst.checkpoints,
        action.name,
        snapshotOf(state.analyst),
        action.nowIso,
      );
      if (nextList.length === 0 && state.analyst.checkpoints === undefined) return state;
      if (nextList === state.analyst.checkpoints) return state;
      return {
        ...state,
        analyst: { ...state.analyst, checkpoints: nextList },
      };
    }
    case "restoreCheckpoint": {
      const found = state.analyst.checkpoints?.find((cp) => cp.id === action.id);
      if (found === undefined) return state;
      const current = snapshotOf(state.analyst);
      const base = state.dragStart ?? current;
      const target = cloneSnapshot({
        assumptions: found.assumptions,
        manualOverrides: found.manualOverrides,
      });
      if (snapshotsEqual(base, target)) {
        return state.dragStart === null && snapshotsEqual(current, target)
          ? state
          : { ...state, analyst: withSnapshot(state.analyst, target), dragStart: null };
      }
      return {
        analyst: withSnapshot(state.analyst, target),
        history: pushHistory(state.history, base, target),
        dragStart: null,
      };
    }
    case "deleteCheckpoint": {
      const existing = state.analyst.checkpoints;
      if (existing === undefined) return state;
      const nextList = removeCheckpoint(existing, action.id);
      if (nextList !== undefined && nextList.length === existing.length) return state;
      if (nextList === undefined) {
        const rest = Object.fromEntries(
          Object.entries(state.analyst).filter(([key]) => key !== "checkpoints"),
        ) as unknown as AnalystState;
        return { ...state, analyst: rest };
      }
      return {
        ...state,
        analyst: { ...state.analyst, checkpoints: nextList },
      };
    }
    case "patchAnalyst": {
      const next = typeof action.patch === "function" ? action.patch(state.analyst) : action.patch;
      return { ...state, analyst: next };
    }
  }
}
