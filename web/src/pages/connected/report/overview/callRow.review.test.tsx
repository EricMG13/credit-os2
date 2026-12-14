// Coordinator review, part 1, items A3–A6, B10, B17, C20–C21: the call row draws only the
// modules' words, groups nothing into good or bad, and states every missing side.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { PublishedTraceProvider } from "../PublishedTrace";
import { CallRow } from "./CallRow";

afterEach(cleanup);

let line = 0;
const text = (heading: string, ...paragraphs: string[]): Section => ({
  heading,
  level: 3,
  line: (line += 1),
  blocks: paragraphs.map((paragraph) => ({
    type: "text" as const,
    line: (line += 1),
    end: line,
    text: paragraph,
  })),
});

function entry(
  module: string,
  sections: Section[],
  extra: Partial<OutputEntry["output"]> = {},
): OutputEntry {
  return {
    output: {
      id: `${module}-1`,
      module,
      label: module,
      href: `${module}.md`,
      sha256: "a".repeat(64),
      ...extra,
    },
    sections: [
      { heading: module, level: 1, line: (line += 1), blocks: [] },
      { heading: "Findings", level: 2, line: (line += 1), blocks: [] },
      ...sections,
    ],
    selected: true,
  };
}

const run = {
  folder: "run-1",
  issuer: "Northbridge",
  title: "Full credit assessment",
  period: "FY2025",
  asOf: "2026-03-31",
  pathway: null,
  modules: {},
  changes: { first_run: true },
} as unknown as PublishedRun;
const snapshot = { workspace: { runs: {} }, chips: {} } as unknown as Snapshot;

function view(entries: OutputEntry[], lead?: OutputEntry): ReportView {
  return {
    folder: run.folder,
    entries,
    lead,
    modules: entries.map(({ output }) => ({
      id: output.module,
      name: output.module,
      state: "Delivered",
      outputs: [],
    })),
    models: [],
    catalogue: undefined,
  } as unknown as ReportView;
}

const decision = (bias: string) => text("Decision", `Final Action Bias: ${bias}. Reason.`);

/** The run as a verified publication whose published lead is the entry's first bottom-line paragraph. */
function on(lead: OutputEntry, base: PublishedRun = run): PublishedRun {
  const block = lead.sections
    .find((section) => section.heading === "Bottom line")
    ?.blocks.find((item) => item.type === "text");
  if (block?.type !== "text") throw new Error("fixture: the lead has no bottom-line paragraph");
  return {
    ...base,
    publicationVerified: true,
    lead: {
      module: lead.output.module,
      output: lead.output.id,
      sha256: lead.output.sha256,
      line: block.line,
      text: block.text,
    },
  };
}

it("shows no stance in the call, whatever the committee decides", () => {
  for (const bias of ["Avoid", "Add Exposure", "Watchlist"]) {
    const lead = entry("CP-2", [text("Bottom line", "The view.")]);
    const committee = entry("CP-6", [text("Bottom line", "Sized."), decision(bias)]);
    const { unmount } = render(
      <CallRow snapshot={snapshot} run={on(lead)} view={view([lead, committee], lead)} />,
    );
    const call = screen.getByRole("region", { name: "The call" });
    expect(within(call).queryByText(new RegExp(bias))).toBeNull();
    expect(within(call).queryByText("Sized.")).toBeNull();
    expect(within(call).getByText("Committee action and size")).toBeVisible();
    unmount();
  }
});

it("draws the confidence band in its own word, neutral, whatever the band", () => {
  for (const band of ["Low", "High", "Moderate"]) {
    const lead = entry("CP-2", [text("Bottom line", "The view.")], {
      confidence: { value: 120, band },
    });
    const { unmount } = render(
      <CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />,
    );
    const tile = screen.getByRole("region", { name: "Confidence" });
    const word = within(tile).getByText(band);
    expect(word.className).not.toMatch(
      /warning|success|error|better-mark|worse-mark|scale-better|scale-worse/,
    );
    expect(tile.querySelector(".fill-warning-mark, .fill-worse-mark")).toBeNull();
    unmount();
  }
});

