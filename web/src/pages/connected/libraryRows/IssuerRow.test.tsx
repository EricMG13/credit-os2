import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { CatalogueRun, LibraryIndex, LibraryRun, Snapshot } from "../publishedReport";
import { CleanShell } from "../../../clean-sheet/CleanShell";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { CreditView } from "./CreditView";
import { groupIssuers } from "./group";
import { IssuerRow } from "./IssuerRow";
import type { LoadSnapshot } from "./rowSnapshot";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const run = (id: string, date: string, extra: Partial<CatalogueRun> = {}): CatalogueRun => ({
  id,
  name: "Acme",
  issuer: "Acme",
  title: "Full credit assessment",
  date,
  sector: "Industrial",
  period: "FY2025",
  metrics: {},
  ...extra,
});

function index(entries: CatalogueRun[], published: string[]): LibraryIndex {
  return {
    catalogue: { real: entries },
    workspace: {
      runs: Object.fromEntries(
        published.map((id) => [id, { folder: id, issuerKey: "acme", pathway: "credit_snapshot" }]),
      ),
    },
  };
}

const METRICS: CatalogueRun["metrics"] = {
  net_leverage: {
    value: "2.25",
    unit: "x",
    period: "FY2025",
    prior: { value: "3.00", period: "FY2024" },
    change: "-0.75",
  },
  coverage: { value: "4.19", unit: "x", period: "FY2025" },
  cash: { value: "100", unit: "US$m", period: "FY2025" },
  undrawn: { value: "250", unit: "US$m", period: "FY2025" },
};

function renderGroup(lib: LibraryIndex) {
  const [group] = groupIssuers(lib);
  if (!group) throw new Error("no group");
  return render(
    <ul>
      <IssuerRow group={group} />
    </ul>,
  );
}

function draw(entries: CatalogueRun[], published: string[]) {
  return renderGroup(index(entries, published));
}

it("draws one row for an issuer with the three figures, grouped status/scope, and explicit report link", () => {
  draw([run("acme-2026", "2026-03-31", { metrics: METRICS })], ["acme-2026"]);
  const row = screen.getByRole("listitem");
  expect(within(row).getByRole("heading", { name: "Acme" })).toBeVisible();
  expect(within(row).queryByText("Not shown in the Library")).toBeNull();
  expect(within(row).getAllByText("2.25x")[0]).toHaveClass("font-mono");
  expect(within(row).getByText("better")).toBeVisible();
  expect(within(row).getByText("4.19x")).toBeVisible();
  expect(within(row).getAllByText("No prior period stated")).toHaveLength(2);
  expect(within(row).getByText("$100m")).toBeVisible();
  expect(within(row).getAllByText("FY25").length).toBeGreaterThanOrEqual(3); // §1.1 for figures.
  expect(within(row).queryByText(/Undrawn/)).toBeNull();
  expect(within(row).getByText("Full credit assessment")).toBeVisible();
  expect(within(row).getByText("31 March 2026")).toBeVisible();
  expect(within(row).getByText("Delivered")).toBeVisible();
  expect(
    within(row).getByRole("link", {
      name: "Open Full · 31 Mar 2026 — Acme, Full credit assessment, 31 March 2026",
    }),
  ).toHaveAttribute("href", "/report/acme-2026");
  const openCalendar = within(row).getByRole("link", { name: /^Open Calendar/ });
  expect(openCalendar).toHaveAccessibleName("Open Calendar for Acme");
  expect(openCalendar).toHaveAttribute("href", "/report/acme-2026#calendar");
  expect(openCalendar).toHaveClass("cs-quiet-link");
});

it("draws a figure the catalogue does not quote as a dash and 'Not shown here'", () => {
  draw([run("acme-2026", "2026-03-31")], ["acme-2026"]);
  expect(screen.getAllByText("–")).toHaveLength(3); // §1.2 missing.
  expect(screen.getAllByText("Not shown here")).toHaveLength(3);
});

