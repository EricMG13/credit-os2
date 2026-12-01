// Answer key: the backend's rule for a past rating (`_PAST_RATING` in cpos_launch_tables.py) —
// a status that STARTS with superseded, withdrawn, replaced or historical. The same words later in
// a status do not make the rating past.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { Table } from "../../publishedReport";
import { RatingRegister } from "./ratingRegister";

afterEach(cleanup);

function column(status: string) {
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
    rows: [{ line: 11, cells: ["Moody's", "Issuer", "B2", "Stable", "2025-03-31", status, "1"] }],
  };
  render(<RatingRegister table={table} href={() => "#evidence/x"} />);
  return within(screen.getByRole("region", { name: "Moody's" }));
}

it.each([
  "Current; outlook withdrawn",
  "Current; replaced the earlier outlook",
  "Affirmed; watch superseded",
  "Current — historical high",
  "Withdrawnness review pending",
])("keeps a rating with status '%s' in its agency column", (status) => {
  expect(column(status).queryByText("B2")).not.toBeNull();
});

it.each([
  "Superseded",
  "Superseded by the March action",
  "Withdrawn",
  "WITHDRAWN; no longer rated",
  "Replaced",
  "Historical",
  "historical — prior rating",
  "**Withdrawn**",
  "`Superseded` (T2R.2)",
])("keeps a rating with status '%s' out of its agency column", (status) => {
  const own = column(status);
  expect(own.queryByText("B2")).toBeNull();
  expect(screen.getByText("Other rating records")).toBeInTheDocument();
});
