import type { KeyboardEvent, ReactElement } from "react";
import { useRef } from "react";
import { cx } from "@/utils/cx";

const CHIP =
  "inline-flex min-h-8 min-w-8 cursor-pointer items-center justify-center rounded-ds-xs border px-3 text-small font-medium outline-focus-ring transition-colors duration-100 ease-linear focus-visible:outline-2 focus-visible:outline-offset-2";
const ON = "border-success-edge bg-surface-selected text-pastel-blue-ink";
const OFF = "border-transparent text-text-small-strong hover:bg-surface-card";
const DISABLED = "gap-hatch cursor-not-allowed border-transparent text-text-disabled";

export interface ToggleChipsProps<T extends string> {
  /** The group's accessible name, e.g. "Case". */
  label: string;
  options: readonly { value: T; label: string; disabled?: boolean }[];
  value: T;
  onChange: (value: T) => void;
}

/** One row of chips, one selected (period, case). Arrow keys move the selection. */
export function ToggleChips<T extends string>({
  label,
  options,
  value,
  onChange,
}: ToggleChipsProps<T>): ReactElement | null {
  const group = useRef<HTMLDivElement>(null);
  if (options.length === 0) return null;
  // The tab stop is the selected chip, or the first enabled chip when the value is not an enabled option.
  // A disabled chip is never the tab stop.
  const stop = options.some((option) => option.value === value && !option.disabled)
    ? value
    : options.find((option) => !option.disabled)?.value;

  const move = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const step =
      event.key === "ArrowRight" || event.key === "ArrowDown"
        ? 1
        : event.key === "ArrowLeft" || event.key === "ArrowUp"
          ? -1
          : 0;
    if (step === 0) return;
    event.preventDefault();
    let at = index;
    let next = options[at];
    // Step past disabled chips; stop after one lap when every other chip is disabled.
    for (let lap = 0; lap < options.length; lap += 1) {
      at = (at + step + options.length) % options.length;
      next = options[at];
      if (!next?.disabled) break;
    }
    if (next === undefined || next.disabled || at === index) return;
    onChange(next.value);
    group.current?.querySelectorAll<HTMLButtonElement>('[role="radio"]')[at]?.focus();
  };

  return (
    <div
      ref={group}
      role="radiogroup"
      aria-label={label}
      className="flex w-fit max-w-full flex-wrap gap-0.5 rounded-ds-sm border border-border-hairline bg-surface-subtle p-1"
    >
      {options.map((option, index) => {
        const on = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={on && !option.disabled}
            aria-disabled={option.disabled ? true : undefined}
            tabIndex={option.value === stop ? 0 : -1}
            className={cx(CHIP, option.disabled ? DISABLED : on ? ON : OFF)}
            onClick={() => {
              if (option.disabled) return;
              onChange(option.value);
            }}
            onKeyDown={(event) => {
              move(event, index);
            }}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
