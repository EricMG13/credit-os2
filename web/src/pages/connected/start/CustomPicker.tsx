import { useId, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { moduleName } from "../api";
import {
  OFFERED,
  PRESETS,
  complete,
  PHASES,
  phaseAddedAfter,
  phaseScopeNote,
  togglePhase,
} from "./customSelection";
import type { IntakeView } from "./intake";

const NAME = "custom";
const CHECK = "flex items-center gap-2 text-small font-medium text-text-primary";

/** "A, B and C": module names run together as a sentence. */
function nameSentence(names: readonly string[]) {
  const last = names.at(-1) ?? "";
  return names.length < 2 ? last : `${names.slice(0, -1).join(", ")} and ${last}`;
}

/** Whether two module arrays carry the same ids, regardless of order. */
function sameModules(a: readonly string[], b: readonly string[]): boolean {
  if (a.length !== b.length) return false;
  const left = [...a].sort();
  const right = [...b].sort();
  return left.every((id, at) => id === right[at]);
}

/**
 * The modules of a custom selection: every module the analyst may choose, by reader name, with what
 * it answers and what it needs first. The rules add what a chosen module needs, say why, and hold
 * the two every run opens with. Three presets set the choice.
 *
 * `view.chooseModules` must update `view.modules` with the emitted ids (order may be normalized):
 * external replacements to a different module set clear `phaseAdded`, while an ignored call or an
 * external reset to the identical module set cannot be distinguished without a reset revision.
 */
export function CustomPicker({ view }: { view: Pick<IntakeView, "modules" | "chooseModules"> }) {
  const prefix = useId();
  const done = complete(view.modules);
  // Parents only a phase tick put in the list: they return to "Added" when its last phase is cleared.
  const [phaseAdded, setPhaseAdded] = useState<ReadonlySet<string>>(new Set());
  const [prevModules, setPrevModules] = useState(view.modules);
  const [lastEmitted, setLastEmitted] = useState<readonly string[]>(view.modules);
  if (view.modules !== prevModules) {
    setPrevModules(view.modules);
    if (!sameModules(view.modules, lastEmitted)) {
      setLastEmitted(view.modules);
      if (phaseAdded.size > 0) setPhaseAdded(new Set());
    }
  }
  const emit = (modules: string[], nextPhaseAdded: ReadonlySet<string>) => {
    setPhaseAdded(nextPhaseAdded);
    setLastEmitted(modules);
    view.chooseModules(modules);
  };
  const choosePreset = (modules: string[]) => {
    emit(modules, new Set());
  };
  return (
    <fieldset className="grid min-w-0 gap-3 lg:col-span-2">
      <legend className="mb-2 text-small font-medium text-text-primary">
        Modules for this run
      </legend>
      <div role="group" aria-label="Start from" className="flex flex-wrap items-center gap-2">
        <span className="text-small text-text-secondary">Start from</span>
        {PRESETS.map((preset) => (
          <Button
            key={preset.id}
            color="secondary"
            size="sm"
            onPress={() => {
              choosePreset([...preset.modules]);
            }}
          >
            {preset.name}
          </Button>
        ))}
      </div>
      <ul className="grid items-start gap-2 lg:grid-cols-2">
        {OFFERED.map((module, at) => {
          const reason = done.reasons[module.id];
          const chosen = done.modules.includes(module.id);
          const phases = PHASES[module.id] ?? [];
          const hasSelectedPhase = phases.some(({ id }) => view.modules.includes(id));
          const scopeNote = phaseScopeNote(module.id, hasSelectedPhase);
          const ids = ["answers", "needs", "reason"].map(
            (part) => `${prefix}-${String(at)}-${part}`,
          );
          const needs = module.required.map((id) => moduleName(id, NAME));
          return (
            <li
              key={module.id}
              className="grid gap-1 rounded-ds-md border border-border-hairline px-3 py-2"
            >
              <div className="flex flex-wrap items-baseline justify-between gap-x-4">
                <label className={CHECK}>
                  <input
                    type="checkbox"
                    checked={chosen}
                    aria-describedby={ids.slice(0, reason === undefined ? 2 : 3).join(" ")}
                    disabled={reason !== undefined}
                    onChange={(event) => {
                      const phaseIds = phases.map(({ id }) => id);
                      const next = view.modules.filter(
                        (id) => id !== module.id && !phaseIds.includes(id),
                      );
                      if (event.target.checked) next.push(module.id);
                      let nextPhaseAdded = phaseAdded;
                      if (phaseAdded.has(module.id)) {
                        const trimmed = new Set(phaseAdded);
                        trimmed.delete(module.id);
                        nextPhaseAdded = trimmed;
                      }
                      emit(next, nextPhaseAdded);
                    }}
                  />
                  {moduleName(module.id, NAME)}
                </label>
              </div>
              <p id={ids[0]} className="text-small text-text-secondary">
                {module.answers}
              </p>
              <p id={ids[1]} className="text-caption text-text-tertiary">
                {needs.length ? `Needs first: ${nameSentence(needs)}` : "Needs nothing first"}
                {module.modulesPageOnly && " · No report section of its own"}
              </p>
              {reason !== undefined && (
                <p id={ids[2]} className="text-caption text-text-secondary">
                  {`${(["CP-0", "CP-1"] as const).some((id) => id === module.id) ? "Always in" : "Added"}: ${reason}`}
                </p>
              )}
              {chosen && phases.length > 0 && (
                <fieldset className="ml-6 grid gap-2 border-l-2 border-action pl-3">
                  <legend className="text-caption font-medium text-text-primary">
                    Scope inside this module
                  </legend>
                  {phases.map((phase, phaseAt) => (
                    <label key={phase.id} className={CHECK}>
                      <input
                        type="checkbox"
                        checked={view.modules.includes(phase.id)}
                        aria-label={phase.name}
                        aria-describedby={`${prefix}-${String(at)}-phase-${String(phaseAt)}`}
                        onChange={() => {
                          const next = togglePhase(view.modules, module.id, phase.id, phaseAdded);
                          emit(next, phaseAddedAfter(view.modules, next, module.id, phaseAdded));
                        }}
                      />
                      {phase.name}
                    </label>
                  ))}
                  <ul className="grid gap-2">
                    {phases.map((phase, phaseAt) => (
                      <li
                        key={phase.id}
                        className="grid gap-0.5 border-l border-border-hairline pl-3 text-caption text-text-secondary"
                      >
                        <span>{phase.answers}</span>
                        <span>Needs first: {phase.upstream}</span>
                        {phase.related && <span>{phase.related}</span>}
                        <span
                          id={`${prefix}-${String(at)}-phase-${String(phaseAt)}`}
                          className="sr-only"
                        >
                          {phase.answers} Needs first: {phase.upstream}. {scopeNote}{" "}
                          {phase.related ?? ""}
                        </span>
                      </li>
                    ))}
                  </ul>
                  <p className="text-caption text-text-secondary">{scopeNote}</p>
                  <p className="text-caption text-text-tertiary">
                    This runs the whole module. Selecting a phase does not add a model call.
                  </p>
                </fieldset>
              )}
            </li>
          );
        })}
      </ul>
    </fieldset>
  );
}