it("leaves the run's pathway, timing and unit to the report header, stating none of them again", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />);
  const call = screen.getByRole("region", { name: "The call" });
  expect(within(call).queryByText("Financials as of")).toBeNull();
  for (const term of ["Pathway", "Timing", "Currency"])
    expect(within(call).queryByText(term)).toBeNull();
  expect(within(call).getByText("Modules")).toBeVisible();
});

it("counts the modules as the pipeline does and names each state that is not delivered in its own words", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")]);
  const gaps = entry("CP-1", [text("Bottom line", "Figures.")], { chartGaps: ["x"] } as never);
  const broken = entry("CP-2A", [text("Bottom line", "Stress.")], { parseError: "bad" });
  const changes = entry("CP-8", [text("Bottom line", "About the same.")]);
  const v = view([lead, gaps, broken, changes], lead);
  const ran = (id: string) => ({ outputs: [`${id}-1`], default: `${id}-1` });
  const withModules = {
    ...run,
    modules: {
      "CP-1": ran("CP-1"),
      "CP-2": ran("CP-2"),
      "CP-2A": ran("CP-2A"),
      "CP-8": ran("CP-8"),
    },
  } as unknown as PublishedRun;
  render(<CallRow snapshot={snapshot} run={withModules} view={v} />);
  const toggle = screen.getByRole("button", { name: /^Modules/ });
  expect(toggle).toHaveTextContent("3 · 1 delivered · 1 with gaps · 1 could not be read");
  expect(toggle).toHaveClass("text-text-small-strong");
  expect(toggle).not.toHaveClass("text-text-link");
  expect(toggle.querySelector("svg")).toHaveClass("text-text-link");
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(screen.getByText(/^delivered with gaps: Financial foundation$/i)).not.toBeVisible();
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByText(/^delivered with gaps: Financial foundation$/i)).toBeVisible();
  expect(screen.getByText(/^could not be read: Downside$/i)).toBeVisible();
  fireEvent.click(toggle);
  expect(screen.getByText(/^could not be read: Downside$/i)).not.toBeVisible();
});

it("draws none of CP-8's words on the Overview, whatever they say, and no verdict word of its own", () => {
  const prior = { ...run, folder: "run-0", asOf: "2025-03-31", issuerKey: "nb", pathway: "full" };
  const current = {
    ...run,
    issuerKey: "nb",
    pathway: "full",
    changes: {
      pack: {
        prior: { run: "run-0", as_of: "2025-03-31", pathway: "full" },
        current: { as_of: "2026-03-31", pathway: "full" },
      },
    },
  } as unknown as PublishedRun;
  const snap = {
    catalogue: { real: [] },
    workspace: { runs: { k0: prior, k1: current }, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  } as unknown as Snapshot;
  const lead = entry("CP-2", [text("Bottom line", "The view."), decision("Watchlist")]);
  for (const sentence of [
    "Better — or worse — cannot be judged, the bases differ.",
    "Better; but leverage is worse and the stance moved to Avoid.",
    "Better: no. Worse: yes.",
  ]) {
    const changes = entry("CP-8", [text("Bottom line", sentence)]);
    const { unmount } = render(
      <CallRow snapshot={snap} run={current} view={view([lead, changes], lead)} />,
    );
    const tile = screen.getByRole("region", { name: "Since the earlier run" });
    // The changes module can restate the stance, so its words stay on the Changes page.
    expect(within(tile).queryByText(sentence)).toBeNull();
    expect(tile).not.toHaveTextContent(/Better|Worse|stance|Avoid/i);
    expect(
      within(tile).getByText("A comparison with the earlier run is on the Changes page."),
    ).toBeVisible();
    unmount();
  }
});

it("shows or links every bottom-line paragraph, each with its own trace", () => {
  const lead = entry("CP-2", [
    text(
      "Bottom line",
      "Leverage rose.",
      "The view follows annual_report.pdf page 4.",
      "Cover held at 2.1x.",
    ),
  ]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />);
  const call = screen.getByRole("region", { name: "The call" });
  expect(call).not.toHaveTextContent(/annual_report/);
  expect(within(call).getByText("Cover held at 2.1x.")).toBeVisible();
  expect(within(call).getByRole("link", { name: "Read this passage in Evidence" })).toBeVisible();
  expect(within(call).getAllByRole("link", { name: /^Source for paragraph/ })).toHaveLength(2);
  expect(within(call).getAllByRole("link", { name: "Source for the bottom line" })).toHaveLength(1);
});

it("names the second score's band, and says when the second module recorded no score", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")], {
    confidence: { value: 53, band: "Low" },
  });
  const scored = entry("CP-3", [text("Bottom line", "Pick.")], {
    confidence: { value: 56, band: "Moderate" },
  });
  const { unmount } = render(
    <CallRow snapshot={snapshot} run={on(lead)} view={view([lead, scored], lead)} />,
  );
  expect(
    within(screen.getByRole("region", { name: "Confidence" })).getByText(
      "Security selection 56 · Moderate",
    ),
  ).toBeVisible();
  unmount();
  const unscored = entry("CP-3", [text("Bottom line", "Pick.")]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead, unscored], lead)} />);
  expect(
    within(screen.getByRole("region", { name: "Confidence" })).getByText(
      "Security selection: no score recorded",
    ),
  ).toBeVisible();
});

