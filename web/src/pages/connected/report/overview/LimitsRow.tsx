import { TextLink } from "../../../run/TextLink";
import { readGaps } from "../gapReader";
import type { RowProps } from "./read";

/** 32 px, 44 px on a phone. */
const LINK_CLASS = "inline-flex min-h-8 items-center max-[480px]:min-h-11";

/**
 * The run's limitations as one link to Evidence > What's missing, which lists them (G-8).
 * The count is the reader's `limitation` rows (§1.9.9); with none, nothing is drawn.
 */
export function LimitationsLink({ run, view }: Pick<RowProps, "run" | "view">) {
  const count = readGaps(view.entries, { limitations: { view, run } }).filter(
    ({ kind }) => kind === "limitation",
  ).length;
  if (count === 0) return null;
  return (
    <TextLink className={LINK_CLASS} href="#evidence/missing">
      {`${String(count)} ${count === 1 ? "limitation" : "limitations"}`}
    </TextLink>
  );
}
