import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportReader } from "../ReportLibrary";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import { Modules } from "./Modules";
import { PublishedTraceProvider } from "./PublishedTrace";
import { foundationSlots } from "./leads/foundation/template";
import { leadProps } from "./leads/fixtures/load";
import { bottomLineSection, entry, section, table } from "./overview/rows.fixture";

const h = window.history;
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  h.replaceState(null, "", "/");
});
const sp = (s: string) => s.split("|");
const sec = (hd: string, l: number, c: string, r: string) =>
  section(hd, l, table(l + 1, sp(c), r.split("\n").map(sp)));
const hex = (m: string, s: OutputEntry["sections"], ch = "1"): OutputEntry => {
  const e = entry(m, [], s);
  return { ...e, output: { ...e.output, sha256: ch.repeat(64) } };
};
const FIND = { heading: "Findings", level: 2, line: 1, blocks: [] };
const COV = "Field|Period|Value|Unit|Basis";
type ModOpts = { extra?: OutputEntry[]; runs?: Record<string, PublishedRun>; cur?: PublishedRun };

function renderMod(mod: OutputEntry, name: string, o: ModOpts = {}) {
  const b = leadProps(mod);
  const run = o.cur ?? b.run;
  const entries = [mod, ...(o.extra ?? [])];
  const modules = [{ id: mod.output.module, name, state: "Delivered" as const, outputs: [mod] }];
  const ws = { runs: o.runs ?? { cur: run }, outputs: {}, handoffs: {}, models: [] };
  const snap = { ...b.snapshot, chips: {}, workspace: ws } as Snapshot;
  const view = { ...b.view, entries, modules };
  return render(
    <PublishedTraceProvider snapshot={snap} folder={run.folder} entries={entries} route="modules">
      <Modules run={run} snapshot={snap} module={mod.output.module} view={view} />
    </PublishedTraceProvider>,
  );
}

it("renders CapitalStructureView on CP-1 with D216 names, traces, sectionLines, and C-R10 link from CP-4", () => {
  const c =
    "Instrument|Principal|Currency|Coupon or Margin|Maturity|Ranking|Reported EBITDA|Issuer-Adjusted EBITDA|Covenant EBITDA";
  const r =
    "Term Loan B / BL4793859|600|USD|SOFR + 325|2029-06-30|First lien|3.2|Not supplied: not stated|2.9";
  const cov =
    "cash|FY2025|150|US$m|BS\nundrawn committed facilities|FY2025|200|US$m|Notes\ninterest cover|FY2025|3.4|x|Reported EBITDA";
  const cp1 = hex("CP-1", [
    {
      ...sec("T4.18 Debt instruments", 10, c, r),
      blocks: [
        {
          type: "text" as const,
          line: 10,
          end: 10,
          text: "All money columns below are USD millions.",
        },
        table(11, sp(c), r.split("\n").map(sp)),
      ],
    },
    sec("Coverage data", 30, COV, cov),
  ]);
  const debt = foundationSlots.find((s) => s.id === "debt-stack");
  expect(debt?.read(leadProps(cp1))?.sectionLines).toEqual([10, 30]);
  renderMod(cp1, "Financial foundation");
  const card = screen.getByRole("region", { name: "Capital structure" });
  const w = within(card);
  expect(w.getByText("Term Loan B")).toBeVisible();
  expect(card.textContent).not.toContain("BL4793859");
  expect(w.getByRole("row", { name: /Term Loan B/ })).toHaveTextContent(
    /\$600m.*SOFR \+ 325.*2029-06-30.*First lien.*3\.20x.*–.*2\.90x/,
  );
  expect(w.getByRole("row", { name: /^Cash/ })).toHaveTextContent("$150m");
  expect(w.getByText("3.40x")).toBeVisible();
  expect(w.getByText("Cash $150m · Undrawn $200m")).toBeVisible();
  expect(card.textContent).not.toContain("$350m");
  for (const l of ["Term Loan B", "Cash", "Interest Coverage", "Liquidity"])
    expect(w.getByRole("button", { name: `Show sources for ${l}` })).toBeVisible();
  cleanup();
  renderMod(
    hex("CP-4", [sec("Capital structure", 10, "Item|Value", "Observed|1")]),
    "Legal & covenants",
  );
  const stReg = screen.getByRole("region", { name: "Structure" });
  expect(within(stReg).getByRole("link", { name: /Financial foundation/ })).toHaveAttribute(
    "href",
    "#modules/CP-1",
  );
});