it("links from the run facts to the dates on this page", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />);
  const nav = screen.getByRole("navigation", { name: "On this page" });
  // G-8: the limitations link is "N limitations" to What's missing, drawn by LimitationsLink.
  expect(within(nav).queryByRole("link", { name: "What this run could not do" })).toBeNull();
  expect(within(nav).getByRole("link", { name: "Dates to watch" })).toHaveAttribute(
    "href",
    "#overview/dates",
  );
});

// Coordinator review, part 2, items 3–5.

it("makes a short bottom line the display size at desktop and renders continuation paragraphs open", () => {
  const lead = entry("CP-2", [
    text("Bottom line", "Leverage rose.", "Cover held at 2.1x.", "Liquidity covers two years."),
  ]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />);
  const call = screen.getByRole("region", { name: "The call" });
  expect(within(call).getByText("Leverage rose.")).toHaveClass("text-h2", "lg:text-display");
  expect(within(call).getByText("Cover held at 2.1x.")).toBeVisible();
  expect(within(call).getByText("Liquidity covers two years.")).toBeVisible();
  expect(within(call).queryByText("Read on")).toBeNull();
  expect(call.querySelector("details")).toBeNull();
});

it("does not repeat the lead module's name as a link in the call tile", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />);
  const call = screen.getByRole("region", { name: "The call" });
  expect(within(call).queryByRole("link", { name: "Committee decision" })).toBeNull();
  expect(
    within(call).getByRole("heading", { name: "The call · Fundamental credit" }),
  ).toBeVisible();
});

it("names the validation module and links its page, showing none of its bottom line", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")]);
  const validation = entry("CP-5", [
    text("Bottom line", "Pass with Remediation.", "Four material issues remain."),
  ]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead, validation], lead)} />);
  const tile = screen.getByRole("region", { name: "Evidence clearance" });
  expect(tile).not.toHaveTextContent(/Pass with Remediation|Four material issues/);
  expect(
    within(tile).getByText("Bottom line held on module page — no clearance recorded."),
  ).toBeVisible();
  expect(within(tile).getByRole("link", { name: "Open Evidence validation" })).toHaveAttribute(
    "href",
    "#modules/CP-5",
  );
  expect(tile.querySelector(".min-h-24")).toBeNull();
});

