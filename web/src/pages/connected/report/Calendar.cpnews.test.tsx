import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { containsReference, type OutputEntry, type Snapshot } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { buildCalendar, Calendar } from "./Calendar";
import { PublishedTraceProvider } from "./PublishedTrace";

afterEach(cleanup);

function cpNewsEntry(
  rows: { line: number; cells: string[] }[],
  gap?: string | null,
  tableLine = 45,
): OutputEntry {
  return {
    selected: true,
    output: {
      id: "run-nb/CP-NEWS",
      run: "run-nb",
      module: "CP-NEWS",
      label: "Issuer news",
      href: "",
      sha256: "c".repeat(64),
      events: [{ lane: "Issuer news catalysts", table: tableLine, ...(gap ? { gap } : {}) }],
    },
    sections: [
      {
        heading: "Events: Issuer news catalysts",
        level: 3,
        line: 44,
        blocks: [{ type: "table", line: tableLine, headers: EVENT_HEADERS, rows }],
      },
    ],
  };
}

it("containsReference catches news_pack:<id>, retained web IDs, and raw URLs", () => {
  expect(containsReference("See news_pack:np-002 for details.")).toBe(true);
  expect(containsReference("news_pack:np-001")).toBe(true);
  expect(containsReference("Corroborated by web-4b753bc16daf.")).toBe(true);
  expect(containsReference("https://www.creditsights.com/articles/42")).toBe(true);
  expect(containsReference("http://evil.example/x")).toBe(true);
  expect(containsReference("Web-based refinancing analysis remains valid.")).toBe(false);
});

it("renders golden CP-NEWS catalyst under Issuer news with zero raw citations and exposes written source in Trace", () => {
  const entry = cpNewsEntry([
    {
      line: 47,
      cells: [
        "2026-12-18",
        "day",
        "2026-11-24",
        "EUR 450 million term loan B amend-and-extend commitment deadline",
        "Scheduled — Lender commitment deadline for extension",
        "news_pack:np-002",
        "Wall",
      ],
    },
  ]);
  const snapshot = {
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  } as unknown as Snapshot;

  const calendar = buildCalendar([entry], "nb-run");
  render(
    <PublishedTraceProvider snapshot={snapshot} folder="nb-run" entries={[entry]} route="calendar">
      <Calendar calendar={calendar} asOf="2026-12-01" />
    </PublishedTraceProvider>,
  );

  const table = within(screen.getByRole("table", { name: "Published events" }));
  expect(
    table.getByRole("rowheader", {
      name: "EUR 450 million term loan B amend-and-extend commitment deadline",
    }),
  ).toBeInTheDocument();
  expect(table.getByText("18 Dec 2026")).toBeInTheDocument();
  expect(table.getByText("24 Nov 2026")).toBeInTheDocument();
  expect(
    table.getByText("Scheduled — Lender commitment deadline for extension"),
  ).toBeInTheDocument();
  expect(table.getByText("Maturity wall")).toBeInTheDocument();
  expect(table.getByText("Issuer news")).toBeInTheDocument();

  // Zero bare module codes, zero news_pack:<id>, zero retained web IDs, zero raw URLs in visible DOM.
  expect(document.body.textContent).not.toMatch(/\bCP-NEWS\b/);
  expect(document.body.textContent).not.toMatch(/news_pack:/i);
  expect(document.body.textContent).not.toMatch(/https?:\/\//i);

  // Opening trace exposes the written source citation strictly inside the Trace drawer.
  const traceButton = table.getByRole("button", {
    name: /Show sources for EUR 450 million term loan B amend-and-extend commitment deadline/,
  });
  fireEvent.click(traceButton);
  const dialog = screen.getByRole("dialog");
  expect(dialog.textContent).toContain("news_pack:np-002");
});

it("strips or masks raw news_pack:<id>, web-<hex>, and URLs from non-Evidence calendar cells", () => {
  const entry = cpNewsEntry([
    {
      line: 47,
      cells: [
        "2026-12-18",
        "day",
        "2026-11-24",
        "TLB extension deadline (news_pack:np-002)",
        "Scheduled — per https://www.creditsights.com/a/1",
        "news_pack:np-002",
        "Wall",
      ],
    },
    {
      line: 48,
      cells: [
        "2026-12-20",
        "day",
        "2026-10-09",
        "CMA clearance per web-4b753bc16daf",
        "Historical — Clearance",
        "web-4b753bc16daf",
        "Rating",
      ],
    },
    {
      line: 49,
      cells: [
        "2026-12-22",
        "day",
        "2026-11-25",
        "Coupon reset notice (per news_pack:np-003)",
        "Scheduled — Reset",
        "news_pack:np-003",
        "Cost",
      ],
    },
  ]);

  render(<Calendar calendar={buildCalendar([entry], "nb-run")} asOf="2026-12-01" />);
  const table = within(screen.getByRole("table", { name: "Published events" }));
  expect(table.getByRole("rowheader", { name: "TLB extension deadline" })).toBeInTheDocument();
  expect(table.getByRole("rowheader", { name: "CMA clearance" })).toBeInTheDocument();
  expect(table.getByRole("rowheader", { name: "Coupon reset notice" })).toBeInTheDocument();
  expect(table.getByText("Scheduled — See Evidence")).toBeInTheDocument();
  expect(document.body.textContent).not.toMatch(/news_pack:|web-4b753bc16daf|https?:\/\//i);
});

it("enforces identifiesEachRow on CP-NEWS catalyst rows (refuses duplicate or non-positive row lines)", () => {
  const duplicateLines = cpNewsEntry([
    {
      line: 47,
      cells: [
        "2026-12-18",
        "day",
        "2026-11-24",
        "First catalyst",
        "Scheduled — Deadline",
        "news_pack:np-002",
        "Wall",
      ],
    },
    {
      line: 47,
      cells: [
        "2026-12-20",
        "day",
        "2026-11-24",
        "Second catalyst",
        "Scheduled — Deadline",
        "news_pack:np-003",
        "Wall",
      ],
    },
  ]);

  const calendar = buildCalendar([duplicateLines], "nb-run");
  expect(calendar.rows).toEqual([]);
  expect(calendar.gaps).toHaveLength(1);
  expect(calendar.gaps[0]?.reason).toBe("The event table does not identify each event row.");

  render(<Calendar calendar={calendar} />);
  expect(screen.getByText("The event table does not identify each event row.")).toBeInTheDocument();
  expect(screen.queryByRole("table", { name: "Published events" })).toBeNull();
});

it("renders stated-gap withheld note cleanly when CP-NEWS records zero dated catalysts", () => {
  const statedGapRow = EVENT_HEADERS.map(() => "Not supplied: no dated catalysts");
  const entry = cpNewsEntry([{ line: 47, cells: statedGapRow }], "no dated catalysts");

  const calendar = buildCalendar([entry], "nb-run");
  expect(calendar.rows).toEqual([]);
  expect(calendar.gaps).toHaveLength(1);
  expect(calendar.gaps[0]?.owner).toBe("Issuer news");
  expect(calendar.gaps[0]?.title).toBe("Issuer news catalysts");
  expect(calendar.gaps[0]?.reason).toBe("no dated catalysts");

  render(<Calendar calendar={calendar} />);
  expect(screen.getByText("Issuer news catalysts")).toBeInTheDocument();
  expect(screen.getByText("Issuer news")).toBeInTheDocument();
  expect(screen.getByRole("note")).toHaveTextContent("no dated catalysts");
  expect(document.body.textContent).not.toMatch(/\bCP-NEWS\b/);
});
