import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AppComposerPanel } from "./AppComposerPanel";
import { TrialGridPanel } from "./TrialGridPanel";
import type { AppDefinition, TrialCell, TrialGrid, TrialGridRequest } from "./appsApi";

const definition: AppDefinition = {
  schemaVersion: 1,
  title: "Loan review",
  purpose: "Review leverage clauses.",
  subjectType: "instrument",
  audienceRequest: "private",
  defaultCutoffPolicy: "as_of_date",
  outputType: "evidence_brief",
  updatePolicy: "manual",
  inputs: [],
  blocks: [
    {
      blockId: "leverage",
      kind: "evidence_link",
      order: 0,
      inputBindings: [],
      display: { density: "compact", showWarnings: true },
      optional: false,
      capabilityPin: null,
      methodRef: null,
      pauseRule: null,
    },
  ],
  suggestedText: "",
  essentialDisclosures: {
    preserveWarnings: true,
    preserveExclusions: true,
    preserveLimitations: true,
  },
};

function cell(
  status: TrialCell["status"],
  statusLabel: string,
  valueText: string | null,
  digit?: string,
): TrialCell {
  return {
    blockId: "leverage",
    status,
    statusLabel,
    valueText,
    depHash: digit?.repeat(64) ?? null,
    resultId: digit ? `res-${digit.repeat(16)}` : null,
    reused: false,
  };
}

const absent = cell("absent_full_search", "Absent in fully searched document", null, "a");
const unreadable = cell("unreadable_evidence", "Unreadable evidence", null, "b");
const found = cell("found", "Found", "4.50x", "c");
const queued = cell("not_attempted", "Not attempted", null);
const initial: TrialGrid = {
  columns: ["leverage"],
  rows: [absent, unreadable, found, queued, queued].map((result, index) => ({
    docId: `L${String(index + 1)}`,
    label: `Loan ${String(index + 1)}`,
    rowStatus: index < 3 ? "evaluated" : "queued_for_bulk",
    cells: [result],
  })),
  trialLimit: 3,
  trialCount: 3,
  remainingCount: 2,
  recheckedCount: 0,
  modelCalls: 0,
  trialReceipt: "initial-receipt",
  bulkOfferAllowed: false,
};
const prior = { L1: { leverage: absent }, L2: { leverage: unreadable }, L3: { leverage: found } };
const locked = "Bulk locked until Trial-3 confirmed";
const confirm = "Confirm Trial-3 & unlock bulk";
const button = (name: string) => screen.getByRole("button", { name });
const click = (name: string) => fireEvent.click(button(name));
const row = (docId: string) => screen.getByRole("row", { name: new RegExp(`^${docId}\\b`) });

function mockServer() {
  const reply = vi.fn<(request: TrialGridRequest) => TrialGrid>().mockReturnValue(initial);
  const apps = "/connected/iq/apps";
  const saved = { appId: "loans", title: definition.title, version: 1, rev: 1, status: "private" };
  vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
    if (path === `${apps}/trial-grid` && init?.method === "POST" && typeof init.body === "string") {
      return Promise.resolve(Response.json(reply(JSON.parse(init.body) as TrialGridRequest)));
    }
    const replies: Record<string, unknown> = {
      "/connected/iq/app-catalogue": { capabilities: [], methods: [], blockKinds: [] },
      [apps]: { apps: [saved] },
      [`${apps}/loans`]: { ...saved, definition, liveStatus: "current" },
    };
    return Promise.resolve(
      Response.json(replies[path] ?? {}, { status: path in replies ? 200 : 404 }),
    );
  });
  function request(index: number) {
    const call = reply.mock.calls[index];
    if (!call) throw new Error(`Missing trial request ${String(index + 1)}`);
    return call[0];
  }
  return { reply, request };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("runs three of five sample documents and distinguishes the server's non-value states", async () => {
  const { reply, request } = mockServer();
  const refused = cell("refused", "Refused", null, "e");
  reply.mockReturnValueOnce(initial).mockReturnValueOnce({
    ...initial,
    rows: initial.rows.map((item) => (item.docId === "L1" ? { ...item, cells: [refused] } : item)),
  });
  render(<TrialGridPanel definition={definition} />);
  expect(button(confirm)).toBeDisabled();
  click("Run Trial-3");
  expect(await screen.findByText("Model calls: 0")).toBeVisible();
  expect(screen.getByText("Trial: 3 / 3")).toBeVisible();
  expect(screen.getByText("Queued for bulk: 2")).toBeVisible();
  expect(screen.getByRole("columnheader", { name: "leverage" })).toBeVisible();
  expect(row("L1")).toHaveTextContent("Loan 1");
  expect(row("L1")).toHaveTextContent("Evaluated");
  expect(row("L1")).toHaveTextContent("Absent in fully searched document");
  expect(row("L2")).toHaveTextContent("Unreadable evidence");
  expect(row("L3")).toHaveTextContent("Found");
  expect(within(row("L3")).getByText("4.50x")).toBeVisible();
  for (const id of ["L4", "L5"]) {
    expect(row(id)).toHaveTextContent("Queued for bulk");
    expect(row(id)).toHaveTextContent("Not attempted");
  }
  expect(screen.getByText(locked)).toBeVisible();
  expect(request(0)).toMatchObject({ definition, trialConfirmed: false });
  const { documents } = request(0);
  expect(documents.map(({ docId }) => docId)).toEqual(["L1", "L2", "L3", "L4", "L5"]);
  expect(documents[0]?.clauses).toEqual({ leverage: null });
  expect(documents[1]?.readability).toBe("unreadable");
  expect(documents[2]?.clauses).toEqual({ leverage: "4.50x" });
  fireEvent.click(screen.getByRole("checkbox", { name: "Deny access to L1" }));
  click("Recheck changed");
  expect(await screen.findByText("Refused")).toBeVisible();
  expect(row("L1")).toHaveTextContent("Refused");
  expect(row("L4")).toHaveTextContent("Not attempted");
  expect(request(1).documents[0]?.access).toBe("denied");
});

