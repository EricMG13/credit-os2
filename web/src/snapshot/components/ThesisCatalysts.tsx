// The analyst's own thesis beside the run's catalysts and monitoring triggers, never paired.
import type { Dispatch, SetStateAction } from "react";
import type { AnalystState, SnapshotPayload, ViewMode } from "../types";
import { orDash, Panel } from "./Panel";
import { TraceButton } from "./TraceButton";

export function ThesisCatalysts({
  catalysts,
  mode,
  thesis,
  setAnalyst,
}: {
  catalysts: SnapshotPayload["narrative"]["catalysts"];
  mode: ViewMode;
  thesis: string;
  setAnalyst: Dispatch<SetStateAction<AnalystState>>;
}) {
  const rows = [
    ...catalysts.events.map((item) => ({
      lead: orDash(item.date),
      title: item.event,
      detail: orDash(item.relevance),
      traceId: item.traceId,
    })),
    ...catalysts.triggers.map((item) => ({
      lead: "Trigger",
      title: item.trigger,
      detail: orDash(item.signal),
      traceId: item.traceId,
    })),
  ];
  return (
    <div className="grid gap-4 lg:grid-cols-12">
      <div className="lg:col-span-7">
        <Panel title="Investment thesis">
          {mode === "edit" ? (
            <textarea
              aria-label="Investment thesis"
              rows={8}
              className="w-full rounded-ds-xs border border-border-control p-2 text-sm text-text-primary"
              value={thesis}
              onChange={(event) => {
                const { value } = event.target;
                setAnalyst((state) => ({ ...state, thesis: value }));
              }}
            />
          ) : (
            <p className="whitespace-pre-wrap text-sm text-text-primary">
              {thesis === "" ? "No investment thesis recorded." : thesis}
            </p>
          )}
        </Panel>
      </div>
      <div className="lg:col-span-5">
        <Panel title="Catalysts and monitoring triggers">
          {rows.length === 0 ? (
            <p className="text-sm text-text-secondary">None recorded.</p>
          ) : (
            <ul>
              {rows.map((row, index) => (
                <li key={index} className="flex gap-3 border-t border-border-hairline py-2">
                  <span className="w-20 shrink-0 font-mono text-xs text-text-secondary">
                    {row.lead}
                  </span>
                  <span className="flex-1">
                    <span className="block text-sm text-text-primary">{row.title}</span>
                    <span className="block text-xs text-text-secondary">{row.detail}</span>
                  </span>
                  <TraceButton traceId={row.traceId} label={row.title} />
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}
