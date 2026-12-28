import type { ReactElement } from "react";
import { Select } from "./select";

/** Frozen §1.9.7 contract type; consumers land with S3/S5. @public */
export interface SelectMenuOption<T extends string> {
  value: T;
  label: string;
}

export interface SelectMenuProps<T extends string> {
  /** The field's name: always the accessible name, drawn above the control unless `labelHidden`. */
  label: string;
  labelHidden?: boolean;
  options: readonly SelectMenuOption<T>[];
  /** `null` when nothing is chosen; the control then reads "Select", as `Select` does today. */
  value: T | null;
  onChange: (value: T) => void;
  disabled?: boolean;
}

export function SelectMenu<T extends string>({
  label,
  labelHidden = false,
  options,
  value,
  onChange,
  disabled = false,
}: SelectMenuProps<T>): ReactElement | null {
  if (options.length === 0) return null;

  return (
    <Select
      label={labelHidden ? undefined : label}
      aria-label={labelHidden ? label : undefined}
      items={options.map((option) => ({ id: option.value, label: option.label }))}
      value={value}
      onChange={(key) => {
        const chosen = options.find((option) => option.value === key);
        if (chosen) onChange(chosen.value);
      }}
      isDisabled={disabled}
    >
      {(item) => <Select.Item id={item.id} label={item.label} />}
    </Select>
  );
}
