import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ReportEvidence } from "./Evidence";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";

const evidence = {
  sources: [],
  unused: [],
  unrecorded: [],
  noSourcesModules: [],
  handoffs: [],
  zip: null,
  downloads: [],
  record: { hashes: [], instructions: [], calls: [], cap: null },
};
const entry: OutputEntry = {
  output: { id: "saved", sha256: "a".repeat(64), module: "CP-1", label: "Saved", href: "saved.md" },
  selected: true,
  sections: [{ heading: "Gaps", level: 2, line: 4, blocks: [] }],
};

function show(target: string) {
  const snapshot = {
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  } as unknown as Snapshot;
  render(
    <ReportEvidence
      snapshot={snapshot}
      run={{ folder: "case", evidence } as unknown as PublishedRun}
      entries={[entry]}
      target={target}
      mode="synthetic"
    />,
  );
}

afterEach(cleanup);

it.each(["trace/bogus", "sources/file-99999999999999999999999", "gaps/bogus"])(
  "says the link is unavailable for %s, not that no handoff was delivered",
  (target) => {
    show(target);
    expect(screen.getByRole("alert")).toHaveTextContent("Evidence link unavailable");
    expect(screen.queryByText("No handoff files were delivered for this run.")).toBeNull();
  },
);

it("still opens a module address and the Sources file row address", () => {
  show("trace/CP-1");
  expect(screen.queryByText("Evidence link unavailable")).toBeNull();
  cleanup();
  show("sources/-/file-0");
  expect(screen.queryByText("Evidence link unavailable")).toBeNull();
});
