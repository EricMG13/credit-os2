import { describe, expect, it } from "vitest";
import type { OutputEntry, Section } from "../publishedReport";
import { readGaps } from "./gapReader";

function makeEntry(id: string, selected: boolean, texts: string[], gaps?: string[]): OutputEntry {
  const sections: Section[] = [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    {
      heading: "Limitations",
      level: 3,
      line: 2,
      blocks: texts.map((text, index) => ({
        type: "text",
        line: 3 + index * 2,
        end: 3 + index * 2,
        text,
      })),
    },
  ];
  if (gaps?.length) {
    sections.push({
      heading: "Gaps",
      level: 2,
      line: 20,
      blocks: [
        {
          type: "table",
          line: 21,
          headers: ["Gap", "Severity", "Effect"],
          rows: gaps.map((gap, index) => ({ line: 22 + index, cells: [gap, "Minor", "x"] })),
        },
      ],
    });
  }
  return {
    selected,
    output: {
      id,
      module: "CP-1",
      label: selected ? "Used" : "Saved",
      href: id,
      sha256: "a".repeat(64),
    },
    sections,
  };
}

describe("REF-006: saved vs used output limitation deduplication", () => {
  it("preserves identical limitation text across a selected and a non-selected output of the same module", () => {
    const shared = "Working capital seasonality is unaudited.";
    const used = makeEntry("CP-1/used.md", true, [shared]);
    const saved = makeEntry("CP-1/saved.md", false, [shared]);

    const rows = readGaps([used, saved], { ownLimitations: { pathway: "full" } });
    const limitations = rows.filter((row) => row.kind === "limitation");

    expect(limitations).toHaveLength(2);
    expect(limitations.map((row) => row.entry?.output.id)).toEqual([
      "CP-1/used.md",
      "CP-1/saved.md",
    ]);
    expect(limitations[0]?.dedupKey).toBe(`CP-1|limitation|${shared}`);
    expect(limitations[1]?.dedupKey).not.toBe(limitations[0]?.dedupKey);
  });

  it("still collapses duplicate limitations within the same output and keeps register-gap dedup unchanged", () => {
    const shared = "Working capital seasonality is unaudited.";
    const used = makeEntry("CP-1/used.md", true, [shared, shared], ["Missing schedule"]);
    const saved = makeEntry("CP-1/saved.md", false, [shared, shared], ["Missing schedule"]);

    const rows = readGaps([used, saved], { ownLimitations: { pathway: "full" } });
    const limitations = rows.filter((row) => row.kind === "limitation");
    const registerGaps = rows.filter((row) => row.kind === "register-gap");

    expect(limitations).toHaveLength(2);
    expect(registerGaps).toHaveLength(1);
    expect(registerGaps[0]?.dedupKey).toBe("CP-1|register-gap|Missing schedule");
  });

  it("keeps multiple non-selected outputs separate even when a saved output precedes the selected one", () => {
    const shared = "Working capital seasonality is unaudited.";
    const saved1 = makeEntry("CP-1/saved-1.md", false, [shared]);
    const used = makeEntry("CP-1/used.md", true, [shared]);
    const saved2 = makeEntry("CP-1/saved-2.md", false, [shared]);

    const limitations = readGaps([saved1, used, saved2], {
      ownLimitations: { pathway: "full" },
    }).filter((row) => row.kind === "limitation");

    expect(limitations).toHaveLength(3);
    expect(limitations.map((row) => row.entry?.output.id)).toEqual([
      "CP-1/saved-1.md",
      "CP-1/used.md",
      "CP-1/saved-2.md",
    ]);
    expect(limitations[1]?.dedupKey).toBe(`CP-1|limitation|${shared}`);
    expect(new Set(limitations.map((row) => row.dedupKey)).size).toBe(3);
  });
});
