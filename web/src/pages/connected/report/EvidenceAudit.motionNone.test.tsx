import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import { EvidenceAuditDetails } from "./EvidenceAudit";

// Empty run and snapshot from Evidence.redo.test.tsx.
const run = {
  folder: "retained-tdg",
  evidence: {
    sources: [],
    unused: [],
    unrecorded: [],
    handoffs: [],
    zip: null,
    downloads: [],
    noSourcesModules: [],
    record: { calls: [], instructions: [], hashes: [], cap: null },
  },
} as unknown as PublishedRun;
const snapshot = { chips: {} } as Snapshot;

it("opts Audit records out of disclosure motion because its body unmounts on close", () => {
  render(
    <EvidenceAuditDetails initiallyOpen run={run} entries={[]} snapshot={snapshot}>
      {null}
    </EvidenceAuditDetails>,
  );

  expect(screen.getByText("Audit records").closest("details")).toHaveClass("motion-none");
});
