// Hand-derived answer key: an LTM total is drawn only when every qualifying event that is in, or
// may be in, the twelve months is in it ("missing is never zero", redesign spec). With an as-of of
// 2025-03-31 the twelve months are after 2024-03-31 up to and including 2025-03-31.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { entry as handoff, table } from "../overview/rows.fixture";
import { tableSection } from "./lead.fixture";
import { BusinessCapitalTimeline } from "./BusinessCapitalTimeline";
import { businessCapital } from "./businessCapital";
import { eventsOf, type LaneEvent } from "./read";

afterEach(cleanup);

const none = handoff("CP-1A", [], []);
const day = (date: string) => Date.parse(`${date}T00:00:00Z`);
let line = 0;

/** One placed historical event; `from` and `to` are the first and last day its date covers. */
function ev(
  event: string,
  from: string,
  to = from,
  precision = "day",
  status = "Historical — paid",
): LaneEvent {
  line += 1;
  const date = precision === "day" ? from : from.slice(0, precision === "year" ? 4 : 7);
  const written = { date, precision, published: "", event, status, relevance: "" };
  return { ...written, category: "Historical", from: day(from), to: day(to), line };
}

const special = () => ev("Special dividend paid, USD 2,020 million", "2024-11-27");
const total = (events: LaneEvent[], label: string, asOf = "2025-03-31") =>
  businessCapital(none, events, asOf)?.totals.find((item) => item.label === label)?.total
    ?.display ?? null;

it("draws no distributions total when a month-dated dividend in the window is left out of it", () => {
  const month = ev("Dividend paid, USD 500 million", "2024-06-01", "2024-06-30", "month");
  expect(total([special(), month], "Paid distributions")).toBeNull();
  // The month is never given a day to place it on the timeline.
  expect(
    businessCapital(none, [special(), month], "2025-03-31")?.recent.map((mark) => mark.display),
  ).toEqual(["$2,020m"]);
});

it("draws the one amount of a month that is wholly inside the twelve months", () => {
  const month = ev("Dividend paid, USD 500 million", "2024-06-01", "2024-06-30", "month");
  expect(total([month], "Paid distributions")).toBe("$500m");
});

it("ignores a period that ends before the twelve months and withholds one that straddles them", () => {
  const march = ev("Dividend paid, USD 500 million", "2024-03-01", "2024-03-31", "month");
  expect(total([special(), march], "Paid distributions")).toBe("$2,020m");
  expect(total([special(), march], "Paid distributions", "2025-03-15")).toBeNull();
  expect(total([march], "Paid distributions", "2025-03-15")).toBeNull();
  const year = ev("Dividend paid, USD 500 million", "2024-01-01", "2024-12-31", "year");
  expect(total([special(), year], "Paid distributions")).toBeNull();
  // A month running past the as-of date may be after it.
  const open = ev("Dividend paid, USD 500 million", "2025-03-01", "2025-03-31", "month");
  expect(total([open], "Paid distributions", "2025-03-15")).toBeNull();
});

it("withholds a total when an event in the window states no single amount", () => {
  const unsized = ev("Dividend paid, amount not disclosed", "2024-08-01");
  expect(total([special(), unsized], "Paid distributions")).toBeNull();
  const two = ev("Dividend paid, USD 10 million and USD 20 million", "2024-08-01");
  expect(total([special(), two], "Paid distributions")).toBeNull();
  // Another kind's total is not affected.
  const notes = ev("Notes issued for USD 500 million", "2024-08-02", "2024-08-02", "day");
  expect(total([unsized, notes], "Financing")).toBe("$500m");
});