it("opens to every run newest first, each with its report", () => {
  draw(
    [
      run("acme-2025", "2025-03-31"),
      run("acme-2026", "2026-03-31"),
      run("acme-2024", "2024-03-31"),
    ],
    ["acme-2026", "acme-2025", "acme-2024"],
  );
  const toggle = screen.getByRole("button", { name: "3 runs, Show runs and detail for Acme" });
  expect(toggle).toHaveClass("border-[var(--cs-border-control)]");
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(toggle).not.toHaveAttribute("aria-controls");
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  const fullHistory = screen.getByRole("link", { name: /^Open full history/ });
  expect(fullHistory).toHaveAccessibleName("Open full history for Acme");
  expect(fullHistory).toHaveAttribute("href", "/report/acme-2026#history");
  expect(fullHistory).toHaveClass("cs-quiet-link");
  const runs = within(screen.getByRole("region", { name: "Runs, Acme" })).getAllByRole("listitem");
  expect(runs.map((item) => item.textContent)).toEqual([
    expect.stringContaining("31 March 2026"),
    expect.stringContaining("31 March 2025"),
    expect.stringContaining("31 March 2024"),
  ]);
  expect(within(runs[0] as HTMLElement).getByText("Latest")).toBeVisible();
  expect(
    within(runs[1] as HTMLElement).getByRole("link", { name: "Open report of 31 March 2025" }),
  ).toHaveAttribute("href", "/report/acme-2025");
  expect(
    within(runs[2] as HTMLElement).getByRole("link", { name: "Open report of 31 March 2024" }),
  ).toHaveAttribute("href", "/report/acme-2024");
});

it("says a run without a report has none, and offers no report or Calendar link", () => {
  draw([run("acme-2026", "2026-03-31")], []);
  expect(screen.getByText("No report published")).toBeVisible();
  expect(screen.queryByRole("link", { name: "Acme" })).toBeNull();
  expect(screen.queryByRole("link", { name: /^Open / })).toBeNull();
  expect(screen.queryByRole("link", { name: /^Open Calendar/ })).toBeNull();
  expect(screen.getByText("Needs a published report")).toBeVisible();
});

it("keeps decision limitation out of individual rows and renders explicit pathway+date attribution in expanded panels", () => {
  draw([run("acme-2026", "2026-03-31")], ["acme-2026"]);
  fireEvent.click(screen.getByRole("button", { name: /Show runs and detail/ }));
  expect(screen.queryByText("Not shown in the Library")).toBeNull();
  expect(screen.queryByText(/recorded clearance/)).toBeNull();
  expect(screen.queryByRole("region", { name: "Decision, Acme" })).toBeNull();
  const creditView = screen.getByRole("region", { name: "Credit view, Acme" });
  const moreFigures = screen.getByRole("region", { name: "More figures, Acme" });
  expect(within(creditView).getByText("Full credit assessment · 31 March 2026")).toBeVisible();
  expect(within(moreFigures).getByText("Full credit assessment · 31 March 2026")).toBeVisible();
});

/** A browser that reports every watched row as in view at once. */
function seeEverything() {
  class Seen {
    constructor(private readonly tell: (entries: { isIntersecting: boolean }[]) => void) {}
    observe() {
      this.tell([{ isIntersecting: true }]);
    }
    disconnect() {
      return undefined;
    }
  }
  vi.stubGlobal("IntersectionObserver", Seen);
}

const SHA = "d".repeat(64);
const dated = (rows: string[][]) => ({
  catalogue: { real: [] },
  workspace: {
    runs: {
      run: {
        folder: "acme-2026",
        asOf: "2026-03-31",
        modules: { "CP-2D": { outputs: ["acme-2026/liquidity"], default: "acme-2026/liquidity" } },
      },
    },
    outputs: {
      "acme-2026/liquidity": {
        id: "acme-2026/liquidity",
        run: "run",
        module: "CP-2D",
        label: "Liquidity",
        href: "",
        sha256: SHA,
        events: [{ table: 20, lane: "Dated events" }],
      },
    },
    handoffs: {
      [SHA]: [
        {
          heading: "Events: Dated events",
          line: 19,
          level: 3,
          blocks: [
            {
              type: "table",
              line: 20,
              headers: EVENT_HEADERS,
              rows: rows.map((cells, index) => ({ line: 22 + index, cells })),
            },
          ],
        },
      ],
    },
    models: [],
  },
  chips: {},
});
const event = (date: string, name: string, status = "Scheduled — Contract") => [
  date,
  date.length === 4 ? "year" : "day",
  "2026-01-01",
  name,
  status,
  "Not a file",
  "Refinancing",
];

