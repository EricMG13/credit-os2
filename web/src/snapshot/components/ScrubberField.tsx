// A number you can drag: a horizontal pointer-drag changes the value (Shift is coarse, Alt is
// fine), a plain click focuses the box to type. Adapted from the owner's Credit-Operating-System
// assumptions panel.
import { useRef, useState, type PointerEvent } from "react";
import { XClose } from "@untitledui/icons";

const DRAG_THRESHOLD_PX = 3;
const PX_PER_STEP = 4;

interface ScrubberFieldProps {
  label: string;
  value: number;
  unit: string;
  step: number;
  min: number;
  max: number;
  disabled?: boolean;
  // Overrides the "moved off zero" test, e.g. when one of several years is non-zero.
  changed?: boolean;
  readOnly?: boolean;
  onChange: (value: number) => void;
  // True while the pointer is over the field or dragging it, so the grid can light the cells it moves.
  onActive: (active: boolean) => void;
}

const clamp = (value: number, min: number, max: number): number =>
  Math.min(max, Math.max(min, value));

function speed(event: { shiftKey: boolean; altKey: boolean }): number {
  if (event.shiftKey) return 5;
  return event.altKey ? 0.2 : 1;
}

function formatDelta(value: number, unit: string): string {
  if (value === 0) return "0";
  const places = decimalPlaces(value);
  return `${value > 0 ? "+" : ""}${value.toFixed(places)}${unit === "" ? "" : ` ${unit}`}`;
}

// One decimal for a whole or half figure, more only where the figure itself needs it.
function decimalPlaces(value: number): number {
  const text = String(value).split(".")[1] ?? "";
  return Math.max(1, text.length);
}

export function ScrubberField({
  label,
  value,
  unit,
  step,
  min,
  max,
  disabled = false,
  changed,
  readOnly = false,
  onChange,
  onActive,
}: ScrubberFieldProps) {
  const drag = useRef<{ x: number; start: number; moved: boolean } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  // What is being typed, so an emptied box or a lone "-" is not forced back to the number.
  const [draft, setDraft] = useState<string | null>(null);
  const moved = changed ?? value !== 0;
  // A draft that no longer reads as the value (it was changed from outside) gives way to the value.
  const shown =
    draft !== null && (draft === "" || Number.isNaN(Number(draft)) || Number(draft) === value)
      ? draft
      : value;

  if (readOnly) {
    return (
      <div className="flex min-h-8 items-center justify-between gap-2">
        <span className="text-sm text-text-primary">{label}</span>
        <span className="font-mono text-sm tabular-nums text-text-secondary">
          {formatDelta(value, unit)}
        </span>
      </div>
    );
  }

  const down = (event: PointerEvent<HTMLInputElement>) => {
    if (disabled || event.button !== 0) return;
    drag.current = { x: event.clientX, start: value, moved: false };
    setDraft(null);
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const move = (event: PointerEvent<HTMLInputElement>) => {
    const current = drag.current;
    if (current === null) return;
    const dx = event.clientX - current.x;
    if (!current.moved) {
      if (Math.abs(dx) < DRAG_THRESHOLD_PX) return;
      current.moved = true;
      event.currentTarget.blur();
      onActive(true);
    }
    const moved = current.start + Math.round(dx / PX_PER_STEP) * step * speed(event);
    onChange(clamp(Number(moved.toFixed(4)), min, max));
  };

  const up = (event: PointerEvent<HTMLInputElement>) => {
    const current = drag.current;
    if (current === null) return;
    drag.current = null;
    // Released after the drag is cleared, so the leave it may fire switches the highlight off.
    const target = event.currentTarget as { hasPointerCapture?: (id: number) => boolean };
    if (target.hasPointerCapture?.(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    if (current.moved) onActive(false);
    else input.current?.focus();
  };

  return (
    <div
      className="flex min-h-8 items-center justify-between gap-2"
      title={disabled ? "Not supplied in this run's forecast" : undefined}
    >
      <span className={`text-sm ${disabled ? "text-text-secondary" : "text-text-primary"}`}>
        {label}
      </span>
      <span className="flex items-center gap-1">
        <input
          ref={input}
          type="number"
          aria-label={label}
          aria-disabled={disabled}
          disabled={disabled}
          value={shown}
          min={min}
          max={max}
          step={step}
          style={{ touchAction: "none" }}
          className={`min-h-8 w-24 cursor-ew-resize select-none rounded-ds-xs border bg-surface-card px-2 text-right font-mono text-sm tabular-nums text-text-primary disabled:cursor-not-allowed disabled:bg-action-disabled disabled:text-text-secondary ${moved ? "border-action" : "border-border-control"}`}
          onFocus={() => {
            setDraft(String(value));
          }}
          onBlur={() => {
            setDraft(null);
          }}
          onChange={(event) => {
            setDraft(event.currentTarget.value);
            const typed = event.currentTarget.valueAsNumber;
            if (event.currentTarget.value !== "" && Number.isFinite(typed))
              onChange(clamp(typed, min, max));
          }}
          onPointerDown={down}
          onPointerMove={move}
          onPointerUp={up}
          onPointerCancel={up}
          onPointerEnter={() => {
            if (!disabled) onActive(true);
          }}
          onPointerLeave={() => {
            if (drag.current === null) onActive(false);
          }}
          onDoubleClick={() => {
            setDraft(null);
            onChange(0);
          }}
        />
        <span className="min-w-12 whitespace-nowrap text-xs text-text-secondary">{unit}</span>
        {moved && !disabled ? (
          <button
            type="button"
            aria-label={`Reset ${label}`}
            className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-ds-xs text-text-secondary hover:bg-surface-subtle"
            onClick={() => {
              setDraft(null);
              onChange(0);
            }}
          >
            <XClose className="h-4 w-4" aria-hidden="true" />
          </button>
        ) : (
          <span className="min-h-8 min-w-8" aria-hidden="true" />
        )}
      </span>
    </div>
  );
}
