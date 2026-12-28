// Answer key S3-T4a/T4b, rulings G-13 and O-9 (Legal & covenants, CP-4; CP-1 "Chart data: debt stack" and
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

  it("G-13 card figures: the Structure card draws none of Financial foundation's amounts", () => {
    expect(textOf(structureCard())).not.toMatch(/\$1,200m|\$800m|\$275m|\$1,125m|2\.40x|4\.00x/);
  });

  it("G-13 own items: the Structure card draws Legal & covenants' own Capital structure section as written", () => {
    const card = structureCard();
    const item = within(card)
      .queryAllByRole("row")
      .concat(within(card).queryAllByRole("listitem"))
      .find((candidate) => /Observed\s*1\b/.test(textOf(candidate)));
    expect(item, "a row or item holding Observed and 1").toBeDefined();
  });

  it("G-13 link to the ladder: one link to the capital structure on Financial foundation", () => {
    const links = within(structureCard()).getAllByRole("link", { name: /Financial foundation/ });
    expect(links).toHaveLength(1);
    expect(links[0]?.getAttribute("href")).toMatch(/modules\/CP-1/);
  });

  it("G-13 link to the support map: one link to Evidence validation's support and contradiction map", () => {
    renderModulePage("CP-4", "Legal & covenants", northbridge("CP-4"), [
      northbridge("CP-1"),
      northbridge("CP-5"),
    ]);
    const card = screen.getByRole("region", { name: "Structure" });
    const links = within(card).getAllByRole("link", {
      name: /support and contradiction/i,
    });
    expect(links).toHaveLength(1);
    expect(links[0]?.getAttribute("href")).toMatch(/modules\/CP-5/);
  });

  it("G-13 no equity on the card: no Equity, EV or % EV text in the Structure card", () => {
    expect(textOf(structureCard())).not.toMatch(/\bEquity\b|\bEV\b|% EV/);
  });

  it.todo("G-13 no white box round an entity (browser)");
});

describe("G-13 capital ladder on Financial foundation (O-9)", () => {
  function ladder() {
    renderModulePage("CP-1", "Financial foundation", northbridge("CP-1"), []);
    return screen.getByRole("region", { name: "Capital structure" });
  }

  it("G-13 one debt-stack drawing: the ladder replaces the earlier debt stack item", () => {
    const card = ladder();
    const debtStack = { name: /^Debt stack$/i };
    expect(screen.queryAllByRole("region", debtStack)).toHaveLength(0);
    expect(screen.queryAllByRole("heading", debtStack)).toHaveLength(0);
    const outside = screen.getAllByText(/\$1,200m/).filter((node) => !card.contains(node));
    expect(outside).toHaveLength(0);
  });

  it("G-13 ladder: Cash ($275m) and Net debt $1,125m", () => {
    const card = ladder();
    expect(textOf(rowOf(card, /^Cash/))).toContain("($275m)");
    expect(textOf(rowOf(card, /^Net debt/))).toContain("$1,125m");
  });

  it("G-13 ladder: Senior secured term loan $1,200m, cumulative 2.40x, under Secured", () => {
    const card = ladder();
    const row = rowOf(card, /^Senior secured term loan/);
    expect(textOf(row)).toContain("$1,200m");
    expect(textOf(row)).toContain("2.40x");
    expect(follows(within(card).getAllByText(/^Secured$/)[0] as HTMLElement, row)).toBe(true);
  });

  it("G-13 ladder: Senior notes $800m, cumulative 4.00x, under Unsecured", () => {
    const card = ladder();
    const row = rowOf(card, /^Senior notes/);
    expect(textOf(row)).toContain("$800m");
    expect(textOf(row)).toContain("4.00x");
    expect(follows(within(card).getAllByText(/^Unsecured$/)[0] as HTMLElement, row)).toBe(true);
  });

  it("G-13 ladder: Subordinated notes shows a dash and the reason 'balance not stated'", () => {
    const row = rowOf(ladder(), /^Subordinated notes/);
    expect(textOf(row)).toContain("–");
    expect(reachable(row, /balance not stated/i)).toBe(true);
  });

  it("G-13 no Subordinated heading", () => {
    ladder();
    expect(screen.queryAllByRole("heading", { name: /Subordinated/ })).toHaveLength(0);
  });

  it("G-13 no equity: no Equity, EV or % EV row, column or placeholder", () => {
    expect(textOf(ladder())).not.toMatch(/\bEquity\b|\bEV\b|% EV/);
  });
});
