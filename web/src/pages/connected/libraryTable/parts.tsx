import { useId } from "react";
import type { ReactElement } from "react";

type GroupHeaderProps = {
  l1: string;
  count: number;
  collapsed: boolean;
  onToggle: () => void;
};

/** The full-row header of one sector group: a disclosure button reading "<l1> (<count>)". */
export function GroupHeader({ l1, count, collapsed, onToggle }: GroupHeaderProps): ReactElement {
  return (
    <button
      type="button"
      aria-expanded={!collapsed}
      onClick={onToggle}
      className="inline-flex items-center gap-2 font-medium"
    >
      <svg
        aria-hidden="true"
        viewBox="0 0 16 16"
        width="12"
        height="12"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
      >
        <path d={collapsed ? "M6 3l5 5-5 5" : "M3 6l5 5 5-5"} />
      </svg>
      {`${l1} (${String(count)})`}
    </button>
  );
}

type RunsPartProps = {
  runs: readonly { id: string; label: string; changesHref: string; deliverablesHref: string }[];
};

/** The full-row list of an expanded issuer's runs, each with its Changes and Deliverables links. */
export function RunsPart({ runs }: RunsPartProps): ReactElement {
  const base = useId();
  return (
    <ul className="flex flex-col gap-1">
      {runs.map((run, index) => {
        const labelId = `${base}-${String(index)}`;
        return (
          <li key={run.id} className="flex items-center gap-4">
            <span id={labelId}>{run.label}</span>
            <a href={run.changesHref} aria-describedby={labelId}>
              Changes
            </a>
            <a href={run.deliverablesHref} aria-describedby={labelId}>
              Deliverables
            </a>
          </li>
        );
      })}
    </ul>
  );
}
