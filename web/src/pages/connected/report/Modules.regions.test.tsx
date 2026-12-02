import { cleanup, screen } from "@testing-library/react";
import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { northbridge, renderModulePage } from "./answerKey.fixture";

const HANDOFFS = resolve(__dirname, "../../../../../proof/handoffs");
const MODULES = readdirSync(HANDOFFS)
  .filter((file) => file.endsWith(".md"))
  .map((file) => file.replace(/\.md$/, ""));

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
    it(module, () => {
      expect(repeatedNames(module)).toEqual([]);
    });
  }
});

// C-S3-12: inside a same-named card the Figure / Table switch keeps its name; the card is the one region.
describe("a figure tile's switch keeps its name inside a same-named card", () => {
  for (const [module, name] of [
    ["CP-1", "Debt maturities: figure or table"],
    ["CP-1", "Earnings and debt: figure or table"],
    ["CP-5", "Remediation: figure or table"],
  ] as const) {
    it(`${module} has a group named "${name}"`, () => {
      renderModulePage(module, module, northbridge(module));
      expect(screen.getAllByRole("group", { name }).length).toBeGreaterThan(0);
    });
  }
});

describe("no landmark name is blank or starts with a separator", () => {
  for (const module of MODULES) {
    it(module, () => {
      renderModulePage(module, module, northbridge(module));
      // An unnamed tile (aria-label="") is not a landmark; only the names that are present are checked.
      const names = [
        ...document.querySelectorAll(
          '[role="group"][aria-label], [role="region"], section[aria-label]',
        ),
      ]
        .map((node) =>
          node.getAttribute("role") === "region"
            ? nameOf(node)
            : (node.getAttribute("aria-label") ?? ""),
        )
        .filter((name) => name !== "");
      expect(names.filter((name) => name.trim() === "" || /^[\s:,]/.test(name))).toEqual([]);
    });
  }
});