it("uses the server receipt and prior cells and only shows the bulk offer after server approval", async () => {
  const { reply, request } = mockServer();
  const checked = {
    ...initial,
    trialReceipt: "replacement-receipt",
    rows: initial.rows.map((item) => ({
      ...item,
      cells: item.cells.map((cell) => ({ ...cell, reused: item.rowStatus === "evaluated" })),
    })),
  };
  reply
    .mockReturnValueOnce(initial)
    .mockReturnValueOnce(checked)
    .mockReturnValueOnce({ ...checked, bulkOfferAllowed: true });
  render(<TrialGridPanel definition={definition} />);
  expect(screen.getByRole("radio", { name: "Offline sample" })).toBeChecked();
  expect(
    screen.getByText("Sample fixture only — operational bulk requires supplied documents"),
  ).toBeVisible();
  click("Run Trial-3");
  await screen.findByText("Model calls: 0");
  click(confirm);
  expect(await screen.findAllByText("Reused")).toHaveLength(3);
  const { documents } = request(0);
  expect(request(1)).toEqual({
    definition,
    documents,
    priorCells: prior,
    trialConfirmed: true,
    trialReceipt: "initial-receipt",
  });
  expect(screen.getByText(locked)).toBeVisible();
  expect(screen.queryByText("Bulk offered")).toBeNull();
  click(confirm);
  expect(await screen.findByText("Bulk offered")).toBeVisible();
  expect(screen.getByText("Sample confirmation only (offline fixture)")).toBeVisible();
  expect(screen.queryByText("Operational bulk eligible")).toBeNull();
  expect(request(2).trialReceipt).toBe("replacement-receipt");
  click("Replace L2");
  expect(screen.getByText(locked)).toBeVisible();
  expect(button(confirm)).toBeDisabled();
  click("Restore L2");
  expect(screen.getByText(locked)).toBeVisible();
});

it("uses supplied document evidence and withholds eligibility after switching modes", async () => {
  const { reply, request } = mockServer();
  const documents = ["A101", "A102", "A103", "A104"].map((docId) => ({
    docId,
    label: `Executed facility ${docId}`,
    revision: "signed-v4",
    contentSha256: docId.repeat(16),
    access: "permitted",
    readability: "readable",
    clauses: { leverage: "5.10x" },
  }));
  const evaluated: TrialGrid = {
    ...initial,
    rows: documents.map(({ docId, label }, index) => ({
      docId,
      label,
      rowStatus: index < 3 ? "evaluated" : "queued_for_bulk",
      cells: [index < 3 ? cell("found", "Found", "5.10x", "c") : queued],
    })),
    remainingCount: 1,
    trialReceipt: "supplied-receipt",
  };
  reply.mockReturnValueOnce(evaluated).mockReturnValueOnce({
    ...evaluated,
    bulkOfferAllowed: true,
  });
  render(<TrialGridPanel definition={definition} />);
  fireEvent.click(screen.getByRole("radio", { name: "Supplied documents" }));
  const input = screen.getByRole("textbox", { name: "Supplied Trial-3 documents JSON" });
  fireEvent.change(input, { target: { value: JSON.stringify(documents) } });
  click("Run Trial-3");
  await screen.findByText("Executed facility A101");
  expect(within(row("A101")).getByText("5.10x")).toBeVisible();
  expect(request(0)).toEqual({ definition, documents, trialConfirmed: false });
  click(confirm);
  expect(await screen.findByText("Operational bulk eligible")).toBeVisible();
  expect(request(1)).toMatchObject({
    documents,
    trialConfirmed: true,
    trialReceipt: "supplied-receipt",
  });
  expect(screen.queryByText("Sample confirmation only (offline fixture)")).toBeNull();
  fireEvent.click(screen.getByRole("radio", { name: "Offline sample" }));
  expect(screen.getByText(locked)).toBeVisible();
  expect(screen.queryByText("Operational bulk eligible")).toBeNull();
  expect(screen.queryByText("Executed facility A101")).toBeNull();
});

