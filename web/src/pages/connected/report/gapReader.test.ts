import { describe, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Section } from "../publishedReport";
import type { ReportView } from "../reportView";
import { fixtureEntry } from "./leads/markdown.fixture";
import {
  gapCounts,
  readGaps,
  registerGapRows,
  untitledGaps,
  wroteGapSource,
  type GapReaderKind,
  type GapReaderRow,
} from "./gapReader";
import path from "node:path";
import { readFileSync } from "node:fs";

function entryOf(module: string, sections: Section[], selected = true): OutputEntry {
  return {
    selected,
    output: {
      id: `${module}/h.md`,
      module,
      label: "Saved",
      href: "h.md",
      sha256: "a".repeat(64),
    },
    sections,
  };
}

/** A `## Gaps` table of `Gap | Severity | Effect` rows, as `EvidenceGaps.test.tsx` writes it. */
function gapsEntry(module: string, rows: [string, string, string][], selected = true) {
  return entryOf(
    module,
    [
      {
        heading: "Gaps",
        level: 2,
        line: 1,
        blocks: [
          {
            type: "table",
            line: 2,
            headers: ["Gap", "Severity", "Effect"],
            rows: rows.map((cells, index) => ({ line: 3 + index, cells })),
          },
        ],
      },
    ],
    selected,
  );
}

const register = (rows: string[][], at = 10): Section => ({
  heading: "Gaps register",
  level: 3,
  line: at,
  blocks: [
    {
      type: "table",
      line: at + 2,
      headers: ["Gap", "Why it matters", "Affected modules", "Severity", "Action"],
      rows: rows.map((cells, index) => ({ line: at + 4 + index, cells })),
    },
  ],
});
const findings: Section = { heading: "Findings", level: 2, line: 8, blocks: [] };

describe("severity words (spec 3.2 item 2)", () => {
  const cases: [string, string][] = [
    ["CRITICAL; Open", "Critical"],
    ["Material", "Material"],
    ["High", "Material"],
    ["Scope", "Scope limit"],
    ["Use limitation", "Scope limit"],
    ["Use restriction", "Scope limit"],
    ["Boundary", "Scope limit"],
    ["Decision limitation", "Scope limit"],
    ["Minor", "Minor"],
    ["Low", "Minor"],
    ["Medium", "Minor"],
  ];
  it.each(cases)("%s reads as %s", (written, mapped) => {
    const [row] = readGaps([gapsEntry("CP-1", [["A gap", written, "x"]])]);
    expect(row?.severity).toBe(mapped);
    expect(row?.written).toBe(written);
  });

  it("reads no word as Minor and keeps the written words", () => {
    const [odd, blank] = readGaps([
      gapsEntry("CP-1", [
        ["Odd", "Moderate", "x"],
        ["Blank", "", "x"],
      ]),
    ]);
    expect(odd).toMatchObject({ severity: "Minor", written: "Moderate", reason: "Odd" });
    expect(blank).toMatchObject({ severity: "Minor", written: null });
  });
});

