// Expected values are worked by hand from proof/handoffs/CP-1.md (Northbridge): total debt / EBITDA 3.75 -> 2.80
// is -0.95x, net 3.00 -> 2.25 is -0.75x, cover 3.20 -> 4.00 is +0.80x, cash 300 -> 275 is -8.3%.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { leadProps } from "../lead.fixture";
import { proofHandoff } from "../proof.fixture";
import { foundationGauges } from "./Gauges";

afterEach(cleanup);

function strip() {
  return render(foundationGauges(leadProps(proofHandoff("CP-1"))).content);
}

function tileOf(label: string): HTMLElement {
  const tile = screen.getByText(label).closest<HTMLElement>("div.shadow-card");
  if (!tile) throw new Error(`no tile for ${label}`);
  return tile;
}

it.each([
  ["Total leverage", "2.80x", "–0.95x YoY", "better", "down"],
  ["Net leverage", "2.25x", "–0.75x YoY", "better", "down"],
  ["Interest cover", "4.00x", "+0.80x YoY", "better", "up"],
  ["Cash", "$275m", "–8.3% YoY", "none", "down"],
])("%s draws %s in its FY24 tile with the badge %s", (label, value, badge, tone, arrow) => {
  strip();
  const tile = tileOf(label);
  expect(tile).toHaveTextContent(value);
  expect(tile).toHaveTextContent("FY24");
  const root = screen.getByText(badge).closest<HTMLElement>("[data-tone]");
  expect(root).toHaveAttribute("data-tone", tone);
  expect(root?.querySelector("[data-arrow]")).toHaveAttribute("data-arrow", arrow);
  expect(tile.contains(root)).toBe(true);
});

it("draws no retired wording and no tint", () => {
  const { container } = strip();
  expect(container.textContent).not.toMatch(/up, better|down, worse|Warm|Hot/);
});

it("marks by the desk's bands where the report carries them", () => {
  const props = leadProps(proofHandoff("CP-1"));
  const creditBands = { leverage: [2, 2.5], cover: [5, 4.5] };
  render(foundationGauges({ ...props, snapshot: { ...props.snapshot, creditBands } }).content);
  const band = (label: string) =>
    tileOf(label).querySelector("[data-temperature]")?.getAttribute("data-band");
  expect(band("Total leverage")).toBe("2.5x and above: hot band");
  expect(band("Interest cover")).toBe("below 4.5x: hot band");
});
