import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace } from "@/pages/library/parts/TraceParts";
import { cx } from "@/utils/cx";

/** The non-interactive half of a gap, when the row or figure already owns its source control. */
export function MissingMark({ label = "Value not available" }: { label?: string }) {
  return (
    <>
      <span aria-hidden="true">–</span>
      <span className="sr-only">{label}</span>
    </>
  );
}

export function MissingValue({
  subject,
  reason,
  evidenceHref,
  className,
}: {
  subject: string;
  reason: string;
  evidenceHref?: string;
  className?: string;
}) {
  return (
    <span
      className={cx(
        "inline-flex min-w-0 items-center gap-1 text-text-tertiary tabular-nums",
        className,
      )}
    >
      <MissingMark />
      <LocalTrace trace={localTrace(subject, { gaps: [reason] })} evidenceHref={evidenceHref} />
    </span>
  );
}
