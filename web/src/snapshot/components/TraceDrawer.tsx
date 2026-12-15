// The right-hand drawer: one trace entry, exactly as the run recorded it.
import { useEffect, useRef, type ReactNode } from "react";
import { ArrowRight, XClose } from "@untitledui/icons";
import type { TraceEntry } from "../types";
import { BUTTON, orDash } from "./Panel";

function Field({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="border-t border-border-hairline py-2">
      <dt className="text-xs text-text-secondary">{term}</dt>
      <dd className="whitespace-pre-wrap break-words text-sm text-text-primary">{children}</dd>
    </div>
  );
}

function EntryBody({ entry }: { entry: TraceEntry }) {
  return (
    <dl>
      <Field term="Module">{orDash(entry.moduleName)}</Field>
      <Field term="Kind">{entry.kind}</Field>
      <Field term="Section">{orDash(entry.section)}</Field>
      <Field term="Line">{entry.line ?? "–"}</Field>
      <Field term="Written">{orDash(entry.written)}</Field>
      <Field term="Basis">{orDash(entry.basis)}</Field>
      {entry.operands.length > 0 && (
        <Field term="Computed from">
          {entry.operands.map((operand) => (
            <span key={operand.label} className="flex justify-between gap-4">
              <span>{operand.label}</span>
              <span className="font-mono">{orDash(operand.value)}</span>
            </span>
          ))}
        </Field>
      )}
      {entry.d666Figures.length > 0 && (
        <Field term="Conflicting figures">
          {entry.d666Figures.map((figure, index) => (
            <span key={index} className="block">
              {figure}
            </span>
          ))}
        </Field>
      )}
      {entry.reason !== null && <Field term="Reason">{entry.reason}</Field>}
    </dl>
  );
}

export function TraceDrawer({
  entry,
  onClose,
  onViewSources,
}: {
  entry: TraceEntry | undefined;
  onClose: () => void;
  onViewSources: () => void;
}) {
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const opener = document.activeElement;
    close.current?.focus();
    return () => {
      if (opener instanceof HTMLElement) opener.focus();
    };
  }, []);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
    };
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-20 flex justify-end print:hidden">
      <button
        type="button"
        tabIndex={-1}
        aria-label="Dismiss trace"
        className="absolute inset-0 bg-surface-inverse/20"
        onClick={onClose}
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Trace"
        className="relative h-full w-[420px] max-w-[92vw] overflow-y-auto border-l border-border-container bg-surface-card p-4"
      >
        <div className="flex items-center justify-between pb-2">
          <h2 className="text-sm font-semibold text-text-primary">Trace</h2>
          <button
            ref={close}
            type="button"
            className={`${BUTTON} text-text-secondary hover:bg-surface-subtle`}
            onClick={onClose}
          >
            <XClose className="h-4 w-4" aria-hidden="true" />
            Close
          </button>
        </div>
        {entry === undefined ? (
          <p className="text-sm text-text-secondary">No trace is recorded for this figure.</p>
        ) : (
          <EntryBody entry={entry} />
        )}
        <button
          type="button"
          className={`${BUTTON} mt-3 text-action hover:bg-action-subtle`}
          onClick={onViewSources}
        >
          View in Sources
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
