import type { Metric } from "../slice";
import { YearChange } from "../../connected/report/YearChange";
import { CellValue } from "./CellValue";
import { TraceControl } from "./TraceControl";
import { useContext } from "react";
import { MissingMark } from "@/components/gap/MissingValue";
import { MetricCard, METRIC_FIGURE } from "@/components/metric/MetricCard";
import { RunContext } from "./RunContext";
import { LocalTrace } from "./TraceDrawer";
import { localTrace } from "./TraceParts";
import { TraceMetadata, useSourcedTrace } from "./TraceCitations";

function metricEvidence(item: string, location: Location) {
  const report = /^\/report\/[^/]+\/?$/.exec(location.pathname);
  if (report) return `${report[0]}#evidence/${item}`;
  const library = /^#\/library\/[^/]+\/[^/]+(?=\/)/.exec(location.hash);
  return library ? `${library[0]}/evidence/trace/${encodeURIComponent(item)}` : undefined;
}

/**
 * A working tile keeps the written figure and its trace together. Evidence tiles retain their
 * original in-place detail without another trace control.
 */
export function LibraryMetricTile({
  metric,
  traced = true,
  traceItem,
}: {
  metric: Metric;
  traced?: boolean;
  traceItem?: boolean;
}) {
  const run = useContext(RunContext);
  const withPane = Boolean(useContext(TraceMetadata)) && traced;
  const held = useSourcedTrace(metric.trace == null ? undefined : run?.traces[metric.trace]);
  const value = metric.value;
  const gap = value?.kind === "value" ? null : value?.reason || "No value was recorded.";
  const hasNotes = Boolean(metric.note.trim()) || gap !== null;
  const recorded =
    value?.kind === "value"
      ? [
          { label: "Value", value: value.text },
          ...(metric.yearChange?.unit ? [{ label: "Unit", value: metric.yearChange.unit }] : []),
        ]
      : [];
  const subject = localTrace(metric.label, {
    basis: metric.note ? [metric.note] : [],
    gaps: gap ? [gap] : [],
    recorded,
  });
  const pane = held
    ? {
        ...held,
        notes: {
          ...held.notes,
          basis: [...(held.notes?.basis ?? []), ...(subject.notes?.basis ?? [])],
          gaps: [...(held.notes?.gaps ?? []), ...(subject.notes?.gaps ?? [])],
          recorded: held.notes?.recorded?.length ? held.notes.recorded : recorded,
        },
      }
    : subject;
  return (
    <MetricCard
      as="li"
      traceItem={traceItem && traced && Boolean(metric.trace)}
      label={metric.label}
      value={null}
      alignInGrid
      figure={
        withPane && gap !== null ? (
          <span className={`${METRIC_FIGURE} text-text-tertiary`}>
            <MissingMark />
          </span>
        ) : (
          <CellValue cell={metric.value} figureClass={METRIC_FIGURE} />
        )
      }
      actions={
        !traced ? undefined : withPane && hasNotes && (held || metric.trace === null) ? (
          <LocalTrace
            trace={pane}
            evidenceHref={held ? metricEvidence(held.evidenceItem, window.location) : undefined}
          />
        ) : (
          <TraceControl trace={metric.trace} label="Show sources for this figure" />
        )
      }
    >
      {(metric.yearChange || (!withPane && metric.note)) && (
        <>
          {metric.yearChange && (
            <YearChange
              metricKey={metric.yearChange.key}
              change={metric.yearChange.change}
              unit={metric.yearChange.unit}
              prior={metric.yearChange.prior}
              current={metric.yearChange.current}
              priorValue={metric.yearChange.priorValue}
            />
          )}
          {!withPane && metric.note && (
            <span className="text-sm text-text-tertiary">{metric.note}</span>
          )}
        </>
      )}
    </MetricCard>
  );
}
