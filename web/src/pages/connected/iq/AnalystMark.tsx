import { MessageSquare01 } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { StatusShape } from "@/components/status/shapes";
import { cx } from "@/utils/cx";
import type { IssuerMark, RunMark } from "./api";

const KIND_WORDS = {
  recommendation: "Recommendation",
  note: "Note",
  reviewed: "Reviewed",
} as const;
const DASHED = "border border-dashed border-border-container ring-0";
const FILLED = "border border-border-control bg-surface-inverse text-text-on-action ring-0";
const FILLED_DASHED = "border border-dashed border-border-control ring-0";

/** Full name, kind, earlier-run note, others, and model difference: hover text and label. */
function describe({ kind, name, dashed, others, differs }: IssuerMark | RunMark): string {
  const parts = [name, kind ? KIND_WORDS[kind] : null];
  if (dashed) parts.push("written on an earlier run");
  if (others > 0) {
    parts.push(`and ${String(others)} other ${others === 1 ? "analyst" : "analysts"}`);
  }
  if (differs) parts.push("differs from the model");
  return parts.filter(Boolean).join(", ");
}

/** Library row or run line mark: initials, speech mark or filled pill, "+n", and triangle. */
export function AnalystMark({ mark }: { mark: IssuerMark | RunMark }) {
  if (mark.kind === null || mark.initials === null) return null;
  const words = describe(mark);
  const filled = mark.kind === "recommendation";
  return (
    <span
      role="img"
      aria-label={words}
      title={words}
      data-outline={mark.dashed ? "dashed" : "solid"}
      data-fill={filled ? "filled" : "outline"}
      data-differs={mark.differs ? "true" : undefined}
      className="inline-flex items-center gap-1"
    >
      <Badge
        size="sm"
        color="gray"
        className={cx(filled && FILLED, mark.dashed && (filled ? FILLED_DASHED : DASHED))}
        icon={
          mark.kind === "note" ? (
            <MessageSquare01 aria-hidden="true" className="mr-1 size-3" />
          ) : undefined
        }
      >
        <span aria-hidden="true">{mark.initials}</span>
        {mark.others > 0 && (
          <span aria-hidden="true" className="ml-1">{`+${String(mark.others)}`}</span>
        )}
      </Badge>
      {mark.differs ? (
        <span className="inline-flex shrink-0 text-pastel-amber-ink">
          <StatusShape shape="triangle" />
        </span>
      ) : null}
    </span>
  );
}
