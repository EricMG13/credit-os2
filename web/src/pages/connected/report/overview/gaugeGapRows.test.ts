// G-5: the gap rows follow the module page's reader and tile labels (typed Coverage data first).
import { readFileSync } from "node:fs";
import path from "node:path";
import { createElement, Fragment } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { foundationGauges } from "../leads/foundation/Gauges";
import { leadProps, markdownHandoff } from "../leads/lead.fixture";
import { proofHandoff } from "../leads/proof.fixture";
import { gaugeGapRows } from "./creditGaugeData";

const md = readFileSync(
  path.resolve(import.meta.dirname, "../../../../../../proof/handoffs/CP-1.md"),
  "utf8",
);
const NET_GAP = "Not supplied: net leverage is not stated for FY2024";
const TYPED_NET = "| net leverage | FY2024 | 2.25 | x | Leverage table |";

const tiles = (entry: ReturnType<typeof markdownHandoff>) => {
  render(createElement(Fragment, null, foundationGauges(leadProps(entry)).content));
};

afterEach(cleanup);

describe("gaugeGapRows", () => {
  it("counts a typed Net leverage the module wrote as not supplied, once", () => {
    expect(md).toContain(TYPED_NET);
    const entry = markdownHandoff(
      "CP-1",
      md.replace(TYPED_NET, `| net leverage | FY2024 | ${NET_GAP} | x | Leverage table |`),
    );
    expect(gaugeGapRows(entry)).toEqual([
      {
        kind: "unfilled-slot",
        module: "CP-1",
        severity: null,
        reason: `Net leverage: ${NET_GAP}`,
        dedupKey: "CP-1|unfilled-slot|gauge:Net leverage",
      },
    ]);
    tiles(entry);
    expect(screen.queryByText("Net leverage")).toBeNull();
    expect(screen.getByText("Total leverage")).toBeVisible();
  });

  it("counts nothing for figures the module page draws from Coverage data alone", () => {
    const entry = markdownHandoff(
      "CP-1",
      md.replace(/### Chart data: (leverage|interest cover|liquidity)\n/g, "### Former $1\n"),
    );
    expect(gaugeGapRows(entry)).toEqual([]);
    tiles(entry);
    for (const name of ["Total leverage", "Net leverage", "Interest cover", "Cash"])
      expect(screen.getByText(name)).toBeVisible();
  });

  it("counts a Covenant test the handoff has no table for", () => {
    const entry = markdownHandoff("CP-4", "### Bottom line\n\nThe covenant package is read.\n");
    expect(gaugeGapRows(entry)).toEqual([
      {
        kind: "unfilled-slot",
        module: "CP-4",
        severity: null,
        reason: "Covenant test: Legal & covenants's output has no covenant headroom table.",
        dedupKey: "CP-4|unfilled-slot|gauge:Covenant test",
      },
    ]);
  });

  it("counts nothing for the proof handoffs", () => {
    expect(gaugeGapRows(proofHandoff("CP-1"))).toEqual([]);
    expect(gaugeGapRows(proofHandoff("CP-4"))).toEqual([]);
  });
});