it("gives the confidence score the same trace control as every other tile", () => {
  const lead = entry(
    "CP-2",
    [text("Bottom line", "The view."), text("Confidence inputs", "Inputs.")],
    {
      confidence: { value: 53, band: "Low" },
    },
  );
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />);
  const tile = screen.getByRole("region", { name: "Confidence" });
  expect(
    within(tile).getByRole("link", { name: "Source for the confidence score" }),
  ).toHaveAttribute("href", expect.stringMatching(/#evidence\//));
});

// Coordinator review, round 2, part 2: D2, D4, D8, D9, D10.

it("sizes the bottom line by its length on the ramp, never below the headline figures", () => {
  const short = entry("CP-2", [text("Bottom line", "Leverage rose.")]);
  const { unmount } = render(
    <CallRow snapshot={snapshot} run={on(short)} view={view([short], short)} />,
  );
  expect(screen.getByText("Leverage rose.")).toHaveClass("text-h2", "lg:text-display");
  unmount();
  const words =
    "Gross leverage rose to 6.53x despite stronger earnings, and the declared dividend paid in October reverses the apparent year-end net deleveraging.";
  const long = entry("CP-2", [text("Bottom line", words)]);
  render(<CallRow snapshot={snapshot} run={on(long)} view={view([long], long)} />);
  const shown = screen.getByText(words);
  // docs/rulings/2026-12-01-lead-less-prose.md: the call is always open.
  expect(shown).toBeVisible();
  expect(shown.closest("details")).toBeNull();
  expect(shown.className).not.toMatch(/text-display/);
});

it("tints the lead passage independently of its continuation", () => {
  const lead = entry("CP-2", [text("Bottom line", "Leverage rose.", "Cover held at 2.1x.")]);
  render(
    <PublishedTraceProvider
      snapshot={snapshot}
      folder={run.folder}
      entries={[lead]}
      route="overview"
    >
      <CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />
    </PublishedTraceProvider>,
  );
  const call = within(screen.getByRole("region", { name: "The call" }));
  const source = call.getByRole("button", { name: "Show sources for the bottom line" });
  fireEvent.click(source);
  const item = source.closest('[data-trace-item]:has([aria-expanded="true"])');
  expect(item).toContainElement(call.getByText("Leverage rose."));
  expect(item).not.toContainElement(call.getByText("Cover held at 2.1x."));
});

it("shows the bottom line's continuation once in a visible inset band without Read on", () => {
  const lead = entry("CP-2", [text("Bottom line", "Leverage rose.", "Cover held at 2.1x.")]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />);
  const call = screen.getByRole("region", { name: "The call" });
  const copies = within(call).getAllByText("Cover held at 2.1x.");
  expect(copies).toHaveLength(1);
  expect(copies[0]).toBeVisible();
  expect(within(call).queryByText("Read on")).toBeNull();
  expect(call.querySelector("details")).toBeNull();
});

it("draws no trace in the clearance tile: it shows no passage to trace", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")]);
  const validation = entry("CP-5", [text("Bottom line", "Pass with Remediation.")]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead, validation], lead)} />);
  const tile = screen.getByRole("region", { name: "Evidence clearance" });
  expect(within(tile).queryByRole("link", { name: /^Source for / })).toBeNull();
});

it("spreads no call-row tile apart: only the call's foot goes to the foot", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />);
  for (const name of ["The call", "Since the earlier run"]) {
    const tile = screen.getByRole("region", { name });
    expect(tile.className).not.toMatch(/\bflex-1\b|justify-between/);
  }
  expect(document.body.innerHTML).not.toMatch(/text-\[\d+px\]/);
});

// G-9: the bar and its 0/100 scale labels became a ring gauge; the ring has no scale text to size.
it("draws the confidence as a ring gauge with no scale labels", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")], {
    confidence: { value: 53, band: "Low" },
  });
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />);
  const gauge = within(screen.getByRole("region", { name: "Confidence" })).getByRole("meter");
  expect(gauge.querySelectorAll("svg text")).toHaveLength(0);
  expect(gauge).toHaveTextContent("53");
  expect(gauge).not.toHaveTextContent("100");
});

it("removes inline source markers from the bottom line and links a passage carrying an unnamed id", () => {
  const lead = entry("CP-2", [
    text(
      "Bottom line",
      "Cover is thin [E3].",
      "Leverage of 4.2x [E3] per T4.18 and CP-1 supports Watchlist.",
    ),
  ]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />);
  const call = screen.getByRole("region", { name: "The call" });
  expect(within(call).getByText("Cover is thin.")).toBeVisible();
  expect(call).not.toHaveTextContent(/\[E3\]|T4\.18/);
  expect(
    within(call).getAllByRole("link", { name: "Read this passage in Evidence" }).length,
  ).toBeGreaterThan(0);
});

