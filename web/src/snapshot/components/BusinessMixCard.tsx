// What the issuer does and where its revenue comes from (one period).
import { useState, type Dispatch, type SetStateAction } from "react";
import { Pie, PieChart } from "recharts";
import { narrativeKey } from "../engines/editableFields";
import type { AnalystState, SnapshotPayload, ViewMode } from "../types";
import { categoryColor, parseNum } from "./ChartPrimitives";
import { bindField, EditableMultiline } from "./EditableField";
import { BUTTON, Panel } from "./Panel";
import { TraceButton } from "./TraceButton";

const MIX_ROW =
  "mt-2 grid grid-cols-[136px_1fr] items-center gap-3 border-t border-border-hairline pt-2";
const SEG_ON = "rounded-ds-xs border border-border-hairline bg-surface-card text-text-primary";
const SEG_OFF = "border border-transparent text-text-secondary hover:text-text-primary";

export function BusinessMixCard({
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
  const [view, setView] = useState<"segment" | "geo">("segment");
  const numeric = (list: typeof narrative.segmentMix) =>
    list.flatMap((s) => {
      const value = parseNum(s.value);
      return value === null || value <= 0 ? [] : [{ ...s, num: value }];
    });
  const sets = { segment: numeric(narrative.segmentMix), geo: numeric(narrative.geoMix) };
  const both = sets.segment.length > 0 && sets.geo.length > 0;
  const active = sets[sets.segment.length === 0 ? "geo" : both ? view : "segment"];
  const edit = mode === "edit";
  const desc = narrative.businessDescription;
  const blocks: readonly { key: string; title?: string; slices: typeof active }[] =
    !edit && both
      ? [
          { key: "s", title: "By segment", slices: sets.segment },
          { key: "g", title: "By geography", slices: sets.geo },
        ]
      : active.length > 0
        ? [{ key: "a", slices: active }]
        : [];
  return (
    <Panel
      title="Business and revenue mix"
      action={<TraceButton traceId={desc.traceId} label="Business description" />}
    >
      <EditableMultiline
        label="Business description"
        mode={mode}
        rows={3}
        {...bindField(inputs, setAnalyst, narrativeKey("businessDescription"), desc.value)}
      />
      {blocks.map(({ key, title, slices }) => (
        <div key={key} className={MIX_ROW}>
          <div className="h-[136px] w-[136px]">
            <PieChart width={136} height={136}>
              <Pie
                data={slices.map((s, i) => ({
                  ...s,
                  fill: categoryColor(i),
                }))}
                dataKey="num"
                nameKey="label"
                innerRadius={44}
                outerRadius={68}
                isAnimationActive={false}
              />
            </PieChart>
          </div>
          <div>
            {title !== undefined && (
              <p className="mb-1 text-xs font-medium text-text-secondary">{title}</p>
            )}
            {edit && both && (
              <div
                role="group"
                aria-label="Mix by"
                className="mb-1 inline-flex rounded-ds-sm bg-surface-subtle p-0.5"
              >
                {(["segment", "geo"] as const).map((v) => (
                  <button
                    key={v}
                    type="button"
                    aria-pressed={view === v}
                    className={`${BUTTON} ${view === v ? SEG_ON : SEG_OFF}`}
                    onClick={() => {
                      setView(v);
                    }}
                  >
                    {v === "segment" ? "Segment" : "Geography"}
                  </button>
                ))}
              </div>
            )}
            <table className="w-full text-sm">
              <tbody>
                {slices.map((s, i) => (
                  <tr key={`${String(i)}:${s.label}`} className="border-t border-border-hairline">
                    <td className="py-0.5">
                      <span
                        className="mr-2 inline-block h-2 w-2"
                        style={{ background: categoryColor(i) }}
                      />
                      {s.label}
                    </td>
                    <td className="py-0.5 text-right tabular-nums">{s.value}</td>
                    {edit && (
                      <td className="w-8">
                        <TraceButton traceId={s.traceId} label={s.label} />
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </Panel>
  );
}
