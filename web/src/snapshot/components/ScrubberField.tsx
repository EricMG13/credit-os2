// A compact matrix cell you can drag: horizontal pointer-drag adjusts the delta (Shift is
// coarse, Alt is fine), plain click focuses to type, double-click clears/resets to baseline.
import { useRef, useState, type PointerEvent } from "react";

const DRAG_THRESHOLD_PX = 3;
const PX_PER_STEP = 4;

interface ScrubberCellProps {
  ariaLabel: string;
  value: number;
  caseId: "base" | "downside";
  step: number;
  min: number;
  max: number;
  disabled?: boolean;
  changed?: boolean;
  isPinned?: boolean;
  readOnly?: boolean;
  onChange: (value: number) => void;
  onClear?: () => void;
  onActive: (active: boolean) => void;
  onDragStart?: () => void;
  onDragEnd?: () => void;
}

const clamp = (value: number, min: number, max: number): number =>
  Math.min(max, Math.max(min, value));

function speed(event: { shiftKey: boolean; altKey: boolean }): number {
  if (event.shiftKey) return 5;
  return event.altKey ? 0.2 : 1;
}

function formatSigned(value: number): string {
  const clean = Math.abs(value) < 1e-9 ? 0 : Number(value.toFixed(4));
  if (clean === 0) return "0";
  return `${clean > 0 ? "+" : ""}${String(clean)}`;
}

export function ScrubberCell({
  ariaLabel,
  value,
  caseId,
  step,
  min,
  max,
  disabled = false,
  changed,
  isPinned = false,
  readOnly = false,
  onChange,
  onClear,
  onActive,
  onDragStart,
  onDragEnd,
}: ScrubberCellProps) {
  const drag = useRef<{ x: number; start: number; moved: boolean } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  // What is being typed, so an emptied box or a lone "-" is not forced back to the number.
  const [draft, setDraft] = useState<string | null>(null);
  const moved = changed ?? value !== 0;
  const shown =
    draft !== null && (draft === "" || Number.isNaN(Number(draft)) || Number(draft) === value)
      ? draft
      : value;

  if (readOnly) {
    const readerTone = moved
      ? caseId === "downside"
        ? "text-pastel-amber-ink"
        : "text-action"
      : "text-text-secondary";
    return (
      <span
        title={ariaLabel}
        className={`block min-w-[54px] px-1.5 py-1 text-right font-mono text-xs tabular-nums ${readerTone}`}
      >
        {disabled ? "–" : formatSigned(value)}
      </span>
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
      onDragStart?.();
      onActive(true);
    }
    const next = current.start + Math.round(dx / PX_PER_STEP) * step * speed(event);
    onChange(clamp(Number(next.toFixed(4)), min, max));
  };

  const finishPointer = (event: PointerEvent<HTMLInputElement>) => {
    const current = drag.current;
    if (current === null) return;
    drag.current = null;
    const target = event.currentTarget as { hasPointerCapture?: (id: number) => boolean };
    if (target.hasPointerCapture?.(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    if (current.moved) {
      onDragEnd?.();
      onActive(false);
    } else if (event.type !== "pointercancel") {
      input.current?.focus();
    }
  };

  const edgeTone = disabled
    ? "border-border-subtle text-text-secondary"
    : moved
      ? caseId === "downside"
        ? "border-warning-edge text-pastel-amber-ink"
        : "border-action text-action"
      : "border-border-control text-text-primary";

  return (
    <div title={disabled ? "Not supplied in this run's forecast" : undefined}>
      <input
        ref={input}
        type="number"
        aria-label={ariaLabel}
        aria-disabled={disabled}
        disabled={disabled}
        data-pinned={isPinned ? "true" : undefined}
        value={shown}
        min={min}
        max={max}
        step={step}
        style={{ touchAction: "none" }}
        className={`min-h-8 min-w-[54px] w-full cursor-ew-resize select-none rounded-ds-xs border bg-surface-card px-1.5 text-right font-mono text-xs tabular-nums disabled:cursor-not-allowed disabled:bg-action-disabled disabled:text-text-secondary ${edgeTone}`}
        onFocus={() => {
          setDraft(String(value));
        }}
        onBlur={() => {
          setDraft(null);
        }}
        onChange={(event) => {
          setDraft(event.currentTarget.value);
          const typed = event.currentTarget.valueAsNumber;
          if (event.currentTarget.value !== "" && Number.isFinite(typed)) {
            onChange(clamp(typed, min, max));
          }
        }}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={finishPointer}
        onPointerCancel={finishPointer}
        onPointerEnter={() => {
          if (!disabled) onActive(true);
        }}
        onPointerLeave={() => {
          if (drag.current === null) onActive(false);
        }}
        onDoubleClick={() => {
          if (disabled) return;
          setDraft(null);
          if (onClear !== undefined) onClear();
          else onChange(0);
        }}
      />
    </div>
  );
}
