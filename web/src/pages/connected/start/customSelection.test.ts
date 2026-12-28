/**
 * The web copy of a custom selection's completion and phase rules. `customSelection.cases.json`
 * is the launcher's own completion for each selection, and `tests/test_custom_selection_web.py`
 * holds both the data and that file to the Python registry and `cpos_custom`.
 */
import { describe, expect, it } from "vitest";
import cases from "./customSelection.cases.json";
import { OFFERED, PRESETS, complete } from "./customSelection";
import { PHASES, phaseScopeNote, togglePhase } from "./customSelection";

describe("custom phase selections", () => {
  it("keeps the whole module as the default until a phase is selected", () => {
    expect(PHASES["CP-4"]?.map(({ id }) => id)).toEqual(["CP-4A", "CP-4B", "CP-4D"]);
  });

  it("labels the offered phases by reader name and explains scope", () => {
    const phases = Object.values(PHASES).flat();
    expect(phases.map(({ name }) => name)).not.toContain("Unnamed module");
    expect(
      phases.every(({ answers, upstream }) => answers.length > 20 && upstream.length > 10),
    ).toBe(true);
    expect(phaseScopeNote("CP-4", false)).toBe("Whole module runs.");
    expect(phaseScopeNote("CP-4", true)).toMatch(/Core analysis and selected phases run/);
    expect(PHASES["CP-4"]?.find(({ id }) => id === "CP-4D")?.related).toMatch(
      /Structural priority also runs/,
    );
  });

  it("submits a parent and its chosen phases, reverting to full scope after the last phase is cleared", () => {
    expect(togglePhase(["CP-4"], "CP-4", "CP-4D")).toEqual(["CP-4", "CP-4D"]);
    expect(togglePhase(["CP-4", "CP-4D"], "CP-4", "CP-4B")).toEqual(["CP-4", "CP-4B", "CP-4D"]);
    expect(togglePhase(["CP-4", "CP-4D"], "CP-4", "CP-4D")).toEqual(["CP-4"]);
  });
});

describe("the launcher's own completion", () => {
  it.each(cases)("", (item) => {
    const done = complete(item.chosen);
    expect(done.modules).toEqual(item.completed);
    expect(done.reasons).toEqual(item.reasons);
    expect([...done.modulesPageOnly].sort()).toEqual(item.page_only);
  });
});

describe("the rules", () => {
  it("add CP-0 and CP-1 with the source reason, and a producer with the module it serves", () => {
    const done = complete(["CP-6"]);
    expect(done.modules).toEqual(["CP-0", "CP-1", "CP-1A", "CP-2", "CP-3", "CP-5", "CP-6"]);
    expect(done.reasons["CP-0"]).toBe(
      "Every run needs the source register and the financial base.",
    );
    expect(done.reasons["CP-5"]).toBe("Needed by Committee decision.");
    expect(done.reasons["CP-2"]).toBe("Needed by Security selection and Committee decision.");
    expect(done.reasons["CP-6"]).toBeUndefined();
  });

  it("never name a module that is not offered, and drop CP-MODEL and repeats", () => {
    const done = complete(["CP-MODEL", "CP-8", "CP-4", "CP-4", "CP-OS", "nonsense"]);
    expect(done.modules).toEqual(["CP-0", "CP-1", "CP-4"]);
  });

  it("flag the modules that own no report block as modules-page-only", () => {
    expect([...complete(["CP-5", "CP-DR"]).modulesPageOnly].sort()).toEqual([
      "CP-0",
      "CP-5",
      "CP-DR",
    ]);
  });

  it("offer the registry's modules less the five that cannot be chosen, and three presets", () => {
    expect(OFFERED).toHaveLength(21);
    expect(OFFERED.map(({ id }) => id)).not.toContain("CP-8");
    expect(PRESETS.map(({ name }) => name)).toEqual([
      "Governance and ESG",
      "Covenant Capacity",
      "Portfolio Fit",
    ]);
  });
});
