// S1 redesign: the report header (breadcrumb, name, sector, fact chips, section control), the
// Overview assembled from its tile rows in the mockup's order, and History reached from the header.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportReader } from "./ReportLibrary";
import type { Block, Section, Snapshot } from "./publishedReport";
import type * as CallRowModule from "./report/overview/CallRow";

const callRenders = vi.hoisted(() => vi.fn());
vi.mock("./report/overview/CallRow", async (load) => {
  const original = await load<typeof CallRowModule>();
  const RealCallRow = original.CallRow;
  return {
    ...original,
    CallRow(props: ComponentProps<typeof RealCallRow>) {
      callRenders();
      return <RealCallRow {...props} />;
    },
  };
});

const text = (line: number, value: string): Block => ({
  type: "text",
  line,
  end: line,
  text: value,
});
const h = (heading: string, level: number, line: number, blocks: Block[] = []): Section => ({
  heading,
  level,
  line,
  blocks,
});

const LEAD = "Leverage is high but liquidity covers the next two years.";
/** The fundamental credit module: the run's published credit view. */
const credit: Section[] = [
  h("Findings", 2, 1),
  h("Bottom line", 3, 3, [text(4, LEAD)]),
  h("Key findings", 3, 6, [text(7, "Cover is thin at 2.1x.")]),
  h("Contrary evidence and what would change the view", 3, 9, [text(10, "Cash flow held.")]),
  h("Limitations", 3, 12, [text(13, "The forecast rests on one year of audited figures.")]),
];
/** The committee: its decision is shown on its own page only. */
const committee: Section[] = [
  h("Findings", 2, 1),
  h("Bottom line", 3, 3, [text(4, "The secured layer is watched.")]),
  h("Decision", 3, 15, [text(16, "Final Action Bias: Watchlist. The secured layer is watched.")]),
];

const SHA2 = "2".repeat(64);
const SHA6 = "6".repeat(64);

function snapshot({ preview = false }: { preview?: boolean } = {}) {
  const run = (folder: string, asOf: string) => ({
    folder,
    issuer: "Acme",
    issuerKey: "acme",
    asOf,
    period: "FY2025",
    pathway: "credit_snapshot",
    modules: {
      "CP-2": { outputs: [`${folder}/cp2`], default: `${folder}/cp2` },
      "CP-6": { outputs: [`${folder}/cp6`], default: `${folder}/cp6` },
    },
    record: { steps: [{ module: "CP-2" }, { module: "CP-6" }] },
    publicationVerified: true,
    lead: { module: "CP-2", output: `${folder}/cp2`, sha256: SHA2, line: 4, text: LEAD },
    evidence: { sources: [], unused: [], unrecorded: [], handoffs: [], downloads: [], zip: null },
  });
  return {
    catalogue: {
      real: [
        {
          id: "acme",
          name: "Acme Holdings",
          issuer: "Acme",
          title: "",
          date: "",
          period: "FY2025",
          sector: "Industrial machinery",
          metrics: { cash: { unit: "US$m" } },
          ratings: [
            {
              agency: "Moody's",
              label: "B1",
              scope: "issuer",
              outlook: "Negative",
              date: "2026-02-28",
            },
          ],
        },
      ],
    },
    workspace: {
      runs: { acmeKey: run("acme", "2026-03-31"), oldKey: run("acme-old", "2025-03-31") },
      outputs: {
        "acme/cp2": {
          id: "acme/cp2",
          run: "acmeKey",
          module: "CP-2",
          sha256: SHA2,
          label: "CP-2",
          href: "",
        },
        "acme/cp6": {
          id: "acme/cp6",
          run: "acmeKey",
          module: "CP-6",
          sha256: SHA6,
          label: "CP-6",
          href: "",
        },
      },
      handoffs: { [SHA2]: credit, [SHA6]: committee },
      models: [],
    },
    chips: {},
    ...(preview && { preview: { reason: "A test preview." } }),
  } as unknown as Snapshot;
}

const REVIEW_URL = "/connected/deliverables/acme/recommendation-review.json";