it("scrubs M1 text/dates, matches M2 non-greedy basis, M3 reported Cash, M4 US$m/multi-period/blocked CP-1D", () => {
  const sC =
    "Facility|Ranking|Secured|Amount|Cumulative leverage|Reporting unit|Basis and limitation";
  const tC = "Period ID|Instrument|Principal|Reporting unit|Spread / Margin|Ranking";
  const tR =
    "FY2023|Senior (CP-1D)|700|US$m|SOFR + 400|First lien\nFY2024|Senior (CP-1D)|500|US$m|SOFR + 300 (CP-1D)|First lien (CP-1D)\nFY2024 pro forma|Senior (CP-1D)|450|US$m|SOFR + 250|First lien";
  const cp1 = hex("CP-1", [
    sec(
      "Chart data: debt stack",
      10,
      sC,
      "Senior (CP-1D)|1|Yes|500|3.2|US$m|Reported EBITDA 3813; not adjusted EBITDA",
    ),
    sec("T4.18 — Debt Facilities", 20, tC, tR),
    sec(
      "Net debt data",
      30,
      "Period|Gross debt|Cash|Net debt|Reporting unit",
      "FY2024|500|100|400|US$m\nFY2024 pro forma|450|250|200|US$m",
    ),
    sec("Coverage data", 40, COV, "undrawn committed facilities|FY2023|150|US$m|Notes"),
  ]);
  const qa = sec("Coverage data", 10, COV, "quality-adjusted leverage|FY2024|4.1|x|QA");
  const bCp1d = hex("CP-1D", [FIND, bottomLineSection("Not assessable: incomplete."), qa], "2");
  renderMod(cp1, "Financial foundation", { extra: [bCp1d] });
  const card = screen.getByRole("region", { name: "Capital structure" });
  const w = within(card);
  expect(card.textContent).not.toMatch(/CP-1D|US\$mm|\$250m|4\.10x/);
  const register = w.getAllByRole("row", { name: /^Senior \(Earnings quality\)/ });
  expect(register).toHaveLength(3);
  expect(register[0]).toHaveTextContent(/FY2023.*\$700m.*SOFR \+ 400.*First lien/);
  expect(register[1]).toHaveTextContent(
    /FY2024.*\$500m.*SOFR \+ 300 \(Earnings quality\).*First lien \(Earnings quality\)/,
  );
  expect(register[2]).toHaveTextContent(/FY2024 pro forma.*\$450m.*SOFR \+ 250.*First lien/);
  const chart = w.getByRole("row", { name: /^Debt stack · Senior \(Earnings quality\)/ });
  expect(
    within(chart)
      .getAllByRole("cell")
      .slice(4, 7)
      .map((cell) => cell.textContent),
  ).toEqual(["–", "–", "–"]);
  expect(
    w.getByRole("row", { name: /^Cumulative leverage · Debt stack · Senior \(Earnings quality\)/ }),
  ).toHaveTextContent("3.20x · Reported EBITDA 3813; not adjusted EBITDA");
  expect(w.getByRole("row", { name: /^Cash/ })).toHaveTextContent("$100m");
  expect(w.getByText("Cash $100m (FY24) · Undrawn $150m (FY23)")).toBeVisible();
});

