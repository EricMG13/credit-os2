/** Frozen acceptance examples for W2, W3 and W7 (PR-03, R2-02 and design-grill-2 F-2/F-3). */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";
import type { CatalogueRun } from "../publishedReport";
import type { LibraryReply } from "./adapter";
import type { CalendarPayload } from "./calendarPayload";

type RunSpec = {
  folder: string;
  issuer: string;
  key: string;
  date: string;
  publishedAt: string;
  earnings?: boolean;
  verified?: boolean;
  leverage?: string;
  event?: { date: string; name: string; source: string };
};
type RunRecord = LibraryReply["workspace"]["runs"][string];

const SEPTEMBER: RunSpec = {
  folder: "alder-september",
  issuer: "Alder",
  key: "alder",
  date: "2025-09-30",
  publishedAt: "2025-10-02T09:00:00Z",
  leverage: "2.70",
  event: { date: "2026-03-15", name: "Spring notes mature", source: "September filing p. 18" },
};
const DECEMBER: RunSpec = {
  folder: "alder-december",
  issuer: "Alder",
  key: "alder",
  date: "2025-12-31",
  publishedAt: "2026-01-05T09:00:00.000002Z",
  earnings: true,
  leverage: "4.60",
  event: { date: "2026-07-20", name: "Summer notes mature", source: "December filing p. 32" },
};
const NOVEMBER: RunSpec = {
  folder: "birch-november",
  issuer: "Birch",
  key: "birch",
  date: "2025-11-30",
  publishedAt: "2025-12-02T09:00:00Z",
};

function calendar(spec: RunSpec, event: NonNullable<RunSpec["event"]>): CalendarPayload {
  const module = spec.earnings ? "CP-NEWS" : "CP-2D";
  const lane = spec.earnings ? "Issuer news catalysts" : "Wall";
  const output = `${spec.folder}/${module}.md`;
  const sha = "b".repeat(64);
  return {
    folder: spec.folder,
    asOf: spec.date,
    pathway: spec.earnings ? "earnings_update" : "credit_snapshot",
    modules: { [module]: { outputs: [output], default: output } },
    outputs: {
      [output]: {
        id: output,
        module,
        sha256: sha,
        state: { established: true },
        events: [{ table: 20, lane, gap: null }],
      },
    },
    handoffs: {
      [sha]: [
        {
          heading: `Events: ${lane}`,
          level: 3,
          line: 19,
          blocks: [
            {
              type: "table",
              line: 20,
              headers: [
                "Event date",
                "Date precision",
                "Published",
                "Event",
                "Status",
                "Source",
                "Credit relevance",
              ],
              rows: [
                {
                  line: 22,
                  cells: [
                    event.date,
                    "day",
                    spec.date,
                    event.name,
                    "Scheduled",
                    event.source,
                    "Wall",
                  ],
                },
              ],
            },
          ],
        },
      ],
    },
  };
}

function run(spec: RunSpec): RunRecord {
  const { folder, key, earnings, event, publishedAt, verified = true } = spec;
  const module = earnings ? "CP-1B" : "CP-2";
  return {
    folder,
    issuerKey: key,
    pathway: earnings ? "earnings_update" : "credit_snapshot",
    publicationVerified: verified,
    assessmentScope: verified ? "standard" : "unverified",
    publishedAt: verified ? publishedAt : null,
    lead: verified
      ? {
          module,
          output: `${folder}/${module}.md`,
          sha256: "a".repeat(64),
          line: 3,
          text: "Refinancing risk remains manageable.",
        }
      : null,
    ...(event ? { calendar: calendar(spec, event) } : {}),
  };
}

const AVAILABLE = { available: true, state: "available" };
const DESK = {
  desk: "last good",
  issuers: {
    alder: { sectorL1: "Technology", indexRating: "BB+", sectorReason: "Subsector not recorded" },
    birch: { sectorL1: "Technology", sectorL2: "Software", sectorReason: "Old subsector note" },
  },
};

