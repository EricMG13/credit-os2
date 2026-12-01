import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace } from "@/pages/library/parts/TraceParts";

/** Module headers expose their limitations without repeating the module's text inline. */
export function LimitationsCount({
  subject,
  limitations,
  evidenceHref,
}: {
  subject: string;
  limitations: readonly string[];
  evidenceHref?: string;
}) {
  const items = [...new Set(limitations.filter((line) => line.trim()))];
  if (!items.length) return null;
  return (
    <LocalTrace trace={localTrace(subject, { limitations: items })} evidenceHref={evidenceHref}>
      {`${String(items.length)} ${items.length === 1 ? "limitation" : "limitations"}`}
    </LocalTrace>
  );
}
