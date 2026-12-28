import { useRef, type ReactElement } from "react";
import { TraceButton } from "@/pages/library/parts/TraceControl";
import type { CatalogueRun } from "../publishedReport";
import { useFigureTrace, type DirectSource } from "../libraryRows/figureTrace";
import type { LoadSnapshot } from "../libraryRows/rowSnapshot";

/**
 * One figure cell's single source control. The loading or failure sentence and the drawer the
 * lookup raises sit in a popover under the control, so the 36 px row keeps its height.
 */
export function FigureTrace({
  catalogue,
  load,
  metricKey,
  name,
  issuer,
  direct,
  label,
}: {
  catalogue: CatalogueRun;
  load: LoadSnapshot;
  metricKey: string;
  name: string;
  issuer: string;
  /** The row the reply names as the figure's source, when the catalogue cannot find it (Secured lev). */
  direct?: DirectSource;
  /** The control's accessible name; default "Show sources for <name>, <issuer>". */
  label?: string;
}): ReactElement {
  const { request, triggerRef, notes } = useFigureTrace(catalogue, load);
  const host = useRef<HTMLSpanElement>(null);
  return (
    <span ref={host} className="relative flex">
      <TraceButton
        label={label ?? `Show sources for ${name}, ${issuer}`}
        labelWithState={false}
        open={() => {
          triggerRef.current = host.current?.querySelector("button") ?? null;
          void request(metricKey, name, direct);
        }}
      />
      <span className="absolute top-full right-0 z-10 w-72 rounded-ds-sm bg-surface-card shadow-lg empty:hidden">
        {notes}
      </span>
    </span>
  );
}
