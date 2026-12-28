// Answer key (docs/rulings/2026-12-01-unsettled-rating-status.md), on the written status without
// emphasis marks. Past: it starts with superseded, withdrawn, replaced or historical; the row is
// drawn under "Other rating records". Unsettled: not past, but a past action is named anywhere; the
// row stays in its agency column, marked "Not read as current". Current: anything else.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { Table } from "../../publishedReport";
import { RatingRegister } from "./ratingRegister";

afterEach(cleanup);

function moody(rows: Table["rows"]) {
  const table: Table = {
    type: "table",
    line: 10,
    headers: [
      "Agency",
      "Issuer/instrument",
      "Rating",
      "Outlook/watch",
      "Effective date",
      "Status",
      "Notches to next trigger",
    ],
    rows,
  };
  render(<RatingRegister table={table} href={() => "#evidence/x"} />);
  return within(screen.getByRole("region", { name: "Moody's" }));
}

const row = (status: string) => ({
  line: 11,
  cells: ["Moody's", "Issuer", "B2", "Stable", "2025-03-31", status, "1"],
});

function state(status: string) {
  const column = moody([row(status)]);
  if (column.queryByText("B2") === null) {
    expect(column.getByText("Value not available")).toBeTruthy();
    expect(screen.getByText("Other rating records")).toBeTruthy();
    return "past";
  }
  expect(screen.queryByText("Other rating records")).toBeNull();
  return column.queryByText("Not read as current") ? "unsettled" : "current";
}

const C = "current",
  U = "unsettled",
  P = "past";

it.each([
  ["Current", C],
  ["Affirmed", C],
  ["Current (affirmed 2025-03-31)", C],
  ["Current; outlook withdrawn", U],
  ["Current — outlook withdrawn", U],
  ["Affirmed; watch superseded", U],
  ["Current; replaces a historical action", U],
  ["Current; supersedes the 2024 action", U],
  ["Current; prior B3 rating superseded", U],
  ["Current; upgrade superseded the B3 rating", U],
  ["Current — historical high", U],
  ["Current; superseded", U],
  ["Current; rating withdrawn", U],
  ["Affirmed, then withdrawn", U],
  ["Current; replaced by the March action", U],
  ["Outlook withdrawn", U],
  ["Rating withdrawn", U],
  ["Rating withdrawal", U],
  ["Prior action; superseded by the 2025-03-31 action", U],
  ["No longer current (withdrawn 2024-12)", U],
  ["Previous rating, replaced", U],
  ["Former rating — historical", U],
  ["Withdrawnness review pending", U],
  ["Superseded", P],
  ["Superseded by the March action", P],
  ["Withdrawn", P],
  ["WITHDRAWN; no longer rated", P],
  ["Withdrawn at issuer's request", P],
  ["Replaced", P],
  ["Historical", P],
  ["historical — prior rating", P],
  ["**Withdrawn**", P],
  ["`Superseded` (T2R.2)", P],
])("reads status '%s' as %s", (status, expected) => {
  expect(state(status)).toBe(expected);
});

it("states no missing current rating in a column that holds only an unsettled row", () => {
  const column = moody([row("Rating withdrawn")]);
  expect(column.queryByText("Value not available")).toBeNull();
  expect(column.getByText("Not read as current")).toBeTruthy();
  expect(column.getByText("Rating withdrawn")).toBeTruthy();
});

it("marks only the unsettled row beside a current one", () => {
  const column = moody([
    {
      line: 11,
      cells: ["Moody's", "Issuer", "B3", "Stable", "2024-09-30", "Rating withdrawn", "0"],
    },
    { line: 12, cells: ["Moody's", "Issuer", "B2", "Stable", "2025-03-31", "Current", "1"] },
  ]);
  expect(column.getAllByText("Not read as current")).toHaveLength(1);
  expect(column.getByText("B2")).toBeTruthy();
});
