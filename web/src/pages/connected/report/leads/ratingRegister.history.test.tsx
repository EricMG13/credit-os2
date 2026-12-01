// Answer key: a rating is past when a past word (superseded, withdrawn, replaced, historical) appears
// anywhere in its status, unless the status begins with Current or Affirmed and the past word applies
// to the outlook or watch. Where that is unclear the rating is past: its row stays visible under
// "Other rating records".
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
  "Affirmed; watch replaced",
  "Current (outlook withdrawn)",
  "Current — outlook withdrawn",
  "Current; negative outlook was withdrawn on 2025-03-31",
  "Affirmed 31 March 2025; Rating Watch Negative withdrawn",
  "Current; outlook replaced by a negative watch",
  "**Current**; outlook withdrawn",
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
  "Rating withdrawn",
  "Prior action; superseded by the 2025-03-31 action",
  "No longer current (withdrawn 2024-12)",
  "Previous rating, replaced",
  "Former rating — historical",
  "Outlook withdrawn",
  "Current; superseded",
  "Current; rating withdrawn",
  "Current; rating and outlook withdrawn",
  "Affirmed, then withdrawn",
  "Affirmed; outlook and rating withdrawn",
  "Current; outlook withdrawn; rating withdrawn",
  "Current; outlook withdrawn with the rating",
  "Current; outlook withdrawn and rating replaced",
  "Current; replaced by the March action",
  "Current — historical high",
])("keeps a rating with status '%s' out of its agency column", (status) => {
  const own = column(status);
  expect(own.queryByText("B2")).toBeNull();
  expect(screen.getByText("Other rating records")).toBeInTheDocument();
});
