import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { CohortComparisonPayload, TypedComparisonItem } from "../apiV2";
import CompareMatrixMode from "./CompareMatrixMode";

afterEach(cleanup);

// Wire representation of the sealed AE-5 comparison.
const matrix = {
  rows: [
    { issuer: "PrimaryCo", value: "4.2", display: "4.2x", flag: null },
    { issuer: "Peer 1", value: "3.8", display: "3.8x", flag: null },
    { issuer: "Peer 2", value: "4.5", display: "4.5x", flag: null },
    { issuer: "Peer 3", value: "5.1", display: "5.1x", flag: null },
    { issuer: "Peer 4", value: null, display: "Not recorded", flag: null },
    { issuer: "Peer 5", value: "3.6", display: "3.6x", flag: "Definition mismatch" },
  ],
  median: "4.35",
} as const;

it("keeps the no-prop heading and unavailable message", () => {
  render(<CompareMatrixMode />);

  expect(screen.getByRole("heading", { name: "Issuer comparison" })).toBeVisible();
  expect(screen.getByText(/comparisons .+ are unavailable in this view/)).toBeVisible();
  expect(screen.queryByRole("table")).toBeNull();
});

it("shows the six issuers in backend order with their exact displays and median", () => {
  render(<CompareMatrixMode matrix={matrix} metric="Net leverage" />);

  const region = screen.getByRole("region", { name: "Issuer comparison matrix" });
  expect(region).toHaveAttribute("tabindex", "0");
  const table = within(region).getByRole("table");
  expect(within(table).getByRole("columnheader", { name: "Issuer" })).toBeVisible();
  expect(within(table).getByRole("columnheader", { name: "Net leverage" })).toBeVisible();
  expect(
    within(table)
      .getAllByRole("rowheader")
      .map((header) => header.textContent),
  ).toEqual(["PrimaryCo", "Peer 1", "Peer 2", "Peer 3", "Peer 4", "Peer 5", "Cohort median"]);
  const values = within(table).getAllByRole("cell");
  expect(values.slice(0, 4).map((cell) => cell.textContent)).toEqual([
    "4.2x",
    "3.8x",
    "4.5x",
    "5.1x",
  ]);
  const mismatch = within(table).getByRole("row", { name: /Peer 5/ });
  expect(within(mismatch).getByText("3.6x")).toBeVisible();
  expect(within(mismatch).getByText("Definition mismatch")).toHaveClass("bg-pastel-amber-fill");
  expect(within(table).getByText("Not recorded")).toHaveClass("bg-pastel-grey-fill");
  expect(within(table).getByRole("cell", { name: "4.35" })).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
});

it("preserves a reported zero and the precision and units of the supplied median", () => {
  const zero = { issuer: "Zero Co", value: "0", display: "0", flag: null };
  const precise = "4.150000000000000000000000000000000001x";
  render(<CompareMatrixMode matrix={{ rows: [...matrix.rows, zero], median: precise }} />);

  expect(screen.getByRole("cell", { name: "0" })).toBeVisible();
  expect(screen.getByRole("cell", { name: "Not recorded" })).toBeVisible();
  expect(screen.getByRole("cell", { name: precise })).toBeVisible();
});

it("sends the selected wire row to Trace and promotes through the supplied callback", () => {
  const select = vi.fn<(cell: unknown) => void>();
  const promote = vi.fn<() => void>();
  render(
    <CompareMatrixMode
      matrix={matrix}
      metric="Net leverage"
      onSelectCell={select}
      onPromoteMatrix={promote}
    />,
  );

  fireEvent.click(screen.getByRole("button", { name: /View evidence for Peer 5, Net leverage/ }));
  expect(select).toHaveBeenCalledExactlyOnceWith(matrix.rows[5]);

  const promoteButton = screen.getByRole("button", { name: "Promote to note" });
  expect(promoteButton).toHaveClass("focus-visible:outline-2", "focus-visible:outline-offset-2");
  fireEvent.click(promoteButton);
  expect(promote).toHaveBeenCalledTimes(1);
});

