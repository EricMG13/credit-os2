import { refusalProblems } from "./plain";

// The service's refusal of pins no check holds (D-ORC-008, owner decision D157), as it is sent:
// tests/quality_loop/test_d_orc_008_refusal.py pins the same wording on the service side.
const unheld =
  "assumptions.cp3c: this run cannot enforce the pinned repricing step-up: the Refinancing & LME " +
  "report is not checked against the pin. Untick Pin Refinancing & LME under Scenario assumptions " +
  "(in a context file, set this entry to null) and try again.";
const absent =
  "assumptions.cp2a: this run does not include Downside, so it cannot enforce the pinned " +
  "downside scenarios. Untick Pin Downside under Scenario assumptions (in a context file, set " +
  "this entry to null) and try again.";

test("a refused pin reads under its assumption group and lands on that section", () => {
  const [first, second] = refusalProblems(`${absent}; ${unheld}`, ["CP-3C"]);
  expect(first?.line).toBe(
    `Scenario assumptions · Downside: ${absent.slice("assumptions.cp2a: ".length)}`,
  );
  expect(first?.field).toBeUndefined(); // the run has no Downside control; the line still shows
  expect(second?.line).toBe(
    `Scenario assumptions · Refinancing & LME: ${unheld.slice("assumptions.cp3c: ".length)}`,
  );
  expect(second?.field).toBe("assumptions");
});
