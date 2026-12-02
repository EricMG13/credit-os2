// Answer key T6 (Northbridge proof handoff CP-1): the change badges on the Financial foundation tiles.
// Expected values are worked by hand from proof/handoffs/CP-1.md (e.g. 2.80 - 3.75 = -0.95), not from the build.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { leadProps } from "../lead.fixture";
import { proofHandoff } from "../proof.fixture";
import { FoundationLead } from "./Foundation";

afterEach(cleanup);

function page() {
  return render(<FoundationLead {...leadProps(proofHandoff("CP-1"))} />);
}

function badge(text: string): HTMLElement {
  const element = screen.getByText(text);
  const root = element.closest<HTMLElement>("[data-tone]");
  if (!root) throw new Error(`"${text}" is drawn but is not a badge (no data-tone)`);
  return root;
}

function arrow(root: HTMLElement) {
  return root.querySelector("[data-arrow]")?.getAttribute("data-arrow") ?? null;
}

function expectBadge(text: string, tone: string | null, arrowDirection: "up" | "down") {
  page();
  const root = badge(text);
  if (tone !== null) expect(root).toHaveAttribute("data-tone", tone);
  expect(arrow(root)).toBe(arrowDirection);
}

it("total leverage draws 2.80x with a better, down badge in its FY24 tile", () => {
  const { container } = page();
  expect(screen.getAllByText("2.80x").length).toBeGreaterThan(0);
  const root = badge("–0.95x YoY");
  expect(root).toHaveAttribute("data-tone", "better");
  expect(arrow(root)).toBe("down");
  let tile: HTMLElement | null = root.parentElement;
  while (tile && !tile.textContent.includes("2.80x")) tile = tile.parentElement;
  if (!tile) throw new Error("No tile holds 2.80x with the badge");
  expect(container.contains(tile)).toBe(true);
  expect(tile.textContent).toContain("FY24");
});

it("net leverage: –0.75x YoY, better, down", () => {
  expectBadge("–0.75x YoY", "better", "down");
});

it("interest cover: +0.80x YoY, better, up", () => {
  expectBadge("+0.80x YoY", "better", "up");
});

it("cash: –8.3% YoY, grey (no direction), down", () => {
  expectBadge("–8.3% YoY", "none", "down");
});

it("gross debt: –6.7% YoY, down; the tone is only recorded (O-10)", () => {
  page();
  const root = badge("–6.7% YoY");
  expect(arrow(root)).toBe("down");
  console.info(`gross debt badge tone observed: ${String(root.getAttribute("data-tone"))}`);
});

it("revenue: +7.1% YoY, better, up", () => {
  expectBadge("+7.1% YoY", "better", "up");
});

it("EBITDA (Reported): +25.0% YoY, grey, up", () => {
  expectBadge("+25.0% YoY", "none", "up");
});

it("Adjusted EBITDA FY24 is not supplied: no badge in its row", () => {
  const { container } = page();
  // The page draws Adjusted EBITDA (FY2023 410, FY2024 not supplied) in Earnings and debt.
  const rows = [...container.querySelectorAll("tr")].filter((row) =>
    row.textContent.startsWith("Adjusted EBITDA"),
  );
  expect(rows.length).toBeGreaterThan(0);
  for (const row of rows) expect(row.querySelector("[data-tone]")).toBeNull();
  const tiles = [...container.querySelectorAll("*")]
    .filter((el) => /^Adjusted EBITDA/.test(el.textContent))
    .filter((el) => el.querySelectorAll("[data-tone]").length > 0 && el.textContent.length < 120);
  expect(tiles).toEqual([]);
});

it("draws none of the retired wording or marks", () => {
  const { container } = page();
  expect(container.textContent).not.toMatch(/up, better|down, worse/);
  const whole = [...container.querySelectorAll("*")].filter((el) => el.textContent === "Better");
  expect(whole).toEqual([]);
  expect(container.textContent).not.toContain("from 3.75x in FY2023");
  expect(container.querySelector("[data-margin-change-bar]")).toBeNull();
});
