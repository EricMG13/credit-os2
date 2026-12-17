// Reviewer probe (U-14-COVERAGE-REST, L1): a pp headroom cell keeps the one-decimal grid precision a percentage had (12.345 -> "12.3 pp").
import { expect, it } from "vitest";
import * as P from "./screenerPacks";
import type { QueryRow } from "./workbenchTypes";

const col = P.availableColumnsForMode("issuers").find((c) => c.id === "covenant.headroom_pct");
it("pp headroom keeps 1-dp grid precision", () => {
  if (!col) throw new Error("column");
  const row: QueryRow = {
    key: "p",
    covenants: { tests: [{ name: "Liq", applies: true, unit: "pp", headroom: "12.345" }] },
  } as QueryRow;
  expect(P.screenerCell(row, col, null).text).toMatch(/^12\.3\s?pp$/);
});
