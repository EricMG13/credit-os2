// Controller answer key re-keyed under docs/rulings/2026-12-08-shaped-credit-narrative.md (amends
// D-34 & G-4): Bottom line and Key findings leads AND supporting text draw openly (no Read more).
import { cleanup, render, screen, within } from "@testing-library/react";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, expect, it } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { fixtureEntry } from "./leads/markdown.fixture";
import { Modules } from "./Modules";

afterEach(cleanup);

const CP5 = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../../../../../proof/handoffs/CP-5.md",
);

function page() {
  const entry = fixtureEntry("CP-5", CP5);
  const view = {
    entries: [entry],
    modules: [{ id: "CP-5", name: "Evidence validation", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  const run = { folder: "r", issuer: "Issuer", asOf: "2026-10-31", pathway: null } as PublishedRun;
  render(<Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module="CP-5" />);
  return {
    header: screen.getByRole("region", { name: "Evidence validation" }),
    findings: screen.getByRole("region", { name: "Findings" }),
  };
}

const LEAD = "Interest cover is thin at 3.1x";
const FULL = "The synthetic issuer's cover is thin at 3.1x.";

it("draws Bottom line and Key findings leads open", () => {
  const { header, findings } = page();
  expect(within(header).getByText("One item was observed")).toBeVisible();
  expect(within(findings).getByText(LEAD)).toBeVisible();
});

it("numbers the key finding leads", () => {
  const li = within(page().findings).getByText(LEAD).closest("li");
  expect(li).not.toBeNull();
  expect(li?.closest("ol")).not.toBeNull();
  expect((li?.textContent ?? "").trim().startsWith("1.")).toBe(true);
});

it("gives each lead its source icon", () => {
  const { header, findings } = page();
  // Re-keyed under 2026-12-08 ruling: Bottom line renders open in .cs-mod-bottom-line (not <ol><li>),
  // while Key findings stay in numbered <li> items; each carries its single trace control.
  const bottomHost = within(header)
    .getByText("One item was observed")
    .closest(".cs-mod-bottom-line, li");
  expect(bottomHost).not.toBeNull();
  expect(
    bottomHost?.querySelector("[aria-haspopup='dialog'], [aria-disabled='true']"),
  ).not.toBeNull();
  const findingLi = within(findings).getByText(LEAD).closest("li");
  expect(findingLi).not.toBeNull();
  expect(
    findingLi?.querySelector("[aria-haspopup='dialog'], [aria-disabled='true']"),
  ).not.toBeNull();
});

it("draws the full supporting paragraph openly under its lead with no Read more collapse", () => {
  const { findings } = page();
  const item = within(findings).getByText(LEAD).closest("li");
  expect(item).not.toBeNull();
  const own = within(item as HTMLElement);
  expect(own.getByText(FULL)).toBeVisible();
  expect(own.queryByRole("button", { name: "Read more" })).toBeNull();
});

it("draws no lead of its own", () => {
  const { header } = page();
  expect(within(header).getAllByText(/^One item was observed$/)).toHaveLength(1);
  expect(within(header).queryByRole("heading", { name: "One item was observed" })).toBeNull();
});
