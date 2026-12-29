import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AppComposerPanel } from "./AppComposerPanel";

const APPS = "/connected/iq/apps";
const CATALOGUE = "/connected/iq/app-catalogue";
const APP = `${APPS}/review`;
const field = { fieldId: "oas_bps", schemaSha256: "a".repeat(64), label: "Dogwood spread" };
const blocks = ["metric", "comparison"].map((kind, order) => ({ kind, blockId: kind, order }));
const definition = { title: "Relative value", blocks };
const saved = { appId: "review", version: 1, rev: 1, status: "private", title: definition.title };
const catalogue = {
  capabilities: [{ connectorId: "conn_dogwood", activeVersion: 1, fields: [field] }],
  methods: [{ methodId: "ll-2-loan-grid", verificationStatus: "held", available: false }],
};
const sparse = { issuerId: "issuer_sparse", status: "not_recorded", displayText: "Not recorded" };
const label = "Unavailable under current access.";
const unavailable = { status: "unavailable", message: label, rows: [], warnings: [] };
const available = { status: "sparse", blockId: "comparison", rows: [sparse], cohortMedian: "220" };
const restrictedBlocks = [{ ...unavailable, blockId: "Dogwood conn_dogwood oas_bps" }, unavailable];
function previewReply(restricted: boolean) {
  return {
    modelCalls: 0,
    completionStatus: restricted ? "incomplete" : "complete",
    completionLabel: restricted ? "Not complete" : "Complete",
    blocks: restricted ? restrictedBlocks : [{ ...available, warnings: [] }],
  };
}

function setup() {
  const requests: { path: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
    const body = typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined;
    requests.push({ path, body });
    const restricted =
      body && typeof body === "object" && "simulateRestricted" in body && body.simulateRestricted;
    const replies: Record<string, unknown> = {
      [CATALOGUE]: catalogue,
      [APPS]: body ? { ...saved, appId: "new-review" } : { apps: [saved] },
      [APP]: { ...saved, definition, liveStatus: "current" },
      [`${APP}/versions`]: { ...saved, version: 2, rev: 2 },
      [`${APP}/screen-ref`]: { ...saved, version: 2, rev: 3 },
      [`${APPS}/preview`]: previewReply(restricted === true),
    };
    const status = path in replies ? 200 : 404;
    return Promise.resolve(Response.json(replies[path] ?? {}, { status }));
  });
  return { requests, ...render(<AppComposerPanel viewerId={1} />) };
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const click = (name: string, root: HTMLElement = document.body) =>
  fireEvent.click(within(root).getByRole("button", { name }));
const fill = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label, { exact: false }), { target: { value } });
const order = () =>
  within(screen.getByRole("list", { name: "Block order" })).getAllByRole("listitem");
async function openSaved() {
  await screen.findByRole("option", { name: "Relative value" });
  fill("Saved apps", "review");
  await waitFor(() => {
    expect(screen.getByLabelText("Title", { exact: false })).toHaveValue("Relative value");
  });
}
function preview() {
  fill("Issuers", "issuer_a, issuer_b, issuer_c, issuer_sparse");
  click("Run preview");
  return screen.findByText("Model calls: 0");
}

it("previews reordered blocks, redacts restricted results, and reloads for a new viewer", async () => {
  const { requests, rerender } = setup();
  await openSaved();
  expect(screen.getByRole("option", { name: /Dogwood spread/ })).toBeInTheDocument();
  expect(screen.getByText("ll-2-loan-grid").closest("li")).toHaveTextContent("Held");
  click("Move Up", order()[1]);
  await preview();
  const reordered = [
    { kind: "comparison", order: 0 },
    { kind: "metric", order: 1 },
  ];
  expect(requests.at(-1)?.body).toMatchObject({ definition: { blocks: reordered } });
  for (const text of ["Complete", "Cohort median: 220", "Not recorded"])
    expect(screen.getByText(text)).toBeVisible();
  fireEvent.click(screen.getByRole("checkbox", { name: "Simulate restricted viewer" }));
  expect(screen.queryByText("Cohort median: 220")).toBeNull();
  click("Run preview");
  expect(await screen.findByText("Not complete")).toBeVisible();
  expect(screen.getByText(label)).toBeVisible();
  expect(screen.getByRole("form", { name: "App composer" })).not.toHaveTextContent(
    /dogwood|oas_bps/i,
  );
  rerender(<AppComposerPanel viewerId={2} />);
  expect(screen.queryByText("Model calls: 0")).toBeNull();
  expect(screen.queryByDisplayValue("Relative value")).toBeNull();
  await screen.findByRole("option", { name: "Relative value" });
  fireEvent(window, new Event("focus"));
  await screen.findByRole("option", { name: "Relative value" });
  for (const path of [CATALOGUE, APPS])
    expect(requests.filter((request) => request.path === path)).toHaveLength(3);
});

it("drops edits without writes, then saves a version and attaches using its revision", async () => {
  const { requests } = setup();
  await openSaved();
  click("Move Down", order()[0]);
  fill("Title", "Unsaved");
  fill("Issuers", "issuer_a");
  click("Drop draft");
  expect(order()[0]).toHaveTextContent("metric");
  expect(screen.getByLabelText("Title", { exact: false })).toHaveValue("Relative value");
  expect(screen.getByLabelText("Issuers", { exact: false })).toHaveValue("");
  expect(requests.every(({ body }) => body === undefined)).toBe(true);
  fill("Title", "Updated");
  click("Save version");
  expect(await screen.findByText("Saved version 2.")).toBeVisible();
  const version = requests.find(({ path }) => path === `${APP}/versions`);
  expect(version?.body).toMatchObject({ expectedRev: 1, definition: { title: "Updated" } });
  fill("Screen ID", "screen-1");
  click("Attach to screen");
  expect(await screen.findByText("App attached to screen.")).toBeVisible();
  expect(requests.at(-1)?.body).toMatchObject({ screenId: "screen-1", expectedRev: 2 });
});

it("creates a new app from a live field", async () => {
  const { requests } = setup();
  await screen.findByText("Held");
  fill("App ID", "new-review");
  fill("Title", "New review");
  fill("Add a field", "0");
  click("Save as app");
  expect(await screen.findByText("Saved version 1.")).toBeVisible();
  const write = requests.find(({ body }) => body);
  expect(write).toMatchObject({ path: APPS, body: { appId: "new-review" } });
});
