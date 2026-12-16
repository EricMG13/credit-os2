// Quiet low-chrome editable controls for the Credit Snapshot, adapted to DESIGN.md tokens.
import { RefreshCcw01 } from "@untitledui/icons";
import type { ResolvedField } from "../engines/editableFields";
import type { ViewMode } from "../types";
import { FOCUS_RING } from "./Panel";

const QUIET_SURFACE =
  "min-h-8 rounded-ds-sm bg-transparent px-2 py-1 text-sm text-text-primary " +
  "transition-colors duration-150 motion-reduce:transition-none " +
  "hover:bg-surface-subtle focus:border-border-control focus:bg-surface-card";

export const QUIET_SELECT_CLASS =
  "w-full border border-border-hairline " + `${QUIET_SURFACE} ${FOCUS_RING}`;

const RESET_BTN =
  "inline-flex h-8 min-h-8 w-8 min-w-8 shrink-0 items-center justify-center rounded-ds-xs " +
  `text-text-secondary hover:bg-surface-subtle hover:text-text-primary snap-no-print ${FOCUS_RING}`;

function restingBorder(field: ResolvedField): string {
  if (field.overridden) return "border border-warning-edge bg-transparent";
  if (field.value === "") return "border border-border-hairline bg-transparent";
  return "border border-transparent bg-transparent";
}

interface EditableTextProps {
  label: string;
  field: ResolvedField;
  mode: ViewMode;
  onChange: (next: string) => void;
  onReset: () => void;
  inputClassName?: string;
  displayClassName?: string;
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
    const blank = field.effective === null || field.effective.trim() === "";
    return (
      <span className={displayClassName === "" ? undefined : displayClassName}>
        {blank ? "–" : field.effective}
      </span>
    );
  }
  return (
    <span className="inline-flex w-full items-center gap-1">
      <input
        type="text"
        aria-label={label}
        value={field.value}
        onChange={(event) => {
          onChange(event.currentTarget.value);
        }}
        className={`${QUIET_SURFACE} ${restingBorder(field)} ${FOCUS_RING} ${inputClassName}`}
      />
      {field.overridden && (
        <button
          type="button"
          aria-label={`Reset ${label} to run value`}
          title="Reset to run value"
          onClick={onReset}
          className={RESET_BTN}
        >
          <RefreshCcw01 className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      )}
    </span>
  );
}
