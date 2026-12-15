import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import { ReportEvidence } from "./Evidence";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("defers fetches while closed, then keeps children findable via beforematch after open", async () => {
  const fetchSpy = vi.fn(() => Promise.resolve(Response.json({ files: [] })));
  vi.stubGlobal("fetch", fetchSpy);
  const run = {
    folder: "audit-beforematch",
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
    chips: {},
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  } as unknown as Snapshot;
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
