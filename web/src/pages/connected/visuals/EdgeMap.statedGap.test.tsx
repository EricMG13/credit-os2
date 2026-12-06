import { expect, it, vi } from "vitest";
import { edgeMap } from "./EdgeMap";

const HEADERS = ["From", "Relationship", "Edge type", "To", "Evidence"];
const table = (to: string) => ({
  line: 1,
  headers: HEADERS,
  rows: [
    ["Margin pressure", "lowers", "assumption", "EBITDA", "Source"],
    ["EBITDA", "trips", "test outcome", to, "Source"],
  ],
});

// Python's map rule (handoff_fields.STATED_GAP) is the exact `Not supplied:`; other words are names.
it("refuses a link whose end reads the exact Not supplied:", () => {
  const refuse = vi.fn(() => null);
  edgeMap(table("Not supplied: unnamed"), { refuse });
  expect(refuse).toHaveBeenCalledWith(
    "a link in its table lacks its start, end, type or relationship",
  );
});

it.each(["Not calculable: unnamed", "not applicable: unnamed", "not supplied: unnamed"])(
  "draws a link whose end reads %s as a stated name",
  (name) => {
    const refuse = vi.fn(() => null);
    const map = edgeMap(table(name), { refuse });
    expect(refuse).not.toHaveBeenCalled();
    expect(map).not.toBeNull();
  },
);
