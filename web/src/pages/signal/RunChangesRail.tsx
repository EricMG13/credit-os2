import type { Ref } from "react";
import type { CovenantQuickFilter, CovenantQuickFilterId, RunChangeItem } from "./companions";
import { FIGURE, LINK } from "./parts/classes";
import { toggleClass } from "./SignalReadingPane";

function RunChangeCard({ item }: { item: RunChangeItem }) {
  return (
    <li className="py-3">
      <a href={item.reportHref} className={`${LINK} min-w-8 text-small hover:underline`}>
        {item.issuerName}
      </a>
      <p className="text-caption text-text-tertiary">
        <span className={FIGURE}>{item.runAsOf ?? "–"}</span> {item.pathwayLabel}
      </p>
      {item.bottomLine && <p className="mt-2 text-small">{item.bottomLine}</p>}
      {item.qualifiers.length > 0 && (
        <ul
          aria-label="Comparison qualifiers"
          className="mt-2 space-y-1 rounded-ds-xs bg-warning-fill p-2 text-caption text-text-secondary"
        >
          {item.qualifiers.map((qualifier) => (
            <li key={qualifier}>{qualifier}</li>
          ))}
        </ul>
      )}
    </li>
  );
}

export function RunChangesRail({
  items,
  filters,
  selected,
  onSelect,
  status,
  allRef,
}: {
  items: RunChangeItem[];
  filters: CovenantQuickFilter[];
  selected: CovenantQuickFilterId | null;
  onSelect: (id: CovenantQuickFilterId | null) => void;
  status?: string;
  /** The "All issuers" button, where focus returns when the page clears the selected filter. */
  allRef?: Ref<HTMLButtonElement>;
}) {
  return (
    <aside
      aria-label="Recent run changes"
      className="rounded-ds-lg border border-border-subtle bg-surface-card p-4"
    >
      <h3 className="text-h4 font-medium">Recent run changes</h3>
      {filters.length > 0 && (
        <div role="group" aria-label="Covenant quick filters" className="mt-3 flex flex-wrap gap-2">
          {[{ id: null, label: "All issuers" }, ...filters].map(({ id, label }) => (
            <button
              key={id ?? "all"}
              ref={id === null ? allRef : undefined}
              type="button"
              className={toggleClass(id === selected)}
              aria-pressed={id === selected}
              onClick={() => {
                onSelect(id === selected ? null : id);
              }}
            >
              {label}
            </button>
          ))}
        </div>
      )}
      {status || items.length === 0 ? (
        <p role="status" className="mt-3 text-small text-text-secondary">
          {status ?? "No published run changes in this scope."}
        </p>
      ) : (
        <ul className="mt-2 divide-y divide-border-hairline">
          {items.map((item) => (
            <RunChangeCard key={item.runFolder} item={item} />
          ))}
        </ul>
      )}
    </aside>
  );
}
