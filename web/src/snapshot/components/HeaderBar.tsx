// The sticky institutional header: identity, workbench controls, the four tabs and the trace key.
import { Download01, Printer } from "@untitledui/icons";
import type { SnapshotPayload, ViewMode } from "../types";
import { BUTTON } from "./Panel";
import { SymbolMark } from "./SymbolMark";
import { TRACE_STATES } from "./TraceButton";

export function HeaderBar({
  meta,
  mode,
  onMode,
  onSaveHtml,
  unsaved,
  tabs,
}: {
  meta: SnapshotPayload["meta"];
  mode: ViewMode;
  onMode: (mode: ViewMode) => void;
  onSaveHtml: () => void;
  unsaved: boolean;
  tabs: readonly { id: string; label: string; count: string; active: boolean }[];
}) {
  const details = [
    `As of ${meta.asOf}`,
    meta.pathwayTitle,
    meta.runKind,
    meta.unitLabel,
    meta.generatedNote,
  ].filter(Boolean);
  return (
    <header className="sticky top-0 z-30 border-b border-border-container bg-surface-card px-4 pt-3 print:static">
      <div className="flex flex-wrap items-center gap-3">
        <SymbolMark />
        <div className="border-l border-border-hairline pl-3">
          <h1 className="snap-display-title text-2xl text-text-primary">{meta.issuer}</h1>
          <p className="text-xs text-text-secondary">Credit snapshot</p>
          <p className="text-xs text-text-secondary">{details.join(" · ")}</p>
        </div>
        <div className="ml-auto flex items-center gap-2 snap-no-print">
          <div
            role="group"
            aria-label="View mode"
            className="flex rounded-ds-sm bg-surface-subtle p-0.5"
          >
            {(["edit", "reader"] as const).map((value) => (
              <button
                key={value}
                type="button"
                aria-pressed={mode === value}
                className={`${BUTTON} ${mode === value ? "bg-surface-card text-text-primary" : "text-text-secondary"}`}
                onClick={() => {
                  onMode(value);
                }}
              >
                {value === "edit" ? "Edit" : "Reader"}
              </button>
            ))}
          </div>
          <button
            type="button"
            className={`${BUTTON} border border-border-container text-text-primary hover:bg-surface-subtle`}
            onClick={() => {
              window.print();
            }}
          >
            <Printer className="h-4 w-4" aria-hidden="true" />
            Print
          </button>
          <button
            type="button"
            className={`${BUTTON} bg-action text-text-on-action hover:bg-action-hover`}
            onClick={onSaveHtml}
          >
            <Download01 className="h-4 w-4" aria-hidden="true" />
            Save HTML
            {unsaved && (
              <>
                <span className="h-2 w-2 rounded-full bg-text-on-action" aria-hidden="true" />
                <span className="sr-only">Unsaved</span>
              </>
            )}
          </button>
        </div>
      </div>
      <div className="flex flex-wrap items-end justify-between gap-2 pt-2 snap-no-print">
        <nav aria-label="Report sections" className="flex gap-4">
          {tabs.map((tab) => (
            <a
              key={tab.id}
              href={`#${tab.id}`}
              aria-current={tab.active ? "page" : undefined}
              className={`inline-flex min-h-8 items-center gap-1.5 border-b-2 text-sm font-medium ${tab.active ? "border-action text-action" : "border-transparent text-text-secondary"}`}
            >
              {tab.label}
              <span className="font-mono text-xs">{tab.count}</span>
            </a>
          ))}
        </nav>
        <ul aria-label="Trace key" className="flex gap-3 pb-1">
          {Object.values(TRACE_STATES).map(({ label, Icon, tone }) => (
            <li key={label} className="flex items-center gap-1 text-xs text-text-secondary">
              <Icon className={`h-4 w-4 ${tone}`} aria-hidden="true" />
              {label}
            </li>
          ))}
        </ul>
      </div>
    </header>
  );
}
