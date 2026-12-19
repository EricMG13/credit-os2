/**
 * A custom selection's rules as the Start run page applies them: which modules the rules add and
 * why, and each module's reader-facing scope phases. It is a copy of
 * `deploy_workflow.owners.cpos_custom` and the registry, held to them by
 * `tests/test_custom_selection_web.py` (the data) and by `customSelection.test.ts` (the
 * launcher's own completion cases).
 */
import { moduleName } from "../api";
import data from "./customSelection.data.json";

/** The pathway id of a custom selection. */
export const CUSTOM = "custom";

/** The reasoning efforts offered for a custom GPT run. */
export const CUSTOM_EFFORTS = ["fast", "balanced", "high"] as const;

type Row = (typeof data.modules)[number];
export type OfferedModule = {
  id: string;
  required: readonly string[];
  /** The first sentence of the module's purpose, verbatim. */
  answers: string;
  /** The module owns no report block of a custom run: it has no report section of its own (it can still lead the run). */
  modulesPageOnly: boolean;
};

const TABLE = new Map<string, Row>(data.modules.map((row) => [row.id, row]));

/** The offered modules, in the registry's order (the planner's tie-break). */
export const OFFERED: readonly OfferedModule[] = data.modules
  .filter((row) => row.offered)
  .map((row) => ({
    id: row.id,
    required: row.required,
    answers: row.answers,
    modulesPageOnly: row.modules_page_only,
  }));
const OFFERED_IDS: ReadonlySet<string> = new Set(OFFERED.map(({ id }) => id));

/** Reader facing phases inside a selected module. A module stays whole until one phase is ticked. */
export const PHASES: Readonly<
  Record<
    string,
    readonly {
      id: string;
      name: string;
      answers: string;
      upstream: string;
      related?: string;
    }[]
  >
> = {
  "CP-1A": [
    {
      id: "CP-2C",
      name: "Sponsor and governance",
      answers: "Assesses sponsor control, incentives and governance.",
      upstream: "Business and transaction facts",
    },
  ],
  "CP-1D": [
    {
      id: "CP-1E",
      name: "Adjusted debt",
      answers: "Identifies debt-like obligations and restates leverage for them.",
      upstream: "The debt facility register and issuer disclosures",
    },
  ],
  "CP-2A": [
    {
      id: "CP-2B",
      name: "Event and catalyst risk",
      answers: "Assesses event and catalyst-driven downside risk.",
      upstream: "The downside case and event timeline",
    },
  ],
  "CP-2E": [
    {
      id: "CP-2F",
      name: "Environmental, social and governance risks",
      answers: "Assesses material environmental, social and governance risks.",
      upstream: "The issuer's business and risk context",
    },
  ],
  "CP-3": [
    {
      id: "CP-3A",
      name: "Instrument priority and recovery",
      answers: "Compares instrument priority and recovery.",
      upstream: "The capital structure and recovery analysis",
    },
    {
      id: "CP-3B",
      name: "Portfolio fit",
      answers: "Assesses how instruments fit the selected portfolio.",
      upstream: "Instrument priority and recovery, the credit view and portfolio holdings",
      related: "Instrument priority and recovery also runs because portfolio fit depends on it.",
    },
  ],
  "CP-4": [
    {
      id: "CP-4A",
      name: "Covenant capacity",
      answers: "Measures covenant headroom and capacity.",
      upstream: "Governing documents, financial data and basket usage",
    },
    {
      id: "CP-4B",
      name: "Structural priority",
      answers: "Maps guarantees, collateral and structural priority.",
      upstream: "The legal entity and debt structure",
    },
    {
      id: "CP-4D",
      name: "Intercreditor control",
      answers: "Assesses enforcement control, standstill and voting.",
      upstream: "The structural priority map",
      related: "Structural priority also runs because intercreditor control depends on it.",
    },
  ],
  "CP-5": [
    {
      id: "CP-5A",
      name: "Cross-module audit",
      answers: "Audits evidence and internal consistency across the selected work.",
      upstream: "The selected modules' completed findings",
    },
  ],
  "CP-6": [
    {
      id: "CP-6A",
      name: "Portfolio posture",
      answers: "Forms the committee's portfolio posture and sizing constraints.",
      upstream: "The portfolio holdings and credit view",
    },
  ],
};

export function phaseScopeNote(parent: string, hasSelectedPhase: boolean) {
  if (!hasSelectedPhase) return "Whole module runs.";
  const phases = PHASES[parent] ?? [];
  return phases.length > 1
    ? "Core analysis and selected phases run. Other phases run when a selected phase or module needs them."
    : "Core analysis and this phase run, with its registers.";
}

