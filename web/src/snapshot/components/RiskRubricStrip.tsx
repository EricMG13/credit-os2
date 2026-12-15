// The 17 rubric factors as one heat strip. A cell is its own trace control.
import { useContext, useState } from "react";
import type { SnapshotPayload } from "../types";
import { orDash, Panel } from "./Panel";
import { TraceContext } from "./TraceButton";

// Levels 1 to 5, in order.
const TONES = [
  "bg-pastel-green-fill text-pastel-green-ink",
  "bg-pastel-blue-fill text-pastel-blue-ink",
  "bg-pastel-grey-fill text-pastel-grey-ink",
  "bg-pastel-amber-fill text-pastel-amber-ink",
  "bg-pastel-red-fill text-pastel-red-ink",
] as const;

export function RiskRubricStrip({ factors }: { factors: SnapshotPayload["scorecard"]["factors"] }) {
  const { onTrace } = useContext(TraceContext);
  const [selected, setSelected] = useState<string | null>(null);
  const chosen = factors.find((item) => item.factor === selected);
  return (
    <Panel title="Risk rubric">
      <div className="grid grid-cols-6 gap-1 min-[640px]:grid-cols-9 min-[1400px]:grid-cols-[repeat(17,minmax(0,1fr))]">
        {factors.map((item) => (
          <button
            key={item.factor}
            type="button"
            aria-label={`${item.factor}: ${item.level === null ? "not scored" : `level ${String(item.level)}`}`}
            aria-pressed={item.factor === selected}
            className={`flex min-h-8 flex-col items-center justify-center rounded-ds-xs px-1 py-1 text-center aria-pressed:outline-2 aria-pressed:outline-focus aria-pressed:outline-solid ${TONES[(item.level ?? 0) - 1] ?? "bg-surface-subtle text-text-secondary"}`}
            onClick={() => {
              setSelected(item.factor);
              onTrace(item.traceId);
            }}
          >
            <span className="text-center text-xs leading-tight">{item.shortLabel}</span>
            <span className="text-sm font-semibold">{item.level ?? "–"}</span>
          </button>
        ))}
      </div>
      {chosen !== undefined && (
        <p className="pt-2 text-sm text-text-primary">
          <span className="font-medium">{chosen.factor}.</span> {orDash(chosen.basis)}
        </p>
      )}
    </Panel>
  );
}