it("shows the next dated event in the closed row once the row is in view, reading the report once", async () => {
  seeEverything();
  const fetch = vi.fn(() =>
    Promise.resolve(
      Response.json(
        dated([event("2028-06-30", "Term loan due"), event("2026-09-15", "Notes call date")]),
      ),
    ),
  );
  vi.stubGlobal("fetch", fetch);
  draw([run("acme-2026", "2026-03-31")], ["acme-2026"]);
  const row = screen.getByRole("listitem");
  const date = await within(row).findByText("15 September 2026");
  expect(date).toHaveAttribute("datetime", "2026-09-15");
  expect(date).toHaveClass("cs-num");
  expect(date).not.toHaveClass("font-mono");
  expect(within(row).getByText("Notes call date")).toBeVisible();
  expect(within(row).queryByText("Term loan due")).toBeNull();
  expect(within(row).getByRole("link", { name: /^Open Calendar/ })).toBeVisible();
  expect(screen.getByRole("button", { name: /Show runs and detail/ })).toHaveAttribute(
    "aria-expanded",
    "false",
  );
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("draws a year-only event date as the module wrote it, with no machine date", async () => {
  seeEverything();
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(dated([event("2028", "Term loan due")])))),
  );
  draw([run("acme-2026", "2026-03-31")], ["acme-2026"]);
  const date = await screen.findByText("2028");
  expect(date).not.toHaveAttribute("datetime");
});

it("says a report with no upcoming event states none, and never a date", async () => {
  seeEverything();
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        Response.json(dated([event("2025-01-01", "Notes issued", "Historical — Published")])),
      ),
    ),
  );
  draw([run("acme-2026", "2026-03-31")], ["acme-2026"]);
  expect(await screen.findByText("No upcoming date stated")).toBeVisible();
});

it("does not read a report for its dates before the row is in view or opened, and shows explicit Next event status", async () => {
  const fetch = vi.fn(() => Promise.resolve(Response.json({})));
  vi.stubGlobal("fetch", fetch);
  draw([run("acme-2026", "2026-03-31")], ["acme-2026"]);
  expect(fetch).not.toHaveBeenCalled();
  expect(screen.getByText("Checking dates…")).toBeVisible();
  expect(screen.getByRole("link", { name: /^Open Calendar/ })).toBeVisible();

  // Unknown dates status
  cleanup();
  seeEverything();
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        Response.json({
          catalogue: { real: [] },
          workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
          chips: {},
        }),
      ),
    ),
  );
  draw([run("acme-2026", "2026-03-31")], ["acme-2026"]);
  expect(await screen.findByText("Calendar dates unverified")).toBeVisible();

  // Failed dates status
  cleanup();
  seeEverything();
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.reject(new TypeError("network down"))),
  );
  draw([run("acme-2026", "2026-03-31")], ["acme-2026"]);
  expect(await screen.findByText("Dates unavailable")).toBeVisible();
});

it("draws better and worse in the better and worse marks, each with its word", () => {
  draw(
    [
      run("acme-2026", "2026-03-31", {
        metrics: {
          ...METRICS,
          coverage: {
            value: "3.00",
            unit: "x",
            period: "FY2025",
            prior: { value: "4.00", period: "FY2024" },
            change: "-1.00",
          },
        },
      }),
    ],
    ["acme-2026"],
  );
  // Ruling C2: the mark colour is on the glyph only; the word stays in ink and the cell is tinted.
  expect(screen.getByText("better").parentElement).toHaveClass("**:data-shape:text-better-mark");
  expect(screen.getByText("worse").parentElement).toHaveClass("**:data-shape:text-worse-mark");
  expect(screen.getByText("better")).not.toHaveClass("text-better-mark");
  expect(screen.getByText("worse")).not.toHaveClass("text-worse-mark");
});

