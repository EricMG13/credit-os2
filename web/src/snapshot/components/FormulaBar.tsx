// The formula bar over the Model grid: the selected cell's coordinate, how its figure is worked,
// and a value box to override it.
import { useEffect, useRef } from "react";
import { getCellFormula, type EvaluatedModel } from "../engines/modelEngine";
import type { SnapshotPayload } from "../types";
import { BUTTON } from "./Panel";
import { TraceButton } from "./TraceButton";

export interface CellRef {
  rowId: string;
  periodId: string;
}

// A text box that commits on Enter or blur and cancels on Escape. Committing the text it was given
// is a cancel, so opening a cell and leaving it never stamps an override.
export function CommitInput({
  initial,
  label,
  className,
  focus = false,
  onCommit,
  onCancel,
}: {
  initial: string;
  label: string;
  className: string;
  focus?: boolean;
  onCommit: (text: string) => void;
  onCancel: () => void;
}) {
  const box = useRef<HTMLInputElement>(null);
  const settled = useRef(false);
  useEffect(() => {
    if (focus) {
      box.current?.focus();
      box.current?.select();
    }
  }, [focus]);
  const finish = (text: string) => {
    if (settled.current) return;
    settled.current = true;
    if (text.trim() === initial.trim()) onCancel();
    else onCommit(text);
  };
  return (
    <input
      ref={box}
      type="text"
      inputMode="decimal"
      aria-label={label}
      defaultValue={initial}
      className={className}
      onFocus={() => {
        settled.current = false;
      }}
      onBlur={(event) => {
        finish(event.currentTarget.value);
      }}
      onKeyDown={(event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          finish(event.currentTarget.value);
        } else if (event.key === "Escape") {
          event.preventDefault();
          event.currentTarget.value = initial;
          finish(initial);
        }
      }}
    />
  );
}

export function FormulaBar({
  model,
  evaluated,
  selected,
  canEdit,
  resetNonce = 0,
  onCommit,
  onReset,
}: {
  model: SnapshotPayload["model"];
  evaluated: EvaluatedModel;
  selected: CellRef | null;
  canEdit: boolean;
  resetNonce?: number;
  onCommit: (text: string) => void;
  onReset: () => void;
}) {
  const frame =
    "flex min-h-10 flex-wrap items-center gap-3 rounded-ds-sm border border-border-container bg-surface-card px-3 py-2";
  if (selected === null) {
    return (
      <div className={frame}>
        <span className="text-sm text-text-secondary">Select a cell to see how it is worked.</span>
      </div>
    );
  }
  const { rowId, periodId } = selected;
  const formula = getCellFormula(model, evaluated, rowId, periodId);
  const display = evaluated.cells[`${rowId}:${periodId}`]?.display ?? "";
  const label = model.sections.flatMap((s) => s.rows).find((row) => row.id === rowId)?.label ?? "";
  return (
    <div className={frame}>
      <span className="rounded-ds-xs bg-surface-selected px-2 py-0.5 font-mono text-xs text-action">
        {formula.ref}
      </span>
      <span className="font-mono text-xs text-text-secondary">fx</span>
      {formula.isManualOverride ? (
        <span className="rounded-ds-xs border border-warning-edge bg-pastel-amber-fill px-2 py-0.5 text-xs font-medium text-pastel-amber-ink">
          Manual override
        </span>
      ) : (
        <span
          title={formula.expression}
          className="min-w-0 flex-1 truncate font-mono text-sm text-text-primary"
        >
          {formula.expression}
        </span>
      )}
      <span className="ml-auto flex flex-wrap items-center gap-2">
        {canEdit && (
          <CommitInput
            key={`${rowId}:${periodId}:${display}:${String(resetNonce)}`}
            initial={display === "–" ? "" : display}
            label="Cell value"
            className="min-h-8 w-32 rounded-ds-xs border border-border-control bg-surface-card px-2 text-right font-mono text-sm tabular-nums text-text-primary"
            onCommit={onCommit}
            onCancel={() => undefined}
          />
        )}
        {canEdit && formula.isManualOverride && (
          <button
            type="button"
            className={`${BUTTON} border border-border-container text-text-primary hover:bg-surface-subtle`}
            onClick={onReset}
          >
            Reset cell
          </button>
        )}
        {formula.traceId !== null && <TraceButton traceId={formula.traceId} label={label} />}
      </span>
    </div>
  );
}
