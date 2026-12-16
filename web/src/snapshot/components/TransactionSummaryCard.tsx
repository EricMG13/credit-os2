// Drawn only when the run carries a transaction; otherwise nothing at all.
import type { Dispatch, SetStateAction } from "react";
import type { AnalystState, SnapshotPayload, ViewMode } from "../types";
import { bindField, EditableText } from "./EditableField";
import { Panel } from "./Panel";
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
      action={
        mode === "edit" ? (
          <TraceButton traceId={transaction.traceId} label="Transaction summary" />
        ) : undefined
      }
    >
      <dl className="grid grid-cols-2 gap-x-6 lg:grid-cols-4">
        {transaction.rows.map((row) => (
          <div key={row.key} className="border-t border-border-hairline py-1">
            <dt className="text-xs text-text-secondary">{row.label}</dt>
            <dd className="text-sm text-text-primary">
              <EditableText
                label={row.label}
                mode={mode}
                {...bindField(inputs, setAnalyst, row.key, row.value)}
              />
            </dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}
