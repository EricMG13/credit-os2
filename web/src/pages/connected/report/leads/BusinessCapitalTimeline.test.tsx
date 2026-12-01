import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { entry, table } from "../overview/rows.fixture";
import { EVENT_HEADERS, tableSection } from "./lead.fixture";
import { eventsOf } from "./read";
import type { OutputEntry } from "../../publishedReport";
import { BusinessCapitalTimeline } from "./BusinessCapitalTimeline";

afterEach(cleanup);

function historyRow(date: string, event: string, status: string, relevance = "") {
  return [
    date,
    date.length === 4 ? "year" : "day",
    "2024-11-07",
    event,
    status,
    "Filing p.5",
    relevance,
  ];
}

function handoff(
  total = "Approximately USD 228 million headline prices",
  subsequent = "Approximately USD 4,348 million total",
) {
  return entry(
    "CP-1A",
    [],
    [
      tableSection(
        "Events: Issuer history",
        table(20, EVENT_HEADERS, [
          historyRow("1993", "Company inception", "Historical — inception"),
          historyRow(
            "2023-09-30",
            "Earlier acquisition, USD 15 million cash",
            "Historical — acquired",
          ),
          historyRow(
            "2023-11-27",
            "USD 35 per share dividend paid; approximately USD 2,020 million including equivalents",
            "Historical — paid",
          ),
          historyRow(
            "2024-03-01",
            "FPT acquisition, approximately USD 57 million cash",
            "Historical — acquired",
          ),
          historyRow(
            "2024-05-21",
            "SEI acquisition, approximately USD 171 million cash",
            "Historical — acquired",
          ),
          historyRow(
            "2024-09-10",
            "Unknown acquisition, USD 200 million",
            "Historical — not acquired",
          ),
          historyRow(
            "2024-09-19",
            "USD 75.00 per share dividend declared with USD 3,000 million new secured financing",
            "Historical — authorized and declared",
          ),
          historyRow(
            "2024-10-18",
            "Special dividend USD 4,216 million and equivalents USD 132 million paid",
            "Historical — paid; subsequent to cutoff",
            subsequent,
          ),
          historyRow("2024-10-19", "Notes issued for USD 65 million", "Scenario — estimated"),
        ]),
      ),
      tableSection(
        "Calculations",
        table(
          70,
          ["ID", "Operation", "Period / currency / quantity", "Inputs", "Output", "Source"],
          [
            [
              "C5",
              "Sum",
              "FY2024 named acquisitions; USD million",
              "57 FPT + 171 SEI",
              total,
              "Filing p.5",
            ],
          ],
        ),
      ),
    ],
  );
}

const href = (line?: number) => `/report/acme#evidence/row-${String(line)}`;

function view(entry: OutputEntry) {
  const lane = eventsOf(entry, "Issuer history");
  if (!lane) throw new Error("missing timeline fixture");
  return <BusinessCapitalTimeline lane={lane} entry={entry} href={href} asOf="2024-09-30" />;
}

it("uses a 24-month axis, separates declared financing from payment, and reads the LTM aggregate from its source", () => {
  render(view(handoff()));
  const tile = within(screen.getByRole("region", { name: "Capital allocation" }));
  const axis = tile.getByRole("region", { name: "24-month capital timeline" });
  expect(within(axis).getByText("Sep-22")).toBeVisible();
  expect(within(axis).getByText("Sep-24")).toBeVisible();
  expect(within(axis).getByText("1993 · Company inception")).toBeVisible();
  const mark = axis.querySelector('span[data-kind="Acquisition"][title="SEI"]');
  const x =
    (100 * (Date.parse("2024-05-21") - Date.parse("2022-09-30"))) /
    (Date.parse("2024-09-30") - Date.parse("2022-09-30"));
  expect(parseFloat(mark?.getAttribute("style")?.split(":")[1] ?? "")).toBeCloseTo(x);
  expect(within(axis).getByText("≈$171m · May-24")).toBeVisible();
  const ltm = within(tile.getByRole("region", { name: "LTM capital allocation" }));
  expect(ltm.getByText("≈$228m")).toBeVisible();
  expect(ltm.getByText("≈$2,020m")).toBeVisible();
  expect(ltm.getByText("$3,000m")).toBeVisible();
  expect(ltm.getByRole("link", { name: "Source for LTM acquisitions" })).toHaveAttribute(
    "href",
    href(72),
  );
  const subsequent = within(tile.getByRole("region", { name: "After the report cutoff" }));
  expect(subsequent.getByText("Dividend paid · ≈$4,348m · Oct-24")).toBeVisible();
  expect(ltm.queryByText(/4,348|\$15m/)).toBeNull();
  expect(tile.queryByText("Unknown")).toBeNull();
  fireEvent.click(tile.getByRole("button", { name: "Table" }));
  expect(tile.getByRole("rowheader", { name: "2024-10-19" })).toBeVisible();
  expect(tile.getByRole("cell", { name: "Scenario — estimated" })).toBeVisible();
});

it("keeps disputed totals as gaps and leaves unreconciled events in Table", () => {
  render(view(handoff("USD 200 million total", "USD 4,349 million total")));
  const ltm = within(screen.getByRole("region", { name: "LTM capital allocation" }));
  expect(ltm.getByText("–")).toBeVisible();
  expect(ltm.queryByText("$200m")).toBeNull();
  expect(screen.queryByRole("region", { name: "After the report cutoff" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Table" }));
  expect(screen.getByRole("cell", { name: "USD 4,349 million total" })).toBeVisible();
});

it("keeps cross-currency events distinct without using their amounts as a common marker scale", () => {
  const report = handoff();
  const event = report.sections[0]?.blocks[0];
  if (event?.type !== "table") throw new Error("missing event fixture");
  event.rows.push({
    line: 42,
    cells: historyRow("2024-06-01", "Other acquisition, GBP 80 million", "Historical — acquired"),
  });
  render(view(report));
  const axis = screen.getByRole("region", { name: "24-month capital timeline" });
  expect(within(axis).getByText("£80m · Jun-24")).toBeVisible();
  expect(
    [...axis.querySelectorAll("span[data-kind]")].map((node) => node.getAttribute("style")),
  ).toEqual(expect.arrayContaining([expect.stringContaining("width: 7px")]));
  for (const mark of axis.querySelectorAll("span[data-kind]"))
    expect(mark.getAttribute("style")).toContain("width: 7px");
  const ltm = within(screen.getByRole("region", { name: "LTM capital allocation" }));
  expect(ltm.queryByText("≈$228m")).toBeNull();
});