describe("register gap rows", () => {
  it("returns the frozen row fields with the module code and the title as written", () => {
    const [row] = readGaps([gapsEntry("CP-1", [["Hedge terms", "Minor", "x"]])]);
    expect(row).toMatchObject({
      kind: "register-gap",
      module: "CP-1",
      severity: "Minor",
      reason: "Hedge terms",
      dedupKey: "CP-1|register-gap|Hedge terms",
      line: 3,
    });
  });

  it("gives no row for an untitled row, which stays among the run's checks", () => {
    const entry = gapsEntry("CP-1", [
      ["", "Minor", "x"],
      ["Named", "Minor", "y"],
    ]);
    expect(readGaps([entry]).map((row) => row.reason)).toEqual(["Named"]);
    expect(untitledGaps([entry])).toEqual([{ entry, line: 3 }]);
  });

  it("keeps the first of two rows with one key, and one key per module", () => {
    const first = gapsEntry("CP-1", [["Same words", "High", "x"]]);
    const again = gapsEntry("CP-1", [["Same words", "Low", "x"]], false);
    const other = gapsEntry("CP-2", [["Same words", "Low", "x"]]);
    const rows = readGaps([first, again, other]);
    expect(rows.map((row) => [row.module, row.severity])).toEqual([
      ["CP-1", "Material"],
      ["CP-2", "Minor"],
    ]);
  });

  it("filters to one module and keeps the order of the entries given", () => {
    const rows = readGaps([
      gapsEntry("CP-2", [["Two", "Low", "x"]]),
      gapsEntry("CP-1", [["One", "Low", "x"]]),
    ]);
    expect(rows.map((row) => row.module)).toEqual(["CP-2", "CP-1"]);
    expect(readGaps(rows.length ? [gapsEntry("CP-1", [["One", "Low", "x"]])] : [], {}).length).toBe(
      1,
    );
    expect(
      readGaps(
        [gapsEntry("CP-2", [["Two", "Low", "x"]]), gapsEntry("CP-1", [["One", "Low", "x"]])],
        { module: "CP-1" },
      ).map((row) => row.reason),
    ).toEqual(["One"]);
  });

  it("reads a gap register under Findings by its headers, with its written affected modules", () => {
    const entry = entryOf("CP-5", [
      findings,
      register([
        ["Hedge terms", "Rate risk", "Rates, FX & hedging", "Minor", "Obtain them"],
        ["Financing absent", "Capacity", "Legal & covenants", "Material", "Obtain it"],
      ]),
    ]);
    const rows = readGaps([entry]);
    expect(rows.map((row) => [row.reason, row.severity, row.affected, row.line])).toEqual([
      ["Hedge terms", "Minor", "Rates, FX & hedging", 14],
      ["Financing absent", "Material", "Legal & covenants", 15],
    ]);
    expect(rows[0]?.section).toBe("Gaps register");
  });

  it("lists a gap once when both the section reader and the header reader carry it", () => {
    // The first table is read by both readers; the second only by the section reader.
    const entry = entryOf("CP-5", [
      {
        heading: "Gaps",
        level: 2,
        line: 1,
        blocks: [
          {
            type: "table",
            line: 3,
            headers: ["Gap", "Why it matters", "Affected modules", "Severity", "Action"],
            rows: [{ line: 5, cells: ["Both read this", "Why", "CP-1", "High", "Act"] }],
          },
          {
            type: "table",
            line: 8,
            headers: ["Gap", "Severity", "Effect"],
            rows: [{ line: 10, cells: ["Section only", "Low", "x"] }],
          },
        ],
      },
    ]);
    const rows = readGaps([entry]);
    expect(rows.map((row) => [row.reason, row.severity])).toEqual([
      ["Both read this", "Material"],
      ["Section only", "Minor"],
    ]);
    expect(rows[0]?.affected).toBe("Financial foundation");
  });

  it("keeps a titled disposition row a gap, as the gap lists read it today", () => {
    const entry = entryOf("CP-5", [
      {
        heading: "Gaps",
        level: 2,
        line: 1,
        blocks: [
          {
            type: "table",
            line: 3,
            headers: [
              "ID",
              "Severity or disposition",
              "Affected conclusion or decision",
              "What remains unresolved and why it matters",
              "Required correction or evidence",
            ],
            rows: [
              { line: 5, cells: ["G1", "MATERIAL; Open", "A decision", "Words one", "Fix"] },
              { line: 6, cells: ["G2", "Preserved difference", "Another", "Words two", "Fix"] },
            ],
          },
        ],
      },
    ]);
    expect(readGaps([entry]).map((row) => row.reason)).toEqual(["Words one", "Words two"]);
  });
});

describe("counts", () => {
  it("counts register gaps by severity and nothing else", () => {
    const rows = readGaps([
      gapsEntry("CP-1", [
        ["a", "Critical", ""],
        ["b", "High", ""],
        ["c", "Material", ""],
        ["d", "Boundary", ""],
        ["e", "", ""],
      ]),
    ]);
    const kind: GapReaderKind = "unfilled-slot";
    const unfilled: GapReaderRow = {
      kind,
      module: "CP-1",
      severity: null,
      reason: "Slot: not in this run",
      dedupKey: "CP-1|unfilled-slot|slot",
    };
    expect(gapCounts([...rows, unfilled])).toEqual({
      Critical: 1,
      Material: 2,
      Minor: 1,
      "Scope limit": 1,
    });
    expect(registerGapRows(rows)).toHaveLength(5);
  });
});

describe("unfilled slots", () => {
  it("passes the rows it is given through, in module order, without building any", () => {
    const unfilled: GapReaderRow = {
      kind: "unfilled-slot",
      module: "CP-2",
      severity: null,
      reason: "Slot: not in this run",
      dedupKey: "CP-2|unfilled-slot|slot",
    };
    const entries = [
      gapsEntry("CP-1", [["One", "Low", ""]]),
      gapsEntry("CP-2", [["Two", "Low", ""]]),
    ];
    const rows = readGaps(entries, { unfilled: [unfilled] });
    expect(rows.map((row) => [row.module, row.kind])).toEqual([
      ["CP-1", "register-gap"],
      ["CP-2", "register-gap"],
      ["CP-2", "unfilled-slot"],
    ]);
    expect(readGaps(entries).some((row) => row.kind === "unfilled-slot")).toBe(false);
  });
});

