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
  expect(screen.getByText("Not recorded for this call")).toHaveClass("sr-only");
  expect(screen.queryByText("Left blank")).toBeNull();
});
it("preserves the existing handoff empty-field label by default", () => {
  render(<PublishedTable table={table} evidence />);
  expect(screen.getByText("Left blank")).toHaveClass("sr-only");
});
