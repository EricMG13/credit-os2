import { useState } from "react";
import { TraceButton } from "@/pages/library/parts/TraceControl";
import { TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import { traceState, type SourcedTrace } from "@/pages/library/parts/TraceParts";

/** The one trace button of a figure card: its sources open in the kit's drawer (S6-Q21, H2). */
export function FigureSources({ trace }: { trace: SourcedTrace }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <TraceButton
        label={trace.heading}
        status={traceState(trace)}
        open={() => {
          setOpen(true);
        }}
      />
      {open && (
        <TraceDrawer
          trace={trace}
          isOpen
          onClose={() => {
            setOpen(false);
          }}
        />
      )}
    </>
  );
}
