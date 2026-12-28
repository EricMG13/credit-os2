import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { DatesRow } from "./DatesRow";

const mocks = vi.hoisted(() => ({ rows: [] as unknown[] }));
vi.mock("../calendarData", () => ({
  buildCalendar: () => ({ rows: mocks.rows, gaps: [] }),
  upcomingCalendarRows: () => mocks.rows,
}));

const props = {
  snapshot: {} as Snapshot,
  run: { folder: "run", asOf: "2025-03-31" } as PublishedRun,
  view: { entries: [] } as unknown as ReportView,
};

const day = (iso: string) => Date.parse(`${iso}T00:00:00Z`);
const row = (
  iso: string,
  name: string,
  owner: string,
  line: number,
  status = "Scheduled",
  relevance = "Maturity wall",
) => ({
  cells: [iso, "day", "", name, status, "", relevance],
  from: day(iso),
  to: day(iso),
  href: `/report/run#evidence/${String(line)}`,
  owner,
  timingWithinRecordedPeriod: false,
});

afterEach(() => {
  cleanup();
  mocks.rows = [];
});

it("deduplicates near-duplicate date and event rows across modules and credits all recording modules", () => {
  mocks.rows = [
    row("2029-06-15", "2029 Senior Notes maturity", "Liquidity", 10),
    row("2029-06-15", "2029  senior notes maturity.", "Refinancing & LME", 20),
    row(
      "2029-06-15",
      "2029 Senior Notes maturity (USD 500m)",
      "Legal & covenants",
      30,
      "Scheduled — Contractual maturity",
      "Refinancing need",
    ),
    row("2029-06-15", "2029 Senior Notes maturity — USD 500m", "Security selection", 40),
  ];
  const { container } = render(<DatesRow {...props} />);
  const tile = screen.getByRole("region", { name: "Dates to watch" });
  const items = within(within(tile).getByRole("list")).getAllByRole("listitem");
  expect(items).toHaveLength(1);
  expect(container.querySelectorAll("[data-mark]")).toHaveLength(1);
  const recorded = within(items[0] as HTMLElement).getByRole("link", {
    name: /^Recorded by 4 modules/,
  });
  expect(recorded).toHaveAccessibleName(
    "Recorded by 4 modules: Liquidity, Refinancing & LME, Legal & covenants, Security selection. Open the issuer calendar",
  );
});

it("preserves distinct events and distinct tranches sharing the same calendar day", () => {
  mocks.rows = [
    row("2029-06-15", "2029 Senior Notes maturity", "Liquidity", 10),
    row("2029-06-15", "2029 Senior Notes maturity (USD 500m)", "Refinancing & LME", 11),
    row("2029-06-15", "Revolving Credit Facility maturity", "Liquidity", 12),
    row("2029-06-15", "Term Loan A maturity", "Liquidity", 13),
    row("2029-06-15", "Term Loan B maturity", "Refinancing & LME", 14),
    row("2029-06-15", "Senior Notes — call protection expiry", "Legal & covenants", 15),
    row("2029-06-15", "Senior Notes — maturity", "Legal & covenants", 16),
  ];
  render(<DatesRow {...props} />);
  const tile = screen.getByRole("region", { name: "Dates to watch" });
  const list = within(tile).getByRole("list");
  expect(within(list).getAllByRole("listitem")).toHaveLength(5);
  expect(within(tile).getByRole("link", { name: "1 later event in the Calendar" })).toBeVisible();
});

it("keeps distinct tranche parentheticals on the same day separate and keeps same titles on different days separate", () => {
  mocks.rows = [
    row("2029-06-15", "Senior Notes due 2029 (Tranche A)", "Liquidity", 10),
    row("2029-06-15", "Senior Notes due 2029 (Tranche B)", "Refinancing & LME", 11),
    row("2030-06-15", "Senior Notes due 2029 (Tranche A)", "Liquidity", 12),
  ];
  render(<DatesRow {...props} />);
  const tile = screen.getByRole("region", { name: "Dates to watch" });
  expect(within(within(tile).getByRole("list")).getAllByRole("listitem")).toHaveLength(3);
});

it("keeps month-precision and day-precision rows with the same start timestamp apart", () => {
  mocks.rows = [
    {
      ...row("2029-06-01", "Senior Notes maturity", "Liquidity", 10),
      cells: ["2029-06", "month", "", "Senior Notes maturity", "Scheduled", "", "Maturity wall"],
      to: day("2029-06-30"),
    },
    row("2029-06-01", "Senior Notes maturity", "Refinancing & LME", 11),
  ];
  render(<DatesRow {...props} />);
  const tile = screen.getByRole("region", { name: "Dates to watch" });
  expect(within(within(tile).getByRole("list")).getAllByRole("listitem")).toHaveLength(2);
});

it("does not split clauses on lowercase 3-letter words like 'put', while splitting on uppercase currencies and case-insensitive keywords", () => {
  mocks.rows = [
    row("2029-06-15", "Senior Notes", "Liquidity", 10),
    row("2029-06-15", "Senior Notes, put option", "Legal & covenants", 11),
    row("2029-06-15", "Senior Notes, USD 500m", "Refinancing & LME", 12),
    row("2029-06-15", "Senior Notes, SCHEDULED", "Security selection", 13),
  ];
  render(<DatesRow {...props} />);
  const tile = screen.getByRole("region", { name: "Dates to watch" });
  const items = within(within(tile).getByRole("list")).getAllByRole("listitem");
  expect(items).toHaveLength(2);
  expect(within(tile).getByText("Senior Notes, put option")).toBeVisible();
  const recorded = within(items[0] as HTMLElement).getByRole("link", {
    name: /^Recorded by 3 modules/,
  });
  expect(recorded).toHaveAccessibleName(
    "Recorded by 3 modules: Liquidity, Refinancing & LME, Security selection. Open the issuer calendar",
  );
});
