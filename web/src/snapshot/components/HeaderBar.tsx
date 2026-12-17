// The sticky institutional header: identity, workbench controls, the four tabs and the trace key.
import { useEffect, useState } from "react";
import { Download01, Printer } from "@untitledui/icons";
import type { SnapshotPayload, ViewMode } from "../types";
import { BUTTON, FOCUS_RING } from "./Panel";
import { SymbolMark } from "./SymbolMark";
import { TRACE_STATES } from "./TraceButton";

const HEADER_STICKY = "sticky top-0 z-30 border-b border-border-container bg-surface-card";
const EDGE_BTN = "border border-border-container text-text-primary hover:bg-surface-subtle";
const ERR_BTN = "snap-no-print border border-error-edge bg-error-fill text-error-text";
const TAB_BASE = "inline-flex min-h-8 items-center gap-1.5 border-b-2 text-sm font-medium";
const MODE_ON = "bg-surface-card text-text-primary";
const TAB_ON = "border-action text-action";

export function HeaderBar({
  meta,
  mode,
  onMode,
  onPrint,
  onSaveHtml,
  unsaved,
  textEditCount = 0,
  onResetTextEdits,
  tabs,
}: {
  meta: SnapshotPayload["meta"];
  mode: ViewMode;
  onMode: (mode: ViewMode) => void;
  onPrint?: () => void;
  onSaveHtml: () => void;
  unsaved: boolean;
  textEditCount?: number;
  onResetTextEdits?: () => void;
  tabs: readonly { id: string; label: string; count: string; active: boolean }[];
}) {
  const [armedReset, setArmedReset] = useState(false);
  const canReset = mode === "edit" && textEditCount > 0 && onResetTextEdits !== undefined;
  if (armedReset && !canReset) setArmedReset(false);
  useEffect(() => {
    if (!armedReset) return;
    const timer = window.setTimeout(() => {
      setArmedReset(false);
    }, 3000);
    return () => {
      window.clearTimeout(timer);
    };
  }, [armedReset]);

  const arm = (next: boolean) => () => {
    setArmedReset(next);
  };
  const runReset = () => {
    setArmedReset(false);
    onResetTextEdits?.();
  };
  const details = [
    `As of ${meta.asOf}`,
    meta.pathwayTitle,
    meta.runKind,
    meta.unitLabel,
    meta.generatedNote,
  ].filter(Boolean);
  return (
    <header className={`${HEADER_STICKY} px-4 pt-3 print:static`}>
      <div className="flex flex-wrap items-center gap-3">
        <SymbolMark />
        <div className="border-l border-border-hairline pl-3">
          <h1 className="snap-display-title text-2xl text-text-primary">{meta.issuer}</h1>
          <p className="text-xs text-text-secondary">Credit snapshot</p>
          <p className="text-xs text-text-secondary">{details.join(" · ")}</p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2 snap-no-print">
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
                className={`${BUTTON} ${mode === value ? MODE_ON : "text-text-secondary"}`}
                onClick={() => {
                  onMode(value);
                }}
              >
                {value === "edit" ? "Edit" : "Reader"}
              </button>
            ))}
          </div>
          {canReset && (
            <button
              type="button"
              className={`${BUTTON} ${armedReset ? ERR_BTN : `snap-no-print ${EDGE_BTN}`}`}
              onBlur={armedReset ? arm(false) : undefined}
              onClick={armedReset ? runReset : arm(true)}
            >
              {armedReset ? "Confirm reset?" : `Reset text edits (${String(textEditCount)})`}
            </button>
          )}
          <button
            type="button"
            className={`${BUTTON} ${EDGE_BTN}`}
            onClick={() => {
              if (onPrint !== undefined) onPrint();
              else window.print();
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
              className={
                `${TAB_BASE} ${FOCUS_RING} ` +
                (tab.active ? TAB_ON : "border-transparent text-text-secondary")
              }
            >
              {tab.label}
              <span className="font-mono text-xs">{tab.count}</span>
            </a>
          ))}
        </nav>
        {mode === "edit" && (
          <ul aria-label="Trace key" className="flex gap-3 pb-1">
            {Object.values(TRACE_STATES).map(({ label, Icon, tone }) => (
              <li key={label} className="flex items-center gap-1 text-xs text-text-secondary">
                <Icon className={`h-4 w-4 ${tone}`} aria-hidden="true" />
                {label}
              </li>
            ))}
          </ul>
        )}
      </div>
    </header>
  );
}
