// Answer key M1 (ModuleRecords) of the 2026-12-19 a11y Mediums (spec v2): a blank card value in a
// wide register at phone width draws an aria-hidden dash and Left blank as sr-only text; no
// role-less span carries aria-label.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RunContext } from "@/pages/library/parts/RunContext";
import type { OutputEntry, Section, Snapshot, Table } from "../publishedReport";
import { sectionTraces } from "../ReportContent";
import { ModuleRecords } from "./ModuleRecords";

afterEach(() => {
  cleanup();
  // @ts-expect-error jsdom has no matchMedia; remove the stub
  delete window.matchMedia;
});

// More than seven columns, with the headings the compact card view picks (Ranking, Principal,
// Coupon or Margin, Maturity). The second row leaves Principal blank.
const HEADERS = [
  "Instrument",
  "Ranking",
  "Principal",
  "Coupon or Margin",
  "Maturity",
  "Currency",
  "Lender",
  "Agent",
  "Security package",
  "Region",
];
const row = (name: string, principal: string, margin: string, maturity: string) => [
  name,
  "First lien",
  principal,
  margin,
  maturity,
  "USD",
  "Bank A",
  "Bank B",
  "All assets",
  "North America",
];
const ROWS = [
  row("Tranche I", "1871", "SOFR + 2.75%", "2028-01-31"),
  row("Tranche J", "", "SOFR + 2.50%", "2031-02-28"),
];
const debt: Table = {
  type: "table",
  line: 21,
  headers: HEADERS,
  rows: ROWS.map((cells, at) => ({ line: 23 + at, cells })),
};
const sections: Section[] = [
  { heading: "Findings", level: 2, line: 1, blocks: [] },
  { heading: "T4.18 Debt instruments", level: 3, line: 19, blocks: [debt] },
];

function drawCards() {
  window.matchMedia = ((query: string) => ({
    matches: query.includes("max-width: 639px"),
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  })) as unknown as typeof window.matchMedia;
  const entry: OutputEntry = {
    selected: true,
    output: { id: "a", module: "CP-1", label: "a", href: "", sha256: "a".repeat(64) },
    sections,
  };
  const traces = sectionTraces({ chips: {} } as Snapshot, entry, entry.sections);
  render(
    <RunContext.Provider value={{ traces, open: vi.fn() }}>
      <ModuleRecords run={{ folder: "tdg-2024" }} entry={entry} />
    </RunContext.Provider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Show records" }));
  const cards = screen.getByRole("list", { name: "Debt instruments" });
  const card = within(cards)
    .getAllByRole("listitem")
    .find((item) => item.textContent.startsWith("Tranche J"));
  if (!card) throw new Error("no card for Tranche J");
  return card;
}

it("M1 a blank card value draws an aria-hidden dash and Left blank as sr-only text", () => {
  const card = drawCards();
  expect(within(card).getByText("Left blank")).toHaveClass("sr-only");
  const dashes = [...card.querySelectorAll("span")].filter((span) =>
    /^[–—]$/.test(span.textContent),
  );
  expect(dashes.length).toBeGreaterThan(0);
  for (const dash of dashes) expect(dash).toHaveAttribute("aria-hidden", "true");
});

it("M1 no role-less span in the cards carries aria-label", () => {
  const card = drawCards();
  expect(card.querySelectorAll("span[aria-label]:not([role])")).toHaveLength(0);
});