it("opens to the figures the row does not show, as one stats strip with its own trace controls", () => {
  draw(
    [
      run("acme-2026", "2026-03-31", {
        metrics: { ...METRICS, revenue: { value: "1250.00", unit: "US$m", period: "FY2025" } },
      }),
    ],
    ["acme-2026"],
  );
  fireEvent.click(screen.getByRole("button", { name: /Show runs and detail/ }));
  const strip = within(screen.getByLabelText("More figures, Acme", { selector: "dl" }));
  expect(strip.getByText("$1,250m")).toBeVisible(); // §1.2 rounds money to millions.
  expect(strip.getAllByText("Not shown here")).toHaveLength(2);
  expect(strip.getByRole("button", { name: "Show sources for Revenue, Acme" })).toBeVisible();
  expect(strip.queryByText("2.25x")).toBeNull();
});

it("reads the report once for its dates, keeps the answer when the row closes and names the report read", async () => {
  const fetch = vi.fn(() =>
    Promise.resolve(
      Response.json({
        catalogue: { real: [] },
        workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
        chips: {},
      }),
    ),
  );
  vi.stubGlobal("fetch", fetch);
  draw([run("acme-2026", "2026-03-31")], ["acme-2026"]);
  const toggle = screen.getByRole("button", { name: /Show runs and detail/ });
  fireEvent.click(toggle);
  await waitFor(() => {
    expect(screen.getByText(/could not be read against its as-of date/)).toBeVisible();
  });
  expect(screen.getByText(/From the report as of 31 March 2026/)).toBeVisible();
  fireEvent.click(toggle);
  fireEvent.click(toggle);
  expect(screen.getByText(/could not be read against its as-of date/)).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(1);
});

const states: [string, string[], string][] = [
  ["Delivered", ["acme-2026"], "filled circle"],
  ["No report published", [], "ring"],
];

it.each(states)("draws a status glyph beside the word %s", (word, published, shape) => {
  draw([run("acme-2026", "2026-03-31")], published);
  const chip = screen.getByText(word).closest("span") as HTMLElement;
  expect(chip.querySelector(`[data-shape="${shape}"]`)).not.toBeNull();
  if (word !== "Delivered") expect(chip.className).not.toMatch(/success|green|brand/);
});

it("draws a triangle beside Test preview in a gray chip, not brand blue or green", () => {
  const [group] = groupIssuers({
    ...index([run("acme-2026", "2026-03-31")], ["acme-2026"]),
    preview: { reason: "test" },
  });
  if (!group) throw new Error("no group");
  render(
    <ul>
      <IssuerRow group={group} />
    </ul>,
  );
  const chip = screen.getByText("Test preview").closest("span") as HTMLElement;
  expect(chip.querySelector('[data-shape="triangle"]')).not.toBeNull();
  expect(chip.className).not.toMatch(/success|green|brand/);
});

it("draws a round sector dot in the slot colour before the sector word, none without a sector", () => {
  const [group] = groupIssuers(index([run("acme-2026", "2026-03-31")], ["acme-2026"]));
  if (!group) throw new Error("no group");
  const { container, rerender } = render(
    <ul>
      <IssuerRow group={group} sectorSlot={4} />
    </ul>,
  );
  const dot = container.querySelector("[data-sector-dot]") as HTMLElement;
  expect(dot).toHaveAttribute("aria-hidden", "true");
  expect(dot).toHaveAttribute("data-sector-slot", "4");
  expect(dot).toHaveClass("cs-sector-dot");
  expect(dot.getAttribute("style") ?? "").toBe("");
  expect(dot.nextSibling?.textContent).toBe("Industrial");
  expect(dot).toBeEmptyDOMElement();
  const none = groupIssuers(
    index([run("acme-2026", "2026-03-31", { sector: "" })], ["acme-2026"]),
  )[0];
  if (!none) throw new Error("no group");
  rerender(
    <ul>
      <IssuerRow group={none} sectorSlot={4} />
    </ul>,
  );
  expect(container.querySelector("[data-sector-dot]")).toBeNull();
});