function reply(specs: RunSpec[]): LibraryReply {
  return {
    catalogue: {
      real: specs.map<CatalogueRun>(({ folder, issuer, date, earnings, leverage }) => {
        const period = earnings ? "FY25" : "Q3 2025";
        const metrics: CatalogueRun["metrics"] = {};
        if (leverage !== undefined) metrics.net_leverage = { value: leverage, unit: "x", period };
        return {
          id: folder,
          name: issuer,
          issuer,
          title: earnings ? "Earnings Update" : "Full credit assessment",
          date,
          period,
          metrics,
        };
      }),
    },
    workspace: { runs: Object.fromEntries(specs.map((spec) => [spec.folder, run(spec)])) },
    rv: DESK,
    completeness: {
      alder: {
        R: { available: true, state: "Delivered", pathway: "credit_snapshot" },
        F: AVAILABLE,
        C: AVAILABLE,
        M: AVAILABLE,
        S: { ...AVAILABLE, count7d: 2 },
      },
    },
    signalState: "ok",
  };
}

function snapshot(record: RunRecord) {
  const { folder, calendar: cal } = record;
  if (!cal) throw new Error(`Missing event fixture for ${folder}`);
  return {
    catalogue: { real: [] },
    workspace: {
      runs: { [folder]: { ...record, asOf: cal.asOf, modules: cal.modules } },
      outputs: Object.fromEntries(
        Object.entries(cal.outputs).map(([id, output]) => [
          id,
          { ...output, run: folder, label: "Liquidity", href: "" },
        ]),
      ),
      handoffs: cal.handoffs,
      models: [],
    },
    chips: {},
  };
}

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(800);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

async function open(body: LibraryReply, query = "") {
  window.history.replaceState(null, "", `/${query}`);
  vi.stubGlobal("fetch", (url: string) => {
    if (url === "/connected/library") return Promise.resolve(Response.json(body));
    const record = Object.values(body.workspace.runs).find(
      ({ folder }) => url === `/connected/snapshot?run=${folder}`,
    );
    if (record) return Promise.resolve(Response.json(snapshot(record)));
    throw new Error(`Unexpected request ${url}`);
  });
  render(<ReportLibrary />);
  return screen.findByRole("grid", { name: "Library" });
}

function issuerRow(issuer: string) {
  const row = screen.getByRole("rowheader", { name: new RegExp(`\\b${issuer}\\b`) }).closest("tr");
  if (!row) throw new Error(`Expected a Library row for ${issuer}`);
  return within(row);
}

type View = "Credit metrics" | "Status & schedule";

function show(view: View) {
  const views = within(screen.getByRole("group", { name: "Library table view" }));
  const button = views.getByRole("button", { name: view });
  if (button.getAttribute("aria-pressed") !== "true") fireEvent.click(button);
  expect(button).toHaveAttribute("aria-pressed", "true");
}

function pressTrace(button: HTMLElement) {
  fireEvent.pointerDown(button, { pointerType: "mouse", button: 0, isPrimary: true });
  fireEvent.mouseDown(button, { button: 0 });
  act(() => {
    button.focus();
  });
  fireEvent.click(button);
}

describe("W2 · Library run badges", () => {
  it.each(["Credit metrics", "Status & schedule"] as const)(
    "%s shows Partial and Unverified and omits a Delivered badge",
    async (view) => {
      const unverified = {
        ...NOVEMBER,
        folder: "cedar-november",
        issuer: "Cedar",
        key: "cedar",
        verified: false,
      };
      const body = reply([DECEMBER, NOVEMBER, unverified]);
      body.completeness = {
        alder: { R: { available: true, state: "Partial", pathway: "earnings_update" } },
      };
      await open(body);
      show(view);
      expect.soft(issuerRow("Alder").queryByText("Partial")).toBeVisible();
      expect.soft(issuerRow("Cedar").queryByText("Unverified")).toBeVisible();
      expect(issuerRow("Birch").queryByText("Delivered")).toBeNull();
    },
    15_000,
  );
});

