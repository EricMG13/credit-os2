// The analyst's own thesis beside the run's catalysts and monitoring triggers, never paired.
import type { Dispatch, SetStateAction } from "react";
import { catalystEventKey, catalystTriggerKey } from "../engines/editableFields";
import type { AnalystState, SnapshotPayload, ViewMode } from "../types";
import { bindField, EditableText } from "./EditableField";
import { FOCUS_RING, Panel } from "./Panel";
import { TraceButton } from "./TraceButton";

const THESIS_BOX =
  "w-full rounded-ds-sm border border-border-hairline bg-transparent p-2 text-sm " +
  "text-text-primary transition-colors duration-150 motion-reduce:transition-none " +
  `hover:bg-surface-subtle focus:border-border-control focus:bg-surface-card ${FOCUS_RING}`;

export function ThesisCatalysts({
  catalysts,
  mode,
  thesis,
  inputs = {},
  setAnalyst,
}: {
  catalysts: SnapshotPayload["narrative"]["catalysts"];
  mode: ViewMode;
  thesis: string;
  inputs?: Readonly<Record<string, string>>;
  setAnalyst: Dispatch<SetStateAction<AnalystState>>;
}) {
  const showThesis = mode === "edit" || thesis.trim() !== "";
  const edit = mode === "edit";
  const box = (key: string, label: string, val: string | null, cls: string) => (
    <EditableText
      label={label}
      mode={mode}
      displayClassName={cls}
      {...bindField(inputs, setAnalyst, key, val)}
    />
  );
  const rows = [
    ...catalysts.events.map((e, i) => ({
      id: `e-${String(i)}`,
      lead: box(
        catalystEventKey(i, "date"),
        `Event ${String(i + 1)} date`,
        e.date,
        "font-mono text-xs text-text-secondary",
      ),
      title: box(
        catalystEventKey(i, "event"),
        `Event ${String(i + 1)}`,
        e.event,
        "block text-sm text-text-primary",
      ),
      detail: box(
        catalystEventKey(i, "relevance"),
        `Event ${String(i + 1)} relevance`,
        e.relevance,
        "block text-xs text-text-secondary",
      ),
      traceLabel: e.event,
      traceId: e.traceId,
    })),
    ...catalysts.triggers.map((t, i) => ({
      id: `t-${String(i)}`,
      lead: (
        <span className={`block font-mono text-xs text-text-secondary ${edit ? "py-1.5" : ""}`}>
          Trigger
        </span>
      ),
      title: box(
        catalystTriggerKey(i, "trigger"),
        `Trigger ${String(i + 1)}`,
        t.trigger,
        "block text-sm text-text-primary",
      ),
      detail: box(
        catalystTriggerKey(i, "signal"),
        `Trigger ${String(i + 1)} signal`,
        t.signal,
        "block text-xs text-text-secondary",
      ),
      traceLabel: t.trigger,
      traceId: t.traceId,
    })),
  ];
  return (
    <div className="grid gap-4 lg:grid-cols-12">
      {showThesis && (
        <div className="lg:col-span-7">
          <Panel title="Investment thesis">
            {edit ? (
              <textarea
                aria-label="Investment thesis"
                rows={8}
                className={THESIS_BOX}
                value={thesis}
                onChange={(e) => {
                  const { value } = e.target;
                  setAnalyst((s) => ({ ...s, thesis: value }));
                }}
              />
            ) : (
              <p className="whitespace-pre-wrap text-sm text-text-primary">{thesis}</p>
            )}
          </Panel>
        </div>
      )}
      <div className={showThesis ? "lg:col-span-5" : "lg:col-span-12"}>
        <Panel title="Catalysts and monitoring triggers">
          {rows.length === 0 ? (
            <p className="text-sm text-text-secondary">None recorded.</p>
          ) : (
            <ul>
              {rows.map((r) => (
                <li
                  key={r.id}
                  className="flex items-start gap-3 border-t border-border-hairline py-2"
                >
                  <div className={edit ? "w-28 shrink-0" : "w-20 shrink-0"}>{r.lead}</div>
                  <div className={`min-w-0 flex-1 ${edit ? "space-y-1" : ""}`}>
                    {r.title}
                    {r.detail}
                  </div>
                  {edit && <TraceButton traceId={r.traceId} label={r.traceLabel} />}
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}