it("UX-3 disambiguates same-day runs without exposing folder ids", () => {
  const [group] = groupIssuers({
    catalogue: {
      real: [
        run("secret-folder-alpha", "2026-03-31", { title: "Deep credit assessment" }),
        run("secret-folder-beta", "2026-03-31"),
        run("secret-folder-gamma", "2026-03-31"),
      ],
    },
    workspace: {
      runs: {
        a: { folder: "secret-folder-alpha", issuerKey: "acme", pathway: "deep_credit_assessment" },
        b: {
          folder: "secret-folder-beta",
          issuerKey: "acme",
          pathway: "credit_snapshot",
          publishedAt: "2026-03-31T10:00:00Z",
        },
        c: {
          folder: "secret-folder-gamma",
          issuerKey: "acme",
          pathway: "credit_snapshot",
          publishedAt: "2026-03-31T14:30:00Z",
        },
      },
    },
  });
  if (!group) throw new Error("no group");
  render(
    <ul>
      <IssuerRow group={group} />
    </ul>,
  );
  fireEvent.click(screen.getByRole("button", { name: /Show runs and detail for Acme/ }));
  const runsRegion = screen.getByRole("region", { name: "Runs, Acme" });
  expect(within(runsRegion).getByText("Latest")).toBeVisible();
  expect(
    within(runsRegion).getByText("Newest available report selected by default."),
  ).toBeVisible();
  const links = within(within(runsRegion).getByRole("list")).getAllByRole("link");
  expect(new Set(links.map((l) => l.textContent)).size).toBe(3);
  expect(new Set(links.map((l) => l.getAttribute("aria-label") ?? l.textContent)).size).toBe(3);
  expect(runsRegion.textContent).not.toMatch(/secret-folder|CP-/);
});

it("S01-A3 draws a partial specialist report with half-filled circle Partial badge instead of blue Delivered", () => {
  renderGroup({
    catalogue: {
      real: [
        run("cinder-2026", "2026-03-31", {
          name: "Cinder",
          issuer: "Cinder",
          title: "Earnings Update",
        }),
      ],
    },
    workspace: {
      runs: {
        cinder: {
          folder: "cinder-2026",
          issuerKey: "cinder",
          pathway: "earnings_update",
          publicationVerified: true,
          assessmentScope: "partial",
        },
      },
    },
  });
  expect(screen.queryByText("Delivered")).toBeNull();
  const badge = screen.getByText("Partial · Earnings Update").closest("span") as HTMLElement;
  expect(badge.querySelector('[data-shape="half-filled circle"]')).not.toBeNull();
  expect(screen.getByText("No standard issuer report")).toBeVisible();
  expect(
    screen.getByRole("link", {
      name: "Open Earnings Update · 31 Mar 2026 — Cinder, Earnings Update, 31 March 2026",
    }),
  ).toHaveAttribute("href", "/report/cinder-2026");
});

