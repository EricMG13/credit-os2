import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { basisDocumentsDerivation } from "@/pages/library/parts/TraceParts";
import { evidencePath, type OutputEntry, type Snapshot } from "../publishedReport";
import { traceForLine } from "../ReportContent";
import {
  PublishedSource,
  PublishedTraceProvider,
  type PublishedTraceContext,
} from "./PublishedTrace";
import { lineTraceNotes } from "./traceCitations";

afterEach(cleanup);

const entryWith = (sections: OutputEntry["sections"]): OutputEntry => ({
  selected: true,
  output: {
    id: "alsn/CP-1.md",
    module: "CP-1",
    label: "Financial foundation",
    href: "CP-1.md",
    sha256: "a".repeat(64),
  },
  sections,
});

const snapshot = { chips: {} } as unknown as Snapshot;

function openPublishedTrace(
  entry: OutputEntry,
  name: string,
  notes: NonNullable<PublishedTraceContext["notes"]>,
  cleanSheet = true,
  details: PublishedTraceContext["details"] = [],
) {
  const href = evidencePath("alsn", entry, 23);
  const body = (
    <PublishedTraceProvider snapshot={snapshot} folder="alsn" entries={[entry]} route="overview">
      <PublishedSource
        href={href}
        name={name}
        context={{ heading: name, statement: "", details, notes }}
      >
        Source
      </PublishedSource>
    </PublishedTraceProvider>
  );
  render(cleanSheet ? <div className="cs-root">{body}</div> : body);
  fireEvent.click(screen.getByRole("button", { name: /^Sources ·/u }));
  const dialog = screen.getByRole("dialog");
  const pane = within(dialog);
  const dl = pane.getByRole("region", { name: "Findings" }).querySelector("dl");
  return {
    href,
    dialog,
    pane,
    terms: [...(dl?.querySelectorAll("dt") ?? [])].map((dt) => dt.textContent),
    defs: [...(dl?.querySelectorAll("dd") ?? [])].map((dd) => dd.textContent),
  };
}

