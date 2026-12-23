import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ToolEventReply } from "./api";
import { EvidenceBreakdownCard } from "./EvidenceBreakdownCard";
import type { EvidenceBreakdown } from "./EvidenceBreakdownCard";
import { installIqTestCleanup } from "./iqTestHelpers";
import { ToolTimeline } from "./ToolTimeline";

installIqTestCleanup();

const breakdown: EvidenceBreakdown = {
  dimensions: {
    scope: "verified",
    event_id: "not_recorded",
    event_date: "not_supplied",
    period: "mismatch",
    instrument: "not_applicable",
    terms_version: "not_applicable",
  },
  mismatchDetails: { period: { expected: "Q3 2026", observed: "Q2 2026" } },
};

const evidenceCall: ToolEventReply = {
  id: 1,
  messageId: 4,
  seqKey: "call-1",
  toolName: "check_evidence",
  phase: "end",
  outcome: "ok",
  at: "2026-12-22T09:00:00Z",
};

it("pairs each evidence dimension with its verdict and describes the period mismatch", () => {
  render(<EvidenceBreakdownCard breakdown={breakdown} />);

  const card = screen.getByRole("region", { name: "Evidence breakdown" });
  const verdicts = [
    ["Scope", "Verified"],
    ["Event", "Not recorded"],
    ["Date", "Not supplied"],
    ["Period", "Mismatch"],
    ["Instrument", "Not applicable"],
    ["Terms version", "Not applicable"],
  ] as const;
  for (const [label, verdict] of verdicts) {
    expect(within(card).getByText(label).parentElement).toHaveTextContent(verdict);
  }

  expect(within(card).getByText("Expected").nextElementSibling).toHaveTextContent("Q3 2026");
  expect(within(card).getByText("Observed").nextElementSibling).toHaveTextContent("Q2 2026");
});

it("explains a mismatch using wire data when the comparison values are unavailable", () => {
  render(
    <EvidenceBreakdownCard
      breakdown={{
        dimensions: { ...breakdown.dimensions, event_date: "mismatch" },
        gaps: [{ field: "event", reason: "event_after_run" }],
      }}
    />,
  );

  expect(screen.getByText("Event date is after the run’s as-of date")).toBeVisible();
  expect(screen.getByText("Expected and observed values unavailable")).toBeVisible();
  expect(screen.queryByText("Q2 2026")).not.toBeInTheDocument();
});

it("shows only the breakdown keyed to a timeline entry when expanded", () => {
  const events = [
    evidenceCall,
    { ...evidenceCall, id: 2, seqKey: "constructor", toolName: "run_figures" },
  ];
  const { rerender } = render(<ToolTimeline events={events} />);
  const toggle = screen.getByRole("button", { name: "Used 2 tools" });
  fireEvent.click(toggle);

  expect(screen.getByText("Check evidence")).toBeVisible();
  expect(screen.getByText("Check figures")).toBeVisible();
  expect(screen.queryByRole("region", { name: "Evidence breakdown" })).not.toBeInTheDocument();

  rerender(
    <ToolTimeline
      events={events}
      evidenceBreakdowns={{ [evidenceCall.seqKey]: breakdown, "unmatched-call": breakdown }}
    />,
  );
  const card = screen.getByRole("region", { name: "Evidence breakdown" });
  expect(screen.getByText("Check evidence").closest("li")).toContainElement(card);

  fireEvent.click(toggle);
  expect(screen.queryByRole("region", { name: "Evidence breakdown" })).not.toBeInTheDocument();
});