describe("limitations", () => {
  const limited = (module: string, blocks: string[]) =>
    entryOf(module, [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "Bottom line",
        level: 3,
        line: 2,
        blocks: [{ type: "text", line: 3, end: 3, text: "Lead: A claim\nThe view holds." }],
      },
      {
        heading: "Limitations",
        level: 3,
        line: 5,
        blocks: blocks.map((text, at) => ({
          type: "text",
          line: 6 + at * 2,
          end: 6 + at * 2,
          text,
        })),
      },
    ]);
  const run = {
    folder: "case",
    modules: { "CP-1": {}, "CP-2": {} },
  } as unknown as PublishedRun;

  it("reads each module's limitations as runLimitations does, a Lead line with its paragraph", () => {
    const entries = [
      limited("CP-1", ["Lead: Cover is unaudited\nThe cover figure is unaudited.", "Second one."]),
      limited("CP-2", ["Second one."]),
    ];
    const view = { entries } as unknown as ReportView;
    const rows = readGaps(entries, { limitations: { view, run } });
    expect(rows.map((row) => [row.module, row.kind, row.severity, row.reason])).toEqual([
      ["CP-1", "limitation", null, "The cover figure is unaudited."],
      ["CP-1", "limitation", null, "Second one."],
      // Two modules writing one limitation are two rows: the key carries the module.
      ["CP-2", "limitation", null, "Second one."],
    ]);
    expect(rows[0]?.dedupKey).toBe("CP-1|limitation|The cover figure is unaudited.");
    expect(gapCounts(rows)).toEqual({ Critical: 0, Material: 0, Minor: 0, "Scope limit": 0 });
  });

  it("draws no limitation without a view and run", () => {
    expect(readGaps([limited("CP-1", ["One."])])).toEqual([]);
  });
});

describe("a module that wrote no gap source", () => {
  it("is not read as zero gaps", () => {
    const none = entryOf("CP-1", [{ heading: "Findings", level: 2, line: 1, blocks: [] }]);
    expect(wroteGapSource(none)).toBe(false);
    expect(readGaps([none])).toEqual([]);
  });

  it("is read when it wrote rows, an explicit None., or a register stating none", () => {
    expect(wroteGapSource(gapsEntry("CP-1", [["A", "Low", ""]]))).toBe(true);
    const none = entryOf("CP-1", [
      {
        heading: "Gaps",
        level: 2,
        line: 1,
        blocks: [{ type: "text", line: 3, end: 3, text: "None." }],
      },
    ]);
    expect(wroteGapSource(none)).toBe(true);
    const sentinel = entryOf("CP-1", [
      findings,
      {
        heading: "Gaps register",
        level: 3,
        line: 10,
        blocks: [
          {
            type: "table",
            line: 12,
            headers: ["Gap", "Why it matters", "Affected modules", "Severity", "Action"],
            rows: [{ line: 14, cells: ["None", "None", "None", "None", "None"] }],
          },
        ],
      },
    ]);
    expect(wroteGapSource(sentinel)).toBe(true);
  });

  it("is not read when its rows have no title", () => {
    expect(wroteGapSource(gapsEntry("CP-1", [["", "Minor", "x"]]))).toBe(false);
  });
});

describe("the TDG replay's gaps table", () => {
  const file = path.resolve(import.meta.dirname, "leads", "fixtures", "cp5_tdg_replay.md");
  const entry = fixtureEntry("CP-5", file);

  it("lists each titled integrity exception once, with counts equal to those rows by severity", () => {
    // Expected from the markdown, independent of the reader: the numbered rows of the table.
    const written = readFileSync(file, "utf8")
      .split("\n")
      .filter((line) => /^\| CP5-\d+ \|/.test(line))
      .map((line) => line.split("|").map((cell) => cell.trim()));
    expect(written).toHaveLength(3);
    const rows = readGaps([entry]);
    const lines = rows.map((row) => row.line);
    expect(new Set(lines).size).toBe(lines.length);
    const tabled = rows.filter((row) => (row.line ?? 0) >= 224);
    expect(tabled.slice(0, 3).map((row) => row.reason)).toEqual(written.map((cells) => cells[4]));
    expect(tabled.map((row) => row.line)).toHaveLength(7);
    // G1-G4 are titled rows the gap lists read today: "Review boundary" is a Scope limit,
    // the other three name no §3.2 word and are Minor.
    expect(gapCounts(tabled)).toEqual({ Critical: 1, Material: 1, Minor: 4, "Scope limit": 1 });
    // The section's opening sentence is read as a prose gap by the section reader, as today.
    expect(rows.filter((row) => (row.line ?? 0) < 224)).toHaveLength(1);
    expect(untitledGaps([entry])).toEqual([]);
  });
});
