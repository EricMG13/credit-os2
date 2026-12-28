import { expect, it } from "vitest";
import { localTrace } from "@/pages/library/parts/TraceParts";
import { lineTraceNotes } from "./traceCitations";
import type { handoffBlockAt } from "../ReportContent";

const at = (cell: string) =>
  ({
    section: { heading: "Breach data", level: 3, line: 1, blocks: [] },
    block: {
      type: "table",
      line: 2,
      headers: ["Period", "Breach"],
      rows: [{ line: 4, cells: ["FY25", cell] }],
    },
  }) as unknown as NonNullable<ReturnType<typeof handoffBlockAt>>;

it.each(["Not supplied: no EBITDA", "Not applicable: no path", "Not calculable: no EBITDA"])(
  "REPORTS-Q-022: %j lands in the gaps",
  (cell) => {
    const notes = lineTraceNotes(localTrace("Breach", {}), at(cell), 4).notes;
    expect(notes?.gaps).toEqual([{ label: "FY25 · Breach", value: cell, rowLabel: "FY25" }]);
  },
);
