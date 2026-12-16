// The quiet trace control, in the four trace states. The context gives every block, including the
// blocks later slices slot in, the run's trace map and the drawer's opener.
import { createContext, useContext } from "react";
import { AlertCircle, AlertTriangle, FileSearch02, InfoCircle } from "@untitledui/icons";
import type { TraceEntry } from "../types";

export const TraceContext = createContext<{
  traceById: Readonly<Record<string, TraceEntry>>;
  onTrace: (traceId: string) => void;
}>({
  traceById: {},
  onTrace: () => {
    throw new Error("A trace control was drawn outside the Snapshot");
  },
});

export const TRACE_STATES = {
  source: { label: "Source", Icon: FileSearch02, tone: "text-text-secondary" },
  note: { label: "Note", Icon: InfoCircle, tone: "text-trace-note" },
  limitation: { label: "Limitation", Icon: AlertTriangle, tone: "text-trace-limitation" },
  gap: { label: "Gap", Icon: AlertCircle, tone: "text-trace-gap" },
} as const;

export function TraceButton({ traceId, label }: { traceId: string; label: string }) {
  const { traceById, onTrace } = useContext(TraceContext);
  if (traceId === "") return null;
  // A figure with no recorded entry is drawn as a gap, and the drawer says so.
  const state = traceById[traceId]?.state ?? "gap";
  const { Icon, tone } = TRACE_STATES[state];
  return (
    <button
      type="button"
      className={`inline-flex h-8 min-h-8 w-8 min-w-8 shrink-0 items-center justify-center rounded-ds-xs hover:bg-surface-subtle snap-no-print ${tone}`}
      aria-label={`Trace ${label} (${state})`}
      data-trace-state={state}
      onClick={() => {
        onTrace(traceId);
      }}
    >
      <Icon className="h-4 w-4" aria-hidden="true" />
    </button>
  );
}