describe("W-08 PublishedTraceProvider deduplication & derived upstream context", () => {
  it("deduplicates Period, Value/Written figure, and Unit/Reporting unit on Coverage data rows and shows derived source context", () => {
    const entry = entryWith([
      {
        heading: "Coverage data",
        level: 3,
        line: 20,
        blocks: [
          {
            type: "table",
            line: 21,
            headers: ["Field", "Period", "Value", "Unit", "Basis"],
            rows: [
              {
                line: 23,
                cells: [
                  "gross leverage",
                  "LTM Q3 2026",
                  "3.31",
                  "x",
                  "Calculation K67; reported EBITDA.",
                ],
              },
            ],
          },
        ],
      },
    ]);

    const { href, dialog, pane, terms, defs } = openPublishedTrace(entry, "Gross leverage", {
      basis: ["Calculation K67; reported EBITDA."],
      recorded: [
        { label: "Period", value: "LTM Q3 2026" },
        { label: "Written figure", value: "3.31" },
        { label: "Reporting unit", value: "x" },
      ],
    });

    expect(terms).toEqual(["Period", "Written figure", "Reporting unit", "Field"]);
    expect(defs).toEqual(["LTM Q3 2026", "3.31", "x", "gross leverage"]);
    expect(pane.queryByText("No source passage was recorded for this item.")).toBeNull();
    expect(
      pane.getByText(
        /Derived figure — inspect the calculation inputs above or open the upstream source table in Evidence\./,
      ),
    ).toBeVisible();
    expect(pane.getByRole("link", { name: /upstream/i })).toHaveAttribute("href", href);
    expect(dialog.querySelector(".gap-hatch")).toBeNull();
  });

  it("shows derived source context under the Calculations derivation tree when Basis and limitation references K67", () => {
    const entry = entryWith([
      {
        heading: "Chart data: leverage",
        level: 3,
        line: 20,
        blocks: [
          {
            type: "table",
            line: 21,
            headers: ["Period", "Total debt / EBITDA", "Reporting unit", "Basis and limitation"],
            rows: [
              {
                line: 23,
                cells: ["LTM Q3 2026", "3.31", "x", "Calculation K67; reported EBITDA."],
              },
            ],
          },
        ],
      },
      {
        heading: "Calculations",
        level: 2,
        line: 40,
        blocks: [
          {
            type: "table",
            line: 41,
            headers: ["ID", "Calculation", "Operation", "Result", "Source"],
            rows: [
              {
                line: 43,
                cells: ["K67", "Gross leverage", "3999 / 1208", "3.31", "T4.6; T4.4"],
              },
            ],
          },
        ],
      },
    ]);

    const { pane } = openPublishedTrace(entry, "Gross leverage", {
      basis: ["Calculation K67; reported EBITDA."],
      recorded: [
        { label: "Period", value: "LTM Q3 2026" },
        { label: "Written figure", value: "3.31" },
        { label: "Reporting unit", value: "x" },
      ],
    });

    expect(pane.getByText(/K67 · Operation: 3999 \/ 1208/)).toBeVisible();
    expect(pane.queryByText("No source passage was recorded for this item.")).toBeNull();
    expect(
      pane.getByText(
        /Derived figure — inspect the calculation inputs above or open the upstream source table in Evidence\./,
      ),
    ).toBeVisible();
  });

  it("deduplicates Period and Reporting unit on Chart data rows while keeping distinct metric columns", () => {
    const entry = entryWith([
      {
        heading: "Chart data: leverage",
        level: 3,
        line: 20,
        blocks: [
          {
            type: "table",
            line: 21,
            headers: [
              "Period",
              "Total debt / EBITDA",
              "Net debt / EBITDA",
              "Reporting unit",
              "Basis and limitation",
            ],
            rows: [
              {
                line: 23,
                cells: ["FY2025", "3.31", "2.90", "x", "Calculated from T4.6 and T4.4"],
              },
            ],
          },
        ],
      },
    ]);

    const { pane, terms, defs } = openPublishedTrace(entry, "Gross leverage", {
      basis: ["Calculated from T4.6 and T4.4"],
      recorded: [
        { label: "Period", value: "FY2025" },
        { label: "Written figure", value: "3.31" },
        { label: "Reporting unit", value: "x" },
      ],
    });

    expect(terms).toEqual([
      "Period",
      "Written figure",
      "Reporting unit",
      "Total debt / EBITDA",
      "Net debt / EBITDA",
    ]);
    expect(defs).toEqual(["FY2025", "3.31", "x", "3.31", "2.90"]);
    expect(pane.queryByText("No source passage was recorded for this item.")).toBeNull();
    expect(
      pane.getByText(
        /Derived figure — inspect the calculation inputs above or open the upstream source table in Evidence\./,
      ),
    ).toBeVisible();
  });

  it("keeps genuinely distinct values when caller notes and handoff row values differ", () => {
    const entry = entryWith([
      {
        heading: "Coverage data",
        level: 3,
        line: 20,
        blocks: [
          {
            type: "table",
            line: 21,
            headers: ["Field", "Period", "Value", "Unit", "Basis"],
            rows: [{ line: 23, cells: ["cash", "FY2025", "497", "USD m", "Balance sheet p. 42"] }],
          },
        ],
      },
    ]);

    const { pane, terms, defs } = openPublishedTrace(
      entry,
      "Cash",
      {
        recorded: [
          { label: "Period", value: "FY2025" },
          { label: "Reporting unit", value: "US$m" },
        ],
      },
      false,
    );

    expect(terms).toEqual(["Period", "Reporting unit", "Field", "Value", "Unit"]);
    expect(defs).toEqual(["FY2025", "US$m", "cash", "497", "USD m"]);
    expect(pane.getByText("No source passage was recorded for this item.")).toBeVisible();
  });

  it("PROBE_1_ADDBACK_DETAILS: does not treat caller-injected context.details as derived calculation steps", () => {
    const entry = entryWith([
      {
        heading: "Add-backs",
        level: 3,
        line: 20,
        blocks: [
          {
            type: "table",
            line: 21,
            headers: ["Add-back", "Amount", "Basis"],
            rows: [{ line: 23, cells: ["Restructuring", "15", "Annual report p. 51"] }],
          },
        ],
      },
    ]);

    const { pane } = openPublishedTrace(entry, "Restructuring", {}, true, [
      { label: "Achievability assessment", value: "Challenged; unresolved 15" },
      { label: "scope_limits.0", value: "Standalone perimeter applies." },
    ]);

    expect(pane.getByText("Achievability assessment")).toBeVisible();
    expect(pane.getByText("Challenged; unresolved 15")).toBeVisible();
    expect(pane.getByText("No source passage was recorded for this item.")).toBeVisible();
    expect(pane.queryByText(/Derived figure — inspect the calculation inputs above/)).toBeNull();
  });

  it.each([
    "Calculation K68; adjusted EBITDA.",
    "Pro forma Net debt / EBITDA from T4.4 and T4.6.",
    "Calculated from T4.4 EBITDA excluding leases.",
  ])(
    "PROBE_3_QUALIFIED_DERIVED_BASIS: preserves derived-figure detection when lineTraceNotes routes %j into limitations",
    (qualifiedBasis) => {
      const entry = entryWith([
        {
          heading: "Coverage data",
          level: 3,
          line: 20,
          blocks: [
            {
              type: "table",
              line: 21,
              headers: ["Field", "Period", "Value", "Unit", "Basis"],
              rows: [
                {
                  line: 23,
                  cells: ["adjusted leverage", "LTM Q3 2026", "4.10", "x", qualifiedBasis],
                },
              ],
            },
          ],
        },
      ]);

      const rawTrace = traceForLine(snapshot, entry, 0, 23, null, true);
      expect(rawTrace).toBeTruthy();
      const block = entry.sections[0]?.blocks[0];
      if (!rawTrace || !entry.sections[0] || !block) throw new Error("Missing coverage row");
      const enriched = lineTraceNotes(
        { ...rawTrace, citations: [] },
        { section: entry.sections[0], block },
        23,
        "Adjusted leverage",
      );
      expect(enriched.notes?.limitations).toContain(qualifiedBasis);
      expect(basisDocumentsDerivation(enriched)).toBe(true);

      const { href, pane } = openPublishedTrace(entry, "Adjusted leverage", {});
      expect(pane.queryByText("No source passage was recorded for this item.")).toBeNull();
      expect(
        pane.queryByText("Direct table value — no separate formula steps recorded."),
      ).toBeNull();
      expect(
        pane.getByText(
          /Derived figure — inspect the calculation inputs above or open the upstream source table in Evidence\./,
        ),
      ).toBeVisible();
      expect(pane.getByRole("link", { name: /upstream/i })).toHaveAttribute("href", href);
    },
  );
});
