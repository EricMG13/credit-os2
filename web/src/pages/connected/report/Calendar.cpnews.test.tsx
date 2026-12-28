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
  expect(containsReference("ref_news_pack:np-002")).toBe(true);
  expect(containsReference("news_pack:")).toBe(true);
  expect(containsReference("news_pack: np-002")).toBe(true);
  expect(containsReference("news_pack:-")).toBe(true);
  expect(containsReference("news_pack:..")).toBe(true);
  expect(containsReference("Corroborated by web-4b753bc16daf.")).toBe(true);
  expect(containsReference("src_web-4b753bc16daf")).toBe(true);
  expect(containsReference("web-4b753b")).toBe(true);
  expect(containsReference("https://www.creditsights.com/articles/42")).toBe(true);
  expect(containsReference("http://evil.example/x")).toBe(true);
  expect(containsReference("See url_www.evil.example/x")).toBe(true);
  expect(containsReference("app.creditsights.com/articles/42")).toBe(true);
  expect(containsReference("app.creditsights.com:443/articles/42")).toBe(true);
  expect(containsReference("app.creditsights.com:443")).toBe(true);
  expect(containsReference("app.creditsights.com")).toBe(true);
  expect(containsReference("app.creditsights.com?docid=42")).toBe(true);
  expect(containsReference("1-s3://bucket")).toBe(true);
  expect(containsReference(".https://evil.com")).toBe(true);
  expect(containsReference("1a://foo")).toBe(false);
  expect(containsReference("ny.matrix.ms.com/articles/42")).toBe(true);
  expect(containsReference("ny.matrix.ms.com")).toBe(true);
  expect(containsReference("levfininsights.com")).toBe(true);
  expect(containsReference("marquee.gs.com")).toBe(true);
  expect(
    containsReference("eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fcreditsights.com"),
  ).toBe(true);
  expect(containsReference("javascript:alert(1)")).toBe(true);
  expect(containsReference("vbscript:msgbox(1)")).toBe(true);
  expect(containsReference("data:text/html,<script>alert(1)</script>")).toBe(true);
  expect(containsReference("mailto:desk@creditsights.com")).toBe(true);
  expect(containsReference("blob:https://www.creditsights.com/123")).toBe(true);
  expect(containsReference("Chart data: debt maturities")).toBe(false);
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
    {
      line: 50,
      cells: [
        "2026-12-23",
        "day",
        "2026-11-26",
        "Refinancing notice [news_pack:np-004]",
        "Scheduled — Notice",
        "news_pack:np-004",
        "Wall",
      ],
    },
    {
      line: 51,
      cells: [
        "2026-12-24",
        "day",
        "2026-11-27",
        "Extension vote (news_pack:np-005; web-4b753b)",
        "Scheduled — Vote",
        "news_pack:np-005",
        "Wall",
      ],
    },
    {
      line: 52,
      cells: [
        "2026-12-26",
        "day",
        "2026-11-28",
        "Portal notice (https://www.creditsights.com/a(1)/b)",
        "Scheduled — javascript:alert(1)",
        "app.creditsights.com/articles/42",
        "Wall",
      ],
    },
    {
      line: 53,
      cells: [
        "2026-12-27",
        "day",
        "2026-11-29",
        "Malicious link javascript:alert(1)",
        "Scheduled — ref_news_pack:np-006",
        "src_web-4b753bc16daf",
        "Wall",
      ],
    },
    {
      line: 54,
      cells: [
        "2026-12-28",
        "day",
        "2026-11-30",
        "Unbalanced note (unbalanced per news_pack:np-007",
        "Scheduled — Note",
        "news_pack:np-007",
        "Wall",
      ],
    },
    {
      line: 55,
      cells: [
        "2026-12-29",
        "day",
        "2026-11-30",
        "Matrix update (ny.matrix.ms.com/articles/42)",
        "Scheduled — app.creditsights.com",
        "ny.matrix.ms.com",
        "Wall",
      ],
    },
    {
      line: 56,
      cells: [
        "2026-12-30",
        "day",
        "2026-11-30",
        "Data payload data:text/html,<img src=x onerror=alert(1)>",
        "Scheduled — news_pack: np-008",
        "news_pack:",
        "Wall",
      ],
    },
  ]);

  render(<Calendar calendar={buildCalendar([entry], "nb-run")} asOf="2026-12-01" />);
  const table = within(screen.getByRole("table", { name: "Published events" }));
  expect(table.getByRole("rowheader", { name: "TLB extension deadline" })).toBeInTheDocument();
  expect(table.getByRole("rowheader", { name: "CMA clearance" })).toBeInTheDocument();
  expect(table.getByRole("rowheader", { name: "Coupon reset notice" })).toBeInTheDocument();
  expect(table.getByRole("rowheader", { name: "Refinancing notice" })).toBeInTheDocument();
  expect(table.getByRole("rowheader", { name: "Extension vote" })).toBeInTheDocument();
  expect(table.getByRole("rowheader", { name: "Portal notice" })).toBeInTheDocument();
  expect(table.getByRole("rowheader", { name: "Matrix update" })).toBeInTheDocument();
  expect(table.getAllByRole("rowheader", { name: "See Evidence" })).toHaveLength(3);
  expect(table.getAllByText("Scheduled — See Evidence")).toHaveLength(5);
  expect(document.body.textContent).not.toMatch(
    /news_pack:|web-4b753b|https?:\/\/|javascript:|data:text\/html|onerror=|creditsights\.com|ny\.matrix\.ms\.com|\[\s*\]|\(\s*;\s*\)|\/b\)/i,
  );
});

