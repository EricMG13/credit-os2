import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { AnalystMark } from "./AnalystMark";
import type { IssuerMark, RunMark } from "./api";

afterEach(cleanup);

const reviewedByA: RunMark = {
  kind: "reviewed",
  initials: "AA",
  name: "Analyst A",
  dashed: false,
  others: 0,
  latestRun: "P2",
};
const noteByBOnP1: RunMark = {
  kind: "note",
  initials: "AB",
  name: "Analyst B",
  dashed: false,
  others: 0,
  latestRun: "P2",
};
const noteByBOnRow: IssuerMark = {
  kind: "note",
  initials: "AB",
  name: "Analyst B",
  dashed: true,
  others: 1,
  has: true,
  needs: false,
};
const nothing: IssuerMark = {
  kind: null,
  initials: null,
  name: null,
  dashed: false,
  others: 0,
  has: false,
  needs: true,
};

it("S0-2: a Reviewed mark is initials in a solid outline, no icon, the name in the label", () => {
  render(<AnalystMark mark={reviewedByA} />);
  const badge = screen.getByRole("img", { name: /Analyst A/u });
  expect(badge).toHaveTextContent("AA");
  expect(badge).toHaveAttribute("data-outline", "solid");
  expect(badge.querySelector("svg")).toBeNull();
  expect(within(badge).queryByText(/^\+/u)).toBeNull();
  expect(badge).toHaveAttribute("title", expect.stringContaining("Analyst A"));
  expect(badge.getAttribute("aria-label")).not.toContain("earlier run");
});

it("S0-4: a note on P1's line is the initials, the speech mark and a solid outline", () => {
  render(<AnalystMark mark={noteByBOnP1} />);
  const badge = screen.getByRole("img", { name: /Analyst B/u });
  expect(badge).toHaveTextContent("AB");
  expect(badge).toHaveAttribute("data-outline", "solid");
  expect(badge.querySelector("svg")).not.toBeNull();
  expect(badge.getAttribute("aria-label")).not.toContain("earlier run");
});

it("S0-4: a note on an older run, on P's row, is dashed, shows +1 and says so in its label", () => {
  render(<AnalystMark mark={noteByBOnRow} />);
  const badge = screen.getByRole("img", { name: /Analyst B/u });
  expect(badge).toHaveTextContent("AB");
  expect(badge).toHaveAttribute("data-outline", "dashed");
  expect(badge.querySelector("svg")).not.toBeNull();
  expect(within(badge).getByText("+1")).toBeVisible();
  expect(badge.getAttribute("aria-label")).toContain("written on an earlier run");
  expect(badge.getAttribute("aria-label")).toMatch(/and 1 other analyst/u);
  expect(badge.getAttribute("title")).toContain("written on an earlier run");
});

it("draws no element for a mark of kind null", () => {
  const { container } = render(<AnalystMark mark={nothing} />);
  expect(container).toBeEmptyDOMElement();
});
