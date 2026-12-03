// R4-report: a module page counts the Limitations passage of its own handoff, whether or not the
// handoff is the one the report uses (selected), blocked, or CP-8's. From reviewer probe P1 (R2 A4).
import { describe, expect, it } from "vitest";
import type { OutputEntry, Section } from "../publishedReport";
import { readGaps } from "./gapReader";

const lim: Section = {
  heading: "Limitations",
  level: 3,
  line: 5,
  blocks: [
    {
      type: "text",
      line: 6,
      end: 6,
      text: "The 2024 accounts are unaudited, so leverage may move.",
    } as never,
  ],
};
const entry = (module: string, selected: boolean): OutputEntry =>
  ({
    selected,
    output: { id: `${module}/h.md`, module, label: "Saved", href: "h.md", sha256: "a".repeat(64) },
    sections: [{ heading: "Findings", level: 2, line: 1, blocks: [] }, lim],
  }) as never;
const blockedEntry = (): OutputEntry =>
  ({
    selected: true,
    output: {
      id: "CP-1C/h.md",
      module: "CP-1C",
      label: "Saved",
      href: "h.md",
      sha256: "a".repeat(64),
    },
    sections: [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "Bottom line",
        level: 3,
        line: 2,
        blocks: [{ type: "text", line: 3, end: 3, text: "Not assessable: no peer data." }],
      },
      lim,
    ],
  }) as never;

const header = (e: OutputEntry) =>
  readGaps([e], { module: e.output.module, ownLimitations: { pathway: null } }).filter(
    (row) => row.kind === "limitation",
  );

describe("a module's own handoff limitations", () => {
  it("counts a blocked module's written limitation", () => {
    expect(header(blockedEntry())).toHaveLength(1);
  });
  it("counts the selected CP-1 limitation", () => {
    const rows = header(entry("CP-1", true));
    expect(rows.map((row) => row.reason)).toEqual([
      "The 2024 accounts are unaudited, so leverage may move.",
    ]);
  });
  it("counts a saved (not selected) output's limitation", () => {
    expect(header(entry("CP-1", false))).toHaveLength(1);
  });
  it("counts CP-8's limitation", () => {
    expect(header(entry("CP-8", true))).toHaveLength(1);
  });
  it("reads an earlier-format handoff's summary limitation", () => {
    const old = {
      selected: false,
      output: {
        id: "CP-1/h.md",
        module: "CP-1",
        label: "x",
        href: "h.md",
        sha256: "a".repeat(64),
        summary: { limitation: "Peer set is thin.", line: 4, bottomLine: "b" },
      },
      sections: [{ heading: "Findings", level: 2, line: 1, blocks: [] }],
    } as never as OutputEntry;
    expect(header(old).map((row) => row.reason)).toEqual(["Peer set is thin."]);
  });
});
