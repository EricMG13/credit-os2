// C-S2-T: the Overview credit-gauge strip reads CP-1 through the module page's reader.
import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { markdownHandoff } from "../leads/lead.fixture";
import { gaugeGapRows } from "./creditGaugeData";
import { OverviewCreditGauges } from "./OverviewCreditGauges";
import { rowProps } from "./rows.fixture";

const proof = readFileSync(
  path.resolve(import.meta.dirname, "../../../../../../proof/handoffs/CP-1.md"),
  "utf8",
);
const TYPED_NET = "| net leverage | FY2024 | 2.25 | x | Leverage table |";
const NET_GAP = "Not supplied: net leverage is not stated for FY2024";
const COVERAGE_ONLY = (markdown: string) =>
  markdown.replace(/### Chart data: (leverage|interest cover|liquidity)\n/g, "### Former $1\n");

const handoff = (markdown: string) => markdownHandoff("CP-1", markdown);
const strip = (markdown: string) => {
  const entry = handoff(markdown);
  const { container } = render(<OverviewCreditGauges {...rowProps([entry])} />);
  return { entry, container };
};
function tile(label: string) {
  const parent = screen.getByText(label).closest(".grid > *");
  if (!(parent instanceof HTMLElement)) throw new Error(`No tile for ${label}`);
  return within(parent);
}

afterEach(cleanup);

describe("one figure, one reader", () => {
  it("(a) draws no Net leverage tile where Coverage data says it is not supplied, and counts the gap once", () => {
    expect(proof).toContain(TYPED_NET);
    const markdown = proof.replace(
      TYPED_NET,
      `| net leverage | FY2024 | ${NET_GAP} | x | Leverage table |`,
    );
    const { entry, container } = strip(markdown);
    expect(screen.queryByText("Net leverage")).toBeNull();
    expect(container.textContent).not.toContain("2.25x");
    const reasons = gaugeGapRows(entry).filter(
      ({ reason }) => reason === `Net leverage: ${NET_GAP}`,
    );
    expect(reasons).toHaveLength(1);
    expect(gaugeGapRows(entry)).toHaveLength(1);
  });

  it("(b) draws the four tiles from Coverage data alone, as the module page does", () => {
    const { entry } = strip(COVERAGE_ONLY(proof));
    expect(tile("Gross leverage").getByText("2.80x")).toBeVisible();
    expect(tile("Net leverage").getByText("2.25x")).toBeVisible();
    expect(tile("Interest cover").getByText("4.00x")).toBeVisible();
    expect(tile("Liquidity").getByText("$275m")).toBeVisible();
    expect(tile("Undrawn facilities").getByText("$400m")).toBeVisible();
    expect(gaugeGapRows(entry)).toEqual([]);
  });

  it("(c) shows the basis tag and pro forma of the Coverage row actually read", () => {
    // The chart tables write "Synthetic." (no tag, no pro forma); only Coverage data writes these.
    const markdown = proof
      .replace(
        "| gross leverage | FY2024 | 2.80 | x | Leverage table |",
        "| gross leverage | FY2024 | 2.80 | x | Adjusted EBITDA |",
      )
      .replace(
        TYPED_NET,
        "| net leverage | FY2024 | 2.25 | x | Reported EBITDA; net figure before dividend (pro forma 2.10) |",
      );
    expect(markdown).not.toBe(proof);
    strip(markdown);
    // Controller amendment: the frozen MetricTile draws "<period> · <basis tag>" in one span.
    expect(tile("Gross leverage").getByText(/^\S+ · Adjusted$/)).toBeVisible();
    const net = tile("Net leverage");
    expect(net.getByText(/^\S+ · Reported$/)).toBeVisible();
    expect(net.getByText(/PF 2\.10x/)).toBeVisible();
    expect(tile("Interest cover").queryByText(/PF/)).toBeNull();
  });

  it("(d) draws the unchanged proof handoff as it does today", () => {
    const { container } = strip(proof);
    expect(tile("Gross leverage").getByText("2.80x")).toBeVisible();
    expect(tile("Net leverage").getByText("2.25x")).toBeVisible();
    expect(tile("Interest cover").getByText("4.00x")).toBeVisible();
    expect(tile("Liquidity").getByText("$275m")).toBeVisible();
    expect(tile("Undrawn facilities").getByText("$400m")).toBeVisible();
    expect(container.textContent).not.toContain("PF");
  });
});