describe("W3 · assessment and latest run", () => {
  it(
    "keeps the September Full assessment's metric and issuer link by default",
    async () => {
      await open(reply([DECEMBER, SEPTEMBER]));
      show("Credit metrics");
      const alder = issuerRow("Alder");
      expect(alder.getByRole("link", { name: "Alder" })).toHaveAttribute(
        "href",
        "/report/alder-september",
      );
      expect(alder.getByRole("gridcell", { name: "2.70x" })).toBeVisible();
      expect(alder.queryByText("4.60x")).toBeNull();
      expect(alder.queryByText(/^(Delivered|Partial)$/)).toBeNull();
    },
    15_000,
  );

  it(
    "shows the December Earnings Update and its Partial state in Latest run",
    async () => {
      await open(reply([DECEMBER, SEPTEMBER]));
      show("Status & schedule");
      const alder = issuerRow("Alder");
      expect(alder.getByRole("link", { name: "Alder" })).toHaveAttribute(
        "href",
        "/report/alder-september",
      );
      expect.soft(alder.queryByText("Earnings Update · FY25")).toBeVisible();
      expect.soft(alder.queryByText("Partial")).toBeVisible();
      expect(alder.queryByText("Delivered")).toBeNull();
    },
    15_000,
  );

  it(
    "sorts Latest run on the December date even though the assessment is from September",
    async () => {
      const grid = await open(reply([DECEMBER, SEPTEMBER, NOVEMBER]));
      show("Status & schedule");
      const header = within(grid).getByRole("columnheader", { name: "Latest run" });
      const issuerLinks = () =>
        within(grid)
          .getAllByRole("link", { name: /^(Alder|Birch)$/ })
          .map((link) => link.textContent);
      fireEvent.click(within(header).getByText("Latest run"));
      expect(header).toHaveAttribute("aria-sort", "ascending");
      expect.soft(issuerLinks()).toEqual(["Birch", "Alder"]);
      fireEvent.click(within(header).getByText("Latest run"));
      expect(header).toHaveAttribute("aria-sort", "descending");
      expect(issuerLinks()).toEqual(["Alder", "Birch"]);
    },
    15_000,
  );

  it.each([
    [
      "",
      "20 July 2026",
      "Summer notes mature",
      "December filing p. 32",
      "/report/alder-december",
      "Earnings Update · FY25",
    ],
    [
      "?pathway=Full+credit+assessment",
      "15 March 2026",
      "Spring notes mature",
      "September filing p. 18",
      "/report/alder-september",
      "Full credit assessment · Q3 2025",
    ],
    [
      "?pathway=Earnings+Update",
      "20 July 2026",
      "Summer notes mature",
      "December filing p. 32",
      "/report/alder-december",
      "Earnings Update · FY25",
    ],
  ])(
    "Next event and its Evidence link follow the latest run with filter %j",
    async (query, date, event, source, report, latest) => {
      await open(reply([DECEMBER, SEPTEMBER]), query);
      show("Status & schedule");
      const alder = issuerRow("Alder");
      expect.soft(alder.queryByText(latest)).toBeVisible();
      expect.soft(alder.queryByText(date)).toBeVisible();
      expect.soft(alder.queryByText(event)).toBeVisible();
      pressTrace(alder.getByRole("button", { name: "Show source for the next event, Alder" }));
      const drawer = await screen.findByRole("dialog", { name: /Sources for/ });
      expect.soft(drawer).toHaveTextContent(event);
      expect.soft(drawer).toHaveTextContent(source);
      expect(within(drawer).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
        "href",
        expect.stringMatching(new RegExp(`^${report}#evidence/`)),
      );
    },
    15_000,
  );

  it.each(["", "?pathway=Earnings+Update"])(
    "keeps assessment completeness and RV-book Rating correctly attributed with filter %j",
    async (query) => {
      await open(reply([DECEMBER, SEPTEMBER]), query);
      show("Status & schedule");
      const alder = issuerRow("Alder");
      const rating = alder.getByRole("gridcell", { name: /BB\+/ });
      expect(within(rating).getByText("BB+")).toBeVisible();
      expect(within(rating).getByTitle("Last good read of the RV book")).toBeVisible();
      expect(rating).not.toHaveTextContent(/assessment/i);
      expect(rating).not.toHaveAccessibleName(/assessment/i);
      expect(rating).not.toHaveAccessibleDescription(/assessment/i);
      expect(within(rating).queryByTitle(/assessment/i)).toBeNull();

      const basis = /\brepresentative (?:credit )?(?:assessment|report|run)\b/i;
      const report = alder.getByRole("button", { name: /^Report: Delivered\b/ });
      const forecast = alder.getByRole("button", {
        name: /^Forecast: Published model available\b/,
      });
      const covenants = alder.getByRole("button", {
        name: /^Covenants: Legal & covenants available\b/,
      });
      const group = alder.queryByRole("group", { name: basis });
      const attributed = [
        ...alder.queryAllByRole("button", { name: basis }),
        ...alder.queryAllByRole("button", { description: basis }),
      ];
      const drawnRunIdentity = /Earnings Update|alder-(?:september|december)|2025/i;
      for (const chip of [report, forecast, covenants]) {
        if (group) expect(group).toContainElement(chip);
        else expect.soft(attributed).toContain(chip);
        expect(chip).not.toHaveAccessibleName(drawnRunIdentity);
        expect(chip).not.toHaveAccessibleDescription(drawnRunIdentity);
      }
      const market = alder.getByRole("button", { name: "Market: Matched in RV book" });
      const signal = alder.getByRole("button", { name: "Signal: 2 updates in last 7 days" });
      expect(attributed).not.toContain(market);
      expect(attributed).not.toContain(signal);
      if (group) {
        expect(group).not.toContainElement(market);
        expect(group).not.toContainElement(signal);
        expect(group).not.toHaveAccessibleName(drawnRunIdentity);
      }
    },
    15_000,
  );

  it.each([
    ["2026-01-05T09:00:00.000001Z", "Summer notes mature"],
    ["2026-01-05T09:00:00.000002Z", "Same day bridge maturity"],
  ])(
    "orders on as-of date, verified publication time and folder for %s",
    async (publishedAt, expected) => {
      const tied = {
        ...DECEMBER,
        folder: "alder-a-december",
        publishedAt,
        event: {
          date: "2026-08-01",
          name: "Same day bridge maturity",
          source: "Bridge agreement p. 4",
        },
      };
      const olderAsOf = {
        ...DECEMBER,
        folder: "alder-older-earnings",
        date: "2025-12-30",
        publishedAt: "2026-01-06T12:00:00Z",
        event: { date: "2026-08-02", name: "Earlier report's notes", source: "Filing p. 6" },
      };
      await open(reply([DECEMBER, olderAsOf, SEPTEMBER, tied]));
      show("Status & schedule");
      expect(issuerRow("Alder").getByText(expected)).toBeVisible();
    },
    15_000,
  );

  it(
    "shows no report and an unknown calendar when there is no admitted run",
    async () => {
      const body = reply([DECEMBER]);
      body.workspace.runs = {};
      body.completeness = {};
      await open(body, "?pathway=Earnings+Update");
      show("Status & schedule");
      const alder = issuerRow("Alder");
      expect(alder.getByText("No report yet")).toBeVisible();
      expect(alder.getByText("No report published")).toBeVisible();
      expect(alder.getByRole("button", { name: "Alder next event: not known" })).toBeVisible();
      expect(alder.queryByRole("button", { name: /Show source for the next event/ })).toBeNull();
      expect(alder.queryByRole("link", { name: "Alder" })).toBeNull();
    },
    15_000,
  );
});

