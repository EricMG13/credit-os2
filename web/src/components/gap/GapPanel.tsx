import { StatusShape } from "@/components/status/shapes";
import { MissingValue } from "./MissingValue";

export function GapPanel({
  reason,
  role,
  sourcePane = false,
}: {
  reason: string;
  role?: "note";
  sourcePane?: boolean;
}) {
  return sourcePane ? (
    <div role={role}>
      <MissingValue subject="Missing figure" reason={reason} />
    </div>
  ) : (
    <div className="gap-hatch flex flex-col gap-2 rounded-ds-md border border-dashed border-border-gap p-4 text-gap-text">
      <p className="flex items-center gap-2 text-body font-semibold">
        <StatusShape shape="dashed ring" />
        Not established for this run
      </p>
      <p role={role} className="text-small first-letter:uppercase">
        {reason}
      </p>
    </div>
  );
}
