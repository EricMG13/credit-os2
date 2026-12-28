import { cleanup, fireEvent, render, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { markdownHandoff } from "./lead.fixture";
import { recoveryPage } from "./recovery.fixture";
import { regionNamed } from "../regionQueries";

afterEach(cleanup);

// Exact stated amounts and fulcrums from the R07 synthetic distress case.
const REGISTER = `## Findings

### Bottom line

Synthetic distress case.

#### T4E.5 Value waterfall

| scenario | entity | available value | priority claim | allocation | residual | currency and scale |
| --- | --- | --- | --- | --- | --- | --- |
| Base | Northbridge Synthetic Group | 750 | Senior secured term loan: 600 | 600 | 150 | USD m |
| Base | Northbridge Synthetic Group | 150 | Senior unsecured notes: 400 | 150 | 0 | USD m |
| Downside | Northbridge Synthetic Group | 450 | Senior secured term loan: 600 | 450 | 0 | USD m |
| Downside | Northbridge Synthetic Group | 0 | Senior unsecured notes: 400 | 0 | 0 | USD m |

#### T4E.6 Fulcrum class

| scenario/EV range | fulcrum class/range |
| --- | --- |
| Base | Senior unsecured notes |
| Downside | Senior secured term loan |
`;

function page(markdown = REGISTER) {
  return render(recoveryPage(markdownHandoff("CP-4C", markdown)));
}

const allocation = () => regionNamed("Value allocation"); // G-6

it("names the written scenario when no case switch is needed", () => {
  page(
    REGISTER.split("\n")
      .filter((line) => !line.startsWith("| Downside |"))
      .join("\n"),
  );
  const box = within(allocation());
  expect(box.getByText("Base · $m")).toBeVisible();
  expect(box.queryByRole("group", { name: "Scenario" })).toBeNull();
});

it("marks the class only in its stated scenario and preserves the written zero", () => {
  page();
  const box = within(allocation());
  const base = within(box.getByRole("list", { name: "Class waterfall" }));
  const [loan, notes] = base.getAllByRole("listitem");
  expect(loan).toHaveTextContent("Allocated $600m");
  expect(notes).toHaveTextContent("Allocated $150m");
  expect(notes).toHaveAttribute("data-fulcrum");
  expect(loan).not.toHaveAttribute("data-fulcrum");
  expect(box.getByRole("link", { name: "Source for fulcrum" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-20$/),
  );
  fireEvent.click(box.getByRole("button", { name: "Downside" }));
  const [stressedLoan, stressedNotes] = within(
    box.getByRole("list", { name: "Class waterfall" }),
  ).getAllByRole("listitem");
  expect(stressedLoan).toHaveTextContent("Allocated $450m");
  expect(stressedNotes).toHaveTextContent("Allocated $0m");
  expect(stressedLoan).toHaveAttribute("data-fulcrum");
  expect(stressedNotes).not.toHaveAttribute("data-fulcrum");
  expect(box.getByRole("link", { name: "Source for fulcrum" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-21$/),
  );
  fireEvent.click(box.getByRole("button", { name: "Table" }));
  expect(box.getAllByRole("cell", { name: "450" })).toHaveLength(2);
  expect(box.queryByRole("cell", { name: "750" })).toBeNull();
});

it.each([
  ["150 | 0 | USD m", "149 | 0 | USD m"],
  ["150 | Senior unsecured notes", "149 | Senior unsecured notes"],
  ["Base | Northbridge Synthetic Group | 150", "Base | Another pool | 150"],
  ["150 | 0 | USD m", "150 | 0 | EUR m"],
  ["150 | 0 | USD m", "Not supplied: pending distribution | 0 | USD m"],
])("withholds geometry if a row changes %s to %s", (original, replacement) => {
  page(REGISTER.replace(original, replacement));
  const box = within(allocation());
  expect(box.getByText(/do not establish a single reconciled waterfall/)).toBeVisible();
  expect(box.queryByRole("list", { name: "Class waterfall" })).toBeNull();
  expect(allocation().querySelector("[data-fulcrum]")).toBeNull();
  fireEvent.click(box.getByRole("button", { name: "Table" }));
  expect(box.getByRole("table")).toBeVisible();
});

it.each([
  ["| Base | Senior unsecured notes |", "| Scenario 1 | Senior unsecured notes |"],
  ["| Base | Senior unsecured notes |", "| Base | Notes tranche |"],
  [
    "| Base | Senior unsecured notes |",
    "| Base | Senior unsecured notes |\n| Base | Senior secured term loan |",
  ],
])("does not infer a fulcrum from the ambiguous register row %s", (original, replacement) => {
  page(REGISTER.replace(original, replacement));
  expect(within(allocation()).getByRole("list", { name: "Class waterfall" })).toBeVisible();
  expect(allocation().querySelector("[data-fulcrum]")).toBeNull();
});
