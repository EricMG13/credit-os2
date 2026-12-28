// Answer key M1 (ReportContent) of the 2026-12-19 a11y Mediums (spec v2): an empty published-table
// cell draws an aria-hidden dash and its label (Left blank, or the caller's emptyLabel) as sr-only
// text; no role-less span carries aria-label.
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

const dashesIn = (root: HTMLElement) =>
  [...root.querySelectorAll("span")].filter((span) => /^[–—]$/.test(span.textContent));

it("M1 an empty cell draws an aria-hidden dash and Left blank as sr-only text", () => {
  const { container } = render(<PublishedTable table={table} evidence />);
  expect(screen.getByText("Left blank")).toHaveClass("sr-only");
  const dashes = dashesIn(container);
  expect(dashes).toHaveLength(1);
  expect(dashes[0]).toHaveAttribute("aria-hidden", "true");
  expect(container.querySelectorAll("span[aria-label]:not([role])")).toHaveLength(0);
});

it("M1 a caller's emptyLabel is the sr-only text, not Left blank", () => {
  const { container } = render(
    <PublishedTable table={table} evidence emptyLabel="Not recorded for this call" />,
  );
  expect(screen.getByText("Not recorded for this call")).toHaveClass("sr-only");
  expect(screen.queryByText("Left blank")).toBeNull();
  const dashes = dashesIn(container);
  expect(dashes).toHaveLength(1);
  expect(dashes[0]).toHaveAttribute("aria-hidden", "true");
  expect(container.querySelectorAll("span[aria-label]:not([role])")).toHaveLength(0);
});
