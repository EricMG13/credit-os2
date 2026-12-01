import type { KeyboardEvent, ReactElement } from "react";
import { useRef } from "react";
import { cx } from "@/utils/cx";

const CHIP =
  "inline-flex min-h-8 cursor-pointer items-center rounded-ds-xs border px-3 text-small font-medium whitespace-nowrap outline-focus-ring transition duration-100 ease-linear focus-visible:outline-2 focus-visible:outline-offset-2";
const ON = "border-border-container bg-surface-selected text-text-primary";
const OFF = "border-border-hairline bg-surface-card text-text-secondary";

export interface ToggleChipsProps<T extends string> {
  /** The group's accessible name, e.g. "Case". */
  label: string;
  options: readonly { value: T; label: string }[];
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
  // The tab stop is the selected chip, or the first when the value is not among the options.
  const stop = options.some((option) => option.value === value) ? value : options[0]?.value;

  const move = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const step =
      event.key === "ArrowRight" || event.key === "ArrowDown"
        ? 1
        : event.key === "ArrowLeft" || event.key === "ArrowUp"
          ? -1
          : 0;
    if (step === 0) return;
    event.preventDefault();
    const next = options[(index + step + options.length) % options.length];
    if (next === undefined) return;
    onChange(next.value);
    group.current
      ?.querySelectorAll<HTMLButtonElement>('[role="radio"]')
      [options.indexOf(next)]?.focus();
  };

  return (
    <div ref={group} role="radiogroup" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((option, index) => {
        const on = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={option.value === stop ? 0 : -1}
            className={cx(CHIP, on ? ON : OFF)}
            onClick={() => {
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
