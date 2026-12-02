// Answer key S3, coordinator item U (S2 item U, G-5 "nothing collected, nothing drawn") and C-S3-13
// item 1: with no Credit gauges figure collected, the Credit gauges card is not drawn; its figures'
// gap rows stay in the module header's count and pane, each fact counted once (§1.9.9), beside the
// module's unfilled slots. The implementer does not edit this file.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import type { buildReportView } from "../reportView";
import { Modules } from "./Modules";

afterEach(cleanup);

type View = ReturnType<typeof buildReportView>;

// A CP-1 handoff that writes nothing: no gauge figure is collected and every slot is unfilled.
function emptyFoundation() {
  const entry: OutputEntry = {
    selected: true,
    output: { id: "a", module: "CP-1", label: "a", href: "", sha256: "a".repeat(64) },
    sections: [],
  };
  const view: View = {
    entries: [entry],
    modules: [{ id: "CP-1", name: "Financial foundation", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  };
  render(
    <Modules
      view={view}
      run={{ folder: "r", issuer: "Issuer", asOf: "2026-10-31" } as PublishedRun}
      snapshot={{ chips: {} } as Snapshot}
    />,
  );
  return within(screen.getByRole("region", { name: "Financial foundation" }));
}

describe("item U: no Credit gauges figure collected", () => {
  it("draws no Credit gauges card", () => {
    emptyFoundation();
    expect(screen.queryByRole("region", { name: "Credit gauges" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Credit gauges" })).toBeNull();
  });

  it("counts the gauge figures' gaps and the unfilled slots on the header, each once", () => {
    const header = emptyFoundation();
    // Five gauge figures not drawn (Total leverage, Net leverage, Interest cover, Cash, Undrawn
    // facilities) and six unfilled slots, the count Evidence › What's missing lists (C-S3-13).
    fireEvent.click(header.getByRole("button", { name: "Sources · 11 gaps" }));
    const pane = within(screen.getByRole("dialog"));
    expect(pane.getByText(/^Total leverage: /)).toBeVisible();
    expect(pane.getByText(/^Undrawn facilities: /)).toBeVisible();
    // The card's absence is not a second fact beside its figures' rows.
    expect(pane.queryByText(/^Credit gauges: /)).toBeNull();
  });
});
