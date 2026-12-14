import { readFileSync } from "node:fs";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { CreditRiskLens } from "../workbench/CreditRiskLens";
import { MonitorLens } from "../workbench/MonitorLens";
import { MonitorRatingTabbedCard } from "../workbench/MonitorRatingTabbedCard";
import { ScatterAndCurveView } from "../workbench/ScatterAndCurveView";
import type { QueryPayload } from "../workbench/workbenchTypes";
import { ForecastScope } from "./LegacyForecast";
import { portfolioLimits } from "./PortfolioLimits";

it.each([
  "./PortfolioLimits.tsx",
  "./LegacyForecast.tsx",
  "../workbench/MonitorLens.tsx",
  "../workbench/MonitorRatingTabbedCard.tsx",
  "../workbench/CreditRiskLens.tsx",
  "../workbench/ScatterAndCurveView.tsx",
])("%s uses no native details or motion opt-out", (file) => {
  const source = readFileSync(new URL(file, import.meta.url), "utf8");
  expect(source).not.toMatch(/<details\b|\bh\(\s*["']details["']|\bmotion-none\b/u);
});

function disclosure(name: string | RegExp, initiallyOpen = false) {
  const trigger = screen.getByRole("button", { name, exact: true });
  expect(trigger.tagName).toBe("BUTTON");
  const panelId = trigger.getAttribute("aria-controls");
  expect(panelId).toBeTruthy();
  const panel = document.getElementById(panelId ?? "");
  if (!panel) throw new Error("The disclosure trigger must control a mounted panel");

  const current = (open: boolean) => {
    expect(trigger).toHaveAttribute("aria-expanded", String(open));
    expect(document.getElementById(panel.id)).toBe(panel);
    if (open) {
      expect(panel).not.toHaveAttribute("hidden");
      expect(panel).toBeVisible();
    } else {
      expect(panel).toHaveAttribute("hidden", "until-found");
      expect(panel).not.toBeVisible();
      expect(within(panel).queryAllByRole("link")).toHaveLength(0);
      expect(within(panel).queryAllByRole("button")).toHaveLength(0);
    }
  };

  current(initiallyOpen);
  return {
    trigger,
    content: within(panel),
    async toggle(open: boolean) {
      fireEvent.click(trigger);
      expect(trigger).toHaveAttribute("aria-expanded", String(open));
      await waitFor(() => {
        current(open);
      });
    },
  };
}

it("keeps published exposures and proposals closed until requested, with the written table intact", async () => {
  render(
    portfolioLimits(
      {
        line: 14,
        headers: [
          "Limit",
          "Current exposure",
          "Proposed exposure",
          "Limit value",
          "Reporting unit",
          "Basis and limitation",
        ],
        rows: [["Single issuer", "2.50", "3.00", "5.00", "% NAV", "Desk mandate"]],
      },
      {
        folder: "run-2026-01",
        output: "CP-6",
        sha256: "a".repeat(64),
        asOf: "2026-01-31",
        tableLines: [14],
      },
      { title: "Portfolio limits" },
    ),
  );
  const name = "Published exposures and proposals";
  const section = disclosure(name);
  expect(section.trigger).toHaveClass("min-h-8", "max-[480px]:min-h-11");
  expect(section.trigger.querySelectorAll("svg")).toHaveLength(1);
  expect(section.content.queryByRole("table", { name })).toBeNull();
  await section.toggle(true);
  const table = within(section.content.getByRole("table", { name }));
  expect(table.getByRole("cell", { name: "3.00", exact: true })).toBeVisible();
  expect(table.getByRole("cell", { name: "Desk mandate", exact: true })).toBeVisible();
  await section.toggle(false);
  expect(section.content.queryByRole("table", { name })).toBeNull();
});

it("keeps the model scope notes and their Evidence link inside a closed disclosure", async () => {
  const note = "Base period is twelve months to 30 June 2026.";
  render(<ForecastScope model={{ cashflow: { limits: [note] } }} />);
  const section = disclosure("Model scope and basis");
  expect(section.content.getByText(note)).toBeInTheDocument();
  await section.toggle(true);
  expect(section.content.getByText(note)).toBeVisible();
  expect(
    section.content.getByRole("link", { name: "Full model notes and limitations" }),
  ).toHaveAttribute("href", "#evidence/record/notes");
  await section.toggle(false);
});

const emptyScope: QueryPayload = {
  rows: [],
  totalCount: 0,
  portfolioSummary: null,
  signalState: null,
  excludedCounts: { unverified: 0, preview: 0, missing: 0 },
  cohortStats: null,
  cohortTraceId: null,
  cohortQualifyingCount: 0,
  cohortExcluded: [],
};

function expectGapBadge(trigger: HTMLElement) {
  expect(trigger).toHaveClass("cs-cov-flag", "inline-flex", "min-h-8", "items-center");
}

it("starts with the Monitor gap badge collapsed and keeps the two named gaps", async () => {
  render(
    <MonitorLens
      data={emptyScope}
      showRec
      canStart={false}
      heatmapRows={[]}
      activeCell={null}
      onSelectCell={vi.fn()}
    >
      {null}
    </MonitorLens>,
  );
  const section = disclosure("What's missing · 2");
  expectGapBadge(section.trigger);
  await section.toggle(true);
  expect(section.content.getByText("Fundamental credit · Credit Score × Valuation")).toBeVisible();
  await section.toggle(false);
});

it("starts with Credit Risk gaps open and retains the badge and the written limitations", async () => {
  render(
    <CreditRiskLens
      rows={[{ key: "issuer-1", name: "Issuer 1", runState: "Delivered" }]}
      snapshotRevision="rev"
      onIssuer={vi.fn()}
      onTrace={vi.fn()}
    />,
  );
  const section = disclosure("What's missing · 4", true);
  expectGapBadge(section.trigger);
  const gap = section.content.getByText(/Downside stress not supplied \(0 of 1 issuers\)/u);
  expect(gap).toBeVisible();
  await section.toggle(false);
  expect(gap).not.toBeVisible();
  await section.toggle(true);
  expect(gap).toBeVisible();
});

it("keeps dated ratings initially closed and preserves the median and weighted trace actions", async () => {
  const onTrace = vi.fn();
  const date = "2026-03-31";
  render(
    <MonitorRatingTabbedCard
      rows={[]}
      monitor={{
        rated: 1,
        cappedCount: 0,
        medianRank: 16,
        outlooks: {},
        runStates: {},
        recommendations: {},
        rvLoaded: true,
        hasCovenants: false,
        hasDownside: false,
        medianDm: null,
        medianChange: null,
        ratingTransitions: {
          window: "3M",
          upgrades: 0,
          downgrades: 1,
          unchanged: 0,
          matched: 1,
          total: 1,
          priorMedianRank: 15,
          latestMedianRank: 16,
          trendPoints: [
            { date: "2026-01-31", medianRank: 15 },
            { date: "2026-02-28", medianRank: 15 },
            {
              date,
              medianRank: 16,
              traceId: "median-mar",
              weightedRank: 15,
              weightedTraceId: "weighted-mar",
              weightedCount: 1,
              total: 1,
            },
          ],
        },
      }}
      rvLoaded
      periodKey={null}
      portfolioActive
      expanded={false}
      onToggleExpand={vi.fn()}
      onTrace={onTrace}
    />,
  );
  fireEvent.click(screen.getByRole("tab", { name: "Transitions" }));
  const section = disclosure("Dated rating values and traces");
  await section.toggle(true);
  expect(
    section.content.getByText(/2026-03-31 · Median B-.*Weighted B \(1 \/ 1 rated\)/u),
  ).toBeVisible();
  for (const [kind, id] of [
    ["median", "median-mar"],
    ["weighted", "weighted-mar"],
  ] as const) {
    const trace = section.content.getByRole("button", {
      name: "Trace for " + kind + " rating on " + date,
    });
    expect(trace).toBeEnabled();
    fireEvent.click(trace);
    expect(onTrace).toHaveBeenLastCalledWith(id, expect.objectContaining({ target: trace }));
  }
  await section.toggle(false);
});

it("starts the enabled OLS trace collapsed and preserves the computed badge, caption and operands", async () => {
  render(
    <ScatterAndCurveView
      rows={[1, 2, 3, 4, 5].map((n) => ({
        key: String(n),
        name: "Issuer " + String(n),
        runAsOf: "2026-01-01",
        creditScore: n,
        rv: { Currency: "USD", mid_3y_dm: Number(n === 1) },
      }))}
      periodKey={null}
      snapshotRevision="rev"
      selectedKeys={new Set()}
      reloadRevision={vi.fn()}
      onIssuer={vi.fn()}
    />,
  );
  fireEvent.change(screen.getByLabelText("X axis"), { target: { value: "rec.credit_score" } });
  expect(screen.queryByText("OLS fit Trace")).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: "Show OLS fit (computed)" }));
  const section = disclosure(/^computed R²: 0\.50 · n = 5 · OLS fit Trace$/u);
  expect(within(section.trigger).getByText("computed", { exact: true })).toHaveClass(
    "cs-cov-computed",
  );
  await section.toggle(true);
  expect(section.content.getByText("Slope -1/5 · Intercept 4/5")).toBeVisible();
  expect(section.content.getByText("Issuer 1 · 2/5 bps above line")).toBeVisible();
  await section.toggle(false);
});
