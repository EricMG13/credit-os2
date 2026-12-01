// Answer key S3-T4a, ruling G-13 (Legal & covenants, CP-4; CP-1 "Chart data: debt stack" and
// "Net debt data"). Northbridge synthetic run, as of 2025-03-31. Visible text and roles only; the
// implementer does not edit this file.
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { northbridge, reachable, renderModulePage, textOf } from "./answerKey.fixture";

afterEach(cleanup);

const page = () =>
  renderModulePage("CP-4", "Legal & covenants", northbridge("CP-4"), [northbridge("CP-1")]);

function structureCard() {
  page();
  return screen.getByRole("region", { name: "Structure" });
}

const rowOf = (card: HTMLElement, label: RegExp) => {
  const row = within(card)
    .getAllByRole("row")
    .find((candidate) => label.test(textOf(candidate)));
  expect(row, `a ladder row matching ${label.source}`).toBeDefined();
  return row as HTMLElement;
};

const follows = (earlier: Element, later: Element) =>
  (earlier.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;

describe("G-13 Structure card", () => {
  it("G-13 one card: exactly one region titled Structure", () => {
    page();
    expect(screen.getAllByRole("region", { name: "Structure" })).toHaveLength(1);
  });

  it("G-13 no old cards: no heading or region titled Legal entities or Intercreditor", () => {
    page();
    const old = { name: /^(Legal entities|Intercreditor)$/ };
    expect(screen.queryAllByRole("heading", old)).toHaveLength(0);
    expect(screen.queryAllByRole("region", old)).toHaveLength(0);
  });

  it("G-13 chain: Synthetic A before Synthetic B, joined by Ownership and Payment rank", () => {
    const card = structureCard();
    const first = within(card).getAllByText("Synthetic A")[0] as HTMLElement;
    const second = within(card).getAllByText("Synthetic B")[0] as HTMLElement;
    expect(follows(first, second)).toBe(true);
    expect(within(card).getAllByText(/Ownership/).length).toBeGreaterThan(0);
    expect(within(card).getAllByText(/Payment rank/).length).toBeGreaterThan(0);
  });

  it("G-13 no Guarantee text in the card", () => {
    expect(textOf(structureCard())).not.toMatch(/Guarantee/i);
  });

  it("G-13 ladder: Cash ($275m) and Net debt $1,125m", () => {
    const card = structureCard();
    expect(textOf(rowOf(card, /^Cash/))).toContain("($275m)");
    expect(textOf(rowOf(card, /^Net debt/))).toContain("$1,125m");
  });

  it("G-13 ladder: Senior secured term loan $1,200m, cumulative 2.40x, under Secured", () => {
    const card = structureCard();
    const row = rowOf(card, /^Senior secured term loan/);
    expect(textOf(row)).toContain("$1,200m");
    expect(textOf(row)).toContain("2.40x");
    expect(follows(within(card).getAllByText(/^Secured$/)[0] as HTMLElement, row)).toBe(true);
  });

  it("G-13 ladder: Senior notes $800m, cumulative 4.00x, under Unsecured", () => {
    const card = structureCard();
    const row = rowOf(card, /^Senior notes/);
    expect(textOf(row)).toContain("$800m");
    expect(textOf(row)).toContain("4.00x");
    expect(follows(within(card).getAllByText(/^Unsecured$/)[0] as HTMLElement, row)).toBe(true);
  });

  it("G-13 ladder: Subordinated notes shows a dash and the reason 'balance not stated'", () => {
    const row = rowOf(structureCard(), /^Subordinated notes/);
    expect(textOf(row)).toContain("–");
    expect(reachable(row, /balance not stated/i)).toBe(true);
  });

  it("G-13 no Subordinated heading", () => {
    page();
    expect(screen.queryAllByRole("heading", { name: /Subordinated/ })).toHaveLength(0);
  });

  it("G-13 no equity: no Equity, EV or % EV row, column or placeholder", () => {
    expect(textOf(structureCard())).not.toMatch(/\bEquity\b|\bEV\b|% EV/);
  });

  it.todo("G-13 no white box round an entity (browser)");
});
