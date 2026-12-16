// The 17 rubric factors as one heat strip. A cell is its own trace control.
import { useContext, useState } from "react";
import { resolveField, rubricBasisKey } from "../engines/editableFields";
import type { SnapshotPayload, ViewMode } from "../types";
import { FOCUS_RING, orDash, Panel } from "./Panel";
import { TraceContext } from "./TraceButton";

// Levels 1 to 5, in order.
const TONES = [
  "bg-pastel-green-fill text-pastel-green-ink",
  "bg-pastel-blue-fill text-pastel-blue-ink",
  "bg-pastel-grey-fill text-pastel-grey-ink",
  "bg-pastel-amber-fill text-pastel-amber-ink",
  "bg-pastel-red-fill text-pastel-red-ink",
] as const;

const TILE =
  "flex min-h-8 flex-col items-center justify-center rounded-ds-xs px-1 py-1 text-center";
const PRESS = "aria-pressed:outline-2 aria-pressed:outline-focus aria-pressed:outline-solid";

export function RiskRubricStrip({
  factors,
  mode = "edit",
  inputs = {},
}: {
  factors: SnapshotPayload["scorecard"]["factors"];
  mode?: ViewMode;
  inputs?: Readonly<Record<string, string>>;
}) {
  const { onTrace } = useContext(TraceContext);
  const [selected, setSelected] = useState<string | null>(null);
  const chosen = factors.find((item) => item.factor === selected);
  const basis =
    chosen === undefined
      ? null
      : resolveField(inputs, rubricBasisKey(chosen.factor), chosen.basis).effective;
  return (
    <Panel title="Risk rubric">
      <div
        className={
          "grid grid-cols-6 gap-1 min-[640px]:grid-cols-9 " +
          "min-[1400px]:grid-cols-[repeat(17,minmax(0,1fr))]"
        }
      >
        {factors.map((item) => {
          const tone = TONES[(item.level ?? 0) - 1] ?? "bg-surface-subtle text-text-secondary";
          const label =
            `${item.factor}: ` +
            (item.level === null ? "not scored" : `level ${String(item.level)}`);
          const hidden = mode === "reader" ? true : undefined;
          const inner = (
            <>
              <span aria-hidden={hidden} className="text-center text-xs leading-tight">
                {item.shortLabel}
              </span>
              <span aria-hidden={hidden} className="text-sm font-semibold">
                {item.level ?? "–"}
              </span>
            </>
          );
          return mode === "reader" ? (
            <div key={item.factor} className={`${TILE} ${tone}`}>
              <span className="sr-only">{label}</span>
              {inner}
            </div>
          ) : (
            <button
              key={item.factor}
              type="button"
              aria-label={label}
              aria-pressed={item.factor === selected}
              className={`${TILE} ${PRESS} ${FOCUS_RING} ${tone}`}
              onClick={() => {
                setSelected(item.factor);
                onTrace(item.traceId);
              }}
            >
              {inner}
            </button>
          );
        })}
      </div>
      {mode === "edit" && chosen !== undefined && (
        <p className="pt-2 text-sm text-text-primary">
          <span className="font-medium">{chosen.factor}.</span> {orDash(basis)}
        </p>
      )}
    </Panel>
  );
}