it("renders primary and same-day collapsed related links with WCAG Label-in-Name, no p-0!, and UTC/ordinal disambiguation", () => {
  const atlasLite = (folder: string, publishedAt?: string) => ({
    folder,
    issuerKey: "atlas",
    pathway: "lite_credit_assessment",
    publicationVerified: true,
    assessmentScope: "standard" as const,
    ...(publishedAt ? { publishedAt } : {}),
  });
  const atlasEntry = (id: string, date: string, title: string) =>
    run(id, date, { name: "Atlas Components", issuer: "Atlas Components", title });
  const { container } = renderGroup({
    catalogue: {
      real: [
        atlasEntry("atlas-deep-2025", "2025-12-31", "Deep credit assessment"),
        atlasEntry("atlas-lite-pm", "2026-03-31", "Lite credit assessment"),
        atlasEntry("atlas-lite-am", "2026-03-31", "Lite credit assessment"),
        atlasEntry("atlas-lite-notime", "2026-03-31", "Lite credit assessment"),
      ],
    },
    workspace: {
      runs: {
        deep: {
          folder: "atlas-deep-2025",
          issuerKey: "atlas",
          pathway: "deep_credit_assessment",
          publicationVerified: true,
          assessmentScope: "standard" as const,
          lead: {
            module: "CP-2",
            output: "atlas-deep-2025/CP-2.md",
            sha256: SHA,
            line: 1,
            text: "Stable.",
          },
        },
        pm: atlasLite("atlas-lite-pm", "2026-03-31T16:45:00Z"),
        am: atlasLite("atlas-lite-am", "2026-03-31T09:15:00Z"),
        notime: atlasLite("atlas-lite-notime"),
      },
    },
  });
  const primary = container.querySelector(".cs-report-link") as HTMLAnchorElement;
  expect(primary).not.toBeNull();
  expect(primary.className).not.toContain("p-0!");
  expect(primary).not.toHaveAttribute("aria-label");
  expect(primary.textContent).toBe(
    "Open Deep · 31 Dec 2025 — Atlas Components, Deep credit assessment, 31 December 2025",
  );

  expect(screen.getByText(/^(Standard assessment|Selected report)$/)).toHaveClass(
    "text-text-small-strong",
  );
  const relatedList = screen.getByRole("list", { name: "Other reports, Atlas Components" });
  const relatedLinks = within(relatedList).getAllByRole("link");
  expect(relatedLinks).toHaveLength(3);
  for (const link of relatedLinks) {
    expect(link).not.toHaveAttribute("aria-label");
    expect(link.textContent).not.toMatch(/atlas-lite|CP-/);
  }
  const visibleTexts = relatedLinks.map((l) => l.querySelector("[data-text]")?.textContent ?? "");
  expect(new Set(visibleTexts).size).toBe(3);
  expect(visibleTexts).toContain("Lite · 31 Mar 2026 (16:45 UTC)");
  expect(visibleTexts).toContain("Lite · 31 Mar 2026 (09:15 UTC)");
  fireEvent.click(
    screen.getByRole("button", { name: /Show runs and detail for Atlas Components/ }),
  );
  expect(screen.getByText("Standard assessment selected by default.")).toBeVisible();
});

it("uses 36px (size-9) desktop targets, single-badge Column 1 metadata, and opens TraceDrawer from Credit view", async () => {
  const { container } = renderGroup({
    catalogue: { real: [run("acme-2026", "2026-03-31", { metrics: METRICS })] },
    workspace: {
      runs: {
        acme: {
          folder: "acme-2026",
          issuerKey: "acme",
          pathway: "credit_snapshot",
          publicationVerified: true,
          assessmentScope: "standard" as const,
          lead: {
            module: "CP-2",
            output: "acme-2026/CP-2.md",
            sha256: SHA,
            line: 5,
            text: "Leverage is moderate.",
          },
        },
      },
    },
  });
  const toggle = screen.getByRole("button", { name: /Show runs and detail for Acme/ });
  expect(toggle).toHaveClass("min-h-9");
  const figureTraceBtn = screen.getByRole("button", {
    name: "Show sources for Net leverage, Acme",
  });
  expect(figureTraceBtn).toHaveClass("size-9");

  // Column 1 renders pathway and date as quiet inline metadata, not extra grey pill badges.
  const firstCol = container.querySelector(".cs-bento-row-inner > div") as HTMLElement;
  const pathwayEl = within(firstCol).getByText("Full credit assessment");
  const dateEl = within(firstCol).getByText("31 March 2026");
  expect(pathwayEl.closest("span")?.className ?? "").not.toContain("bg-utility-gray");
  expect(dateEl.closest("span")?.className ?? "").not.toContain("bg-utility-gray");

  fireEvent.click(toggle);
  const creditTrace = screen.getByRole("button", {
    name: "Show sources for credit view, Acme (Full credit assessment, 31 March 2026)",
  });
  expect(creditTrace).toHaveClass("size-9");
  // S1 check findings: the action colour is not text (contrast in Dark and Dim); small text is near-black.
  for (const trace of [figureTraceBtn, creditTrace]) {
    expect(trace).toHaveClass("hover:text-pastel-blue-ink");
    expect(trace).not.toHaveClass("hover:text-action");
  }
  expect(toggle).toHaveClass("text-text-small-strong");
  expect(screen.getByText("Next event")).toHaveClass("text-text-small-strong");
  for (const grey of ["text-text-secondary", "text-[var(--cs-ink-secondary)]"])
    expect(toggle).not.toHaveClass(grey);
  const findingP = screen.getByText("Leverage is moderate.");
  expect(findingP).not.toHaveClass("flex-1");
  expect(findingP.parentElement).toHaveClass("justify-start");

  fireEvent.click(creditTrace);
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText("Published narrative lead")).toBeVisible();
  expect(
    within(dialog).getByText("Open in Evidence to inspect the full passage and cited sources."),
  ).toBeVisible();
  expect(within(dialog).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    `/report/acme-2026#evidence/acme-2026%2FCP-2.md~${SHA}-5`,
  );
  fireEvent.keyDown(dialog, { key: "Escape" });
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  expect(creditTrace).toHaveFocus();
});

