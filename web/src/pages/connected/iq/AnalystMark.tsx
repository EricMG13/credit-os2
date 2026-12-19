import { MessageSquare01 } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import type { IssuerMark, RunMark } from "./api";

const KIND_WORDS = { note: "Note", reviewed: "Reviewed" } as const;
const DASHED = "border border-dashed border-border-container ring-0";

/** The full name, kind, "written on an earlier run" and other analysts: hover text and label. */
function describe({ kind, name, dashed, others }: IssuerMark | RunMark): string {
  const parts = [name, kind ? KIND_WORDS[kind] : null];
  if (dashed) parts.push("written on an earlier run");
  if (others > 0) {
    parts.push(`and ${String(others)} other ${others === 1 ? "analyst" : "analysts"}`);
  }
  return parts.filter(Boolean).join(", ");
}

/** The mark of a Library row or run line: initials, a speech mark for a note, "+n" for others. */
export function AnalystMark({ mark }: { mark: IssuerMark | RunMark }) {
  if (mark.kind === null || mark.initials === null) return null;
  const words = describe(mark);
  return (
    <span
      role="img"
      aria-label={words}
      title={words}
      data-outline={mark.dashed ? "dashed" : "solid"}
      className="inline-flex"
    >
      <Badge
        size="sm"
        color="gray"
        className={mark.dashed ? DASHED : undefined}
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
    </span>
  );
}
