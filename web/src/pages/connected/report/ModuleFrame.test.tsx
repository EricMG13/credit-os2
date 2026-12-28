import { cleanup, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, expect, it } from "vitest";
import { fixtureEntry } from "./leads/markdown.fixture";
import { ModuleFindings, NextModule } from "./ModuleFrame";

const css = readFileSync(
  path.resolve(import.meta.dirname, "../../../styles/clean-sheet-report.css"),
  "utf8",
);

afterEach(cleanup);

it("draws no next-module link after the last module", () => {
  const { container } = render(
    <NextModule next={undefined} href={(id) => `#modules/${id}`} wide={false} />,
  );
  expect(container).toBeEmptyDOMElement();
});

it("states the next module's stage, place and state", () => {
  render(
    <NextModule
      next={{ id: "CP-4", name: "Legal & covenants", state: "Not assessable" }}
      href={(id) => `#modules/${id}`}
      wide={false}
    />,
  );
  const link = screen.getByRole("link", { name: "Next module: Legal & covenants" });
  expect(link).toHaveAttribute("href", "#modules/CP-4");
  expect(link).toHaveTextContent("Structure and market · stage 4 of 5 · Not assessable");
});

it("keeps the contrary evidence heading on one line in the alternate findings layout", () => {
  const heading = "Contrary evidence and what would change the view";
  const entry = fixtureEntry(
    "CP-5",
    path.resolve(import.meta.dirname, "../../../../../proof/handoffs/CP-5.md"),
  );
  render(
    <ModuleFindings hollow={{}} missing={["Key findings", heading]} entry={entry} folder="r" />,
  );
  expect(
    screen.getByRole("heading", { name: heading }).querySelector(".whitespace-nowrap"),
  ).toHaveTextContent(heading);
});

it.each([
  [5, "(width >= 34rem) and (width < 56rem)", 6],
  [5, "(width >= 56rem)", 5],
  [6, "(width >= 34rem) and (width < 67rem)", 3],
  [6, "(width >= 67rem)", 6],
])("balances %i credit gauges at %s", (count, query, columns) => {
  expect(css.replace(/\s+/g, " ")).toContain(
    `@container ${query} { .cs-credit-gauges:has(> :nth-child(${String(count)}):last-child) { grid-template-columns: repeat(${String(columns)}, minmax(0, 1fr));`,
  );
});

it("separates adjacent quiet metadata chips with a middot", () => {
  expect(css).toContain(".cs-root .cs-report-chip + .cs-report-chip::before");
  expect(css).not.toContain(".cs-root li + .cs-report-chip::before");
});
