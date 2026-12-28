// Answer key T6 (Northbridge proof handoff CP-1): the change badges on the Financial foundation tiles.
// Expected values are worked by hand from proof/handoffs/CP-1.md (e.g. 2.80 - 3.75 = -0.95), not from the build.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Modules } from "../../Modules";
import { leadProps } from "../lead.fixture";
import { proofHandoff } from "../proof.fixture";

afterEach(cleanup);

function page() {
  // The gauge strip is drawn on the Financial foundation module page, so render that page.
  const entry = proofHandoff("CP-1");
  const { snapshot, run, view } = leadProps(entry);
  return render(
    <Modules
      view={{
        ...view,
        modules: [
          { id: "CP-1", name: "Financial foundation", state: "Delivered", outputs: [entry] },
        ],
      }}
      run={run}
      snapshot={{ ...snapshot, chips: {} }}
    />,
  );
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

it("EBITDA (Reported): +25.0% YoY, better, up", () => {
  // C-D6-4
  expectBadge("+25.0% YoY", "better", "up"); // C-D6-4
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

it("draws none of the retired wording or marks in S2's parts of the page", () => {
  const { container } = page();
  // Scoped to the gauge strip tiles, the Earnings and debt card and the Margins/KPIs table.
  // InterestCover.tsx (S3's file, reported for S3) still draws "+0.80x, up, better"; that is out of
  // S2's scope, so the whole page is not searched.
  const region = (label: RegExp) =>
    [...container.querySelectorAll<HTMLElement>("*")]
      .filter((el) => label.test(el.textContent) && el.textContent.length < 4000)
      .at(-1);
  const regions = [/Total leverage/, /Earnings and debt/i].map(region); // G-5, C-S3-7
  expect(screen.queryByRole("region", { name: /Margins/i })).toBeNull(); // G-5, C-S3-7
  for (const part of regions) {
    expect(part).toBeDefined();
    expect(part?.textContent).not.toMatch(/up, better|down, worse/);
    expect(part?.textContent).not.toContain("from 3.75x in FY2023");
    expect(part?.querySelector("[data-margin-change-bar]")).toBeNull();
  }
  const whole = [...container.querySelectorAll("*")].filter((el) => el.textContent === "Better");
  expect(whole).toEqual([]);
  expect(container.textContent).not.toContain("from 3.75x in FY2023");
  expect(container.querySelector("[data-margin-change-bar]")).toBeNull();
});
