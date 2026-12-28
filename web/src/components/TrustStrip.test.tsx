import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { trustStripOf } from "@/pages/connected/publishedReport";
import type { PublishedRun, Snapshot, TrustStripData } from "@/pages/connected/publishedReport";
import { CallRow, TrancheCalls } from "@/pages/connected/report/overview/CallRow";
import { buildReportView } from "@/pages/connected/reportView";
import { SnapshotApp } from "@/snapshot/SnapshotApp";
import { makePayload } from "@/snapshot/components/payload.fixture";
import { ConfidenceGauge } from "./kit/ConfidenceGauge";
import { TrustStrip } from "./TrustStrip";

afterEach(cleanup);

const strip: TrustStripData = {
  schema_version: "1",
  evidence: {
    deal_stage: "marketed",
    band: "Preliminary",
    core_present: 4,
    core_due: 4,
    supp_present: 0,
    supp_due: 4,
    solvency_core_ok: true,
  },
  grounding: {
    band: "Strong",
    assessable: 16,
    verified_assessable: 15,
    critical_errors: 0,
    material_errors: 0,
    minor_errors: 0,
  },
  readiness: {
    band: "Conditional",
    blocking_count: 0,
    conditional_count: 2,
    blockers: [
      {
        id: "executed-agreement",
        item: "Executed credit agreement pending",
        severity: "conditional",
        module: "CP-4",
        locator: "Terms",
      },
      {
        id: "final-pricing",
        item: "Final pricing pending",
        severity: "conditional",
        module: "CP-3",
        locator: "Pricing",
      },
    ],
  },
};

it.each([
  ["Price talk", "Missing documents · Price talk"],
  ["Summary terms (summary_terms+)", "Missing documents · Summary terms or a fuller agreement"],
])("names %s only on the full strip", (name, expected) => {
  const data: TrustStripData = {
    ...strip,
    evidence: {
      deal_stage: "marketed",
      core_due: 4,
      supp_present: 0,
      supp_due: 4,
      solvency_core_ok: true,
      band: "Sparse",
      core_present: 3,
      missing_due: [name],
    },
  };
  const { rerender } = render(<TrustStrip data={data} />);
  expect(screen.getByText(expected)).toBeVisible();
  rerender(<TrustStrip data={data} compact />);
  expect(screen.queryByText(expected)).toBeNull();
});

it.each([
  "This run has no credit scorecard, so no score or call is given.",
  "The instrument assessment was stopped before completion.",
])("puts the reason beside the strip under tranche proposals on both pages · %s", (reason) => {
  function checkReason() {
    expect(screen.getByText("Tranche proposals")).toBeVisible();
    expect(screen.getByText(reason)).toBeVisible();
    expect(screen.queryByRole("list", { name: "Tranche proposals" })).toBeNull();
  }

  const { unmount } = render(
    <TrancheCalls run={{ publicationVerified: true, trust_strip: strip, deal_hold: reason }} />,
  );
  checkReason();
  unmount();

  const payload = { ...makePayload(), trust_strip: strip, deal_hold: reason };
  render(<SnapshotApp payload={payload} initialAnalyst={null} pristineDocHtml="" />);
  checkReason();
});

it("shows the three AE-1 bands and due-document counts", () => {
  render(<TrustStrip data={strip} />);
  expect(screen.getByText("Evidence · Preliminary")).toBeVisible();
  expect(screen.getByText("Grounding · Strong")).toBeVisible();
  expect(screen.getByText("Core documents 4/4 · Supporting 0/4")).toBeVisible();
  const trigger = screen.getByRole("button", { name: "Readiness · Conditional" });
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(trigger);
  expect(screen.getByText(/Executed credit agreement pending/)).toBeVisible();
  expect(screen.getByText(/Final pricing pending/)).toBeVisible();
  expect(screen.queryByRole("link")).toBeNull();
});

it("prioritizes blocking items, links overflow and restores focus on Escape", () => {
  render(
    <TrustStrip
      compact
      data={{
        ...strip,
        readiness: {
          band: "Not Decidable",
          blocking_count: 1,
          conditional_count: 3,
          blockers: [
            ...strip.readiness.blockers,
            {
              id: "covenants",
              item: "Covenants pending",
              severity: "conditional",
              module: "CP-4",
              locator: "",
            },
            {
              id: "audit",
              item: "Audited financials missing",
              severity: "blocking",
              module: "CP-2",
              locator: "",
            },
          ],
        },
      }}
    />,
  );
  const trigger = screen.getByRole("button", { name: "Readiness · Not Decidable" });
  fireEvent.click(trigger);
  const items = screen.getAllByRole("listitem");
  expect(items).toHaveLength(3);
  expect(items[0]).toHaveTextContent("Blocking · Audited financials missing");
  expect(screen.queryByText(/Covenants pending/)).toBeNull();
  const more = screen.getByRole("link", { name: "+1 more in Evidence" });
  expect(more).toHaveAttribute("href", "#evidence");
  more.focus();
  fireEvent.keyDown(more, { key: "Escape" });
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(trigger).toHaveFocus();
  expect(screen.queryByRole("link")).toBeNull();
});

it("passes through the backend strip and keeps archived axes unknown", () => {
  const archived = { ...strip, legacy_archive: true };
  expect(trustStripOf({ trust_strip: archived })).toBe(archived);
  expect(trustStripOf({})).toEqual({ legacy: true });
  render(<ConfidenceGauge trustStrip={archived} value={53} band="Low" />);
  expect(screen.getByText("Legacy Archive")).toBeVisible();
  expect(screen.getByText("Grounding · Strong")).toBeVisible();
  expect(screen.queryByRole("meter")).toBeNull();
});

it("shows the published Trust Strip on Overview without a historical module score", () => {
  const run: PublishedRun = {
    folder: "run-1",
    issuer: "PrimaryCo",
    title: "Full credit assessment",
    period: "FY2025",
    asOf: "2026-03-31",
    pathway: "full_credit_assessment",
    modules: {},
    trust_strip: strip,
    evidence: {
      sources: [],
      unused: [],
      unrecorded: [],
      noSourcesModules: [],
      handoffs: [],
      zip: null,
      downloads: [],
      record: { hashes: [], instructions: [], calls: [], cap: null },
    },
  };
  const snapshot: Snapshot = {
    catalogue: { real: [] },
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  };
  const view = buildReportView(snapshot, run.folder, run);
  render(<CallRow run={run} snapshot={snapshot} view={view} />);
  expect(screen.getByRole("region", { name: "Trust strip" })).toBeVisible();
  expect(screen.getByText("Evidence · Preliminary")).toBeVisible();
  expect(screen.queryByRole("region", { name: "Confidence" })).toBeNull();
});