function open(
  hash: string,
  snap = snapshot(),
  mode: "synthetic" | "live" = "synthetic",
  review?: Promise<Response>,
) {
  const fetch = vi.fn((url: string) => {
    if (review && url === REVIEW_URL) return review;
    if (review && url === "/connected/coverage/query") {
      return Promise.resolve(Response.json({ data: { signalState: "empty" } }));
    }
    return Promise.resolve(
      url === "/connected/snapshot?run=acme"
        ? Response.json(snap)
        : Response.json({ error: "not found" }, { status: 404 }),
    );
  });
  vi.stubGlobal("fetch", fetch);
  window.history.replaceState(null, "", `/report/acme${hash}`);
  render(<ReportReader id="acme" mode={mode} />);
  return fetch;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  callRenders.mockClear();
  window.history.replaceState(null, "", "/");
});

const ORDER = [
  "The call",
  "Confidence",
  "Evidence clearance",
  "Since the earlier run",
  "Credit gauges",
  "Key findings",
  "Contrary evidence and what would change the view",
  "Maturity wall",
  "Capital structure by rank",
  "Downside scenarios",
  "Forward path",
  "Module views",
  "Dates to watch",
]; // G-8: "What this run could not do" is removed

it("assembles the Overview from its tile rows in the mockup's order, under one hidden h2", async () => {
  const snap = snapshot();
  const run = snap.workspace.runs.acmeKey;
  if (!run) throw new Error("Expected the Acme fixture");
  const digest = "1".repeat(64);
  const id = "acme/cp1";
  run.modules["CP-1"] = { outputs: [id], default: id };
  snap.workspace.outputs[id] = {
    id,
    run: "acmeKey",
    module: "CP-1",
    sha256: digest,
    label: "CP-1",
    href: "",
    charts: [{ title: "Debt maturities", table: 10, unit: "US$m", columns: [1] }],
  };
  snap.workspace.handoffs[digest] = [
    h("Chart data: debt maturities", 3, 9, [
      {
        type: "table",
        line: 10,
        headers: ["Period", "Debt maturing", "Reporting unit", "Basis and limitation"],
        rows: [{ line: 12, cells: ["FY2026", "500", "US$m", ""] }],
      },
    ]),
  ];
  open("#overview", snap);
  const page = await screen.findByRole("region", { name: "Overview" });
  const heading = within(page).getByRole("heading", { level: 2, name: "Overview" });
  expect(heading).toHaveClass("sr-only");
  const names = within(page)
    .getAllByRole("region")
    .map((region) => region.getAttribute("aria-label") ?? "")
    .filter((name) => ORDER.includes(name));
  expect(names).toEqual(ORDER);
  // The page's own h2 only: every tile head, the pipeline's included, is an h3 under it.
  expect(within(page).getAllByRole("heading", { level: 2 })).toHaveLength(1);
});

it("U17-02 omits wholly uncollected Structure frames and preserves the written credit view", async () => {
  open("#overview");
  const overview = within(await screen.findByRole("region", { name: "Overview" }));
  expect(within(overview.getByRole("region", { name: "The call" })).getByText(LEAD)).toBeVisible();
  const findings = within(overview.getByRole("region", { name: "Key findings" }));
  expect(findings.getByText("Cover is thin at 2.1x.", { exact: true })).toBeVisible();
  expect(findings.getByRole("button", { name: "Show sources for Key findings 1" })).toBeVisible();
  const contrary = within(
    overview.getByRole("region", { name: "Contrary evidence and what would change the view" }),
  );
  expect(contrary.getByText("Cash flow held.", { exact: true })).toBeVisible();
  expect(
    overview.queryAllByRole("region", { name: /^(?:Maturity wall|Capital structure by rank)$/u }),
  ).toHaveLength(0);
});

