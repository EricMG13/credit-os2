// Answer key T6 (Northbridge proof handoff CP-1B): change badges on Earnings changes.
// Expected values worked by hand from proof/handoffs/CP-1B.md (19.5% to 21.0% = +150bps; 2,100 to 2,250 = +7.1%).
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { EarningsDeltaLead } from "./earningsDelta";
import { leadProps } from "./lead.fixture";
import { proofHandoff } from "./proof.fixture";

afterEach(cleanup);

function page() {
  return render(<EarningsDeltaLead {...leadProps(proofHandoff("CP-1B"))} />);
}

function badge(text: string): HTMLElement {
  const root = screen.getByText(text).closest<HTMLElement>("[data-tone]");
  if (!root) throw new Error(`"${text}" is drawn but is not a badge (no data-tone)`);
  return root;
}

it("EBITDA margin: +150bps YoY, grey (O-10), up", () => {
  page();
  const root = badge("+150bps YoY");
  expect(root).toHaveAttribute("data-tone", "none");
  expect(root.querySelector("[data-arrow]")).toHaveAttribute("data-arrow", "up");
});

it("revenue: +7.1% YoY, better, up", () => {
  page();
  const root = badge("+7.1% YoY");
  expect(root).toHaveAttribute("data-tone", "better");
  expect(root.querySelector("[data-arrow]")).toHaveAttribute("data-arrow", "up");
});

it("draws no retired wording", () => {
  const { container } = page();
  expect(container.textContent).not.toMatch(/up, better|down, worse/);
  const whole = [...container.querySelectorAll("*")].filter((el) => el.textContent === "+150");
  expect(whole).toEqual([]);
});
