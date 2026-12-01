import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ReportEvidence } from "./Evidence";
import { fixtureEntry, sectionsOf } from "./leads/markdown.fixture";
import { renderValidationPage } from "./leads/validation.fixture";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";

afterEach(cleanup);

const FIXTURES = path.resolve(import.meta.dirname, "leads", "fixtures");
const REGISTER = path.join(FIXTURES, "cp5_g16_register.md");
const PRE_G16 = path.join(FIXTURES, "cp5_tracked_pre_g16.md");
const identity = { sha256: "a".repeat(64) };

const fixtureA = () => fixtureEntry("CP-5", REGISTER, identity);
const fixtureB = () => fixtureEntry("CP-5", PRE_G16, identity);
/** Fixture A with the Hedge gap's line removed, loaded through the same section reader. */
function fixtureWithoutHedge(): OutputEntry {
  const text = readFileSync(REGISTER, "utf8");
  const kept = text
    .split("\n")
    .filter((line) => !line.includes("Hedge terms are summarised"))
    .join("\n");
  expect(kept).not.toContain("Hedge terms are summarised");
  return { ...fixtureA(), sections: sectionsOf(kept) };
}

// Copied from Evidence.test.tsx renderEvidence (not imported from another test file).
const emptyEvidence = {
  sources: [],
  unused: [],
  unrecorded: [],
  noSourcesModules: [],
  handoffs: [],
  zip: null,
  downloads: [],
  record: { hashes: [], instructions: [], calls: [], cap: null },
};

function renderEvidence(entries: OutputEntry[], target: string) {
  const run = { folder: "case", evidence: emptyEvidence } as unknown as PublishedRun;
  const snapshot = {
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  } as unknown as Snapshot;
  return render(
    <ReportEvidence
      snapshot={snapshot}
      run={run}
      entries={entries}
      target={target}
      mode="synthetic"
    />,
  );
}

const WORDS = ["Critical", "Material", "Minor"] as const;
type Counts = Record<(typeof WORDS)[number], number | null>;

/**
 * controller-owned; S3-T8 replaces the card form.
 * Today the Clearance card draws its counts as a `dl` of label/value rows: a `dt` with the word
 * and a `dd` with the number. The word is matched case-insensitively so a failure is on the number.
 */
function clearanceCounts(container: HTMLElement): Counts {
  const found: Counts = { Critical: null, Material: null, Minor: null };
  for (const dt of container.querySelectorAll("dt")) {
    const word = WORDS.find((w) => w.toLowerCase() === dt.textContent.trim().toLowerCase());
    const value = dt.nextElementSibling;
    if (word && value?.tagName === "DD") found[word] = Number(value.textContent.trim());
  }
  return found;
}

const clearanceCard = () => screen.getByRole("region", { name: "Clearance" });

/** The Trust tab's "Gaps by severity" strip as numbers, by label. */
function trustCounts() {
  const strip = screen.getByRole("term", { name: "Critical" }).closest("dl");
  if (!strip) throw new Error("no Gaps by severity strip");
  return Object.fromEntries(
    [...strip.querySelectorAll("dt")].map((dt) => [
      dt.textContent.trim(),
      Number(dt.nextElementSibling?.textContent.trim()),
    ]),
  );
}

const MATERIAL_GAP = "Acquisition financing terms are absent";
const MINOR_GAP = "Hedge terms are summarised";

describe("G-16 one gap reader feeds every count and list", () => {
  it("A1 G-16 Clearance card draws the register's counts, not the written ones", () => {
    const { container } = renderValidationPage(fixtureA());
    const card = clearanceCard();
    expect(card.querySelector("[data-clearance]")).toHaveTextContent(/^Restricted$/);
    for (const word of WORDS) expect(within(card).getAllByText(word).length).toBeGreaterThan(0);
    expect(card.textContent).not.toMatch(/material\s*0/i);
    expect(clearanceCounts(container)).toEqual({ Critical: 0, Material: 1, Minor: 1 });
  });

  it("A2 G-16 Evidence Trust lists both register gaps, Material first, with register counts", () => {
    const { container } = renderEvidence([fixtureA()], "trust");
    const text = container.textContent;
    expect(text).toContain(MATERIAL_GAP);
    expect(text).toContain(MINOR_GAP);
    expect(text.indexOf(MATERIAL_GAP)).toBeLessThan(text.indexOf(MINOR_GAP));
    expect(text).not.toContain("No gaps recorded");
    const counts = trustCounts();
    expect(counts["Material"]).toBe(1);
    expect(counts["Minor"]).toBe(1);
    expect(counts["Critical"]).toBe(0);
  });

  it("A3 G-16 Evidence What's missing has one row per register gap with its module", () => {
    renderEvidence([fixtureA()], "missing");
    expect(document.body.textContent).not.toContain("No gaps for this selection");
    const ledger = screen.getByRole("table", { name: "Recorded gaps" });
    const rows = within(ledger).getAllByRole("row").slice(1);
    const rowOf = (title: string) => {
      const matching = rows.filter((row) => row.textContent.includes(title));
      expect(matching).toHaveLength(1);
      return matching[0] as HTMLElement;
    };
    expect(rowOf(MATERIAL_GAP)).toHaveTextContent("Legal & covenants");
    expect(rowOf(MINOR_GAP)).toHaveTextContent("Rates, FX & hedging");
    expect(rows).toHaveLength(2);
  });

  it("A4 G-16 removing a register row removes it from the card, Trust and What's missing", () => {
    const { container } = renderValidationPage(fixtureWithoutHedge());
    expect(clearanceCounts(container)).toEqual({ Critical: 0, Material: 1, Minor: 0 });
    cleanup();
    renderEvidence([fixtureWithoutHedge()], "trust");
    expect(document.body.textContent).toContain(MATERIAL_GAP);
    expect(document.body.textContent).not.toContain(MINOR_GAP);
    expect(trustCounts()["Minor"]).toBe(0);
    cleanup();
    renderEvidence([fixtureWithoutHedge()], "missing");
    expect(document.body.textContent).not.toContain(MINOR_GAP);
  });

  it("A5 G-16 without a register the card draws no written Minor 1; the handoff keeps it", () => {
    expect(readFileSync(PRE_G16, "utf8")).toContain("| MINOR | 1 |");
    const { container } = renderValidationPage(fixtureB());
    expect(clearanceCounts(container).Minor).not.toBe(1);
    expect(clearanceCard().textContent).not.toMatch(/minor\s*1/i);
    cleanup();
    renderEvidence([fixtureB()], "record");
    // Audit's Handoffs table names the CP-5 handoff; the written counts stay in it, unused.
    const handoff = screen
      .getAllByRole("row")
      .filter((row) => /Evidence validation/.test(row.textContent));
    expect(handoff.length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "Confidence inputs" })).toBeVisible();
  });
});
