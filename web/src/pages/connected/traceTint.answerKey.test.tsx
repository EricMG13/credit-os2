import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { FindingParagraph, ReportFindings } from "./ReportContent";
import {
  evidencePath,
  type OutputEntry,
  type PublishedRun,
  type Snapshot,
} from "./publishedReport";
import { traceKey } from "./reportView";

const RENEWAL = {
  type: "text",
  line: 13,
  end: 13,
  text: "Renewal remains **uncertain**.\nBasis: Original filing, page 2.",
} as const;
const DOWNSIDE = {
  type: "text",
  line: 19,
  end: 19,
  text: "Downside remains material.\nBasis: Original filing, page 3.",
} as const;
const EXCERPT = "Exact retained page-three excerpt.";
const SOURCES = "Show sources for this passage";
const REPEATED_SOURCES = "Show sources for the repeated passage";

function renderFindings(repeatDownside = false) {
  const entry: OutputEntry = {
    output: { id: "case/output.md", sha256: "a".repeat(64), module: "CP-1B", href: "", label: "" },
    selected: true,
    sections: [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "Bottom line",
        level: 3,
        line: 10,
        blocks: [
          {
            type: "text",
            line: 11,
            end: 11,
            text: "Judgement retained.\nBasis: Original filing, page 1.",
          },
          RENEWAL,
          DOWNSIDE,
        ],
      },
    ],
  };
  const run: PublishedRun = {
    folder: "case",
    issuer: "Acme",
    title: "Full credit assessment",
    period: "FY2025",
    asOf: "2026-03-31",
    pathway: null,
    modules: { "CP-1B": { outputs: [entry.output.id], default: entry.output.id } },
    evidence: {
      sources: [],
      unused: [],
      unrecorded: [],
      noSourcesModules: [],
      handoffs: [],
      zip: null,
      downloads: [],
      record: { hashes: [], instructions: [], calls: [], cap: null },
    },
  };
  const snapshot: Snapshot = {
    catalogue: { real: [] },
    workspace: {
      runs: { [run.folder]: run },
      outputs: { [entry.output.id]: entry.output },
      handoffs: { [entry.output.sha256]: entry.sections },
      models: [],
    },
    chips: {
      "case/output.md:19": [
        {
          source: "Original filing",
          excerpt: EXCERPT,
          label: null,
          quote: null,
          file: null,
          sha256: null,
          reason: null,
        },
      ],
    },
  };
  render(
    <ReportFindings
      snapshot={snapshot}
      run={run}
      entry={entry}
      entryIndex={0}
      beforeLimitations={
        repeatDownside ? (
          <FindingParagraph
            block={DOWNSIDE}
            href={evidencePath(run.folder, entry, DOWNSIDE.line)}
            trace={traceKey(entry, DOWNSIDE.line)}
            traceLabel={REPEATED_SOURCES}
          />
        ) : undefined
      }
    />,
  );
  const [renewal, downside] = screen.getAllByRole("button", { name: SOURCES });
  assert(renewal && downside, "Expected sources controls for both report passages");
  return { renewal, downside };
}

async function openSources(button: HTMLElement) {
  fireEvent.click(button);
  const drawer = await screen.findByRole("dialog", { name: "Sources for Bottom line" });
  expect(within(drawer).getByText(EXCERPT)).toBeInTheDocument();
  return drawer;
}

it("marks the opened paragraph and clears expansion when its sources close", async () => {
  const { renewal, downside } = renderFindings();
  const passage = screen.getByText("Downside remains material.");
  const drawer = await openSources(downside);

  expect
    .soft(downside, "The opened paragraph's control is expanded")
    .toHaveAttribute("aria-expanded", "true");
  expect
    .soft(renewal, "The other paragraph's control stays collapsed")
    .toHaveAttribute("aria-expanded", "false");
  const owner = downside.closest("[data-trace-item]");
  expect
    .soft(owner?.contains(passage), "The opened control and paragraph share a marked trace item")
    .toBe(true);
  expect.soft(owner?.contains(renewal), "The marker belongs to one paragraph").not.toBe(true);

  fireEvent.click(within(drawer).getByRole("button", { name: "Close" }));
  await waitFor(() => expect(drawer).not.toBeInTheDocument());
  const closedControls = screen.getAllByRole("button", { name: SOURCES });
  expect(closedControls[1], "Closing sources collapses the opener").toHaveAttribute(
    "aria-expanded",
    "false",
  );
});

it("marks only the opener when two controls resolve to the same handoff evidence", async () => {
  const { downside } = renderFindings(true);
  const repeated = screen.getByRole("button", { name: REPEATED_SOURCES });
  await openSources(repeated);

  expect
    .soft(repeated, "The opener for the shared evidence is expanded")
    .toHaveAttribute("aria-expanded", "true");
  expect(downside, "The other control for the same evidence stays collapsed").toHaveAttribute(
    "aria-expanded",
    "false",
  );
});
