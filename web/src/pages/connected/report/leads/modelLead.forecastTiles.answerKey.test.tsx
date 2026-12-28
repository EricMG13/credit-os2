// Answer key T6 forecast tiles (Northbridge proof handoff CP-2G), coordinator ruling 2026-12-02.
// Written values (proof/handoffs/CP-2G.md, Coverage data, Base case): net leverage FY2026E 1.23 (line 211),
// FY2027E 0.75 (line 215); interest cover FY2026E 8.75 (line 212), FY2027E 10.26 (line 216).
// The run writes no FY2025 net leverage or interest cover; line 82 holds only FY2025 inputs (debt 600, cash 100,
// EBITDA 300, interest 36). Delivery adds no analysis, so no base is derived: per §1.7.1 "No prior, no badge",
// these tiles draw no badge (no [data-tone] element).
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { leadProps } from "./lead.fixture";
import { ModelLead } from "./modelLead";
import { proofHandoff } from "./proof.fixture";

afterEach(cleanup);

function tileOf(label: string, value: string): HTMLElement {
  const labelEl = screen.getByText(label);
  let node: HTMLElement | null = labelEl;
  while (node && !node.textContent.includes(value)) node = node.parentElement;
  if (!node) throw new Error(`no ancestor of "${label}" holds "${value}"`);
  return node;
}

function renderLead(): void {
  render(<ModelLead {...leadProps(proofHandoff("CP-2G"))} />);
}

it("Net leverage, highest forecast year: 1.23x, FY26E, no badge", () => {
  renderLead();
  const tile = tileOf("Net leverage, highest forecast year", "1.23x");
  expect(tile).toHaveTextContent("FY26E");
  expect(tile.querySelector("[data-tone]")).toBeNull();
});

it("Net leverage, FY27E: 0.75x, no badge", () => {
  renderLead();
  const tile = tileOf("Net leverage, FY27E", "0.75x");
  expect(tile.querySelector("[data-tone]")).toBeNull();
});

it("Interest cover, lowest forecast year: 8.75x, FY26E, no badge", () => {
  renderLead();
  const tile = tileOf("Interest cover, lowest forecast year", "8.75x");
  expect(tile).toHaveTextContent("FY26E");
  expect(tile.querySelector("[data-tone]")).toBeNull();
});

it("draws no element whose whole text is Funding gap", () => {
  renderLead();
  expect(screen.queryByText(/^Funding gap$/)).toBeNull();
});
