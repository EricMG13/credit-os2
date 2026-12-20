import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, render, screen, within } from "@testing-library/react";
import type { LibraryData } from "@/data";
import { pricesDrawn } from "../run/noPrice.testkit";
import { SourceContext } from "../source";
import { libraryRoutes as routes } from "./routes";

type Json = Record<string, unknown>;
type Slice = { issuers: { id: string; runs: { id: string; evidence: { record: Json } }[] }[] };

const fixture = JSON.parse(
  readFileSync(
    path.resolve(import.meta.dirname, "..", "..", "..", "fixtures", "library.json"),
    "utf8",
  ),
) as { issuers: LibraryData["issuers"]; slice: Slice };

const RECORD = "/library/:issuer/:run/evidence/record";
// Ruling 2026-12-16-coverage-and-start-run-design-grill, F-5: no prices, spending-cap figures or
// spending-cap bars appear anywhere in the UI, Evidence > Record included.
const FORBIDDEN = [/USD \d/, /Spend against the cap/, /\bcap(ped)?\b/i, /Cost, USD/, /\bcost\b/i];

function renderRecord(issuer: string, run: string, library: unknown = fixture.slice) {
  const data: LibraryData = {
    schema: "credit-os-data/1",
    issuers: fixture.issuers,
    library,
  };
  const found = routes.find((r) => r.path === RECORD);
  if (found === undefined) throw new Error("no record route");
  return render(
    <SourceContext.Provider value={data}>{found.render({ issuer, run })}</SourceContext.Provider>,
  );
}

const visits = fixture.slice.issuers
  .filter((i) => fixture.issuers.some((x) => x.id === i.id))
  .flatMap((i) => i.runs.map((r) => [i.id, r.id] as const));

/** The text a cell draws: the visually hidden words are left out. */
const drawn = (cell: Element) => {
  const copy = cell.cloneNode(true) as Element;
  for (const hidden of copy.querySelectorAll(".sr-only")) hidden.remove();
  return copy.textContent;
};

afterEach(cleanup);

type CallsData = {
  title: string;
  count: string;
  note: string;
  columns: string[];
  rows: { label: string; cells: (string | null)[] }[];
  total: { label: string; cells: (string | null)[] };
};
type CallsSlice = {
  issuers: { runs: { evidence: { record: { calls: CallsData } } }[] }[];
};

describe("Evidence, Record draws no spend or cost (coverage/F-5)", () => {
  it("visits every fixture run that carries a spend", () => {
    expect(visits.length).toBeGreaterThan(8);
  });

  it.each(visits)("%s %s: no bar, no price, cap or cost text", (issuer, run) => {
    const { container } = renderRecord(issuer, run);
    expect(screen.queryByRole("progressbar")).toBeNull();
    const text = container.textContent;
    for (const pattern of FORBIDDEN) expect(text, String(pattern)).not.toMatch(pattern);
  });

  it("keeps the model calls register with its other columns, values and order as delivered", () => {
    renderRecord("halden-aerostructures", "2026-09-30");
    const calls = screen.getByRole("table", { name: "Model calls" });
    expect(
      within(calls)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["Module", "Calls", "Retries", "Tokens in", "Tokens out"]);
    const body = within(calls)
      .getAllByRole("row")
      .slice(1)
      .map((row) => [...row.querySelectorAll("th,td")].map(drawn));
    expect(body).toEqual([
      ["Business profile", "3", "0", "182,400", "9,150"],
      ["Capital structure", "5", "1", "264,900", "14,720"],
      ["Recovery", "2", "1", "58,300", "1,040"],
      ["Peer comparison", "4", "0", "n.a.", "n.a."],
      ["Total", "41", "6", "n.a.", "n.a."],
    ]);
    expect(screen.getByRole("heading", { name: "Model calls 41" })).toBeVisible();
  });

  it("still renders a data file that has no spend", () => {
    const slice = structuredClone(fixture.slice);
    const record = slice.issuers[0]?.runs[0]?.evidence.record;
    if (record === undefined) throw new Error("no record");
    Reflect.deleteProperty(record, "spend");
    renderRecord("halden-aerostructures", "2026-09-30", slice);
    expect(screen.getByRole("table", { name: "Model calls" })).toBeVisible();
    expect(screen.getByRole("table", { name: "Module timings" })).toBeVisible();
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  it("redacts price headers, cell amounts, count and title on Model calls", () => {
    const slice = structuredClone(fixture.slice) as unknown as CallsSlice;
    const calls = slice.issuers[0]?.runs[0]?.evidence.record.calls;
    if (calls === undefined) throw new Error("no calls");
    calls.title = "Model calls ($4.20)";
    calls.count = "$4.20";
    calls.note = "Token pricing and fees.";
    calls.columns = ["Module", "Calls", "Price (USD)", "Costs", "Amount paid", "Value"];
    calls.rows = [{ label: "Business profile", cells: ["3", "0.50", "0.50", "0.50", "$1.20"] }];
    calls.total = { label: "Total", cells: ["3", "0.50", "0.50", "0.50", "$4.20"] };

    renderRecord("halden-aerostructures", "2026-09-30", slice);
    const table = screen.getByRole("table", { name: "Model calls" });
    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["Module", "Calls"]);
    expect(screen.getByRole("heading", { name: "Model calls" })).toBeVisible();
    expect(pricesDrawn()).toEqual([]);
  });

  it("omits the Total row sentence from the partial footnote when Total is redacted", () => {
    const slice = structuredClone(fixture.slice) as unknown as CallsSlice;
    const calls = slice.issuers[0]?.runs[0]?.evidence.record.calls;
    if (calls === undefined) throw new Error("no calls");
    calls.columns = ["Module", "Calls", "Cost, USD"];
    calls.rows = [{ label: "Business profile", cells: ["3", "0.50"] }];
    calls.total = { label: "Total spend ($4.20)", cells: ["3", "$4.20"] };

    renderRecord("halden-aerostructures", "2026-09-30", slice);
    const table = screen.getByRole("table", { name: "Model calls" });
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    expect(screen.getByText("Call rows cover 1 of 13 modules in the run.")).toBeVisible();
    expect(screen.queryByText(/The Total row is the delivered total/)).toBeNull();
    expect(pricesDrawn()).toEqual([]);
  });
});