it("shows progress and allows retry after failure without displaying an old result", () => {
  const retry = vi.fn<() => void>();
  const { rerender } = render(<CompareMatrixMode loading />);
  expect(screen.getByRole("status")).toHaveTextContent("Loading issuer comparison");

  rerender(<CompareMatrixMode matrix={matrix} error onRetry={retry} />);
  expect(screen.getByRole("alert")).toHaveTextContent("The issuer comparison could not be loaded.");
  expect(screen.queryByRole("table")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(retry).toHaveBeenCalledTimes(1);
});

it("distinguishes an empty result from a result with no comparable median", () => {
  const { rerender } = render(<CompareMatrixMode matrix={{ rows: [], median: null }} />);
  expect(screen.getByText("No issuer figures were returned.")).toBeVisible();
  expect(screen.queryByRole("table")).toBeNull();

  rerender(<CompareMatrixMode matrix={{ rows: [matrix.rows[4]], median: null }} />);
  expect(screen.getByRole("cell", { name: "Not recorded" })).toBeVisible();
  expect(screen.getByRole("cell", { name: "Not available" })).toBeVisible();
});

const dimensions = {
  metric: "Net leverage",
  period: "FY2025",
  unit: "x",
  definition: "net",
  currency: null,
  scale: null,
  instrumentScope: null,
} as const;

const typedMatrix = {
  order: "neutral",
  basis: {
    ...dimensions,
    quantityFamily: "ratio",
    subjectIssuerId: "id:A",
    expectedInstruments: {},
  },
  cohortMembers: ["id:A", "id:B", "id:C", "id:D", "id:E", "id:F"],
  rows: [
    { issuerName: "A", value: "4.2", display: "4.2x", flag: null, exclusionReason: null },
    { issuerName: "B", value: "3.8", display: "3.8x", flag: null, exclusionReason: null },
    { issuerName: "C", value: "4.5", display: "4.5x", flag: null, exclusionReason: null },
    { issuerName: "D", value: "5.1", display: "5.1x", flag: null, exclusionReason: null },
    {
      issuerName: "E",
      value: null,
      display: "Not recorded",
      flag: null,
      exclusionReason: "Not recorded",
    },
    {
      issuerName: "F",
      value: "3.6",
      display: "3.6x",
      flag: "Definition mismatch",
      exclusionReason: "Definition mismatch",
      definition: "gross",
    },
  ].map((row) => ({
    ...dimensions,
    instrumentId: null,
    issuerId: `id:${row.issuerName}`,
    eligible: row.exclusionReason === null,
    sourceRef: `Evidence for ${row.issuerName}`,
    ...row,
  })),
  subjectIncluded: { median: "4.35", includedCount: 4, withheld: false, withheldReason: null },
  peersOnly: { median: "4.5", includedCount: 3, withheld: false, withheldReason: null },
} as const;

const direct = (matrix: CohortComparisonPayload = typedMatrix): TypedComparisonItem => ({
  resultId: "00001111222233334444555566667777",
  resultVersion: 1,
  messageId: null,
  kind: "comparison",
  stepId: null,
  variant: "direct",
  reviewState: "current",
  reviewReason: null,
  requiresFreshDecision: false,
  sourcePins: [{ issuerKey: "id:F", folder: "source-run-F" }],
  payload: matrix,
  comparison: matrix,
  matrix,
});

it("shows both exact medians in neutral order and keeps row evidence in the trace", async () => {
  const typedResult = direct();
  const select = vi.fn();
  const keep = vi.fn();
  render(
    <CompareMatrixMode
      typedResult={typedResult}
      noteWritesEnabled
      onKeepComparison={keep}
      onSelectRowTrace={select}
    />,
  );
  const table = screen.getByRole("table");
  expect(
    within(table)
      .getAllByRole("rowheader")
      .map((header) => header.textContent.replace(/\s*Subject$/, "")),
  ).toEqual(["A", "B", "C", "D", "E", "F"]);
  expect(screen.getByText("4.35")).toBeVisible();
  expect(screen.getByText("4 eligible")).toBeVisible();
  expect(screen.getByText("4.5")).toBeVisible();
  expect(screen.getByText("3 eligible")).toBeVisible();
  expect(within(table).getByRole("row", { name: /^F/ })).toHaveTextContent("Definition mismatch");
  expect(screen.queryByText("source-run-F")).toBeNull();
  const peers = screen.getByRole("button", { name: /Peers only/ });
  fireEvent.click(peers);
  expect(peers).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByText("Outside peer view")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Keep to note" }));
  expect(keep).toHaveBeenCalledExactlyOnceWith(typedResult);
  fireEvent.click(screen.getByRole("button", { name: "View evidence for F, Net leverage" }));
  const trace = within(await screen.findByRole("dialog", { name: "Comparison evidence" }));
  expect(trace.getByText("Evidence for F")).toBeVisible();
  expect(trace.getByText("source-run-F")).toBeVisible();
  expect(select).toHaveBeenCalledExactlyOnceWith(typedResult.matrix?.rows[5]);
});

it("keeps six rows when both views are withheld and preserves zero and exact exclusions", () => {
  const withheld = {
    median: null,
    includedCount: 2,
    withheld: true,
    withheldReason: "Withheld: fewer than three eligible rows (2 eligible).",
  } as const;
  const reasons = [
    "instrument ID mismatch",
    "Conflicting issuer observations",
    "period mismatch, instrument scope mismatch",
  ];
  const altered = {
    ...typedMatrix,
    rows: typedMatrix.rows.map((row, index) => {
      const reason = reasons[index - 1];
      if (index === 0) return { ...row, value: "0", display: "0" };
      return reason ? { ...row, eligible: false, exclusionReason: reason } : row;
    }),
    subjectIncluded: withheld,
    peersOnly: {
      ...withheld,
      includedCount: 1,
      withheldReason: "Withheld: fewer than three eligible rows (1 eligible).",
    },
  } satisfies CohortComparisonPayload;
  render(<CompareMatrixMode typedResult={direct(altered)} />);
  expect(screen.getAllByRole("rowheader")).toHaveLength(6);
  expect(screen.getByRole("cell", { name: "0" })).toBeVisible();
  expect(
    screen
      .getAllByText("Not recorded")
      .some((item) => item.classList.contains("bg-pastel-grey-fill")),
  ).toBe(true);
  for (const reason of reasons)
    expect(screen.getByText(reason)).toHaveClass("bg-pastel-amber-fill");
  expect(screen.getByText(withheld.withheldReason)).toBeVisible();
  expect(screen.getByText("Withheld: fewer than three eligible rows (1 eligible).")).toBeVisible();
});

it("closes the trace on revocation and replaces all findings with the neutral state", async () => {
  const keep = vi.fn();
  const { rerender } = render(
    <CompareMatrixMode typedResult={direct()} noteWritesEnabled={false} onKeepComparison={keep} />,
  );
  expect(
    screen.getByText("Keeping to Research Notes is disabled in this workspace."),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "Keep to note" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /Claim trace/ }));
  expect(await screen.findByRole("dialog")).toBeVisible();
  rerender(<CompareMatrixMode typedResult={direct()} unavailable />);
  expect(screen.getByRole("status")).toHaveTextContent("This comparison is unavailable.");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.queryByText(/4\.35|mismatch|eligible|source-run-F/)).toBeNull();
});

it("identifies the result in the claim badge while write policy is unknown", () => {
  const result = direct();
  render(<CompareMatrixMode typedResult={result} />);
  const badge = screen.getByRole("button", { name: new RegExp(result.resultId) });
  expect(badge).toHaveTextContent(result.resultId.slice(0, 8));
  expect(badge).toHaveTextContent("v1 · Claim trace");
  expect(
    screen.getByText("Keeping to Research Notes is disabled in this workspace."),
  ).toBeVisible();
});