it("U17-02 retains a collected maturity zero and distinguishes the missing stack", async () => {
  const snap = snapshot();
  const run = snap.workspace.runs.acmeKey;
  if (!run) throw new Error("Expected the Acme fixture");
  const digest = "1".repeat(64);
  const id = "acme/cp1";
  run.modules["CP-1"] = { outputs: [id], default: id };
  snap.workspace.outputs[id] = {
    id,
    run: "acmeKey",
    module: "CP-1",
    sha256: digest,
    label: "CP-1",
    href: "",
    charts: [{ title: "Debt maturities", table: 10, unit: "US$m", columns: [1] }],
  };
  snap.workspace.handoffs[digest] = [
    h("Chart data: debt maturities", 3, 9, [
      {
        type: "table",
        line: 10,
        headers: ["Period", "Debt maturing", "Reporting unit", "Basis and limitation"],
        rows: [{ line: 12, cells: ["FY2027", "0", "US$m", "Unaudited."] }],
      },
    ]),
  ];
  open("#overview", snap);
  const wall = within(await screen.findByRole("region", { name: "Maturity wall" }));
  expect(wall.getByRole("img", { name: "Debt maturing by period, $m: FY27 0." })).toBeVisible();
  expect(wall.getByText("Unaudited.")).toBeVisible();
  expect(wall.getByRole("button", { name: "Show sources for the maturity wall" })).toBeVisible();
  const stack = within(screen.getByRole("region", { name: "Capital structure by rank" }));
  expect(stack.getByText("Financial foundation's output has no debt stack table.")).toBeVisible();
  expect(stack.queryByRole("img")).toBeNull();
});

it("renders the Overview call once when recording the completed entrance", async () => {
  await act(() => {
    open("#overview", snapshot({ preview: true }));
    return Promise.resolve();
  });
  expect(await screen.findByRole("region", { name: "The call" })).toHaveTextContent(LEAD);
  expect(callRenders).toHaveBeenCalledTimes(1);
});

it("updates the recommendation review without rerendering the Overview call", async () => {
  let send!: (response: Response) => void;
  const review = new Promise<Response>((resolve) => {
    send = resolve;
  });
  const fetch = open("#overview", { ...snapshot(), reportFolder: "acme" }, "synthetic", review);
  expect(await screen.findByRole("region", { name: "The call" })).toHaveTextContent(LEAD);
  const signal = await screen.findByRole("region", { name: "Scoped Signal" });
  expect(signal).toHaveTextContent("No Signal stories in scope");
  expect(fetch.mock.calls.map(([url]) => url)).toContain(REVIEW_URL);
  expect(callRenders.mock.calls.length).toBeGreaterThan(0);
  callRenders.mockClear();

  send(
    Response.json({
      label: "proposed · to review",
      contradictions: [
        {
          factor: "Liquidity",
          level: 2,
          figures: ["Liquidity scored 2 of 5", "11 months to empty"],
        },
      ],
    }),
  );
  const rail = screen.getByRole("navigation", { name: "Resources & downloads" });
  expect(await within(rail).findByText("proposed · to review")).toBeVisible();
  expect(within(rail).getByText("11 months to empty")).toBeVisible();
  expect(callRenders).not.toHaveBeenCalled();
});

