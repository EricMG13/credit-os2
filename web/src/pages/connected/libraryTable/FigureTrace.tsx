import type { ReactElement } from "react";
import type { CatalogueRun } from "../publishedReport";
import { useFigureTrace } from "../libraryRows/figureTrace";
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
}: {
  catalogue: CatalogueRun;
  load: LoadSnapshot;
  metricKey: string;
  name: string;
  issuer: string;
}): ReactElement {
  const { button, notes } = useFigureTrace(catalogue, load);
  return (
    <span className="relative -my-1 flex">
      {button(metricKey, name, issuer)}
      <span className="absolute top-full right-0 z-10 w-72 rounded-ds-sm bg-surface-card shadow-lg empty:hidden">
        {notes}
      </span>
    </span>
  );
}
