import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import type * as EvidenceUnusedResolvedModule from "./EvidenceUnusedResolved";
import { ReportEvidence } from "./Evidence";

const gate = vi.hoisted(() => {
  let resolve!: () => void;
  const promise = new Promise<void>((done) => {
    resolve = done;
  });
  return { promise, resolve };
});

vi.mock("./EvidenceUnusedResolved", async (importOriginal) => {
  await gate.promise;
  return await importOriginal<typeof EvidenceUnusedResolvedModule>();
});

afterEach(() => {
  cleanup();
});

it("keeps #evidence-record-files connected and focused while lazy EvidenceUnusedResolved resolves", async () => {
  const scrollIntoView = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => {});

  try {
    const run = {
      folder: "case",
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
    } as unknown as PublishedRun;
    const snapshot = {
      workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
      chips: {},
    } as unknown as Snapshot;
    const view = {
      catalogue: undefined,
      lead: undefined,
      entries: [],
      modules: [],
      models: [],
    } as unknown as ReportView;

    render(
      <ReportEvidence
        snapshot={snapshot}
        run={run}
        entries={[]}
        target="record/files"
        mode="synthetic"
        view={view}
      />,
    );

    const recordFiles = document.getElementById("evidence-record-files");
    expect(recordFiles).not.toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("Loading unused handoff sections...");

    await vi.waitFor(() => {
      expect(document.activeElement).toBe(recordFiles);
      expect(document.activeElement).not.toBe(document.body);
      expect(scrollIntoView.mock.contexts).toContain(recordFiles);
    });

    await act(async () => {
      gate.resolve();
      await gate.promise;
    });

    await screen.findByRole("heading", { name: "Unused handoff sections" }, { timeout: 10_000 });

    expect(recordFiles?.isConnected).toBe(true);
    expect(document.getElementById("evidence-record-files")).toBe(recordFiles);
    expect(document.activeElement).toBe(recordFiles);
    expect(document.activeElement).not.toBe(document.body);
    expect(screen.queryByText("Loading unused handoff sections...")).toBeNull();
  } finally {
    scrollIntoView.mockRestore();
  }
}, 15_000);