describe("W7 · sector grouping without sector columns or notes", () => {
  it.each(["last good", "not configured"])(
    "keeps the two ruled header sets and sector group labels with the desk %s",
    async (desk) => {
      const standalone = { ...NOVEMBER, folder: "cedar", key: "cedar", issuer: "Cedar" };
      const catalogueOnly = { ...NOVEMBER, folder: "delta", issuer: "Delta" };
      const body = reply([SEPTEMBER, NOVEMBER, standalone, catalogueOnly]);
      delete body.workspace.runs.delta;
      body.rv = { ...DESK, desk };
      const grid = within(await open(body));
      if (desk === "last good") {
        expect(grid.getByRole("button", { name: "Technology (2)" })).toBeVisible();
        expect(grid.getByRole("button", { name: "Unclassified (1)" })).toBeVisible();
        expect(grid.getByRole("button", { name: "Sector not known (1)" })).toBeVisible();
      } else {
        expect(grid.getByRole("button", { name: "Sector not known (4)" })).toBeVisible();
      }
      const headers = () =>
        grid.getAllByRole("columnheader").map((cell) => cell.textContent.trim());
      // Covers both a technical field name such as sectorL2 and a human-facing label.
      const sectorNote = /\bsector.*\b(?:gap|note|reason)\b|\b(?:gap|note|reason)\b.*\bsector/i;
      expect.soft(headers()).toEqual([
        "Issuer",
        "Total lev",
        "Secured lev",
        "Net lev",
        "Int cover",
        "Rating",
      ]);
      expect.soft(grid.queryAllByRole("button", { name: sectorNote })).toEqual([]);
      show("Status & schedule");
      expect.soft(headers()).toEqual([
        "Issuer",
        "Latest run",
        "Completeness",
        "Rating",
        "Next event",
      ]);
      expect(grid.queryAllByRole("button", { name: sectorNote })).toEqual([]);
    },
    15_000,
  );
});