it("renders RiskScoreGauges for broadened T2.13/T2.14 headings with basisText, safeText, and compact priorDate", () => {
  const f =
    "Earnings quality (CP-1D)|4|Reported basis; annual.pdf, p. 12\nScale|2|Strong share\nMaturity|5|annual-report.pdf, page 12\nTech|Not scored|No evidence";
  const a =
    "Management|Positive|Consistent execution\nCredit Direction|Deteriorating|annual-report.pdf, page 4";
  const cp2 = hex("CP-2", [
    FIND,
    sec("T2.13 — Credit scorecard (17 factors)", 20, "Factor|Level|Basis", f),
    sec("**T2.14** Credit assessment", 40, "Assessment|View|Basis", a),
  ]);
  const prior = { run: "r0", as_of: "2024-09-30", pathway: "full" };
  const base = { ...leadProps(cp2).run, issuerKey: "acme", pathway: "full" };
  const pPack = { prior, current: { as_of: "2025-09-30", pathway: "full" } };
  const cur = { ...base, asOf: "2025-09-30", changes: { pack: pPack } };
  const r0 = { ...base, folder: "r0", asOf: "2024-09-30" };
  renderMod(cp2, "Fundamental credit", { runs: { cur, r0 }, cur });
  const g = within(screen.getByRole("region", { name: "Risk score gauges" }));
  expect(g.getByRole("img", { name: "Earnings quality: 4 of 5" })).toBeVisible();
  expect(g.getByText("Reported basis.")).toBeVisible();
  expect(g.getByText("Deteriorating")).toBeVisible();
  expect(g.queryByText(/vs 30 Sep 2024/)).toBeNull();
  expect(g.getByLabelText("warm: 4 · Weak (1–5 scale)")).toBeVisible();
  expect(g.getByLabelText("hot: 5 · Poor (1–5 scale)")).toBeVisible();
  expect(document.body.textContent).not.toMatch(
    /CP-1D|2024-09-30|T2\.13|T2\.14|annual(?:-report)?\.pdf/,
  );
});

it("embeds ScopedSignalStrip and ResourcesRail on Overview, gates preview, and clears stale focus id", async () => {
  const k = { folder: "acme", issuer: "Acme", issuerKey: "acme", pathway: "credit_snapshot" };
  const run = { ...k, publicationVerified: true, modules: {}, evidence: { sources: [] } };
  const ws = { runs: { run }, outputs: {}, handoffs: {}, models: [] };
  const s0 = { reportFolder: "acme", catalogue: { real: [] }, workspace: ws, chips: {} };
  const snap = s0 as unknown as Snapshot;
  const st = (name: string, count7d: number, id: number, headline: string) => ({
    name,
    count7d,
    stories: [{ id, headline, date: "2026-12-05" }],
  });
  const acme = st("Acme", 2, 1, "Term loan repriced");
  const stories = { acme, other: st("Other", 9, 2, "Other news") };
  const payload = { data: { signalState: "ok", signalStories: stories } };
  const stub = (s: Snapshot) => {
    const fn = (u: string) =>
      Promise.resolve(Response.json(u.startsWith("/connected/snapshot") ? s : payload));
    vi.stubGlobal("fetch", vi.fn(fn));
  };
  const url = "/report/acme#overview";
  stub(snap);
  h.replaceState({ reportDeliverableFocusId: "stale-id" }, "", url);
  render(<ReportReader id="acme" mode="synthetic" />);
  const sig = within(await screen.findByRole("region", { name: "Scoped Signal" }));
  expect(sig.getByText("2 stories in 7 days")).toBeVisible();
  fireEvent.click(sig.getByRole("button", { name: "Show previews" }));
  expect(sig.getByText("Term loan repriced")).toBeVisible();
  expect(sig.queryByText("Other news")).toBeNull();
  const rail = within(screen.getByRole("navigation", { name: "Resources & downloads" }));
  const cs = rail.getByRole("link", { name: /Credit Snapshot/ });
  expect(cs).toHaveAttribute("href", "#deliverables");
  expect(cs).toHaveTextContent("HTML");
  expect(cs).not.toHaveTextContent("XLSX");
  fireEvent.click(rail.getByRole("link", { name: /Open Deliverables/ }));
  expect((h.state as Record<string, unknown>).reportDeliverableFocusId).toBeUndefined();
  cleanup();
  stub({ ...snap, preview: { reason: "Preview" } });
  h.replaceState(null, "", url);
  render(<ReportReader id="acme" mode="live" />);
  await screen.findByRole("navigation", { name: "Resources & downloads" });
  expect(screen.queryByRole("region", { name: "Scoped Signal" })).toBeNull();
});
