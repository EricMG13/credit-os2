import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { PublishedTable } from "./ReportContent";
const table = {
  type: "table" as const,
  line: 1,
  headers: ["Attempt", "Error class"],
  rows: [{ line: 2, cells: ["1", ""] }],
};
afterEach(cleanup);
it("names an empty run-record field without describing it as handoff text", () => {
  render(<PublishedTable table={table} evidence emptyLabel="Not recorded for this call" />);
  const reason = screen.getByText("Not recorded for this call");
  expect(reason).toHaveClass("sr-only");
  expect(reason.previousElementSibling).toHaveTextContent(/^–$/u);
  expect(reason.previousElementSibling).toHaveAttribute("aria-hidden", "true");
  expect(screen.queryByText("Left blank")).toBeNull();
});
it("preserves the existing handoff empty-field label by default", () => {
  render(<PublishedTable table={table} evidence />);
  const reason = screen.getByText("Left blank");
  expect(reason).toHaveClass("sr-only");
  expect(reason.previousElementSibling).toHaveTextContent(/^–$/u);
  expect(reason.previousElementSibling).toHaveAttribute("aria-hidden", "true");
});
