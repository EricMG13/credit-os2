// Quiet low-chrome editable controls for the Credit Snapshot, adapted to DESIGN.md tokens.
import { useLayoutEffect, useRef, type Dispatch, type SetStateAction } from "react";
import { RefreshCcw01 } from "@untitledui/icons";
import {
  resetFieldOverride,
  resolveField,
  setFieldOverride,
  type ResolvedField,
} from "../engines/editableFields";
import type { AnalystState, ViewMode } from "../types";
import { FOCUS_RING, orDash, QUIET_SURFACE } from "./Panel";

const BASE = `min-h-8 px-2 py-1 ${QUIET_SURFACE}`;

const RESET_BTN =
  "inline-flex h-8 min-h-8 w-8 min-w-8 shrink-0 items-center justify-center rounded-ds-xs " +
  `text-text-secondary hover:bg-surface-subtle hover:text-text-primary snap-no-print ${FOCUS_RING}`;

function restingBorder(field: ResolvedField): string {
  if (field.overridden) return "border border-warning-edge bg-transparent";
  if (field.value === "") return "border border-border-hairline bg-transparent";
  return "border border-transparent bg-transparent";
}

const resetBtn = (label: string, onReset: () => void) => (
  <button
    type="button"
    aria-label={`Reset ${label} to run value`}
    title="Reset to run value"
    onClick={onReset}
    className={RESET_BTN}
  >
    <RefreshCcw01 className="h-3.5 w-3.5" aria-hidden="true" />
  </button>
);

interface EditableTextProps {
  label: string;
  field: ResolvedField;
  mode: ViewMode;
  onChange: (next: string) => void;
  onReset: () => void;
  inputClassName?: string;
  displayClassName?: string;
}

export function bindField(
  inputs: Readonly<Record<string, string>>,
  setAnalyst: Dispatch<SetStateAction<AnalystState>> | undefined,
  key: string,
  baseline: string | null,
): Pick<EditableTextProps, "field" | "onChange" | "onReset"> {
  return {
    field: resolveField(inputs, key, baseline),
    onChange: (next) => {
      setAnalyst?.((s) => ({ ...s, inputs: setFieldOverride(s.inputs, key, next, baseline) }));
    },
    onReset: () => {
      setAnalyst?.((s) => ({ ...s, inputs: resetFieldOverride(s.inputs, key) }));
    },
  };
}

export function EditableText({
  label,
  field,
  mode,
  onChange,
  onReset,
  inputClassName = "w-full",
  displayClassName = "",
}: EditableTextProps) {
  if (mode === "reader") {
    return (
      <span className={displayClassName === "" ? undefined : displayClassName}>
        {orDash(field.effective)}
      </span>
    );
  }
  return (
    <span className="inline-flex w-full min-w-0 items-center gap-1">
      <input
        type="text"
        aria-label={label}
        value={field.value}
        onChange={(event) => {
          onChange(event.currentTarget.value);
        }}
        className={`${BASE} ${restingBorder(field)} ${inputClassName}`}
      />
      {field.overridden && resetBtn(label, onReset)}
    </span>
  );
}

export function EditableMultiline({
  label,
  field,
  mode,
  onChange,
  onReset,
  rows = 2,
  displayClassName = "text-sm text-text-primary",
}: Omit<EditableTextProps, "inputClassName"> & { rows?: number }) {
  const ref = useRef<HTMLTextAreaElement | null>(null);
  const singleRow = rows === 1;
  useLayoutEffect(() => {
    const el = ref.current;
    if (mode !== "edit" || el === null) return;
    // Size compact fields during layout, including when a narrower column wraps the name.
    if (singleRow && getComputedStyle(el).getPropertyValue("field-sizing") === "content") return;
    // A narrower column wraps more lines, so the height is read again whenever the box resizes.
    const syncHeight = () => {
      if (el.scrollHeight <= 0) return;
      el.style.height = "auto";
      const border = el.offsetHeight - el.clientHeight;
      el.style.height = `${String(el.scrollHeight + border)}px`;
    };
    syncHeight();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(syncHeight);
    ro.observe(el);
    return () => {
      ro.disconnect();
    };
  }, [field.value, mode, singleRow]);
  if (mode === "reader") {
    return <p className={`whitespace-pre-wrap ${displayClassName}`}>{orDash(field.effective)}</p>;
  }
  return (
    <div className="flex w-full min-w-0 items-start gap-1">
      <textarea
        ref={ref}
        aria-label={label}
        rows={rows}
        value={field.value}
        onChange={(event) => {
          onChange(event.currentTarget.value);
        }}
        className={`${BASE} ${restingBorder(field)} w-full resize-none overflow-hidden${singleRow ? " [field-sizing:content]" : ""}`}
      />
      {field.overridden && resetBtn(label, onReset)}
    </div>
  );
}
