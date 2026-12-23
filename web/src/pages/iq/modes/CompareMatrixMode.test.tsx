import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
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
