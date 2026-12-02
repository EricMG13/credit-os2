import { cleanup, screen } from "@testing-library/react";
import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { northbridge, renderModulePage } from "./answerKey.fixture";

const HANDOFFS = resolve(__dirname, "../../../../../proof/handoffs");
const MODULES = readdirSync(HANDOFFS)
  .filter((file) => file.endsWith(".md"))
  .map((file) => file.replace(/\.md$/, ""));

// Modules whose page still repeats a region name because of a file S2 owns.
const S2_OWNED = new Set(["CP-1"]); // CP-1: "Earnings and debt" from leads/foundation/EarningsDebt.tsx

afterEach(cleanup);

/** A region's name: its aria-label, else the text of the element its aria-labelledby points at. */
function nameOf(node: Element) {
  const label = node.getAttribute("aria-label");
  if (label !== null) return label.trim();
  const by = node.getAttribute("aria-labelledby");
  return (by === null ? "" : (document.getElementById(by)?.textContent ?? "")).trim();
}

function repeatedNames(module: string) {
  renderModulePage(module, module, northbridge(module));
  const named = screen
    .queryAllByRole("region")
    .map(nameOf)
    .filter((name) => name !== "");
  return [...new Set(named.filter((name, at) => named.indexOf(name) !== at))];
}

// G-6 one region per card: a module page names each card once; content drawn inside a fixed-slot
// card adds no second landmark of the same name.
describe("a module page draws one region per name", () => {
  it("covers the proof handoffs", () => {
    expect(MODULES.length).toBeGreaterThan(15);
  });
  for (const module of MODULES) {
    if (S2_OWNED.has(module)) {
      // S2-owned, after L-S2b
      it.fails(module, () => {
        expect(repeatedNames(module)).toEqual([]);
      });
    } else {
      it(module, () => {
        expect(repeatedNames(module)).toEqual([]);
      });
    }
  }
});