it("ignores mismatched reportFolder snapshots and drops stale in-flight traces on run change", async () => {
  let resolvePending!: (value: Snapshot | null) => void;
  const mismatched = { ...dated([]), reportFolder: "other-2026" } as unknown as Snapshot;
  const load = vi
    .fn<LoadSnapshot>()
    .mockResolvedValueOnce(mismatched)
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolvePending = resolve;
        }),
    );
  const creditRun = (folder: string): LibraryRun => ({
    folder,
    issuerKey: "acme",
    pathway: "credit_snapshot",
    publicationVerified: true,
    lead: {
      module: "CP-2D",
      output: `${folder}/liquidity`,
      sha256: SHA,
      line: 20,
      text: "Stable.",
    },
  });

  const { rerender } = render(
    <CreditView
      run={creditRun("acme-2026")}
      date="2026-03-31"
      showUnavailableFinding={false}
      load={load}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Sources for this credit view" }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText("Published narrative lead")).toBeVisible();
  expect(within(dialog).queryByText("Events: Dated events")).toBeNull();
  fireEvent.keyDown(dialog, { key: "Escape" });
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  fireEvent.click(screen.getByRole("button", { name: "Sources for this credit view" }));
  rerender(
    <CreditView
      run={creditRun("acme-2027")}
      date="2026-03-31"
      showUnavailableFinding={false}
      load={load}
    />,
  );
  await act(async () => {
    resolvePending({ ...dated([]), reportFolder: "acme-2026" } as unknown as Snapshot);
    await Promise.resolve();
  });
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("renders credit_screening CP-L10 lead as Credit screening and strips module codes with citations in CreditView drawers", async () => {
  const citeSha = "f".repeat(64);
  const screeningRun: LibraryRun = {
    folder: "acme-2026",
    issuerKey: "acme",
    pathway: "credit_screening",
    publicationVerified: true,
    assessmentScope: "partial",
    lead: {
      module: "CP-L10",
      output: "acme-2026/screening",
      sha256: SHA,
      line: 5,
      text: "CP-L10 shows adequate cover (CP-2D) with CP-2D liquidity buffers.",
    },
  };

  // (a) + (b): lead renders "Credit screening" and fallback drawer strips (CP-2D) / CP-2D cleanly.
  const fallbackLoad = vi.fn<LoadSnapshot>().mockResolvedValue(null);
  const { unmount } = render(
    <CreditView
      run={screeningRun}
      date="2026-03-31"
      showUnavailableFinding={false}
      load={fallbackLoad}
    />,
  );
  expect(
    screen.getByText(
      "Credit screening shows adequate cover (Liquidity) with Liquidity liquidity buffers.",
    ),
  ).toBeVisible();
  expect(screen.queryByText(/Short credit snapshot/)).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Sources for this credit view" }));
  const fallbackDialog = await screen.findByRole("dialog");
  expect(fallbackDialog).toHaveTextContent(
    "Credit screening shows adequate cover (Liquidity) with Liquidity liquidity buffers.",
  );
  expect(fallbackDialog.textContent).not.toMatch(/\bCP-(?:2D|L10)\b/);
  unmount();

  // (c): live snapshot drawer renders citationsAt quote & sha256 and strips bare CP-2D / CP-L10 codes.
  const liveSnapshot = {
    reportFolder: "acme-2026",
    catalogue: { real: [] },
    workspace: {
      runs: {
        run: {
          folder: "acme-2026",
          asOf: "2026-03-31",
          pathway: "credit_screening",
          modules: {
            "CP-L10": { outputs: ["acme-2026/screening"], default: "acme-2026/screening" },
          },
        },
      },
      outputs: {
        "acme-2026/screening": {
          id: "acme-2026/screening",
          run: "run",
          module: "CP-L10",
          label: "CP-L10",
          href: "",
          sha256: SHA,
        },
      },
      handoffs: {
        [SHA]: [
          {
            heading: "Bottom line (CP-2D)",
            line: 4,
            level: 2,
            blocks: [
              {
                type: "text",
                line: 5,
                end: 5,
                text: "CP-L10 and CP-2D note stable liquidity.",
              },
            ],
          },
        ],
      },
      models: [],
    },
    chips: {
      "acme-2026/screening:5": [
        {
          label: "Annual report",
          source: "filing.pdf",
          file: "filing.pdf",
          href: `/connected/sources/acme-2026/${citeSha}/filing.pdf`,
          pageHref: `/connected/sources/acme-2026/${citeSha}/filing.pdf?page=12`,
          excerpt: "Cash was $100m at year end.",
          reason: null,
          sha256: citeSha,
        },
      ],
    },
  } as unknown as Snapshot;

  render(
    <CreditView
      run={screeningRun}
      date="2026-03-31"
      showUnavailableFinding={false}
      load={vi.fn<LoadSnapshot>().mockResolvedValue(liveSnapshot)}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Sources for this credit view" }));
  const liveDialog = await screen.findByRole("dialog");
  expect(within(liveDialog).getByText("Cash was $100m at year end.")).toBeVisible();
  expect(within(liveDialog).getByText(citeSha)).toBeVisible();
  expect(liveDialog).toHaveTextContent("Credit screening and Liquidity note stable liquidity.");
  expect(liveDialog).toHaveTextContent("Credit screening · Source line 5");
  expect(liveDialog.textContent).not.toMatch(/\bCP-(?:2D|L10)\b/);
});

it("shows Discuss in Signal deep-link in expanded Runs header only when Signal is hosted", () => {
  draw([run("acme-2026", "2026-03-31")], ["acme-2026"]);
  fireEvent.click(screen.getByRole("button", { name: /Show runs and detail for Acme/ }));
  expect(screen.queryByRole("link", { name: /^Discuss in Signal/ })).toBeNull();
  cleanup();

  const [group] = groupIssuers(
    index(
      [run("acme-2026", "2026-03-31", { name: "Acme Corp", issuer: "Acme Corp" })],
      ["acme-2026"],
    ),
  );
  if (!group) throw new Error("no group");
  render(
    <CleanShell
      current="library"
      sections={[
        { area: "library", href: "/" },
        { area: "signal", href: "/signal" },
      ]}
    >
      <ul>
        <IssuerRow group={group} />
      </ul>
    </CleanShell>,
  );
  fireEvent.click(screen.getByRole("button", { name: /Show runs and detail for Acme Corp/ }));
  const link = screen.getByRole("link", { name: "Discuss in Signal for Acme Corp" });
  expect(link).toHaveAttribute("href", "/signal?issuer=Acme%20Corp");
  expect(link).toHaveClass("cs-quiet-link");
});
