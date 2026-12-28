// Answer key S3-T4a, ruling G-14 (Rates, FX & hedging, CP-2E "Interest rate shock", "T2F.3 - Hedge
// schedule", "T2F.4"). Northbridge synthetic run, as of 2025-03-31. Visible text and roles only;
// the implementer does not edit this file.
import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { cellsOf, northbridge, reachable, renderModulePage, textOf } from "./answerKey.fixture";

afterEach(cleanup);

const page = () => renderModulePage("CP-2E", "Rates, FX & hedging", northbridge("CP-2E"));
const pageText = () => textOf(page().container);

describe("G-14 rate shock", () => {
  it("G-14 +100 bp: bars $8m (before hedges) and $5m (after hedges)", () => {
    expect(pageText()).toMatch(/\+100 bp\s*Before hedges\s*\$8m\s*After hedges\s*\$5m/);
  });

  it("G-14 +100 bp: badge '–37.5% vs before hedges'", () => {
    page();
    expect(screen.getAllByText(/[–−-]37\.5% vs before hedges/)).toHaveLength(1);
  });

  it("G-14 +200 bp: one bar $16m before hedges, no after bar", () => {
    const text = pageText();
    const after = text.slice(text.indexOf("+200 bp"));
    expect(after).toMatch(/Before hedges\s*\$16m/);
    expect(after).not.toMatch(/After hedges\s*\$/);
  });

  it("G-14 +200 bp: the gap reason 'no hedge sensitivity retained' is reachable", () => {
    const { container } = page();
    expect(reachable(container, /no hedge sensitivity retained/i)).toBe(true);
  });

  it("G-14 +200 bp: no badge after the +200 bp group's label", () => {
    const text = pageText();
    expect(text.slice(text.indexOf("+200 bp"))).not.toMatch(/vs before hedges/);
  });

  it("G-14 badge colour (O-10): '–37.5% vs before hedges' is better (green) with a down arrow", () => {
    const { container } = page();
    // The innermost element carrying a tone around the figure: the badge itself, not a wrapper.
    const badge = [...container.querySelectorAll("[data-tone]")].find(
      (node) => /37\.5%/.test(node.textContent) && node.querySelector("[data-tone]") === null,
    );
    expect(badge, "the badge drawn for –37.5% vs before hedges").toBeDefined();
    expect(badge).toHaveAttribute("data-tone", "better");
    expect(badge?.querySelector('[data-arrow="down"]')).not.toBeNull();
  });
});

describe("G-14 split bar", () => {
  it("G-14 split: Hedged $300m and Unhedged $500m · 62.5%", () => {
    const text = pageText();
    expect(text).toMatch(/Hedged\s*\$300m/);
    expect(text).toMatch(/Unhedged\s*\$500m\s*·\s*62\.5%/);
  });

  it("G-14 split: no hedged share drawn, no 37.5% next to Hedged", () => {
    expect(pageText()).not.toMatch(/Hedged\s*\$300m[^A-Za-z]{0,12}37\.5%/);
  });
});

describe("G-14 hedge terms and absent figures", () => {
  it("G-14 hedge terms: the row Rate swap | $300m | Illustrative USD floating debt | 4.00% | 2026 shows with no click", () => {
    page();
    const rows = screen.getAllByRole("row").map((row) => cellsOf(row).join(" | "));
    expect(
      rows.some((row) =>
        /Rate swap.*\$300m.*Illustrative USD floating debt.*4\.00%.*2026/.test(row),
      ),
    ).toBe(true);
  });

  it("G-14 hedge terms: a Notional column (O-11)", () => {
    page();
    expect(screen.getAllByRole("columnheader", { name: /Notional/ }).length).toBeGreaterThanOrEqual(
      1,
    );
  });

  it("G-14 no card titled All-in cover", () => {
    page();
    expect(screen.queryAllByRole("region", { name: "All-in cover" })).toHaveLength(0);
    expect(screen.queryAllByRole("heading", { name: "All-in cover" })).toHaveLength(0);
  });

  it("G-14 no card titled Foreign-currency share", () => {
    page();
    expect(screen.queryAllByRole("region", { name: "Foreign-currency share" })).toHaveLength(0);
    expect(screen.queryAllByRole("heading", { name: "Foreign-currency share" })).toHaveLength(0);
  });
});