it("draws none of the interim Overview's blocks", async () => {
  open("#overview");
  await screen.findByRole("region", { name: "The call" });
  expect(screen.queryByRole("navigation", { name: "Overview sections" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Key charts" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Credit view" })).toBeNull();
  expect(screen.queryByText("This run")).toBeNull();
  expect(screen.queryByRole("link", { name: "Issuer calendar" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Company" })).toBeNull();
});

it("keeps the dates anchor on its tile", async () => {
  open("#overview/dates");
  const dates = await screen.findByRole("heading", { name: "Dates to watch" });
  expect(dates).toHaveAttribute("id", "overview-dates");
  await waitFor(() => {
    expect(document.activeElement).toBe(dates);
  });
});

it("heads every report page with the breadcrumb, the name, the sector line and quiet fact chips", async () => {
  open("#overview");
  const header = await screen.findByRole("region", { name: "Acme Holdings" });
  const crumbs = within(header).getByRole("navigation", { name: "Breadcrumb" });
  const items = within(crumbs).getAllByRole("listitem");
  // The last crumb is the open section; the pathway is the first fact, stated once.
  expect(items.map((item) => item.textContent)).toEqual(["Library", "Acme Holdings", "Overview"]);
  expect(within(crumbs).getByRole("link", { name: "Library" })).toHaveAttribute("href", "/");
  expect(within(crumbs).getByRole("link", { name: "Acme Holdings" })).toHaveAttribute(
    "href",
    "#history",
  );
  expect(items[2]).toHaveAttribute("aria-current", "page");
  expect(within(header).getByRole("heading", { level: 1, name: "Acme Holdings" })).toBeVisible();
  // On a phone the name and the crumbs wrap in full: nothing is clamped or cut to a tooltip.
  expect(within(crumbs).getByRole("list")).toHaveClass("flex-wrap");
  const name = within(header).getByRole("heading", { level: 1 });
  expect(name.className).not.toMatch(/line-clamp|truncate/);
  expect(crumbs.innerHTML).not.toMatch(/truncate/);
  expect(within(header).getByText("Industrial machinery")).toBeVisible();
  const facts = within(within(header).getByRole("list", { name: "Run facts" })).getAllByRole(
    "listitem",
  );
  // A test run says so first; the ratings' source follows them and ends the line.
  expect(facts.map((fact) => fact.textContent)).toEqual([
    "Synthetic test",
    "Full credit assessment",
    "As of 31 Mar 2026 · FY25",
    "$m",
    "Moody's B1 · Negative",
    "Ratings entered at run start",
  ]);
  expect(within(header).queryByRole("link", { name: "Earlier runs" })).toBeNull();
  expect(within(header).getByRole("button", { name: "Switch run: Full · Mar-26" })).toHaveAttribute(
    "aria-expanded",
    "false",
  );
  expect(within(header).getByRole("link", { name: "Run progress" })).toHaveAttribute(
    "href",
    "/run/acme",
  );
  const order = [
    within(header).getByRole("heading", { level: 1 }),
    within(header).getByRole("navigation", { name: "Report sections" }),
    within(header).getByRole("link", { name: "Run progress" }),
  ];
  for (const [earlier, later] of [
    [order[0], order[1]],
    [order[1], order[2]],
  ] as const)
    expect(
      (earlier?.compareDocumentPosition(later as Node) ?? 0) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  expect(within(header).queryByText(/acme-old|acmeKey|CP-6/)).toBeNull();
});

it("lists this issuer’s runs and compares the pinned prior on the current report", async () => {
  const snap = snapshot();
  const current = snap.workspace.runs.acmeKey;
  const prior = snap.workspace.runs.oldKey;
  if (!current || !prior) throw new Error("Missing comparison fixtures");
  prior.pathway = "lite_credit_assessment";
  current.changes = {
    pack: {
      schema: "cpos-changes/4",
      prior: { run: "acme-old", as_of: "2025-03-31", pathway: "lite_credit_assessment" },
      current: { as_of: "2026-03-31", pathway: "credit_snapshot" },
    },
  };
  const duplicateFolder = { ...prior, folder: "duplicate-run" };
  Object.assign(snap.workspace.runs, {
    duplicate: duplicateFolder,
    duplicateAlias: duplicateFolder,
    anotherDate: { ...prior, folder: "history-run", asOf: "2024-03-31" },
    sameName: { ...prior, folder: "different-issuer", issuerKey: "other", asOf: "2025-09-30" },
  });
  open("#overview", snap);
  const toggle = await screen.findByRole("navigation", { name: "Runs of this issuer" });
  const runLinks = within(toggle).getAllByRole("link");
  expect(runLinks.map((link) => link.getAttribute("href"))).toEqual([
    "/report/acme#overview",
    "/report/acme-old#overview",
    "/report/history-run#overview",
  ]);
  expect(runLinks[0]).toHaveAccessibleName(
    "Full credit assessment, 31 Mar 2026, Finished · This run",
  );
  expect(runLinks[0]).toHaveTextContent(/Full.*(?:Mar-26|31 Mar 2026)/u);
  expect(runLinks[0]).toHaveAttribute("aria-current", "page");
  expect(runLinks[1]).toHaveAccessibleName("Lite credit assessment, 31 Mar 2025, Finished");
  expect(runLinks[1]).toHaveTextContent(/Lite.*(?:Mar-25|31 Mar 2025)/u);
  expect(runLinks[2]).toHaveAccessibleName("Lite credit assessment, 31 Mar 2024, Finished");
  expect(runLinks[2]).toHaveTextContent(/Lite.*(?:Mar-24|31 Mar 2024)/u);
  const trigger = await screen.findByRole("button", { name: "Switch run: Full · Mar-26" });
  fireEvent.keyDown(trigger, { key: "ArrowDown" });
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  const menu = await screen.findByRole("menu", { name: /Switch run: Full/ });
  expect(within(menu).queryByText("Published runs")).toBeNull();
  const actions = within(menu).getByRole("group", { name: "Run actions" });
  expect(within(menu).getAllByRole("menuitem")).toHaveLength(2);
  expect(
    within(actions).getByRole("menuitem", { name: "All runs of this issuer" }),
  ).toHaveAttribute("href", "#history");
  fireEvent.keyDown(within(actions).getByRole("menuitem", { name: "Compare with…" }), {
    key: "ArrowRight",
  });
  const compare = await screen.findByRole("menu", { name: /Compare with/ });
  expect(within(compare).getAllByRole("menuitem")).toHaveLength(1);
  expect(
    within(compare).getByRole("menuitem", {
      name: "Lite credit assessment, 31 Mar 2025, Finished",
    }),
  ).toHaveAttribute("href", "#changes");
});

it("keeps run navigation available when no comparison was published", async () => {
  open("#overview");
  const toggle = await screen.findByRole("navigation", { name: "Runs of this issuer" });
  expect(within(toggle).getAllByRole("link", { name: /Full credit assessment/ })).toHaveLength(2);
  const trigger = await screen.findByRole("button", { name: "Switch run: Full · Mar-26" });
  fireEvent.keyDown(trigger, { key: "ArrowDown" });
  const menu = await screen.findByRole("menu", { name: /Switch run: Full/ });
  expect(within(menu).queryByRole("menuitem", { name: "Compare with…" })).toBeNull();
  expect(within(menu).getAllByRole("menuitem")).toEqual([
    within(menu).getByRole("menuitem", { name: "All runs of this issuer" }),
  ]);
});

it("draws the sections as page tabs, Calendar included and current where open", async () => {
  open("#overview");
  const nav = await screen.findByRole("navigation", { name: "Report sections" });
  const links = within(nav).getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    "#overview",
    "#changes",
    "#news",
    "#modules",
    "#forecast",
    "#evidence",
    "#deliverables",
    "#calendar",
  ]);
  // G-10: tabs carry no count
  expect(within(nav).getByRole("link", { name: "Modules" })).toBeVisible();
  expect(within(nav).getByRole("link", { current: "page" })).toHaveTextContent("Overview");
  cleanup();
  open("#calendar");
  const calendar = await screen.findByRole("navigation", { name: "Report sections" });
  expect(within(calendar).getByRole("link", { current: "page" })).toHaveTextContent("Calendar");
  cleanup();
  open("#history");
  const history = await screen.findByRole("navigation", { name: "Report sections" });
  expect(within(history).queryByRole("link", { current: "page" })).toBeNull();
});

it("opens this issuer's runs from the issuer crumb, as a timeline", async () => {
  open("#history");
  const runs = await screen.findByRole("region", { name: "Runs of Acme Holdings" });
  const list = within(runs).getByRole("list", { name: "Runs, newest first" });
  const rows = [...list.children];
  expect(rows[0]).toHaveTextContent("31 March 2026");
  // No run's decision is drawn: the opened run says its decision is not shown.
  expect(within(runs).getByText("Committee action and size: Not shown")).toBeVisible();
  expect(within(runs).queryByText("Watchlist")).toBeNull();
  const current = screen.getByRole("navigation", { name: "Breadcrumb" });
  expect(within(current).getAllByRole("listitem").at(-1)).toHaveTextContent("Runs");
});

it("marks a test preview in the header and offers no Run progress for it", async () => {
  open("#overview", snapshot({ preview: true }), "live");
  const header = await screen.findByRole("region", { name: "Acme Holdings" });
  expect(within(header).getByText("Test preview")).toBeVisible();
  expect(within(header).queryByText("Synthetic test")).toBeNull();
  expect(within(header).queryByRole("link", { name: "Run progress" })).toBeNull();
});

it("shows a retained CP-2 view with trace only in an unverified test preview", async () => {
  const preview = snapshot({ preview: true });
  const run = preview.workspace.runs.acmeKey;
  if (!run) throw new Error("Expected the preview run");
  run.publicationVerified = false;
  run.lead = null;
  open("#overview", preview, "live");
  const call = await screen.findByRole("region", { name: "The call" });
  expect(
    within(call).getByText("Retained fundamental credit assessment · Unverified test preview."),
  ).toBeVisible();
  expect(within(call).getByText(LEAD)).toBeVisible();

  const findings = within(screen.getByRole("region", { name: "Key findings" }));
  // docs/rulings/2026-12-01-lead-less-prose.md: the page draws no 2.1x, so it is open.
  expect(findings.getByText("Cover is thin at 2.1x.")).toBeVisible();
  fireEvent.click(
    within(screen.getByRole("region", { name: "Key findings" })).getByRole("button", {
      name: "Show sources for Key findings 1",
    }),
  );
  const trace = await screen.findByRole("dialog");
  expect(within(trace).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    `/report/acme#evidence/acme%2Fcp2~${SHA2}-7`,
  );
  expect(screen.getAllByText(LEAD)).toHaveLength(1);
  expect(screen.queryByText(/A verified credit view is unavailable/)).toBeNull();
  expect(screen.queryByText("The secured layer is watched.")).toBeNull();
  expect(screen.queryByText(/Watchlist|clearance granted/i)).toBeNull();
});

it("explains an empty Deliverables list and retains preview export gates", async () => {
  open("#deliverables", snapshot({ preview: true }), "live");
  expect(await screen.findByRole("heading", { name: "Deliverables" })).toBeVisible();
  expect(screen.getByRole("note")).toHaveTextContent("Test preview");
  expect(screen.getByText("A test preview.")).toBeVisible();
  expect(screen.getByText("No deliverables are available for this run.")).toBeVisible();
  expect(
    screen.getByText("A verified report for this run is required to export a PDF."),
  ).toBeVisible();
  expect(screen.queryByRole("link", { name: /Credit Snapshot/ })).toBeNull();
  expect(screen.queryByRole("button", { name: /Open print dialog/ })).toBeNull();
});

it("plays the Overview tile entrance once for the loaded run, not on each return to the tab", async () => {
  open("#overview");
  const entering = await screen.findByRole("region", { name: "The call" });
  expect(entering).toHaveAttribute("data-motion");

  fireEvent.click(await screen.findByRole("link", { name: "Changes" }));
  await screen.findByRole("link", { name: "Changes", current: "page" });
  fireEvent.click(screen.getByRole("link", { name: "Overview" }));
  await screen.findByRole("link", { name: "Overview", current: "page" });

  const returned = await screen.findByRole("region", { name: "The call" });
  expect(returned).not.toHaveAttribute("data-motion");
});

it("plays the Overview tile entrance again for a different run, once for it too", async () => {
  const snap = snapshot();
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        url.startsWith("/connected/snapshot?run=acme")
          ? Response.json(snap)
          : Response.json({ error: "not found" }, { status: 404 }),
      ),
    ),
  );
  window.history.replaceState(null, "", "/report/acme#overview");
  const { rerender } = render(<ReportReader id="acme" mode="synthetic" />);
  expect(await screen.findByRole("region", { name: "The call" })).toHaveAttribute("data-motion");

  // The app keys the page by run, so a run switch remounts the report with the Overview open.
  window.history.replaceState(null, "", "/report/acme-old#overview");
  rerender(<ReportReader id="acme-old" mode="synthetic" />);
  await waitFor(() => {
    expect(screen.getByRole("link", { name: "Overview", current: "page" })).toBeInTheDocument();
  });
  expect(await screen.findByRole("region", { name: "The call" })).toHaveAttribute("data-motion");

  fireEvent.click(await screen.findByRole("link", { name: "Changes" }));
  await screen.findByRole("link", { name: "Changes", current: "page" });
  fireEvent.click(screen.getByRole("link", { name: "Overview" }));
  await screen.findByRole("link", { name: "Overview", current: "page" });
  expect(await screen.findByRole("region", { name: "The call" })).not.toHaveAttribute(
    "data-motion",
  );
});
