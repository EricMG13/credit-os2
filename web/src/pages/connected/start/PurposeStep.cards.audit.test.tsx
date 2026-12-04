/** S3.3 answer key (SPEC-targets.md ST-038 and ST-051): E-ST-11 card note, E-ST-12 card layout. */
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { CustomPicker } from "./CustomPicker";
import type { IntakeView } from "./intake";
import { PurposeFields } from "./PurposeStep";

afterEach(cleanup);

const base = {
  caps: { custom: "50" },
  run: { pathway: "custom", run_type: "research", case_kind: "synthetic" },
  earnings: false,
  level: "advanced",
  effort: "balanced",
  modules: ["CP-0", "CP-1", "CP-4", "CP-4B"],
  busy: undefined,
  changePathway: () => undefined,
  changePurpose: () => undefined,
  changeRun: () => undefined,
  changeLevel: () => undefined,
  chooseModules: () => undefined,
};

it("E-ST-11: the Custom card note lists the four documented cases with issuer, date and files", () => {
  render(<PurposeFields view={{ ...base, synthetic: true } as unknown as IntakeView} />);
  const note = screen.getByRole("list", { name: "Custom selection walkthroughs" });
  const text = (name: string) =>
    within(note).getByText(new RegExp(`^${name}`), { selector: "li" }).textContent;
  expect(text("Structural priority")).toBe(
    "Structural priority: Northbridge Synthetic Group, 2025-03-31; northbridge-filing.txt and northbridge-credit-agreement.txt, the agreement marked executed.",
  );
  expect(text("Ratings & triggers")).toBe(
    "Ratings & triggers: Example Synthetic Group, 2025-04-30; northbridge-filing.txt only, no legal documents.",
  );
  expect(text("Market-implied risk")).toBe(
    "Market-implied risk: Example Synthetic Group, 2025-04-30; northbridge-filing.txt only, no legal documents.",
  );
  expect(text("Recovery & fulcrum")).toBe(
    "Recovery & fulcrum: Northbridge Synthetic Group, 2025-04-30; northbridge-filing.txt, northbridge-credit-agreement.txt (marked executed) and northbridge-restructuring-notice.txt.",
  );
});

it("E-ST-11: no walkthrough note off the synthetic server", () => {
  render(<PurposeFields view={{ ...base, synthetic: false } as unknown as IntakeView} />);
  expect(screen.queryByRole("list", { name: "Custom selection walkthroughs" })).toBeNull();
});

it("E-ST-12: module cards keep their own height when a neighbour expands", () => {
  render(<CustomPicker view={{ ...base, synthetic: true } as unknown as IntakeView} />);
  const grid = screen.getAllByRole("listitem")[0]?.parentElement;
  expect(grid?.className).toContain("items-start");
});

it("E-ST-11: the general synthetic note agrees with the four-case list", () => {
  render(<PurposeFields view={{ ...base, synthetic: true } as unknown as IntakeView} />);
  expect(document.body.textContent).not.toContain("covers only");
  expect(document.body.textContent).toContain(
    "The Custom selection walkthroughs cover four documented first runs: Structural priority, Ratings & triggers, Market-implied risk, and Recovery & fulcrum",
  );
});
