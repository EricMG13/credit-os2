import { createContext, useMemo, useState } from "react";
import type { Trace } from "../slice";

/** What a run page's trace controls need from the frame they sit in: the run's traces and the drawer. */
type RunContextValue = {
  traces: Readonly<Record<string, Trace>>;
  open: (key: string, openerId?: string) => void;
};

export const RunContext = createContext<RunContextValue | null>(null);

/** Undefined outside the findings drawer host, null when that host is closed. */
export const FindingsTraceOpener = createContext<string | null | undefined>(undefined);

/** Keep drawer selection independent of the resolver consumed by the report's trace controls. */
export function useFindingsTrace(traces: RunContextValue["traces"]) {
  const [selection, setSelection] = useState<{ key: string; openerId?: string } | null>(null);
  const run = useMemo(
    () => ({
      traces,
      open: (key: string, openerId?: string) => {
        setSelection({ key, openerId });
      },
    }),
    [traces],
  );
  const trace = selection && traces[selection.key];
  return {
    run,
    trace,
    openerId: trace ? (selection.openerId ?? null) : null,
    close: () => {
      setSelection(null);
    },
  };
}
