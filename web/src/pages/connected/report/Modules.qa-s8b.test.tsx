import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type {
  OutputEntry,
  PublishedModule,
  PublishedRun,
  Section,
  Snapshot,
} from "../publishedReport";
import type { ReportView } from "../reportView";
import { Modules } from "./Modules";
import { text } from "./fixtures/blocks";

afterEach(cleanup);

const sections: Section[] = [
  { heading: "Findings", level: 2, line: 1, blocks: [] },
  { heading: "Bottom line", level: 3, line: 2, blocks: [text(3, "The credit is thin.")] },
];

const LINE =
  "Written after the model's context was summarised (259,070 tokens before); check its figures against the earlier modules.";

function draw(module: string, notes: Record<string, Partial<PublishedModule>>) {
  const entry: OutputEntry = {
    selected: true,
    output: { id: `r/${module}.md`, module, label: "a", href: "", sha256: "a".repeat(64) },
    sections,
  };
  const view = {
    entries: [entry],
    modules: [{ id: module, name: "Module", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  const modules = Object.fromEntries(
    Object.entries(notes).map(([id, found]) => [id, { outputs: [], default: null, ...found }]),
  );
  const run = { folder: "r", issuer: "Issuer", asOf: "2026-10-31", modules } as PublishedRun;
  render(<Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module={module} />);
}

it("draws the audit marker as a count by severity and one link, and the compaction line", () => {
  draw("CP-4", {
    "CP-4": {
      auditMarker: {
        counts: [
          ["Critical", 1],
          ["Minor", 2],
        ],
        href: "#modules/CP-5",
      },
      compactionLine: LINE,
    },
  });
  const notes = screen.getByRole("region", { name: "Delivery notes" });
  expect(notes).toHaveTextContent("Audit findings: 1 Critical, 2 Minor");
  const link = screen.getByRole("link", { name: /Evidence validation/ });
  expect(link).toHaveAttribute("href", "#modules/CP-5");
  expect(notes).toHaveTextContent(LINE);
});

it("draws nothing for a module the delivery states nothing about", () => {
  draw("CP-2", { "CP-4": { compactionLine: LINE } });
  expect(screen.queryByRole("region", { name: "Delivery notes" })).toBeNull();
  expect(screen.queryByText(/context was summarised/)).toBeNull();
});
