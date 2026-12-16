import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChartWithTable } from "@/components/chart/ChartWithTable";
import { BentoCard, BentoGrid } from "@/components/kit/Bento";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { ModuleViewsRow } from "../report/overview/ModuleViewsRow";
import { DownsideRecoveryRow } from "./DownsideRecoveryRow";
import { IssuerInspector, TraceDrawer } from "./IssuerInspector";
import type { CoverageEnvelope, IssuerDetail, QueryRow } from "./workbenchTypes";

afterEach(cleanup);

const ratioCell = {
  metric: "net_debt_to_ebitda",
  period_label: "FY24",
  value: "3.25",
  unit: "x",
  origin: "computed" as const,
  cohort_key: null,
  note: null,
  gap_reason: null,
};
const db = (metric: string, base_value: string, downside_value: string) => ({
  metric,
  base_scenario: "Base",
  downside_scenario: "s02",
  base_value,
  downside_value,
});
const sharedRow: QueryRow = {
  key: "a",
  name: "Issuer A",
  downside: {
    scenarios: [
      {
        scenario_id: "s02",
        name: "Stress",
        ebitda_decline: "-20%",
        interest_increase: "",
      },
    ],
    dumbbells: [db("Net leverage (×)", "3.0", "4.5"), db("FCF ($m)", "12", "-5")],
  },
  recovery: {
    scenarios: {
      Base: {
        scenario: "Base",
        fulcrum_class: "2L Notes",
        classes: [
          {
            class_name: "2L Notes",
            recovery_pct: "55.0",
            claim: "200",
            recovery_amount: "110",
            unit: "US$m",
            is_fulcrum: true,
          },
        ],
      },
    },
  },
};

describe("AK-DG20 provenance, rounded edges, and expand details", () => {
  it("strips computed on Inspector while TraceDrawer retains origin badges", async () => {
    const noop = vi.fn();
    const issuerEnv: CoverageEnvelope<IssuerDetail> = {
      schemaVersion: 2,
      snapshotRevision: "r1",
      generatedAt: "2026-01-01",
      warnings: [],
      data: {
        key: "alpha",
        name: "Alpha Corp",
        composite: "B+",
        cp1: { ratio: { net_debt_to_ebitda: ratioCell } },
        tranches: [{ key: "t1", assetClass: "TLB", composite: "B+" }],
      },
    };
    render(
      <>
        <IssuerInspector
          isOpen
          onClose={noop}
          onPeer={noop}
          onTrace={noop}
          load={() => Promise.resolve(issuerEnv)}
          periodKey={null}
          showRec={false}
          peers={[]}
          queryError=""
          onRetry={() => false}
        />
        <TraceDrawer
          traceId="tr-1"
          snapshotRevision="r1"
          peers={[]}
          onClose={noop}
          localTrace={{
            formula: "Net debt / EBITDA",
            operands: [
              { metric: "Net leverage", value: "3.25", unit: "x", origin: "computed" },
              { metric: "EBITDA", value: "100", unit: "$m", origin: "stated" },
            ],
          }}
        />
      </>,
    );
    const insp = within(await screen.findByRole("dialog", { name: "Issuer inspector" }));
    expect(insp.getByRole("columnheader", { name: "Rating" })).toBeVisible();
    expect(insp.getByText("Composite rating")).toBeVisible();
    expect(insp.getByText("3.25x")).toBeVisible();
    expect(insp.queryByText(/computed/i)).toBeNull();
    const trc = within(await screen.findByRole("dialog", { name: "Trace" }));
    for (const label of ["computed", "stated"]) expect(trc.getByText(label)).toBeVisible();
  });

  it("uses rounded active edges and expands Downside, Recovery, and ChartFrame", () => {
    const css = readFileSync(
      path.resolve(import.meta.dirname, "../../../styles/clean-sheet.css"),
      "utf8",
    );
    const railRule = css.match(/^\.cs-rail-item\[aria-current="page"\][^{]*\{([^}]+)\}/m)?.[1];
    expect(railRule).toContain("forced-colors:border forced-colors:border-[Highlight]");
    expect(railRule).toContain("print:border print:border-[var(--cs-ink)]");
    const block = { type: "text" as const, line: 3, end: 3, text: "Stable." };
    const entries = [
      {
        output: { id: "cp1", module: "CP-1", label: "CP-1", href: "CP-1.md", sha256: "a" },
        sections: [
          { heading: "Findings", level: 2, line: 1, blocks: [] },
          { heading: "Bottom line", level: 3, line: 2, blocks: [block] },
        ],
        selected: true,
      },
    ] as OutputEntry[];
    const snapshot = { workspace: { runs: {} } } as unknown as Snapshot;
    const run = {
      folder: "run-1",
      issuer: "Alpha",
      title: "Full credit assessment",
      period: "As of 2026-09-30",
      asOf: "2026-09-30",
      pathway: null,
      modules: { "CP-1": { outputs: ["cp1"], default: "cp1" } },
    } as unknown as PublishedRun;
    const view = { folder: "run-1", entries, modules: [], models: [] } as unknown as ReportView;
    render(
      <>
        <ModuleViewsRow snapshot={snapshot} run={run} view={view} />
        <DownsideRecoveryRow rows={[sharedRow]} onIssuer={vi.fn()} />
        <BentoGrid>
          <BentoCard size="chart" title="Leverage path" expandable>
            <ChartWithTable
              title="Leverage path"
              chart={<div data-testid="chart-plot">Plot</div>}
              table={{ head: ["Year", "Ratio"], rows: [{ label: "FY26E", cells: ["3.00x"] }] }}
            />
          </BentoCard>
        </BentoGrid>
      </>,
    );
    const active = ["border-success-edge", "bg-surface-selected", "text-pastel-blue-ink"];
    const allStage = screen.getByRole("button", { name: /^All/ });
    expect(allStage).toHaveClass(...active);
    expect(allStage).not.toHaveClass("border-pastel-blue-ink");
    expect(screen.getByRole("button", { name: "Net leverage (×)" })).toHaveClass(...active);
    for (const [btn, tbl, text] of [
      ["Expand Base → Downside", "Downside scenario breakdown", "+1.50x"],
      ["Expand Recovery by scenario", "Recovery scenario breakdown", "$110m"],
    ] as const) {
      fireEvent.click(screen.getByRole("button", { name: btn }));
      expect(within(screen.getByRole("table", { name: tbl })).getByText(text)).toBeVisible();
    }
    expect(screen.queryByRole("table", { name: "Leverage path" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Expand Leverage path" }));
    expect(screen.getByTestId("chart-plot")).toBeVisible();
    expect(screen.getByRole("table", { name: "Leverage path" })).toBeVisible();
  });
});