it("enforces identifiesEachRow on CP-NEWS catalyst rows (refuses duplicate or non-positive row lines)", () => {
  const nonPositiveLine = cpNewsEntry([
    {
      line: 0,
      cells: [
        "2026-12-18",
        "day",
        "2026-11-24",
        "Zero-line catalyst",
        "Scheduled — Deadline",
        "news_pack:np-002",
        "Wall",
      ],
    },
  ]);
  const nonPositiveCal = buildCalendar([nonPositiveLine], "nb-run");
  expect(nonPositiveCal.rows).toEqual([]);
  expect(nonPositiveCal.gaps[0]?.reason).toBe("The event table does not identify each event row.");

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

it("strips explicit-port portal hosts and 2-level balanced parens from calendar event names", () => {
  const entry = cpNewsEntry([
    {
      line: 47,
      cells: [
        "2026-12-18",
        "day",
        "2026-11-24",
        "TLB deadline (app.creditsights.com:443/articles/42)",
        "Scheduled — Deadline",
        "news_pack:np-002",
        "Wall",
      ],
    },
    {
      line: 48,
      cells: [
        "2026-12-19",
        "day",
        "2026-11-24",
        "TLB deadline (app.creditsights.com:443)",
        "Scheduled — Deadline",
        "news_pack:np-003",
        "Wall",
      ],
    },
    {
      line: 49,
      cells: [
        "2026-12-20",
        "day",
        "2026-11-24",
        "Portal notice (https://www.creditsights.com/a(b(c)d)/e)",
        "Scheduled — Deadline",
        "news_pack:np-004",
        "Wall",
      ],
    },
  ]);

  const calendar = buildCalendar([entry], "nb-run");
  expect(calendar.rows.map((r) => r.cells[3])).toEqual([
    "TLB deadline",
    "TLB deadline",
    "Portal notice",
  ]);
});

it.each([
  ["Facility repriced: Tranche B / BL1234567.", "Facility repriced: Tranche B."],
  ["Subject: Quarterly refinancing update", "See Evidence"],
  ["From: Desk contact", "See Evidence"],
  ["To: Credit analysts", "See Evidence"],
  ["Message-ID: <desk-update>", "See Evidence"],
  ["Received: via internal relay", "See Evidence"],
])("draws the public catalyst name for %s", (event, expected) => {
  const entry = cpNewsEntry([
    {
      line: 47,
      cells: ["2026-12-18", "day", "2026-11-24", event, "Scheduled", "news_pack:np-002", "Wall"],
    },
  ]);
  render(<Calendar calendar={buildCalendar([entry], "nb-run")} asOf="2026-12-01" />);
  const table = within(screen.getByRole("table", { name: "Published events" }));
  expect(table.getByRole("rowheader", { name: expected })).toBeVisible();
});

it("handles adversarial ReDoS payloads in linear time", () => {
  const calendarPayloads: [string, string][] = [
    [`Event https://www.creditsights.com/(${"a".repeat(200)}!`, "See Evidence"],
    [`Event app.creditsights.com:443/(${"a".repeat(200)}!`, "See Evidence"],
    [`${"a-".repeat(5000)} news_pack:np-002`, "a-".repeat(5000)],
    [`${"a.".repeat(5000)} news_pack:np-002`, "a.".repeat(5000)],
    [`${"a_".repeat(5000)} news_pack:np-002`, "a_".repeat(5000)],
    [`${" ".repeat(10000)} news_pack:np-002`, "See Evidence"],
    [`Event${" ".repeat(10000)}note (news_pack:np-002)`, `Event${" ".repeat(10000)}note`],
  ];

  for (const [payload, expected] of calendarPayloads) {
    const entry = cpNewsEntry([
      {
        line: 47,
        cells: [
          "2026-12-18",
          "day",
          "2026-11-24",
          payload,
          "Scheduled — Deadline",
          "news_pack:np-002",
          "Wall",
        ],
      },
    ]);
    const t0 = performance.now();
    const calendar = buildCalendar([entry], "nb-run");
    const elapsed = performance.now() - t0;
    expect(calendar.rows[0]?.cells[3]).toBe(expected);
    expect(elapsed).toBeLessThan(250);
  }

  for (const payload of [`${"a-".repeat(5000)}!`, `${"a.".repeat(5000)}!`]) {
    const t0 = performance.now();
    expect(containsReference(payload)).toBe(false);
    expect(performance.now() - t0).toBeLessThan(250);
  }
});
