// A delivered spend object (label and note carrying prices) is never drawn: no prices to any role.
import fixture from "../../../test-fixtures/signal-scenes.json";
import { show } from "./test-helpers";

function withSpend(id: string, patch: Record<string, unknown>): unknown {
  const copy = structuredClone(fixture.slice);
  const scene = copy.scenes.find((s) => s.id === id);
  if (scene === undefined) throw new Error("the fixture holds the scene");
  Object.assign(scene.snapshot.settings.ai, patch);
  return copy;
}

describe("AI settings never draw a delivered spend", () => {
  it("draws no spend label or note beside the limit notice", () => {
    const spend = {
      title: "Spend in November",
      label: "USD 15.00 of USD 15.00",
      note: "USD 15.00 spent; 7 dollars left",
      position: 1,
    };
    const { container } = show("/signal/ai-capped/settings/ai", withSpend("ai-capped", { spend }));
    expect(container.textContent).not.toMatch(/USD|dollars|Spend in/i);
  });
});
