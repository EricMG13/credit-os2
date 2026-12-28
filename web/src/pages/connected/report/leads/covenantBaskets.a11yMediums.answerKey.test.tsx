// Answer key M1 (covenantBaskets) of the 2026-12-19 a11y Mediums (spec v2): a dash cell in the
// baskets table draws the dash aria-hidden and Value not available as sr-only text; no role-less
// span carries aria-label. The typed table is the one covenantBaskets.ql-F-WRP1-050.test.tsx draws.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { entry, section, table } from "../overview/rows.fixture";
import { modulePage } from "./lead.page";

afterEach(cleanup);

const TYPED = section(
  "Covenant baskets",
  10,
  table(
    12,
    ["Basket", "Type", "Floor", "Share of EBITDA", "Ratio test", "Estimated Capacity", "Usage"],
    [
      [
        "General debt basket",
        "Grower",
        "–",
        "10%",
        "Secured leverage at or below 4.75x",
        "0 USD million",
        "USD 50 millions not allocated to this basket",
      ],
    ],
  ),
);

function basketRow() {
  const findings = { heading: "Findings", level: 2, line: 1, blocks: [] };
  render(modulePage(entry("CP-4", [], [findings, TYPED]), "CP-4", "Legal & covenants"));
  const baskets = within(screen.getByRole("region", { name: "Baskets and capacity" }));
  return baskets.getByRole("row", { name: /General debt basket/ });
}

it("M1 a dash cell draws an aria-hidden dash and Value not available as sr-only text", () => {
  const row = basketRow();
  const dashes = [...row.querySelectorAll("span")].filter((span) => span.textContent === "–");
  expect(dashes.length).toBeGreaterThan(0);
  for (const dash of dashes) expect(dash).toHaveAttribute("aria-hidden", "true");
  expect(within(row).getByText("Value not available")).toHaveClass("sr-only");
});

it("M1 no role-less span in the baskets row carries aria-label", () => {
  const row = basketRow();
  expect(row.querySelectorAll("span[aria-label]:not([role])")).toHaveLength(0);
});
