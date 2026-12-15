// What the issuer does and where its revenue comes from (one period).
import { useState } from "react";
import { Pie, PieChart, ResponsiveContainer } from "recharts";
import type { SnapshotPayload } from "../types";
import { BUTTON, orDash, Panel } from "./Panel";
import { parseNum } from "./ChartPrimitives";
import { TraceButton } from "./TraceButton";

const LONG = 240;

export function BusinessMixCard({ narrative }: { narrative: SnapshotPayload["narrative"] }) {
  const [more, setMore] = useState(false);
  const [view, setView] = useState<"segment" | "geo">("segment");
  const text = narrative.businessDescription.value ?? "";
  const numeric = (list: typeof narrative.segmentMix) =>
    list.flatMap((s) => {
      const value = parseNum(s.value);
      return value === null || value <= 0 ? [] : [{ ...s, num: value }];
    });
  const sets = { segment: numeric(narrative.segmentMix), geo: numeric(narrative.geoMix) };
  const both = sets.segment.length > 0 && sets.geo.length > 0;
  const slices = sets[sets.segment.length === 0 ? "geo" : both ? view : "segment"];
  return (
    <Panel
      title="Business and revenue mix"
      action={
        <TraceButton traceId={narrative.businessDescription.traceId} label="Business description" />
      }
    >
      <p className={`text-sm text-text-primary ${more ? "" : "line-clamp-3"}`}>{orDash(text)}</p>
      {text.length > LONG && (
        <button
          type="button"
          className={`${BUTTON} text-action`}
          onClick={() => {
            setMore(!more);
          }}
        >
          {more ? "Less" : "More"}
        </button>
      )}
      {slices.length > 0 && (
        <div className="mt-2 grid grid-cols-[136px_1fr] items-center gap-3 border-t border-border-hairline pt-2">
          <div className="h-[136px]">
            <ResponsiveContainer width="100%" height="100%" minWidth={136} minHeight={136}>
              <PieChart>
                <Pie
                  data={slices.map((s, i) => ({
                    ...s,
                    fill: `var(--color-category-${String((i % 8) + 1)})`,
                  }))}
                  dataKey="num"
                  nameKey="label"
                  innerRadius={44}
                  outerRadius={68}
                  isAnimationActive={false}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div>
            {both && (
              <div role="group" aria-label="Mix by" className="mb-1 inline-flex">
                {(["segment", "geo"] as const).map((v) => (
                  <button
                    key={v}
                    type="button"
                    aria-pressed={view === v}
                    className={`${BUTTON} border border-border-control ${view === v ? "bg-surface-selected text-action" : "text-text-secondary"}`}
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
                        style={{ background: `var(--color-category-${String((i % 8) + 1)})` }}
                      />
                      {s.label}
                    </td>
                    <td className="py-0.5 text-right tabular-nums">{s.value}</td>
                    <td className="w-8">
                      <TraceButton traceId={s.traceId} label={s.label} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </Panel>
  );
}
