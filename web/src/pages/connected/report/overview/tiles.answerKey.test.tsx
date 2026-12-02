// Answer key T6 (Northbridge proof handoffs CP-1 and CP-4): the Overview credit gauges.
// Undrawn 450 to 400 is -11.1%, worked by hand from proof/handoffs/CP-1.md.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { proofHandoff } from "../leads/proof.fixture";
import { OverviewCreditGauges } from "./OverviewCreditGauges";
import { rowProps } from "./rows.fixture";

afterEach(cleanup);

function gauges() {
  return render(
    <OverviewCreditGauges {...rowProps([proofHandoff("CP-1"), proofHandoff("CP-4")])} />,
  );
}

it("undrawn facilities: –11.1% YoY, worse, down", () => {
  gauges();
  const root = screen.getByText("–11.1% YoY").closest<HTMLElement>("[data-tone]");
  if (!root) throw new Error("–11.1% YoY is drawn but is not a badge (no data-tone)");
  expect(root).toHaveAttribute("data-tone", "worse");
  expect(root.querySelector("[data-arrow]")).toHaveAttribute("data-arrow", "down");
});

it("the gross leverage tile draws its value with no Warm/Hot word and no tint", () => {
  const { container } = gauges();
  const tile = screen.getByText("Gross leverage", { selector: "dt" }).parentElement;
  if (!tile) throw new Error("No Gross leverage tile");
  expect(tile.textContent).toMatch(/\d\.\d\dx/);
  const words = [...container.querySelectorAll("*")].filter((el) =>
    /^(Warm|Hot)$/.test(el.textContent),
  );
  expect(words).toEqual([]);
  for (const el of [tile, ...tile.querySelectorAll("*")])
    expect(el.getAttribute("class") ?? "").not.toMatch(/bg-pastel-.*-fill|tint/);
});

it("the tightest covenant is its own element and reads – when no current ratio is supplied", () => {
  const { container } = gauges();
  const covenant = container.querySelector("[data-covenant]");
  expect(covenant).not.toBeNull();
  expect(covenant?.textContent).toContain("–");
});