it("withholds a published acquisition total that cannot hold every acquisition in the window", () => {
  const published = handoff(
    "CP-1A",
    [],
    [
      tableSection(
        "Calculations",
        table(
          70,
          ["Operation", "Period / currency / quantity", "Output"],
          [["Sum", "FY2024 named acquisitions; USD million", "USD 228 million"]],
        ),
      ),
    ],
  );
  const bought = (name: string, amount: string, date: string) =>
    ev(`${name} acquisition${amount}`, date, date, "day", "Historical — acquired");
  const two = [
    bought("FPT", ", USD 57 million", "2024-03-01"),
    bought("SEI", ", USD 171 million", "2024-05-21"),
  ];
  const drawn = (events: LaneEvent[]) =>
    businessCapital(published, events, "2024-09-30")?.totals[0]?.total?.display ?? null;
  expect(drawn(two)).toBe("$228m");
  expect(drawn([...two, bought("Third", "", "2024-06-21")])).toBeNull();
});

it("does not count a repayment of a drawn balance as financing", () => {
  const repaid = ev(
    "Repaid USD 300 million drawn under the revolver",
    "2024-12-15",
    "2024-12-15",
    "day",
    "Historical — repaid",
  );
  const data = businessCapital(none, [repaid], "2025-03-31");
  expect(data?.totals.find((item) => item.label === "Financing")?.total).toBeNull();
  expect(data?.recent).toEqual([]);
  const notes = ev("Notes issued for USD 500 million", "2024-08-02");
  expect(total([repaid, notes], "Financing")).toBe("$500m");
});

it.each([
  ["USD 300 million drawn under the revolver", "Historical — repaid"],
  ["Repayment of USD 300 million drawn under the revolver", "Historical — completed"],
  ["Full redemption of the USD 300 million drawn term loan", "Historical — completed"],
  ["Repays USD 300 million drawn under the revolver", "Historical — completed"],
  ["Paid down USD 300 million drawn under the revolver", "Historical — completed"],
])("reads '%s' (%s) as no new financing", (text, status) => {
  const events = [ev(text, "2024-12-15", "2024-12-15", "day", status)];
  expect(total(events, "Financing")).toBeNull();
  expect(businessCapital(none, events, "2025-03-31")?.recent).toEqual([]);
});

it.each([
  "USD 200 million drawn under the revolver to repay the notes",
  "New secured financing of USD 200 million; proceeds repaid the term loan",
])("keeps '%s' as financing", (text) => {
  const events = [ev(text, "2024-12-15", "2024-12-15", "day", "Historical — completed")];
  expect(total(events, "Financing")).toBe("$200m");
});

it.each([
  "Repaid the term loan with USD 400 million of notes issued",
  "USD 400 million drawn balance repaid",
])("withholds the financing total where '%s' cannot be read as new money or not", (text) => {
  const unclear = ev(text, "2024-12-15", "2024-12-15", "day", "Historical — completed");
  const notes = ev("Notes issued for USD 500 million", "2024-08-02");
  expect(total([notes, unclear], "Financing")).toBeNull();
});

function view(rows: string[][]) {
  const headers = [
    "Event date",
    "Date precision",
    "Published",
    "Event",
    "Status",
    "Source",
    "Credit relevance",
  ];
  const full = rows.map(([date = "", precision = "", event = "", status = ""]) => [
    date,
    precision,
    "2025-01-01",
    event,
    status,
    "Filing p.1",
    "",
  ]);
  const report = handoff(
    "CP-1A",
    [],
    [tableSection("Events: Issuer history", table(20, headers, full))],
  );
  const lane = eventsOf(report, "Issuer history");
  if (!lane) throw new Error("missing lane");
  render(
    <BusinessCapitalTimeline
      lane={lane}
      entry={report}
      asOf="2025-03-31"
      href={(at) => `#row-${String(at)}`}
    />,
  );
  return within(screen.getByRole("region", { name: "LTM capital allocation" }));
}

it("draws a stated gap for a total whose dividend could not be placed by date", () => {
  const totals = view([
    ["2024-11-27", "day", "Special dividend paid, USD 2,020 million", "Historical — paid"],
    ["mid 2024", "day", "Dividend paid, USD 500 million", "Historical — paid"],
  ]);
  expect(totals.queryByText("$2,020m")).toBeNull();
  expect(totals.getAllByText("Value not available")).toHaveLength(3);
});
