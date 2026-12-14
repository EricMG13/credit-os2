import { useMemo } from "react";
import { LibraryMetricTile } from "@/pages/library/parts/MetricTile";
import {
  FindingsTraceOpener,
  RunContext,
  useFindingsTrace,
} from "@/pages/library/parts/RunContext";
import { TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import type { Metric, Trace } from "@/pages/library/slice";
import { traceForLine } from "../ReportContent";
import { evidenceHref, type OutputEntry, type Snapshot } from "../publishedReport";

export function MetricGrid({
  records,
  entry,
  entryIndex,
  snapshot,
  folder,
}: {
  records: { metric: Metric; line?: number; trace?: Trace }[];
  entry?: OutputEntry;
  entryIndex: number;
  snapshot: Snapshot;
  folder: string;
}) {
  const { traces, metrics } = useMemo(() => {
    const traces: Record<string, Trace> = {};
    const metrics = records.map(({ metric, line, trace: recordedTrace }) => {
      if (!entry) return metric;
      const trace =
        recordedTrace ??
        (line === undefined ? undefined : traceForLine(snapshot, entry, entryIndex, line));
      if (!trace) return metric;
      const key = trace.evidenceItem;
      traces[key] = trace;
      return { ...metric, trace: key };
    });
    return { traces, metrics };
  }, [records, entry, snapshot, entryIndex]);
  const { run, trace: active, openerId, close } = useFindingsTrace(traces);
  if (!metrics.length) return null;
  return (
    <RunContext.Provider value={run}>
      <FindingsTraceOpener.Provider value={openerId}>
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-[repeat(auto-fit,minmax(12rem,1fr))]">
          {metrics.map((metric) => (
            <LibraryMetricTile key={metric.label} metric={metric} traceItem />
          ))}
        </ul>
      </FindingsTraceOpener.Provider>
      <TraceDrawer
        trace={active ?? null}
        evidenceHref={active ? evidenceHref(folder, active.evidenceItem) : undefined}
        isOpen={Boolean(active)}
        onClose={close}
      />
    </RunContext.Provider>
  );
}
