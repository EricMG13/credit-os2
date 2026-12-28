// Strengths beside weaknesses, then recent performance, editable in Edit mode.
import type { Dispatch, SetStateAction } from "react";
import { MinusCircle, PlusCircle } from "@untitledui/icons";
import { narrativeItemKey, narrativeKey } from "../engines/editableFields";
import type { AnalystState, SnapshotPayload, ViewMode } from "../types";
import { bindField, EditableMultiline } from "./EditableField";
import { Panel } from "./Panel";
import { TraceButton } from "./TraceButton";

const SIDES = [
  { key: "strengths", title: "Strengths", Icon: PlusCircle, tone: "text-action" },
  { key: "weaknesses", title: "Weaknesses", Icon: MinusCircle, tone: "text-pastel-red-ink" },
] as const;

export function CreditSummaryCard({
  narrative,
  mode = "edit",
  inputs = {},
  setAnalyst,
}: {
  narrative: SnapshotPayload["narrative"];
  mode?: ViewMode;
  inputs?: Readonly<Record<string, string>>;
  setAnalyst?: Dispatch<SetStateAction<AnalystState>>;
}) {
  const passage = (
    item: { value: string | null; traceId: string },
    label: string,
    inputKey: string,
  ) => (
    <div
      key={inputKey}
      className="flex items-start justify-between gap-2 border-t border-border-hairline py-2"
    >
      <div className="min-w-0 flex-1">
        <EditableMultiline
          label={label}
          mode={mode}
          {...bindField(inputs, setAnalyst, inputKey, item.value)}
        />
      </div>
      <TraceButton traceId={item.traceId} label={label} />
    </div>
  );
  return (
    <Panel title="Credit summary">
      <div className="grid gap-x-6 md:grid-cols-2">
        {SIDES.map(({ key, title, Icon, tone }) => (
          <div key={key}>
            <h3 className={`flex items-center gap-1.5 pb-1 text-sm font-medium ${tone}`}>
              <Icon className="h-4 w-4" aria-hidden="true" />
              {title}
            </h3>
            {mode === "reader" && narrative.creditSummary[key].length === 0 && (
              <p className="border-t border-border-hairline py-2 text-sm text-text-secondary">–</p>
            )}
            {narrative.creditSummary[key].map((item, i) =>
              passage(
                item,
                `${title} ${String(i + 1)}`,
                narrativeItemKey(key === "strengths" ? "strength" : "weakness", i),
              ),
            )}
          </div>
        ))}
      </div>
      <h3 className="pt-3 pb-1 text-sm font-medium text-text-primary">Recent performance</h3>
      {passage(
        narrative.recentPerformance,
        "Recent performance",
        narrativeKey("recentPerformance"),
      )}
    </Panel>
  );
}
