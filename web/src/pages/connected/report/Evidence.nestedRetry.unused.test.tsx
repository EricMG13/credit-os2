import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { EvidenceAuditDetails } from "./EvidenceAudit";

const loads = vi.hoisted(() => ({ count: 0 }));

vi.mock("./EvidenceUnusedResolved", () => {
  // The named export is read when the lazy loader resolves: the first read rejects the import.
  const chunk = {};
  Object.defineProperty(chunk, "EvidenceUnusedResolved", {
    enumerable: true,
    get() {
      loads.count += 1;
      if (loads.count === 1) throw new Error("chunk failed");
      return () => <h3>Unused handoff sections</h3>;
    },
  });
  return chunk;
});

afterEach(cleanup);

it("contains a failed unused-sections chunk in its panel and recovers on Try again", async () => {
  const errors = vi.spyOn(console, "error").mockImplementation(() => {});
  const run = { folder: "case" } as unknown as PublishedRun;
  const view = { entries: [], modules: [], models: [] } as unknown as ReportView;
  render(
    <EvidenceAuditDetails
      initiallyOpen
      run={run}
      entries={[]}
      snapshot={{} as unknown as Snapshot}
      view={view}
    >
      <p>Sibling audit content</p>
    </EvidenceAuditDetails>,
  );

  expect(await screen.findByRole("alert")).toHaveTextContent("could not be loaded");
  expect(screen.getByText("Sibling audit content")).toBeTruthy();
  expect(loads.count).toBe(1);

  fireEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByRole("heading", { name: "Unused handoff sections" })).toBeTruthy();
  expect(loads.count).toBe(2);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("Sibling audit content")).toBeTruthy();
  errors.mockRestore();
});