it("keeps the published paragraph and the way to the table after it, and names no lead for a table alone", () => {
  const tableSection = (heading: string, paragraph?: string): Section => ({
    heading,
    level: 3,
    line: (line += 1),
    blocks: [
      ...(paragraph
        ? [{ type: "text" as const, line: (line += 1), end: line, text: paragraph }]
        : []),
      {
        type: "table" as const,
        line: (line += 1),
        headers: ["Measure", "View"],
        rows: [{ line: (line += 1), cells: ["Leverage", "High"] }],
      },
    ],
  });
  // A bottom line that is only a table has no paragraph a publication can name as its lead.
  const onlyTable = entry("CP-2", [tableSection("Bottom line")]);
  const { unmount } = render(
    <CallRow snapshot={snapshot} run={run} view={view([onlyTable], onlyTable)} />,
  );
  const call = screen.getByRole("region", { name: "The call" });
  expect(within(call).getByText(/A verified credit view is unavailable/)).toBeVisible();
  expect(within(call).queryByText(/has no bottom line/)).toBeNull();
  unmount();
  const both = entry("CP-2", [tableSection("Bottom line", "Leverage is high.")]);
  render(<CallRow snapshot={snapshot} run={on(both)} view={view([both], both)} />);
  const second = screen.getByRole("region", { name: "The call" });
  expect(within(second).getByText("Leverage is high.")).toBeVisible();
  expect(
    within(second).getAllByRole("link", { name: "Read this table in Evidence" }).length,
  ).toBeGreaterThan(0);
});

it("says why beside the link when a bottom line is sent to Evidence for a source reference", () => {
  const lead = entry("CP-2", [text("Bottom line", "Leverage per T4.18 is 4.2x.")]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead], lead)} />);
  const call = screen.getByRole("region", { name: "The call" });
  expect(
    within(call).getByText("The bottom line cites a source reference; read it in Evidence."),
  ).toBeVisible();
  expect(
    within(call).getAllByRole("link", { name: "Read this passage in Evidence" }).length,
  ).toBeGreaterThan(0);
  expect(call).not.toHaveTextContent(/T4\.18/);
});

// G-9: the second module's score is a caption line under the ring, never a mark drawn on it.
it("names the second module's score as a caption line, never as a mark on the ring or a limit's tick", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")], {
    confidence: { value: 53, band: "Low" },
  });
  const selection = entry("CP-3", [text("Bottom line", "The pick.")], {
    confidence: { value: 56, band: "Low" },
  });
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead, selection], lead)} />);
  const region = screen.getByRole("region", { name: "Confidence" });
  // A tick across a bar is the covenant tile's threshold; another module's score is not a limit.
  expect(region.querySelector("line")).toBeNull();
  expect(region.querySelector("circle[data-second]")).toBeNull();
  expect(within(region).getByText("Security selection 56 · Low")).toBeVisible();
});

it("tints the main confidence score without including the separate selection score", () => {
  const lead = entry(
    "CP-2",
    [text("Bottom line", "The view."), text("Confidence inputs", "Inputs.")],
    {
      confidence: { value: 53, band: "Low" },
    },
  );
  const selection = entry("CP-3", [], { confidence: { value: 56, band: "Low" } });
  const entries = [lead, selection];
  render(
    <PublishedTraceProvider
      snapshot={snapshot}
      folder={run.folder}
      entries={entries}
      route="overview"
    >
      <CallRow snapshot={snapshot} run={on(lead)} view={view(entries, lead)} />
    </PublishedTraceProvider>,
  );
  const tile = within(screen.getByRole("region", { name: "Confidence" }));
  const source = tile.getByRole("button", { name: "Show sources for the confidence score" });
  const gauge = tile.getByRole("meter");
  fireEvent.click(source);
  const owner = source.closest('[data-trace-item]:has([aria-expanded="true"])');
  expect(owner).toContainElement(gauge);
  expect(owner).not.toContainElement(tile.getByText("Security selection 56 · Low"));
});

it("gives each decision that is not shown one gap line and the way to its module", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")]);
  const decision = entry("CP-6", [text("Bottom line", "Add one percent.")]);
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead, decision], lead)} />);
  const decisions = within(screen.getByRole("region", { name: "The call" })).getByLabelText(
    "Decisions",
  );
  const reason = within(decisions).getByText(
    "Bottom line not shown on Overview — no clearance recorded.",
  );
  // G-18: the grey square became a bullet
  expect(reason.closest("p")?.querySelector("[data-bullet]")).not.toBeNull();
  expect(decisions).not.toHaveTextContent("Add one percent");
  expect(within(decisions).getByRole("link", { name: "Open Committee decision" })).toHaveAttribute(
    "href",
    "#modules/CP-6",
  );
});
