/** WEBAPP-Q-013: a parent only a phase tick put in the list returns to "Added" with its last phase. */
import { describe, expect, it } from "vitest";
import { complete, phaseAddedAfter, togglePhase } from "./customSelection";

/** One analyst tick, tracking which parents the tick itself added, as the picker does. */
function tick(
  state: { chosen: string[]; added: ReadonlySet<string> },
  parent: string,
  phase: string,
) {
  const chosen = togglePhase(state.chosen, parent, phase, state.added);
  return { chosen, added: phaseAddedAfter(state.chosen, chosen, parent, state.added) };
}
const start = (chosen: string[]) => ({ chosen, added: new Set<string>() as ReadonlySet<string> });

describe("phase of an added module", () => {
  it("(a) unticking the last phase returns the parent to added", () => {
    expect(complete(["CP-6"]).reasons["CP-1A"]).toMatch(/^Needed by/);
    const ticked = tick(start(["CP-6"]), "CP-1A", "CP-2C");
    expect(ticked.chosen).toEqual(["CP-6", "CP-1A", "CP-2C"]);
    const cleared = tick(ticked, "CP-1A", "CP-2C");
    expect(cleared.chosen).toEqual(["CP-6"]);
    expect(complete(cleared.chosen).reasons["CP-1A"]).toMatch(/^Needed by/);
    expect(complete(cleared.chosen.filter((id) => id !== "CP-6")).modules).toEqual([
      "CP-0",
      "CP-1",
    ]);
  });

  it("(b) an explicitly chosen parent stays after its phase is cleared", () => {
    const ticked = tick(start(["CP-4"]), "CP-4", "CP-4D");
    expect(ticked.chosen).toEqual(["CP-4", "CP-4D"]);
    expect(tick(ticked, "CP-4", "CP-4D").chosen).toEqual(["CP-4"]);
  });

  it("(c) a parent chosen before it was needed survives ticking and clearing a phase", () => {
    const ticked = tick(start(["CP-1A", "CP-6"]), "CP-1A", "CP-2C");
    expect(ticked.chosen).toEqual(["CP-1A", "CP-6", "CP-2C"]);
    expect(tick(ticked, "CP-1A", "CP-2C").chosen).toEqual(["CP-1A", "CP-6"]);
  });
});
