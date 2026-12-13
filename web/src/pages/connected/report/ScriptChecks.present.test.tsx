import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type {
  PublishedRun,
  ScriptCheckOutcome,
  ScriptCheckRecord,
  Snapshot,
} from "../publishedReport";
import { ReportEvidence } from "./Evidence";

/** AK-16: a presence-only check is drawn as `present`, counted apart from `agreed`. */
function check(status: string, register: string): ScriptCheckOutcome {
  return {
    figure: "columns",
    register,
    row: null,
    status,
    reason: "every declared column is present",
    script: null,
    stated: null,
    recomputed: null,
    recomputedLabel: null,
    tolerance: null,
    unit: null,
  };
}
function recordOf(outcomes: ScriptCheckOutcome[]): ScriptCheckRecord {
  return {
    module: "CP-1",
    attempt: 1,
    response: "a".repeat(64),
    counts: [],
    scripts: [],
    outcomes,
  };
}

afterEach(cleanup);

function show(record: ScriptCheckRecord, target = "checks/CP-1") {
  const run = {
    folder: "run",
    evidence: { scriptChecks: [record], sources: [], unused: [], unrecorded: [], handoffs: [] },
  } as unknown as PublishedRun;
  const snapshot = { workspace: { runs: {} }, chips: {} } as unknown as Snapshot;
  render(
    <ReportEvidence
      snapshot={snapshot}
      run={run}
      entries={[]}
      target={target}
      mode="synthetic"
    />,
  );
}

it("draws a present outcome with its own word, counted apart from agreed and after it", () => {
  const outcomes = ["agreed", "present", "present", "disagreed", "not checked", "noted"].map(
    (status, i) => check(status, `T1.${String(i + 1)}`),
  );
  show(recordOf(outcomes));
  const strip = screen.getByLabelText("Script check outcomes");
  const words = within(strip)
    .getAllByText(/^(agreed|present|disagreed|not checked|noted)$/)
    .map((node) => node.textContent);
  expect(words.slice(0, 2)).toEqual(["agreed", "present"]);
  expect(within(strip).getByText("present").parentElement?.textContent).toContain("2");
  const heading = screen.getByRole("heading", { level: 4, name: /^present · 2$/ });
  expect(heading.closest("details")?.textContent).toContain("T1.2");
  expect(heading.closest("details")?.textContent).not.toContain("agreed");
  // Reading order: present sits after noted and before agreed.
  const order = screen
    .getAllByRole("heading", { level: 4 })
    .map((node) => /^[a-z ]+/.exec(node.textContent)?.[0].trim());
  expect(order.indexOf("noted")).toBeLessThan(order.indexOf("present"));
  expect(order.indexOf("present")).toBeLessThan(order.indexOf("agreed"));
});

it("closes a present group of more than 20 checks, like agreed", () => {
  const many = Array.from({ length: 21 }, (_, i) => check("present", `T9.${String(i)}`));
  show(recordOf(many));
  const heading = screen.getByRole("heading", { level: 4, name: /^present · 21$/ });
  expect(heading.closest("details")?.open).toBe(false);
});

it.each([
  [["agreed", "disagreed", "present", "present"], "1 of 2"],
  [["present", "present"], "None recomputed"],
])("separates column presence from check totals for %j", (statuses, passed) => {
  show(recordOf(statuses.map((status, i) => check(status, `T1.${String(i + 1)}`))), "trust/CP-1");
  const strip = within(screen.getByLabelText("Check totals"));
  expect(strip.getByText("checks passed").parentElement?.textContent).toContain(passed);
  expect(strip.getByText("columns present").nextElementSibling).toHaveTextContent(/^2$/);
});
