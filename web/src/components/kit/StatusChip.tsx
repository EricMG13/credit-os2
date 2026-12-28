import type { ReactElement } from "react";
import { cx } from "@/utils/cx";

export type PastelRole =
  "green" | "green-soft" | "grey" | "red-soft" | "red" | "amber" | "blue" | "violet" | "teal";

export interface StatusChipProps {
  /** `null` draws an outline chip with no fill, for a word not on a ruled scale. */
  role: PastelRole | null;
  children: string;
  /** Drawn after the word, e.g. "Material 1". */
  count?: number;
  /** Makes the chip a button, e.g. to open the pane on its gaps. */
  onPress?: () => void;
  /** Extra utility classes on the pill, e.g. to allow wrapping inside table cells. */
  className?: string;
}

// Written out in full: Tailwind scans literal class names.
const ROLE_CLASSES: Record<PastelRole, { chip: string; dot: string }> = {
  green: { chip: "bg-pastel-green-fill text-pastel-green-ink", dot: "bg-pastel-green-ink" },
  "green-soft": {
    chip: "bg-pastel-green-soft-fill text-pastel-green-soft-ink",
    dot: "bg-pastel-green-soft-ink",
  },
  grey: { chip: "bg-pastel-grey-fill text-pastel-grey-ink", dot: "bg-pastel-grey-ink" },
  "red-soft": {
    chip: "bg-pastel-red-soft-fill text-pastel-red-soft-ink",
    dot: "bg-pastel-red-soft-ink",
  },
  red: { chip: "bg-pastel-red-fill text-pastel-red-ink", dot: "bg-pastel-red-ink" },
  amber: { chip: "bg-pastel-amber-fill text-pastel-amber-ink", dot: "bg-pastel-amber-ink" },
  blue: { chip: "bg-pastel-blue-fill text-pastel-blue-ink", dot: "bg-pastel-blue-ink" },
  violet: { chip: "bg-pastel-violet-fill text-pastel-violet-ink", dot: "bg-pastel-violet-ink" },
  teal: { chip: "bg-pastel-teal-fill text-pastel-teal-ink", dot: "bg-pastel-teal-ink" },
};

const OUTLINE = "border border-border-control text-text-primary";
const BASE =
  "inline-flex h-6 items-center gap-1.5 rounded-ds-full px-2.5 text-small font-medium whitespace-nowrap";
const PRESSABLE =
  "cursor-pointer outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2";

/** A pastel pill that always keeps its word. */
export function StatusChip({
  role,
  children,
  count,
  onPress,
  className: extra,
}: StatusChipProps): ReactElement {
  const classes = role === null ? undefined : ROLE_CLASSES[role];
  const content = (
    <>
      {classes !== undefined && (
        <span aria-hidden="true" className={cx("size-1.5 shrink-0 rounded-ds-full", classes.dot)} />
      )}
      <span>{children}</span>
      {count !== undefined && <span>{count}</span>}
    </>
  );
  const className = cx(BASE, classes?.chip ?? OUTLINE, onPress !== undefined && PRESSABLE, extra);
  const dataRole = role ?? "outline";
  return onPress === undefined ? (
    <span data-role={dataRole} className={className}>
      {content}
    </span>
  ) : (
    <button type="button" data-role={dataRole} className={className} onClick={onPress}>
      {content}
    </button>
  );
}

// "Strong OW" and "Strong UW" are the O-8 spellings of the two ends of the scale.
const RECOMMENDATION: Readonly<Record<string, PastelRole>> = {
  ow: "green",
  "strong ow": "green",
  "modest ow": "green-soft",
  mw: "grey",
  "modest uw": "red-soft",
  uw: "red",
  "strong uw": "red",
  "requires more work": "amber",
};

const RELATIVE_VALUE: Readonly<Record<string, PastelRole>> = {
  attractive: "green",
  fair: "grey",
  unclear: "amber",
  expensive: "red",
};

function lookup(table: Readonly<Record<string, PastelRole>>, word: string): PastelRole | null {
  return Object.hasOwn(table, word.trim().toLowerCase())
    ? (table[word.trim().toLowerCase()] ?? null)
    : null;
}

/** G-12. Matching ignores case. A word not on the scale returns `null` (O-8). */
export function recommendationRole(word: string): PastelRole | null {
  return lookup(RECOMMENDATION, word);
}

export function relativeValueRole(word: string): PastelRole | null {
  return lookup(RELATIVE_VALUE, word);
}
