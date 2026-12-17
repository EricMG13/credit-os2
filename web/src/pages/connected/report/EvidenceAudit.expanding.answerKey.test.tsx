import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { ReportEvidence } from "./Evidence";
import type * as Resolved from "./EvidenceUnusedResolved";

const gate = vi.hoisted(() => {
  let resolve!: () => void;
  const promise = new Promise<void>((release) => {
    resolve = release;
  });
  return { promise, resolve };
});

vi.mock("./EvidenceUnusedResolved", async (importOriginal) => {
  await gate.promise;
  return await importOriginal<typeof Resolved>();
});

afterEach(cleanup);

function draw(target: string, view?: ReportView) {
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
    chips: {},
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  } as unknown as Snapshot;
  render(
    <ReportEvidence
      target={target}
      mode="synthetic"
      run={run}
      snapshot={snapshot}
      entries={[]}
      view={view}
    />,
  );
}

const auditTrigger = () => screen.getByRole("button", { name: "Audit records" });

it.each([
  ["audit", ""],
  ["audit/CP-2", "/CP-2"],
])("U17-09 offers scoped destinations before Audit details mount (%s)", (target, scope) => {
  draw(target);
  expect(auditTrigger()).toHaveAttribute("aria-expanded", "false");
  for (const name of ["Script checks", "Handoffs", "Unused handoff sections"]) {
    expect(screen.queryByRole("heading", { name, exact: true })).toBeNull();
  }
  const index = within(screen.getByRole("navigation", { name: /\bAudit\b/iu }));
  expect(index.getByRole("link", { name: /Script checks/iu })).toHaveAttribute(
    "href",
    `#evidence/checks${scope}`,
  );
  expect(index.getByRole("link", { name: /run record/iu })).toHaveAttribute(
    "href",
    `#evidence/record${scope}/run`,
  );
  expect(index.getByRole("link", { name: /model and calculation files/iu })).toHaveAttribute(
    "href",
    `#evidence/record${scope}/files`,
  );
});

// Replaces EvidenceAudit.motionNone.test.tsx under plan §7, Superseded keys and S7.
it("retires the native disclosure and its motion opt-out from EvidenceAudit", () => {
  const source = readFileSync(resolve(import.meta.dirname, "EvidenceAudit.tsx"), "utf8");
  expect(source).not.toMatch(/<details\b|\bmotion-none\b/u);
});

it("mounts Audit records on first open and keeps its controlled panel when closed again", async () => {
  draw("audit");
  const trigger = auditTrigger();
  const id = trigger.getAttribute("aria-controls");
  const panel = id && document.getElementById(id);
  if (!panel) throw new Error("Audit records must control a mounted panel via aria-controls");
  expect(trigger.closest('[class~="lg:col-span-12"]')).toContainElement(panel);
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(panel).toHaveAttribute("hidden", "until-found");
  expect(within(panel).queryByText("Script checks", { exact: true })).toBeNull();
  expect(within(panel).queryByText("Unused handoff sections", { exact: true })).toBeNull();

  trigger.focus();
  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(within(panel).getByRole("heading", { name: "Script checks" })).toBeVisible();
  expect(within(panel).getByRole("heading", { name: "Unused handoff sections" })).toBeVisible();
  expect(trigger).toHaveFocus();

  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  await waitFor(() => expect(panel).toHaveAttribute("hidden", "until-found"));
  expect(document.getElementById(panel.id)).toBe(panel);
  expect(screen.queryByRole("heading", { name: "Script checks" })).toBeNull();
  expect(trigger).toHaveFocus();
});

it("lands the initially open file record before the unused handoffs resolve and keeps focus there", async () => {
  const view = { entries: [], modules: [], models: [] } as unknown as ReportView;
  draw("record/files", view);
  expect(auditTrigger()).toHaveAttribute("aria-expanded", "true");
  const files = document.getElementById("evidence-record-files");
  expect(files).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Loading unused handoff sections...");
  await waitFor(() => expect(files).toHaveFocus());

  await act(async () => {
    gate.resolve();
    await gate.promise;
  });
  await screen.findByRole("heading", { name: "Unused handoff sections" }, { timeout: 10_000 });
  expect(document.getElementById("evidence-record-files")).toBe(files);
  expect(files).toHaveFocus();
  expect(screen.queryByText("Loading unused handoff sections...")).toBeNull();
});
