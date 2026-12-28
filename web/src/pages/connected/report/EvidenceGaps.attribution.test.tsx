// R4 review probe: Evidence > Module limitations attributes each limitation to the handoff that
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { EvidenceGaps } from "./EvidenceGaps";

afterEach(cleanup);
const t = (line: number, text: string) => ({ type: "text" as const, line, end: line, text });
const e = (
  module: string,
  id: string,
  selected: boolean,
  lims: [number, string][],
): OutputEntry => ({
  selected,
  output: { id, module, label: id, href: `${id}.md`, sha256: "a".repeat(64) },
  sections: [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    { heading: "Bottom line", level: 3, line: 2, blocks: [t(3, "Leverage is stable.")] },
    { heading: "Limitations", level: 3, line: 4, blocks: lims.map(([l, x]) => t(l, x)) },
  ],
});
it("each limitation links to the handoff that wrote it", () => {
  const entries = [
    e("CP-3", "cp3", true, [[5, "The 2024 accounts are unaudited."]]),
    e("CP-1", "cp1-used", true, [[5, "The 2024 accounts are unaudited."]]),
    e("CP-1", "cp1-saved", false, [[9, "Peer set is thin."]]),
  ];
  const run = {
    folder: "r",
    issuer: "I",
    asOf: "2026-10-31",
    pathway: null,
    modules: { "CP-1": {}, "CP-3": {} },
    record: { steps: [{ module: "CP-1" }, { module: "CP-3" }] },
  } as unknown as PublishedRun;
  render(
    <EvidenceGaps
      run={run}
      entries={entries}
      view={{ entries } as unknown as ReportView}
      snapshot={{ chips: {} } as unknown as Snapshot}
    />,
  );
  const region = screen.getByRole("region", { name: "Module limitations" });
  const tile = [...region.querySelectorAll("section")].filter((s) => s.querySelector("h4"));
  const groups = tile.map((s) => ({
    h4: s.querySelector("h4")?.textContent,
    items: [...s.querySelectorAll("li")].map((li) => ({
      text: li.querySelector("span")?.textContent,
      href: li.querySelector("a")?.getAttribute("href"),
    })),
  }));
  const listed = groups.flatMap((g) => g.items);
  const thin = listed.find((i) => i.text?.includes("Peer set is thin"));
  // answer key (R7b F1): What's missing lists the run's rows, so the saved output's limitation is
  // not listed; every listed row links to the handoff that wrote it (CP-1's and CP-3's selected ones)
  expect(thin).toBeUndefined();
  expect(listed).toHaveLength(2);
  expect(listed.map((i) => /evidence\/(cp1-used|cp3)~/.exec(i.href ?? "")?.[1]).sort()).toEqual([
    "cp1-used",
    "cp3",
  ]);
});
