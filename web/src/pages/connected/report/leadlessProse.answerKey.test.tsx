// S2 answer key, Item I (coordinator ruling 2026-12-02, extends O-20): a lead-less paragraph in ANY
// module prose section is drawn in full; "Read more" exists only for a paragraph with a written
// `Lead:` line. Surfaces: the Modules page prose tile (ModuleProse), the passage blocks of
// ModuleFrame, and the slot passage (leads/kit/slotContent).
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { RunContext } from "@/pages/library/parts/RunContext";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../publishedReport";
import { traceKey, type ReportView } from "../reportView";
import { Modules } from "./Modules";
import { slotPassages } from "./leads/kit/slotContent";

afterEach(cleanup);

const text = (line: number, value: string) => ({
  type: "text" as const,
  line,
  end: line,
  text: value,
});

const LONG =
  "Cover is adequate through the forecast. Liquidity stays above the covenant floor. Maturities are manageable until the second year.";
const SECOND =
  "Refinancing needs rise later. The sponsor has funded gaps before. Pricing is the open point.";
const LED =
  "Lead: Pricing is the open point\nThe sponsor has funded gaps before. Terms are untested.";

const CONTRARY = "Contrary evidence and what would change the view";

function entryWith(heading: string, paragraphs: string[]): OutputEntry {
  const sections: Section[] = [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    {
      heading,
      level: 3,
      line: 20,
      blocks: paragraphs.map((value, at) => text(21 + at, value)),
    },
  ];
  return {
    selected: true,
    output: {
      id: "r/CP-L10.md",
      module: "CP-L10",
      label: "a",
      href: "",
      sha256: "a".repeat(64),
    },
    sections,
  };
}

const run = { folder: "r", issuer: "Issuer", asOf: "2026-10-31", pathway: null } as PublishedRun;

function page(heading: string, paragraphs: string[]) {
  const entry = entryWith(heading, paragraphs);
  const view = {
    entries: [entry],
    modules: [{ id: "CP-L10", name: "Credit screening", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  render(<Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module="CP-L10" />);
  return screen.getByRole("region", { name: "Credit screening" });
}

function slot(heading: string, paragraphs: string[]) {
  const entry = entryWith(heading, paragraphs);
  const lead = {
    snapshot: { chips: {} } as Snapshot,
    run,
    view: {} as ReportView,
    entry,
    entryIndex: 0,
  };
  const found = slotPassages(lead, [heading.toLowerCase()]);
  if (!found) throw new Error("slotPassages found no section");
  // A held trace per line, so each paragraph's trace control draws as the run frame draws it.
  const traces = Object.fromEntries(
    entry.sections.flatMap(({ blocks }) =>
      blocks.map((block) => [
        traceKey(entry, block.line),
        { title: "Sources", heading: "Sources", subtitle: "", statement: "", excerpt: null },
      ]),
    ),
  ) as unknown as Record<string, never>;
  render(
    <RunContext.Provider value={{ traces, open: () => undefined }}>
      {found.content}
    </RunContext.Provider>,
  );
}

const paragraphOf = (needle: string) => screen.getByText(needle, { exact: false });

for (const [name, draw] of [
  ["a Modules page section", page],
  ["a slot passage", slot],
] as const) {
  it(`${name}: a lead-less paragraph of three sentences is fully visible with no Read more`, () => {
    draw(CONTRARY, [LONG]);
    expect(paragraphOf("Maturities are manageable until the second year.")).toBeVisible();
    expect(paragraphOf("Cover is adequate through the forecast.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
  });

  it(`${name}: several lead-less paragraphs are all fully visible, none behind a summary`, () => {
    draw(CONTRARY, [LONG, SECOND]);
    expect(paragraphOf("Maturities are manageable until the second year.")).toBeVisible();
    expect(paragraphOf("Pricing is the open point.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
  });

  it(`${name}: a paragraph with a Lead line shows the lead and Read more opens the body as written`, () => {
    draw(CONTRARY, [LONG, LED]);
    expect(paragraphOf("Maturities are manageable until the second year.")).toBeVisible();
    expect(screen.getByText("Pricing is the open point")).toBeVisible();
    const more = screen.getAllByRole("button", { name: "Read more" });
    expect(more).toHaveLength(1);
    fireEvent.click(more[0] as HTMLElement);
    expect(
      screen.getByText("The sponsor has funded gaps before. Terms are untested."),
    ).toBeVisible();
    expect(within(document.body).queryByText("Lead:", { exact: false })).toBeNull();
  });
}
