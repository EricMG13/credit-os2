import { expect, it, vi } from "vitest";
import { edgeMap } from "./EdgeMap";

const HEADERS = ["From", "Relationship", "Edge type", "To", "Evidence"];

it.each(["Not supplied: unnamed", "Not calculable: unnamed", "not applicable: unnamed"])(
  "refuses a link whose end reads %s as lacking its end",
  (gap) => {
    const refuse = vi.fn(() => null);
    edgeMap(
      {
        line: 1,
        headers: HEADERS,
        rows: [
          ["Margin pressure", "lowers", "assumption", "EBITDA", "Source"],
          ["EBITDA", "trips", "test outcome", gap, "Source"],
        ],
      },
      { refuse },
    );
    expect(refuse).toHaveBeenCalledWith(
      "a link in its table lacks its start, end, type or relationship",
    );
  },
);
