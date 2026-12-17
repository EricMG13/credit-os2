import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChartWithTable } from "@/components/chart/ChartWithTable";
import { BentoCard } from "@/components/kit/Bento";
import { bottomLine } from "../report/leads/lead.fixture";
import { ModuleViewsRow } from "../report/overview/ModuleViewsRow";
import { entry, rowProps } from "../report/overview/rows.fixture";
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
const scenario = (scenario_id: string, name: string, ebitda_decline: string) => ({
  scenario_id,
  name,
  ebitda_decline,
  interest_increase: "",
});
const recoveryClass = {
  class_name: "2L Notes",
  recovery_pct: "55.0",
  claim: "200",
  recovery_amount: "110",
  unit: "US$m",
  is_fulcrum: true,
};
const baseRecovery = { scenario: "Base", fulcrum_class: "2L Notes", classes: [recoveryClass] };
const sharedRow: QueryRow = {
  key: "a",
  name: "Issuer A",
  downside: {
    scenarios: [
      scenario("s02", "Severe", "-20%"),
      scenario("s03", "Stress", "-5%"),
      scenario("s04", "Stress", "-10%"),
      scenario("s05", "s02", "-40%"),
    ],
    dumbbells: (
      [
        ["Net leverage (×)", "3.0", "4.5", "SEVERE"],
        ["FCF ($m)", "12", "-5", "S02 - SEVERE"],
        ["Debt ($m)", "120", "100", "s02"],
        ["Coverage (×)", "5.0", "4.0", "Stress"],
      ] as const
    ).map(([metric, base_value, downside_value, downside_scenario]) => ({
      metric,
      base_scenario: "Base",
      downside_scenario,
      base_value,
      downside_value,
    })),
  },
  recovery: { scenarios: { Base: baseRecovery } },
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
    const { unmount } = render(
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
      />,
    );
    const insp = within(await screen.findByRole("dialog", { name: "Issuer inspector" }));
    expect(await insp.findByRole("columnheader", { name: "Rating" })).toBeVisible();
    expect(insp.getByText("Composite rating")).toBeVisible();
    expect(insp.getByText("3.25x")).toBeVisible();
    expect(insp.queryByText(/computed/i)).toBeNull();
    unmount();
    render(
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
      />,
    );
    const trc = within(await screen.findByRole("dialog", { name: "Trace" }));
    for (const label of ["computed", "stated"]) expect(await trc.findByText(label)).toBeVisible();
  });

  it("uses rounded active edges and expands Downside, Recovery, and ChartFrame", () => {
    const css = readFileSync(join(import.meta.dirname, "../../../styles/clean-sheet.css"), "utf8");
    const railRule = css.match(/^\.cs-rail-item\[aria-current="page"\][^{]*\{([^}]+)\}/m)?.[1];
    expect(railRule).toContain("forced-colors:border forced-colors:border-[Highlight]");
    expect(railRule).toContain("print:border print:border-[var(--cs-ink)]");
    const cp1 = entry("CP-1", [], bottomLine("Stable."));
    const props = rowProps([cp1]);
    props.run.modules = { "CP-1": { outputs: [cp1.output.id], default: cp1.output.id } };
    const cards = (row: QueryRow) => (
      <>
        <ModuleViewsRow {...props} />
        <DownsideRecoveryRow rows={[row]} onIssuer={vi.fn()} />
        <BentoCard size="chart" title="Leverage path" expandable>
          <ChartWithTable
            title="Leverage path"
            chart={<div data-testid="chart-plot">Plot</div>}
            table={{ head: ["Year", "Ratio"], rows: [{ label: "FY26E", cells: ["3.50x"] }] }}
          />
        </BentoCard>
      </>
    );
    const { rerender } = render(cards(sharedRow));
    const active = ["border-success-edge", "bg-surface-selected", "text-pastel-blue-ink"];
    const allStage = screen.getByRole("button", { name: /^All/ });
    expect(allStage).toHaveClass(...active);
    expect(allStage).not.toHaveClass("border-pastel-blue-ink");
    expect(screen.getByRole("button", { name: "Net leverage (×)" })).toHaveClass(...active);
    const downside = "Downside scenario breakdown";
    fireEvent.click(screen.getByRole("button", { name: "Expand Recovery by scenario" }));
    const tableOf = (name: string) => within(screen.getByRole("table", { name }));
    expect(tableOf("Recovery scenario breakdown").getByText("$110m")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Expand Base → Downside" }));
    const table = tableOf(downside);
    expect(table.getByText("+1.50x")).toBeVisible();
    const shocks = table
      .getAllByRole("row")
      .slice(1)
      .map((row) => within(row).getAllByRole("cell")[2]?.textContent);
    expect(shocks).toEqual(["EBITDA -20%", "EBITDA -20%", "EBITDA -20%", "–"]);
    rerender(cards({ ...sharedRow, recovery: undefined }));
    const collapse = screen.getByRole("button", { name: "Collapse Base → Downside" });
    expect(collapse).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("table", { name: downside })).toBeNull();
    expect(screen.getByRole("button", { name: "Expand Base → Downside" })).toHaveFocus();
    expect(screen.queryByRole("table", { name: "Leverage path" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Expand Leverage path" }));
    expect(screen.getByTestId("chart-plot")).toBeVisible();
    expect(tableOf("Leverage path").getByRole("cell", { name: "3.50x" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Collapse Leverage path" }));
    expect(screen.queryByRole("table", { name: "Leverage path" })).toBeNull();
  });
});
