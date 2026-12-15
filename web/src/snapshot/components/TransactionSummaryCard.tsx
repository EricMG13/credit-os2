// Drawn only when the run carries a transaction; otherwise nothing at all.
import type { Dispatch, SetStateAction } from "react";
import type { AnalystState, SnapshotPayload, ViewMode } from "../types";
import { FIELD, orDash, Panel } from "./Panel";
import { TraceButton } from "./TraceButton";

export function TransactionSummaryCard({
  transaction,
  mode,
  inputs,
  setAnalyst,
}: {
  transaction: SnapshotPayload["transaction"];
  mode: ViewMode;
  inputs: AnalystState["inputs"];
  setAnalyst: Dispatch<SetStateAction<AnalystState>>;
}) {
  if (transaction === null || transaction.rows.length === 0) return null;
  return (
    <Panel
      title="Transaction summary"
      action={<TraceButton traceId={transaction.traceId} label="Transaction summary" />}
    >
      <dl className="grid grid-cols-2 gap-x-6 lg:grid-cols-4">
        {transaction.rows.map((row) => {
          const entered = row.analystSlot ? (inputs[row.key] ?? "") : "";
          return (
            <div key={row.key} className="border-t border-border-hairline py-1">
              <dt className="text-xs text-text-secondary">{row.label}</dt>
              <dd className="text-sm text-text-primary">
                {row.analystSlot && mode === "edit" ? (
                  <input
                    aria-label={row.label}
                    className={FIELD}
                    value={inputs[row.key] ?? row.value ?? ""}
                    onChange={(event) => {
                      const { value } = event.target;
                      setAnalyst((state) => ({
                        ...state,
                        inputs: { ...state.inputs, [row.key]: value },
                      }));
                    }}
                  />
                ) : entered === "" ? (
                  orDash(row.value)
                ) : (
                  `${entered} · analyst entry`
                )}
              </dd>
            </div>
          );
        })}
      </dl>
    </Panel>
  );
}
