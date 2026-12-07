import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import type * as EvidenceAuditModule from "./EvidenceAudit";
import { ReportEvidence } from "./Evidence";

const gate = vi.hoisted(() => {
  let resolve!: () => void;
  const promise = new Promise<void>((done) => {
    resolve = done;
  });
  return { promise, resolve };
});

vi.mock("./EvidenceAudit", async (importOriginal) => {
  await gate.promise;
  return await importOriginal<typeof EvidenceAuditModule>();
});

afterEach(() => {
  cleanup();
});

it("re-focuses #evidence-record-files after lazy EvidenceAudit replaces the Suspense fallback", async () => {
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

    const fallbackElement = document.getElementById("evidence-record-files");
    expect(fallbackElement).not.toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("Loading unused handoff sections...");

    await vi.waitFor(() => {
      expect(document.activeElement).toBe(fallbackElement);
      expect(document.activeElement).not.toBe(document.body);
      expect(scrollIntoView.mock.contexts).toContain(fallbackElement);
    });

    await act(async () => {
      gate.resolve();
      await gate.promise;
    });

    await screen.findByRole("heading", { name: "Unused handoff sections" }, { timeout: 10_000 });

    await vi.waitFor(() => {
      const settledElement = document.getElementById("evidence-record-files");
      expect(fallbackElement?.isConnected).toBe(false);
      expect(settledElement).not.toBeNull();
      expect(settledElement).not.toBe(fallbackElement);
      expect(document.activeElement).toBe(settledElement);
      expect(document.activeElement).not.toBe(document.body);
      expect(scrollIntoView.mock.contexts).toContain(settledElement);
    });
  } finally {
    scrollIntoView.mockRestore();
  }
});
