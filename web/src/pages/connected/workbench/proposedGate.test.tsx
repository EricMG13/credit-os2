import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IssuerInspector } from "./IssuerInspector";
import { buildQualitativeView } from "./qualitativeModel";
import { ScreenerLens } from "./ScreenerPreview";
import type { CoverageEnvelope, IssuerDetail, QueryPayload, QueryRow } from "./workbenchTypes";

// Rule (AGENTS.md; docs/rulings/2026-11-25-deliverables-and-recommendations.md): a recommendation
// is drawn and searched only while the row is "proposed". A blank or n/a row carrying a stray
// "Buy" must show and match nothing.
afterEach(cleanup);

type Status = "proposed" | "blank" | "na";
const rowOf = (status: Status): QueryRow => ({
  key: status,
  name: `Issuer ${status}`,
  runAsOf: "2025-03-31",
  runSector: "Industrials",
  status,
  finalRecommendation: "Buy",
  rawCellRecommendation: "Buy",
});
const proposed = rowOf("proposed");
const blank = rowOf("blank");
const na = rowOf("na");

describe("a blank or n/a row draws and searches no recommendation", () => {
  it("screener draws Buy and the Proposed flag only on the proposed row", () => {
    render(
      <ScreenerLens
        rows={[proposed, blank, na]}
        totalCount={3}
        columns={["issuer.name", "rec.final"]}
        mode="issuers"
        sort={[]}
        onModeChange={vi.fn()}
        onViewStateChange={vi.fn()}
        onIssuer={vi.fn()}
      />,
    );
    const rowFor = (name: string) => screen.getByRole("row", { name: new RegExp(name) });
    expect(within(rowFor("Issuer proposed")).getByText("Buy")).toBeInTheDocument();
    expect(within(rowFor("Issuer proposed")).getByText("Proposed")).toBeInTheDocument();
    for (const name of ["Issuer blank", "Issuer na"]) {
      expect(within(rowFor(name)).queryByText("Buy")).toBeNull();
      expect(within(rowFor(name)).queryByText("Proposed")).toBeNull();
    }
  });

  async function inspect(status: Status, dealHold?: string) {
    const noop = vi.fn();
    const env: CoverageEnvelope<IssuerDetail> = {
      schemaVersion: 2,
      snapshotRevision: "r1",
      generatedAt: "2026-01-01",
      warnings: [],
      data: {
        key: status,
        name: `Issuer ${status}`,
        status,
        finalRecommendation: "Buy",
        rawCellRecommendation: "Buy",
        dealHold,
      },
    };
    render(
      <IssuerInspector
        isOpen
        onClose={noop}
        onPeer={noop}
        onTrace={noop}
        load={() => Promise.resolve(env)}
        periodKey={null}
        showRec
        peers={[]}
        queryError=""
        onRetry={() => false}
      />,
    );
    const dlg = within(await screen.findByRole("dialog", { name: "Issuer inspector" }));
    await dlg.findByText(`Issuer ${status}`);
    return dlg;
  }

  it("inspector badges and draws Buy only for a proposed row", async () => {
    const dlg = await inspect("proposed");
    expect(dlg.getByText("Proposed")).toBeInTheDocument();
    expect(dlg.getByText("Buy")).toBeInTheDocument();
  });

  it.each(["blank", "na"] as const)("inspector draws no Buy or badge for a %s row", async (s) => {
    const dlg = await inspect(s);
    expect(dlg.queryByText("Proposed")).toBeNull();
    expect(dlg.queryByText("Buy")).toBeNull();
  });

  const holdMessage = "Deal fields for new-issue runs are not released yet.";
  it.each(["blank", "proposed"] as const)(
    "inspector draws dealHold and no Buy or badge for a %s row",
    async (s) => {
      const dlg = await inspect(s, holdMessage);
      expect(dlg.getByText(holdMessage)).toBeInTheDocument();
      expect(dlg.queryByText("Proposed")).toBeNull();
      expect(dlg.queryByText("Buy")).toBeNull();
    },
  );

  const payload = (rows: QueryRow[]): QueryPayload => ({
    rows,
    totalCount: rows.length,
    portfolioSummary: null,
    signalState: "ok",
    excludedCounts: { unverified: 0, preview: 0, missing: 0 },
    cohortStats: null,
    cohortTraceId: null,
    cohortQualifyingCount: 0,
    cohortExcluded: [],
  });

  it("qualitative search and timeline match and show Buy only for the proposed row", () => {
    const view = buildQualitativeView(payload([proposed, blank, na]), "buy", true);
    expect(view.shown.map((x) => x.row.key)).toEqual(["proposed"]);
    expect(view.items.map((i) => i.summary)).toEqual(["Proposed: Buy"]);
    expect(view.items.map((i) => i.issuerKey)).toEqual(["proposed"]);
  });

  it("qualitative timeline draws no Proposed text for a blank or n/a row", () => {
    const view = buildQualitativeView(payload([blank, na]), "", true);
    expect(view.shown).toHaveLength(2);
    for (const { entry } of view.shown)
      expect(entry.tags.map(([k]) => k)).not.toContain("Proposed");
    expect(view.items.map((i) => i.summary).join("|")).not.toContain("Buy");
  });
});