it.each([
  [413, "payload_too_large"],
  [422, "trial_evidence_too_large"],
] as const)(
  "tells the analyst to reduce the input when the server replies HTTP %i",
  async (status, error) => {
    vi.stubGlobal("fetch", () => Promise.resolve(Response.json({ error }, { status })));
    render(<TrialGridPanel definition={definition} />);
    click("Run Trial-3");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The request is too large. Reduce the amount of input and try again.",
    );
    expect(button(confirm)).toBeDisabled();
  },
);

it.each(['"b1":"4.5x","b1":"3.0x"', String.raw`"b1":"4.5x","b\u0031":"3.0x"`])(
  "rejects duplicate clause names in supplied JSON (%s)",
  (clauses) => {
    const { reply } = mockServer();
    render(<TrialGridPanel definition={definition} />);
    fireEvent.click(screen.getByRole("radio", { name: "Supplied documents" }));
    const json = `[{"docId":"L1","label":"Loan 1","revision":"r1","contentSha256":"${"a".repeat(64)}","access":"permitted","readability":"readable","clauses":{${clauses}}}]`;
    fireEvent.change(screen.getByRole("textbox", { name: "Supplied Trial-3 documents JSON" }), {
      target: { value: json },
    });
    click("Run Trial-3");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Supplied documents JSON contains duplicate object keys.",
    );
    expect(reply).not.toHaveBeenCalled();
    expect(button(confirm)).toBeDisabled();
  },
);

it("sends evaluated prior cells when supplied JSON changes and omits the old receipt", async () => {
  const { request } = mockServer();
  const documents = initial.rows.map(({ docId, label }) => ({
    docId,
    label: `${label} ": {}`,
    revision: "rev-1",
    contentSha256: "a".repeat(64),
    access: "permitted",
    readability: "readable",
    clauses: { leverage: "4.50x" },
  }));
  render(<TrialGridPanel definition={definition} />);
  fireEvent.click(screen.getByRole("radio", { name: "Supplied documents" }));
  const input = screen.getByRole("textbox", { name: "Supplied Trial-3 documents JSON" });
  fireEvent.change(input, { target: { value: JSON.stringify(documents) } });
  click("Run Trial-3");
  await screen.findByText("Model calls: 0");
  const updated = documents.map((doc) =>
    doc.docId === "L2" ? { ...doc, revision: "rev-2", clauses: { leverage: "3.75x" } } : doc,
  );
  fireEvent.change(input, { target: { value: JSON.stringify(updated) } });
  expect(button(confirm)).toBeDisabled();
  expect(screen.queryByRole("table")).toBeNull();
  click("Recheck changed");
  await screen.findByText("Model calls: 0");
  expect(request(1)).toEqual({
    definition,
    documents: updated,
    priorCells: prior,
    trialConfirmed: false,
  });
});

it("keeps bulk locked after editing and restoring the exact supplied JSON", async () => {
  const { reply, request } = mockServer();
  reply
    .mockReturnValueOnce(initial)
    .mockReturnValueOnce({ ...initial, bulkOfferAllowed: true })
    .mockReturnValueOnce(initial);
  const documents = initial.rows.map(({ docId, label }) => ({
    docId,
    label,
    revision: "rev-1",
    contentSha256: "a".repeat(64),
    access: "permitted",
    readability: "readable",
    clauses: { leverage: "4.50x" },
  }));
  const json = JSON.stringify(documents);
  render(<TrialGridPanel definition={definition} />);
  fireEvent.click(screen.getByRole("radio", { name: "Supplied documents" }));
  const input = screen.getByRole("textbox", { name: "Supplied Trial-3 documents JSON" });
  fireEvent.change(input, { target: { value: json } });
  click("Run Trial-3");
  await screen.findByText("Model calls: 0");
  click(confirm);
  expect(await screen.findByText("Operational bulk eligible")).toBeVisible();
  fireEvent.change(input, { target: { value: JSON.stringify(documents.slice(1)) } });
  fireEvent.change(input, { target: { value: json } });
  expect(screen.getByText(locked)).toBeVisible();
  expect(screen.queryByText("Operational bulk eligible")).toBeNull();
  expect(button(confirm)).toBeDisabled();
  expect(button("Recheck changed")).toBeEnabled();
  click("Recheck changed");
  await screen.findByText("Model calls: 0");
  expect(request(2)).toEqual({
    definition,
    documents,
    priorCells: prior,
    trialConfirmed: false,
  });
});