/**
 * Toggle a phase while keeping its parent in the submitted selection. A parent that only the
 * phase tick put in the list (`phaseAdded`, see `phaseAddedAfter`) leaves it again with the last
 * phase, so it returns to being added by the rules; a parent the analyst chose stays.
 */
export function togglePhase(
  chosen: readonly string[],
  parent: string,
  phase: string,
  phaseAdded: ReadonlySet<string> = new Set(),
) {
  const parentPhases = PHASES[parent]?.map(({ id }) => id) ?? [];
  const next = chosen.filter((id) => !parentPhases.includes(id));
  const parentSelected = chosen.includes(parent);
  const phases = chosen.filter((id) => parentPhases.includes(id));
  const selected = phases.includes(phase)
    ? phases.filter((id) => id !== phase)
    : [...phases, phase];
  if (selected.length === 0)
    return phaseAdded.has(parent) ? next.filter((id) => id !== parent) : next;
  if (!parentSelected) next.push(parent);
  return [...next, ...parentPhases.filter((id) => selected.includes(id))];
}

/** The parents only a phase tick put in the list, after `togglePhase` took `before` to `after`. */
export function phaseAddedAfter(
  before: readonly string[],
  after: readonly string[],
  parent: string,
  phaseAdded: ReadonlySet<string>,
) {
  const result = new Set(phaseAdded);
  if (!after.includes(parent)) result.delete(parent);
  else if (!before.includes(parent)) result.add(parent);
  return result;
}

export const PRESETS: readonly { id: string; name: string; modules: readonly string[] }[] =
  data.presets;

export type Completion = {
  /** The chosen modules and those the rules add, in planned order; never CP-8 or the forecast. */
  modules: readonly string[];
  /** Why each module the rules added is in the run; a chosen module has none. */
  reasons: Readonly<Record<string, string>>;
  modulesPageOnly: ReadonlySet<string>;
};

/**
 * Each planned module's producers within the plan: its required ones, its optional ones that are
 * planned, and the fan-in of the evidence check (every module but itself and the decision) and of
 * the comparison with the earlier run (every other module).
 */
function dependencies(planned: ReadonlySet<string>) {
  const result = new Map<string, Set<string>>();
  for (const id of planned) {
    const row = TABLE.get(id);
    const needs = new Set(row?.required ?? []);
    for (const optional of row?.optional ?? []) if (planned.has(optional)) needs.add(optional);
    if (id === "CP-5")
      for (const other of planned) if (!data.not_cp5_fan_in.includes(other)) needs.add(other);
    if (id === "CP-8")
      for (const other of planned) if (!data.not_cp8_fan_in.includes(other)) needs.add(other);
    result.set(id, needs);
  }
  return result;
}

/** The planner's order: waves of modules whose producers are done, each wave in registry order. */
function planned(selected: ReadonlySet<string>) {
  const remaining = dependencies(selected);
  const ordered: string[] = [];
  while (remaining.size) {
    const ready = data.modules
      .map(({ id }) => id)
      .filter((id) => remaining.has(id) && remaining.get(id)?.size === 0);
    if (!ready.length) throw new Error("The selected modules depend on each other.");
    for (const id of ready) {
      ordered.push(id);
      remaining.delete(id);
      for (const needs of remaining.values()) needs.delete(id);
    }
  }
  return ordered;
}

function names(ids: readonly string[]) {
  const named = ids.map((id) => moduleName(id, "custom"));
  const last = named.at(-1) ?? "";
  return named.length === 1 ? last : `${named.slice(0, -1).join(", ")} and ${last}`;
}

/**
 * The chosen modules completed by the registry's rules, as `cpos_custom.complete`: CP-0 and CP-1
 * are always in, any other module only as a required producer of a module in the run. An entry that
 * is not offered (the forecast, CP-8, an unknown name) is left out: the page never offers one.
 */
export function complete(chosen: readonly string[]): Completion {
  const picked = [...new Set(chosen.filter((id) => OFFERED_IDS.has(id)))];
  const closure = new Set<string>([...data.always, ...picked]);
  for (const id of closure) for (const needed of TABLE.get(id)?.required ?? []) closure.add(needed);
  const modules = planned(closure);
  const reasons: Record<string, string> = {};
  for (const id of modules) {
    if (picked.includes(id)) continue;
    reasons[id] = data.always.includes(id)
      ? data.reasons.source
      : `Needed by ${names(modules.filter((other) => TABLE.get(other)?.required.includes(id)))}.`;
  }
  return {
    modules,
    reasons,
    modulesPageOnly: new Set(modules.filter((id) => TABLE.get(id)?.modules_page_only)),
  };
}
