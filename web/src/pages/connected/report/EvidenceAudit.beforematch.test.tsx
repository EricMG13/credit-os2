import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ConnectedRun } from "../api";
import type { PublishedRun, Snapshot } from "../publishedReport";
import { ReportEvidence } from "./Evidence";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("defers fetches while closed, then keeps children findable via beforematch after open", async () => {
  const connectedRun: ConnectedRun = {
    id: "audit-beforematch",
    status: "finished",
    reason: "",
    issuer_name: "Test Issuer",
    as_of: "2026-11-17",
    pathway: "lite_credit_assessment",
    modules: [],
    observed_at: "2026-11-17T07:00:00Z",
    cap: null,
    spent: null,
    events: [],
  };
  const fetchSpy = vi.fn((input: RequestInfo | URL) => {
    const url = input instanceof Request ? input.url : String(input);
    const body = url.includes("/connected/artifacts/") ? { files: [] } : connectedRun;
    return Promise.resolve(Response.json(body));
  });
  vi.stubGlobal("fetch", fetchSpy);
  const run: PublishedRun = {
    folder: "audit-beforematch",
    issuer: "Test Issuer",
    title: "Test Report",
    period: "2026 Q3",
    asOf: "2026-11-17",
    pathway: "lite_credit_assessment",
    modules: {},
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
    chips: {},
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  };
  render(
    <ReportEvidence target="audit" mode="synthetic" run={run} snapshot={snapshot} entries={[]} />,
  );
  const trigger = screen.getByRole("button", { name: "Audit records" });
  const panel = document.getElementById(trigger.getAttribute("aria-controls") ?? "");
  if (!panel) throw new Error("Audit records must control a mounted panel");

  expect(panel).toHaveAttribute("hidden", "until-found");
  expect(fetchSpy).not.toHaveBeenCalled();

  fireEvent.click(trigger);
  expect(within(panel).getByRole("heading", { name: "Script checks" })).toBeVisible();

  fireEvent.click(trigger);
  await waitFor(() => expect(panel).toHaveAttribute("hidden", "until-found"));
  expect(within(panel).getByText("Script checks")).toBeInTheDocument();

  fireEvent(panel, new Event("beforematch", { bubbles: true }));
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  await waitFor(() => expect(panel).not.toHaveAttribute("hidden"));
  expect(within(panel).getByRole("heading", { name: "Script checks" })).toBeVisible();
});