it.each([
  ["", "Enter valid JSON"],
  ["{", "Enter valid JSON"],
  ["[]", "Supply a JSON array of 1 to 20 documents"],
  [JSON.stringify([{ docId: "document-1" }]), "Each document needs ID"],
])("rejects malformed or empty supplied documents (%s) before sending them", (json, message) => {
  const { reply } = mockServer();
  render(<TrialGridPanel definition={definition} />);
  fireEvent.click(screen.getByRole("radio", { name: "Supplied documents" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Supplied Trial-3 documents JSON" }), {
    target: { value: json },
  });
  click("Run Trial-3");
  expect(screen.getByRole("alert")).toHaveTextContent(message);
  expect(reply).not.toHaveBeenCalled();
  expect(button(confirm)).toBeDisabled();
});

it("replaces L2 and shows the server's selective recheck of the prior results", async () => {
  const replacement = {
    ...cell("found", "Found", "3.75x", "d"),
    replacedPriorResultId: "res-bbbbbbbbbbbbbbbb",
  };
  const { reply, request } = mockServer();
  reply.mockReturnValueOnce(initial).mockReturnValueOnce({
    ...initial,
    recheckedCount: 1,
    rows: initial.rows.map((item, index) => {
      if (index === 1) return { ...item, cells: [replacement] };
      return index < 3
        ? { ...item, cells: item.cells.map((cell) => ({ ...cell, reused: true })) }
        : item;
    }),
  });
  render(<TrialGridPanel definition={definition} />);
  click("Run Trial-3");
  await screen.findByText("Unreadable evidence");
  click("Replace L2");
  expect(button(confirm)).toBeDisabled();
  click("Recheck changed");
  expect(await screen.findByText("Rechecked: 1")).toBeVisible();
  const sent = request(1);
  expect(sent.priorCells).toEqual(prior);
  expect(sent.trialConfirmed).toBe(false);
  expect(sent.trialReceipt).toBeUndefined();
  expect(sent.documents[1]).toMatchObject({
    docId: "L2",
    revision: "rev-2",
    contentSha256: "a".repeat(64),
    readability: "readable",
    clauses: { leverage: "3.75x" },
  });
  for (const [index, doc] of request(0).documents.entries()) {
    if (index !== 1) expect(sent.documents[index]).toEqual(doc);
  }
  expect(row("L1")).toHaveTextContent("res-aaaaaaaaaaaaaaaa");
  expect(row("L1")).toHaveTextContent("Reused");
  expect(row("L3")).toHaveTextContent("res-cccccccccccccccc");
  expect(row("L3")).toHaveTextContent("Reused");
  expect(row("L2")).toHaveTextContent("res-dddddddddddddddd");
  expect(row("L2")).toHaveTextContent("Replaced res-bbbbbbbbbbbbbbbb");
  expect(row("L2")).toHaveTextContent("3.75x");
  expect(row("L2")).not.toHaveTextContent("Reused");
});

it("passes current draft edits to the grid and resets both views for a new viewer", async () => {
  const { request } = mockServer();
  const { rerender } = render(<AppComposerPanel viewerId={1} />);
  await screen.findByRole("option", { name: "Loan review" });
  fireEvent.change(screen.getByLabelText("Saved apps"), { target: { value: "loans" } });
  await waitFor(() => {
    expect(screen.getByLabelText(/^Title/)).toHaveValue("Loan review");
  });
  fireEvent.change(screen.getByLabelText(/^Title/), { target: { value: "Edited loan review" } });
  click("Trial-3 Grid");
  click("Run Trial-3");
  expect(await screen.findByText("Model calls: 0")).toBeVisible();
  expect(request(0).definition).toEqual({ ...definition, title: "Edited loan review" });
  click("Composer");
  expect(screen.getByLabelText(/^Title/)).toHaveValue("Edited loan review");
  fireEvent.change(screen.getByLabelText(/^Title/), { target: { value: "Revised draft" } });
  click("Trial-3 Grid");
  expect(screen.queryByRole("table")).toBeNull();
  expect(button(confirm)).toBeDisabled();
  click("Recheck changed");
  await screen.findByText("Model calls: 0");
  expect(request(1)).toMatchObject({ definition: { title: "Revised draft" }, priorCells: prior });
  click("Replace L2");
  rerender(<AppComposerPanel viewerId={2} />);
  await screen.findByRole("form", { name: "App composer" });
  expect(screen.getByLabelText(/^Title/)).toHaveValue("");
  click("Trial-3 Grid");
  expect(screen.queryByRole("table")).toBeNull();
  expect(button(confirm)).toBeDisabled();
  expect(button("Run Trial-3")).toBeDisabled();
  expect(button("Replace L2")).toBeVisible();
  expect(screen.getByText(locked)).toBeVisible();
});
