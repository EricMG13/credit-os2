import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishPreviewReply } from "../../connected/api/notesApi";
import { ConnectedApp } from "../../connected/ConnectedApp";
import { press } from "../../connected/MarketFileSettings.support";
import { IqChat } from "../../iq/IqChat";
import NoteEditorMode from "../../iq/modes/NoteEditorMode";
import {
  jsonReply,
  makeDeferred,
  makeSession,
  parseRequestBody,
  pendingResponse,
  TEST_SID,
  urlOf,
} from "../../iq/iqTestHelpers";
import DataSourcesTab from "./DataSourcesTab";
// [SYNTHETIC-UNIT] UI assertions for EX-50B-01 through EX-50B-05 using mocked HTTP.
const admin = "/admin/api/data/connectors";
const analyst = "/connected/iq/data-sources";
const rights = {
  display: true,
  model_processing: false,
  retention: true,
  quote: false,
  export: true,
  onward_distribution: false,
};
const fields = [
  { fieldId: "yield", label: "Yield", unit: "bp", limitations: "Business days only" },
];
const permittedSource = {
  connectorId: "desk",
  displayName: "Desk rates",
  sourceClass: "macro",
  cutoffPolicy: "as_of_date",
  freshness: "fresh",
  coverage: ["period"],
  fields,
  rights,
};
const button = (name: string) => screen.getByRole("button", { name });
afterEach(vi.unstubAllGlobals);

const connector = {
  connector_id: "desk",
  display_name: "Desk rates",
  status: "approved",
  last_success_at: null,
  fields: JSON.stringify(fields),
  rights_json: rights,
  supported_dimensions_json: ["period"],
  audience_json: '{"scope":"all_analysts"}',
};
const preview = {
  connectorId: "desk",
  currentRev: 1,
  currentStatus: "approved",
  proposedAction: "apply_repair",
  affectedDraftCount: 1,
  affectedEditionCount: 2,
  cacheInvalidationCount: 1,
  impactDigest: "a".repeat(64),
  affectedItems: [],
  permissionDelta: { quote: { before: true, after: false } },
};
const stale = "This source has changed. Review the latest impact.";
const current = {
  ...preview,
  currentRev: 2,
  currentStatus: "suspended",
  impactDigest: "b".repeat(64),
};
const receipt = { connectorId: "desk", status: "approved", rev: 3, replayed: true };
const suspended = { ...connector, status: "suspended" };

function refreshConnectors() {
  press(button("Refresh connectors"));
  return screen.findByRole("button", { name: "Preview impact" });
}

function sendRepair(reason = "Restore feed") {
  fireEvent.change(screen.getByRole("textbox", { name: /^Reason/ }), {
    target: { value: reason },
  });
  press(button("Apply"));
}

it("previews without writing, handles stale and lost replies, and preserves the FIGI review", async () => {
  const candidate = {
    id: 11,
    raw_name: "Harbour",
    candidate_issuer_id: "harbour",
    figi: "BBG000BLNNH6",
    match_kind: "exact_figi",
  };
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ candidates: [candidate] }))
    .mockResolvedValueOnce(Response.json({ connectors: [connector] }))
    .mockResolvedValueOnce(Response.json(preview))
    .mockResolvedValueOnce(
      Response.json({ error: "stale_preview", message: stale }, { status: 409 }),
    )
    .mockResolvedValueOnce(Response.json({ connectors: [suspended] }))
    .mockResolvedValueOnce(Response.json(current))
    .mockRejectedValueOnce(new TypeError("Failed to fetch"))
    .mockResolvedValueOnce(Response.json(receipt))
    .mockResolvedValueOnce(Response.json({ connectors: [suspended] }))
    .mockResolvedValueOnce(Response.json(current))
    .mockResolvedValueOnce(Response.json(current))
    .mockResolvedValueOnce(Response.json({ ...current, currentRev: 4 }))
    .mockResolvedValueOnce(Response.json({ ...receipt, rev: 5, replayed: false }))
    .mockResolvedValueOnce(Response.json({ error: "unavailable" }, { status: 503 }));
  vi.stubGlobal("fetch", fetcher);
  render(<DataSourcesTab />);
  const health = within(screen.getByRole("region", { name: "Connector health" }));
  expect(health.queryByRole("status")).toBeNull();
  press(button("Load data sources"));
  const checkbox = await screen.findByRole("checkbox", { name: /Select Harbour/ });
  const figiReason = screen.getByRole("textbox", { name: "Approval reason" });
  fireEvent.click(checkbox);
  fireEvent.change(figiReason, { target: { value: "Verified issuer" } });
  await refreshConnectors();
  const feedback = health.getByRole("status");
  expect(feedback).toBeEmptyDOMElement();
  const open = () => {
    press(button("Preview impact"));
    return screen.findByRole("dialog", { name: "Review impact for Desk rates" });
  };
  expect(await open()).toHaveTextContent("quote true → false");
  expect(fetcher.mock.calls[2]?.[0]).toBe(`${admin}/desk/impact-preview?action=apply_repair`);
  expect(fetcher.mock.calls[2]?.[1]?.method ?? "GET").toBe("GET");
  expect(fetcher).toHaveBeenCalledTimes(3);
  sendRepair();
  expect(await screen.findByRole("alert")).toHaveTextContent(stale);
  expect(screen.queryByRole("button", { name: "Apply" })).toBeNull();
  expect(fetcher.mock.calls[4]?.[0]).toBe(admin);
  expect(await health.findByText(/^Status suspended/)).toBeVisible();
  await open();
  sendRepair();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    /connector change could not be confirmed/i,
  );
  press(button("Apply"));
  expect(await health.findByText("Desk rates repaired.")).toBe(feedback);
  expect(health.getByRole("status")).toBe(feedback);
  expect(await health.findByText(/^Status suspended/)).toBeVisible();
  expect(fetcher.mock.calls[8]?.[0]).toBe(admin);
  const body = (index: number) => fetcher.mock.calls[index]?.[1]?.body;
  expect(parseRequestBody(fetcher.mock.calls[3]?.[1])).toMatchObject({
    expectedImpactDigest: preview.impactDigest,
  });
  expect(body(7)).toBe(body(6));
  expect(body(7)).toContain('"expectedRev":2');
  for (const index of [6, 7]) {
    expect(parseRequestBody(fetcher.mock.calls[index]?.[1])).toMatchObject({
      expectedImpactDigest: current.impactDigest,
    });
  }
  const operationId = (index: number) =>
    (parseRequestBody(fetcher.mock.calls[index]?.[1]) as { operationId: string }).operationId;
  expect(operationId(7)).toBeTruthy();
  expect(operationId(7)).not.toBe(operationId(3));
  const focused = () =>
    waitFor(() => {
      expect(button("Preview impact")).toHaveFocus();
    });
  await focused();
  fireEvent.keyDown(await open(), { key: "Escape" });
  await focused();
  press(within(await open()).getByRole("button", { name: "Cancel" }));
  await focused();
  await open();
  sendRepair("Restore suspended feed");
  expect(await health.findByRole("alert")).toHaveTextContent(
    /connector health could not be confirmed/i,
  );
  expect(feedback).toHaveTextContent("Desk rates repaired.");
  expect(health.queryByText(/^Status /)).toBeNull();
  expect(health.queryByRole("button", { name: "Preview impact" })).toBeNull();
  expect(screen.queryByText("No unmatched candidates are pending.")).toBeNull();
  expect(checkbox).toBeChecked();
  expect(figiReason).toHaveValue("Verified issuer");
});

it.each(["a".repeat(63), "A".repeat(64), "g".repeat(64)])(
  "refuses a preview with a malformed impact digest (%s)",
  async (impactDigest) => {
    const fetcher = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({ connectors: [connector] }))
      .mockResolvedValueOnce(Response.json({ ...preview, impactDigest }));
    vi.stubGlobal("fetch", fetcher);
    render(<DataSourcesTab />);
    press(await refreshConnectors());

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Connector impact could not be confirmed.",
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByRole("button", { name: "Apply" })).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(2);
  },
);

it.each([
  ["preview", 401],
  ["preview", 403],
  ["apply", 401],
  ["apply", 403],
] as const)("clears protected connector state when %s returns %s", async (step, status) => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ connectors: [connector] }));
  if (step === "apply") fetcher.mockResolvedValueOnce(Response.json(preview));
  fetcher
    .mockResolvedValueOnce(Response.json({ error: "forbidden" }, { status }))
    .mockResolvedValueOnce(Response.json({ connectors: [connector] }))
    .mockResolvedValueOnce(Response.json(preview))
    .mockResolvedValueOnce(Response.json({ ...receipt, rev: 2, replayed: false }))
    .mockResolvedValueOnce(Response.json({ connectors: [connector] }));
  vi.stubGlobal("fetch", fetcher);
  render(<DataSourcesTab />);
  press(await refreshConnectors());
  if (step === "apply") {
    await screen.findByRole("dialog");
    sendRepair();
  }
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "An authenticated Admin session is required.",
  );
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByRole("combobox", { name: "Connector" })).toBeNull();
  expect(screen.queryByText(/^Status /)).toBeNull();
  await waitFor(() => {
    expect(button("Refresh connectors")).toHaveFocus();
  });

  press(await refreshConnectors());
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByRole("textbox", { name: /^Reason/ })).toHaveValue("");
  sendRepair("New review reason");
  expect(await screen.findByText("Desk rates repaired.")).toBeVisible();
  if (step === "apply") {
    const bodies = fetcher.mock.calls
      .filter(([input]) => urlOf(input) === `${admin}/desk/repair`)
      .map(([, init]) => parseRequestBody(init) as { operationId: string });
    expect(bodies).toHaveLength(2);
    expect(bodies[0]?.operationId).not.toBe(bodies[1]?.operationId);
  }
});

it("displays the reloaded health after cancelling the fresh preview", async () => {
  const reload = makeDeferred();
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ connectors: [connector] }))
    .mockResolvedValueOnce(Response.json(preview))
    .mockResolvedValueOnce(Response.json({ error: "stale_preview" }, { status: 409 }))
    .mockReturnValueOnce(reload.promise)
    .mockResolvedValueOnce(Response.json(current));
  vi.stubGlobal("fetch", fetcher);
  render(<DataSourcesTab />);
  const trigger = await refreshConnectors();
  press(trigger);
  await screen.findByRole("dialog");
  sendRepair();
  expect(await screen.findByRole("alert")).toHaveTextContent(stale);
  expect(screen.queryByText(/^Status approved/)).toBeNull();
  expect(screen.queryByRole("button", { name: "Preview impact" })).toBeNull();
  reload.resolve(Response.json({ connectors: [suspended] }));
  expect(await screen.findByText(/^Status suspended/)).toBeVisible();
  expect(screen.getByRole("alert")).toHaveTextContent(stale);
  press(button("Preview impact"));
  press(within(await screen.findByRole("dialog")).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByText(/^Status suspended/)).toBeVisible();
  expect(screen.queryByText(/^Status approved/)).toBeNull();
});

it("requires a fresh preview when the affected notes change at the same connector revision", async () => {
  const changed = { ...preview, affectedDraftCount: 2, impactDigest: "c".repeat(64) };
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ connectors: [connector] }))
    .mockResolvedValueOnce(Response.json(preview))
    .mockResolvedValueOnce(Response.json({ error: "stale_preview" }, { status: 409 }))
    .mockResolvedValueOnce(Response.json({ connectors: [connector] }))
    .mockResolvedValueOnce(Response.json(changed))
    .mockResolvedValueOnce(Response.json({ ...receipt, rev: 2 }))
    .mockResolvedValueOnce(Response.json({ connectors: [connector] }));
  vi.stubGlobal("fetch", fetcher);
  render(<DataSourcesTab />);
  press(await refreshConnectors());
  await screen.findByRole("dialog");
  sendRepair();
  expect(await screen.findByRole("alert")).toHaveTextContent(stale);
  expect(screen.queryByRole("button", { name: "Apply" })).toBeNull();
  press(await screen.findByRole("button", { name: "Preview impact" }));
  await screen.findByRole("dialog");
  sendRepair();
  expect(await screen.findByText("Desk rates repaired.")).toBeVisible();
  const expectedRev = preview.currentRev;
  expect(parseRequestBody(fetcher.mock.calls[2]?.[1])).toMatchObject({
    expectedRev,
    expectedImpactDigest: preview.impactDigest,
  });
  expect(parseRequestBody(fetcher.mock.calls[5]?.[1])).toMatchObject({
    expectedRev,
    expectedImpactDigest: changed.impactDigest,
  });
});

it("identifies duplicate connector names through selection, preview, and Apply", async () => {
  const other = { ...connector, connector_id: "other-desk" };
  const unique = { ...connector, connector_id: "unique", display_name: "Unique rates" };
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ connectors: [connector, other, unique] }))
    .mockResolvedValueOnce(Response.json({ ...preview, connectorId: "other-desk" }))
    .mockResolvedValueOnce(Response.json({ ...receipt, connectorId: "other-desk", rev: 2 }))
    .mockResolvedValueOnce(Response.json({ connectors: [connector, other, unique] }));
  vi.stubGlobal("fetch", fetcher);
  render(<DataSourcesTab />);
  const trigger = await refreshConnectors();
  const select = screen.getByRole("combobox", { name: "Connector" });
  expect(within(select).getByRole("option", { name: "Desk rates (desk)" })).toHaveValue("desk");
  expect(within(select).getByRole("option", { name: "Unique rates" })).toHaveValue("unique");
  expect(within(select).getByRole("option", { name: "Desk rates (other-desk)" })).toHaveValue(
    "other-desk",
  );
  fireEvent.change(select, { target: { value: "other-desk" } });
  press(trigger);
  await screen.findByRole("dialog", { name: "Review impact for Desk rates (other-desk)" });
  sendRepair();
  expect(await screen.findByText("Desk rates (other-desk) repaired.")).toBeVisible();
  expect(fetcher.mock.calls[1]?.[0]).toBe(`${admin}/other-desk/impact-preview?action=apply_repair`);
  expect(fetcher.mock.calls[2]?.[0]).toBe(`${admin}/other-desk/repair`);
});

it.each([
  { status: "approved", rev: 2, replayed: false },
  { status: "suspended", rev: 1, replayed: false },
  { status: "suspended", rev: 3, replayed: true },
])("refuses a contradictory suspend receipt (%o)", async (outcome) => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ connectors: [connector] }))
    .mockResolvedValueOnce(Response.json({ ...preview, proposedAction: "suspend" }))
    .mockResolvedValueOnce(Response.json({ connectorId: "desk", ...outcome }));
  vi.stubGlobal("fetch", fetcher);
  render(<DataSourcesTab />);
  const trigger = await refreshConnectors();
  fireEvent.change(screen.getByRole("combobox", { name: "Action" }), {
    target: { value: "suspend" },
  });
  press(trigger);
  const dialog = await screen.findByRole("dialog");
  sendRepair();
  expect(await within(dialog).findByRole("alert")).toHaveTextContent(
    "The connector change could not be confirmed.",
  );
  expect(screen.queryByText("Desk rates suspended.")).toBeNull();
  expect(fetcher).toHaveBeenCalledTimes(3);
});

it("loads permitted metadata only when the mounted IQ picker is opened", async () => {
  const source = { ...permittedSource, credentialBindingName: "SECRET_VALUE" };
  const fetcher = vi.fn<typeof fetch>((input) =>
    urlOf(input) === analyst
      ? Promise.resolve(Response.json({ connectors: [source] }))
      : pendingResponse(),
  );
  vi.stubGlobal("fetch", fetcher);
  render(<IqChat search="?source=desk" />);
  expect(fetcher.mock.calls.some(([input]) => urlOf(input).startsWith(analyst))).toBe(false);
  press(button("Data sources"));
  const region = await screen.findByRole("region", { name: "Data sources" });
  const picker = within(region);
  expect(await picker.findByText("Desk rates")).toBeVisible();
  const details = ["as of date", "period", /Yield/, /· bp/, "Business days only", /macro · fresh/];
  for (const text of details) {
    expect(picker.getByText(text)).toBeVisible();
  }
  expect(picker.getAllByText(/ · (Allowed|Denied)$/)).toHaveLength(6);
  expect(picker.queryByText("SECRET_VALUE")).toBeNull();
});

it("reaches the last source in a long picker by keyboard", async () => {
  const names = Array.from({ length: 20 }, (_, index) => `Desk rates ${String(index + 1)}`);
  const connectors = names.map((displayName, index) => ({
    ...permittedSource,
    connectorId: `desk-${String(index + 1)}`,
    displayName,
  }));
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>((input) =>
      urlOf(input) === analyst ? jsonReply({ connectors }) : pendingResponse(),
    ),
  );
  render(<IqChat />);
  press(button("Data sources"));
  const picker = within(screen.getByRole("region", { name: "Data sources" }));
  const headings = await picker.findAllByRole("heading", { name: /^Desk rates /u });
  expect(headings).toHaveLength(names.length);
  for (const heading of headings) {
    expect(within(heading).getByRole("button").tabIndex).toBe(0);
  }
  const first = picker.getByRole("button", { name: "Desk rates 1" });
  const last = picker.getByRole("button", { name: "Desk rates 20" });
  first.focus();
  fireEvent.keyDown(first, { key: "End" });
  expect(last).toHaveFocus();
  fireEvent.keyDown(last, { key: "Home" });
  expect(first).toHaveFocus();
});

it.each([
  ["focus", "suspension"],
  ["visibilitychange", "audience removal"],
  ["viewer", "authority failure"],
] as const)("clears the open picker on %s after %s", async (trigger, change) => {
  const pending = makeDeferred();
  const loadSources = vi
    .fn<() => Promise<Response>>()
    .mockResolvedValueOnce(Response.json({ connectors: [permittedSource] }))
    .mockReturnValueOnce(pending.promise);
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>((input) => (urlOf(input) === analyst ? loadSources() : pendingResponse())),
  );
  const { rerender } = render(<IqChat viewerId={7} />);
  press(button("Data sources"));
  expect(await screen.findByText("Desk rates")).toBeVisible();

  if (trigger === "viewer") {
    rerender(<IqChat viewerId={8} />);
  } else if (trigger === "visibilitychange") {
    becomeVisible();
  } else {
    fireEvent(window, new Event(trigger));
  }
  const picker = within(screen.getByRole("region", { name: "Data sources" }));
  expect(picker.getByRole("status")).toHaveTextContent("Loading data sources…");
  expect(picker.queryByText("Desk rates")).toBeNull();
  if (change === "authority failure") {
    pending.resolve(Response.json({ error: "unavailable" }, { status: 503 }));
    expect(await picker.findByRole("alert")).toHaveTextContent("Data sources could not be loaded.");
  } else {
    pending.resolve(Response.json({ connectors: [] }));
    expect(await picker.findByText("No data sources are available.")).toBeVisible();
  }
  expect(picker.queryByText("Desk rates")).toBeNull();
  expect(loadSources).toHaveBeenCalledTimes(2);
});

it("shows field permissions separately from permissive connector defaults", async () => {
  const defaults = { ...rights, quote: true, export: true };
  const source = {
    ...permittedSource,
    rights: defaults,
    fields: [
      { ...fields[0], rights: { ...defaults, quote: false, export: false } },
      { fieldId: "tenor", label: "Tenor", unit: "years", limitations: "Full years" },
    ],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>((input) =>
      urlOf(input) === analyst ? jsonReply({ connectors: [source] }) : pendingResponse(),
    ),
  );
  render(<IqChat />);
  press(button("Data sources"));
  const picker = within(screen.getByRole("region", { name: "Data sources" }));
  expect(await picker.findByText("Connector defaults")).toBeVisible();
  const yieldField = picker.getByText("Yield").closest("li");
  if (!yieldField) throw new Error("Yield field is missing its list item");
  expect(within(yieldField).getByText("quote · Denied")).toBeVisible();
  expect(within(yieldField).getByText("export · Denied")).toBeVisible();
  expect(picker.getByText("quote · Allowed")).toBeVisible();
  expect(picker.getByText("export · Allowed")).toBeVisible();
  const tenorField = picker.getByText("Tenor").closest("li");
  expect(tenorField).toHaveTextContent("Full years");
  expect(tenorField).not.toHaveTextContent(/Allowed|Denied/u);
});

it("opens permitted Research Notes without mounting Admin chat for a granted analyst", async () => {
  const fetcher = vi.fn<typeof fetch>((input) => {
    const path = urlOf(input);
    if (path === "/auth/me") {
      return jsonReply({
        account: {
          id: 7,
          display_name: "Proof Analyst",
          profile_type: "analyst",
          capabilities: { iq_access: true },
        },
      });
    }
    if (path === "/connected/iq/workspace-flags") {
      return jsonReply({ workspacePreview: false });
    }
    if (path === "/connected/iq/notes?optional=1") return jsonReply({ notes: [] });
    if (path === analyst) return jsonReply({ connectors: [] });
    return pendingResponse();
  });
  vi.stubGlobal("fetch", fetcher);
  render(<ConnectedApp path="/iq" search="" mode="live" signIn />);
  expect(await screen.findByRole("tab", { name: "Published", selected: true })).toBeVisible();
  expect(await screen.findByText("No published editions.")).toBeVisible();
  expect(screen.queryByRole("tab", { name: "Ask" })).toBeNull();
  expect(screen.queryByRole("link", { name: /memory/i })).toBeNull();
  press(button("Data sources"));
  expect(await screen.findByText("No data sources are available.")).toBeVisible();
  const chatRequests = fetcher.mock.calls.filter(([url]) =>
    /\/iq\/(sessions|memory|topics|starters)/u.test(urlOf(url)),
  );
  expect(chatRequests).toHaveLength(0);
});

const notesAnalyst = {
  id: 7,
  display_name: "Proof Analyst",
  profile_type: "analyst",
  capabilities: { iq_access: true },
};
const notesAdmin = { ...notesAnalyst, profile_type: "admin" };
const memoryPath = "/connected/iq/memory";

function becomeVisible() {
  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  fireEvent(document, new Event("visibilitychange"));
  visibility.mockRestore();
}

it("switches the same IQ viewer from Admin chat to Notes after a visibility refresh", async () => {
  const demotion = makeDeferred();
  let readProfile = () => jsonReply({ account: notesAdmin });
  const fetcher = vi.fn<typeof fetch>((input) => {
    const path = urlOf(input);
    if (path === "/auth/me") return readProfile();
    if (path === "/connected/iq/workspace-flags") return jsonReply({ workspacePreview: false });
    if (path === "/connected/iq/notes?optional=1") return jsonReply({ notes: [] });
    return pendingResponse();
  });
  vi.stubGlobal("fetch", fetcher);
  render(<ConnectedApp path="/iq" search="" mode="live" signIn />);
  const ask = await screen.findByRole("tab", { name: "Ask", selected: true });
  expect(ask).toBeVisible();

  readProfile = () => demotion.promise;
  becomeVisible();
  expect(ask).toBeVisible();
  await act(async () => {
    demotion.resolve(Response.json({ account: notesAnalyst }));
    await demotion.promise;
  });

  expect(screen.getByRole("tab", { name: "Published", selected: true })).toBeVisible();
  expect(ask).not.toBeInTheDocument();
  expect(screen.queryByRole("tab", { name: "Ask" })).toBeNull();
  expect(screen.queryByRole("link", { name: /memory/i })).toBeNull();
});

it("refuses direct Memory navigation for a Notes-granted Analyst", async () => {
  const fetcher = vi.fn<typeof fetch>((input) =>
    urlOf(input) === "/auth/me" ? jsonReply({ account: notesAnalyst }) : pendingResponse(),
  );
  vi.stubGlobal("fetch", fetcher);
  render(<ConnectedApp path="/iq/memory" mode="live" signIn />);
  expect(await screen.findByRole("heading", { name: "Page not found" })).toBeVisible();
  expect(fetcher.mock.calls.some(([input]) => urlOf(input) === memoryPath)).toBe(false);
});

it("opens Memory when the service confirms local mode", async () => {
  const fetcher = vi.fn<typeof fetch>((input) => {
    const path = urlOf(input);
    if (path === "/auth/me") return jsonReply({ account: { ...notesAnalyst, local: true } });
    if (path === memoryPath) return jsonReply({ rows: [], privatePartExists: false });
    return pendingResponse();
  });
  vi.stubGlobal("fetch", fetcher);
  render(<ConnectedApp path="/iq/memory" mode="live" />);
  expect(await screen.findByText("No saved memory")).toBeVisible();
});

it("preserves a Memory edit during refresh and unmounts after same-account demotion", async () => {
  const focusRefresh = makeDeferred();
  const unavailableRefresh = makeDeferred();
  const demotion = makeDeferred();
  const readProfile = vi.fn(() => jsonReply({ account: notesAdmin }));
  const row = {
    id: 13,
    label: "private",
    text: "Retained private Memory row",
    state: "active",
    rev: 1,
    writtenInSession: null,
    createdAt: "2026-12-27T02:00:00Z",
    changedAt: "2026-12-27T02:00:00Z",
  };
  const fetcher = vi.fn<typeof fetch>((input) => {
    const path = urlOf(input);
    if (path === "/auth/me") return readProfile();
    if (path === memoryPath) return jsonReply({ rows: [row], privatePartExists: true });
    return pendingResponse();
  });
  vi.stubGlobal("fetch", fetcher);
  render(<ConnectedApp path="/iq/memory" mode="live" signIn />);
  expect(await screen.findByText(row.text)).toBeVisible();
  const rail = within(screen.getByRole("navigation", { name: "Areas" }));
  expect(rail.getByRole("link", { name: "Research Notes", current: "page" })).toBeVisible();
  press(button("Edit"));
  const input = screen.getByRole("textbox", { name: "Memory text" });
  const unsaved = "Unsaved Memory edit";
  fireEvent.change(input, { target: { value: unsaved } });

  readProfile.mockClear().mockReturnValue(focusRefresh.promise);
  fireEvent(window, new Event("focus"));
  expect(readProfile).toHaveBeenCalledOnce();
  expect(input).toBeVisible();
  await act(async () => {
    focusRefresh.resolve(Response.json({ account: notesAdmin }));
    await focusRefresh.promise;
  });
  expect(input).toHaveValue(unsaved);

  readProfile.mockClear().mockReturnValue(unavailableRefresh.promise);
  becomeVisible();
  expect(readProfile).toHaveBeenCalledOnce();
  expect(input).toBeVisible();
  await act(async () => {
    unavailableRefresh.resolve(Response.json({ error: "unavailable" }, { status: 503 }));
    await unavailableRefresh.promise;
  });
  expect(input).toBeVisible();
  expect(input).toHaveValue(unsaved);

  readProfile.mockReturnValue(demotion.promise);
  becomeVisible();
  demotion.resolve(Response.json({ account: notesAnalyst }));
  expect(await screen.findByRole("heading", { name: "Page not found" })).toBeVisible();
  expect(input).not.toBeInTheDocument();
  expect(screen.queryByText(row.text)).toBeNull();
  expect(fetcher.mock.calls.filter(([input]) => urlOf(input) === memoryPath)).toHaveLength(1);
});

it.each([
  ["a cancellation acknowledgement", { cancelled: true }],
  [
    "a redacted cancellation receipt",
    { cancelled: true, items: [], paused: false, pauseCause: null },
  ],
  ["an authorized queue response", { items: [], paused: false, pauseCause: null }],
] as const)("clears the queue and reloads on %s", async (_kind, receipt) => {
  const sessionPath = `/connected/iq/sessions/${TEST_SID}`;
  const session = makeSession({
    queued: {
      items: [
        {
          id: 32,
          position: 1,
          body: "Queued follow-up",
          topicIds: [],
          acceptPrivate: false,
          createdAt: "2026-12-27T02:00:00Z",
        },
      ],
      paused: false,
      pauseCause: null,
    },
  });
  const loadSession = vi
    .fn<() => Promise<Response>>()
    .mockResolvedValueOnce(Response.json(session))
    .mockImplementation(pendingResponse);
  const fetcher = vi.fn<typeof fetch>((input, init) => {
    const path = urlOf(input);
    if (path === sessionPath) return loadSession();
    if (path === `${sessionPath}/queue/32` && init?.method === "DELETE") {
      return jsonReply(receipt);
    }
    return pendingResponse();
  });
  vi.stubGlobal("fetch", fetcher);
  render(<IqChat sessionId={TEST_SID} />);
  const queue = await screen.findByRole("region", { name: "Queued follow-ups" });
  expect(within(queue).getByText("Queued follow-up")).toBeVisible();
  press(within(queue).getByRole("button", { name: "Cancel follow-up 1" }));
  await waitFor(() => {
    expect(loadSession).toHaveBeenCalledTimes(2);
  });
  expect(screen.queryByRole("region", { name: "Queued follow-ups" })).toBeNull();
});

it.each([
  [{ displayText: "4.3x", valueText: "4.3", unit: "x", scale: "", currency: null }, "4.3x"],
  [{ displayText: null, valueText: "385", unit: "bp", scale: "1", currency: "USD" }, "USD 385 bp"],
  [
    { displayText: "", valueText: "42", unit: "per year", scale: "million", currency: "USD" },
    "USD 42 million per year",
  ],
  [{ valueText: "0", unit: "bp", scale: "", currency: null }, "0 bp"],
] as const)("formats a permitted observation (%o)", async (amount, expected) => {
  const observation = {
    connectorId: "desk",
    observationId: "one",
    period: "2026-11",
    status: "fresh",
    definition: "Desk observation",
    limitations: "",
    rights,
    ...amount,
  };
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValue(Response.json({ observation })));
  render(<IqChat search="?source=desk&obs=one" />);
  expect(await screen.findByText(expected)).toBeVisible();
});

it("shows the same unavailable card for restricted and unknown mounted IQ links", async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ error: "unavailable" }, { status: 403 }))
    .mockResolvedValueOnce(Response.json({ error: "unavailable" }, { status: 404 }));
  vi.stubGlobal("fetch", fetcher);
  const { container, rerender } = render(<IqChat search="?source=restricted&obs=one" />);
  await screen.findByRole("heading", { name: "Unavailable" });
  expect(screen.getByText("This item is unavailable.")).toBeVisible();
  const refused = container.textContent;
  rerender(<IqChat search="?source=missing&obs=two" />);
  await screen.findByRole("heading", { name: "Unavailable" });
  expect(container.textContent).toBe(refused);
  expect(fetcher.mock.calls.map(([input]) => input)).toEqual([
    `${analyst}/restricted/observations/one`,
    `${analyst}/missing/observations/two`,
  ]);
});

it.each(["focus", "visibilitychange", "viewer"])(
  "clears a partial observation while rechecking after %s",
  async (trigger) => {
    const observation = {
      connectorId: "desk",
      observationId: "one",
      period: "2026-11",
      status: "partial",
      definition: "Desk observation",
      limitations: "Business days only",
      rights,
      valueText: "42",
      displayText: "42 bp",
      unit: "bp",
      scale: "",
      currency: null,
    };
    const denied = makeDeferred();
    const fetcher = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({ observation }))
      .mockReturnValueOnce(denied.promise);
    vi.stubGlobal("fetch", fetcher);
    const search = "?source=desk&obs=one";
    const { rerender } = render(<IqChat search={search} viewerId={7} />);
    expect(await screen.findByText("42 bp")).toBeVisible();
    expect(screen.getByText("2026-11 · partial")).toBeVisible();
    expect(screen.getByText(observation.limitations)).toBeVisible();

    if (trigger === "viewer") {
      rerender(<IqChat search={search} viewerId={8} />);
    } else if (trigger === "visibilitychange") {
      const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
      fireEvent(document, new Event(trigger));
      visibility.mockRestore();
    } else {
      fireEvent(window, new Event(trigger));
    }
    expect(screen.getByText("Loading observation…")).toBeVisible();
    for (const value of ["42 bp", observation.definition, observation.limitations]) {
      expect(screen.queryByText(value)).toBeNull();
    }
    denied.resolve(Response.json({ error: "unavailable" }, { status: 404 }));
    expect(await screen.findByRole("heading", { name: "Unavailable" })).toBeVisible();
    expect(fetcher).toHaveBeenCalledTimes(2);
  },
);

const restrictedDraft = {
  id: 224,
  rev: 4,
  status: "draft",
  title: "Restricted draft title",
  text: "Restricted draft body",
  mnpi_label: "public",
  entries: [],
  session_id: null,
} as const;
const draftPath = "/connected/iq/notes/224";

it.each(["retention_not_permitted", "display_not_permitted", "connector_restricted"])(
  "clears a draft after Save returns %s",
  async (error) => {
    const fetcher = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({ error }, { status: 422 }));
    vi.stubGlobal("fetch", fetcher);
    const onNoteUnavailable = vi.fn();
    render(
      <NoteEditorMode
        note={restrictedDraft}
        noteWritesEnabled
        onNoteUnavailable={onNoteUnavailable}
      />,
    );
    expect(screen.getByText(restrictedDraft.title)).toBeVisible();
    const editor = screen.getByRole("textbox", { name: "Note text" });
    expect(editor).toHaveValue(restrictedDraft.text);
    fireEvent.change(editor, { target: { value: `${restrictedDraft.text} with an edit` } });
    press(button("Save draft"));

    expect(await screen.findByText("This note is unavailable.")).toBeVisible();
    expect(fetcher).toHaveBeenCalledExactlyOnceWith(
      draftPath,
      expect.objectContaining({ method: "PATCH" }),
    );
    expect(onNoteUnavailable).toHaveBeenCalledExactlyOnceWith(restrictedDraft.id);
    expect(screen.queryByText(restrictedDraft.title)).toBeNull();
    expect(editor).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save draft" })).toBeNull();
  },
);

it("requires a fresh author-only preview after the broad public preview is refused", async () => {
  const authorId = 7;
  const broadPreview = `${draftPath}/publish-preview?rev=4&eligible_rows_only=0`;
  const narrowedPreview = `${broadPreview}&intended_audience=7`;
  const pending = makeDeferred();
  const fetcher = vi.fn<typeof fetch>((input, init) => {
    const path = urlOf(input);
    if (path === broadPreview && init?.method === "GET") {
      return jsonReply({ error: "not_found" }, 404);
    }
    if (path === narrowedPreview && init?.method === "GET") return pending.promise;
    expect(path).toBe(`${draftPath}/publish`);
    expect(init?.method).toBe("POST");
    return jsonReply({ error: "retention_not_permitted" }, 422);
  });
  vi.stubGlobal("fetch", fetcher);
  const onNoteUnavailable = vi.fn();
  render(
    <NoteEditorMode
      note={restrictedDraft}
      viewerId={authorId}
      publishPreviewEnabled
      onNoteUnavailable={onNoteUnavailable}
    />,
  );
  const narrow = await screen.findByRole("button", { name: "Preview for author only" });
  expect(screen.getByRole("alert")).toHaveTextContent("Pre-publish checks are unavailable.");
  expect(button("Publish")).toBeDisabled();
  expect(fetcher.mock.calls.map(([input]) => urlOf(input))).toEqual([broadPreview]);
  press(narrow);
  expect(button("Publish")).toBeDisabled();
  fireEvent.submit(screen.getByRole("form", { name: "Pre-publish checks" }));
  expect(fetcher.mock.calls.map(([input]) => urlOf(input))).toEqual([
    broadPreview,
    narrowedPreview,
  ]);

  const proof: PublishPreviewReply = {
    authorityState: "d04a_controlled_proof",
    authorityReasons: [],
    resolverStatus: "ready",
    eligible: true,
    blockingReasons: [],
    claims: [],
    unsupportedOperations: [],
    omittedOperations: [],
    canPreviewEligibleRowsOnly: false,
    advisories: [],
    uncheckedProse: false,
    intendedAudience: [authorId],
    availableAudience: [
      { id: authorId, label: "Mina Patel" },
      { id: 9, label: "Owen Cole" },
    ],
    previewDigest: "d".repeat(64),
    trace: {
      policyDigest: "a".repeat(64),
      contentDigest: "b".repeat(64),
      buildSha: "f".repeat(40),
      venue: "d04a-isolated-proof",
      pins: [],
    },
  };
  pending.resolve(Response.json(proof));
  await waitFor(() => expect(button("Publish")).toBeEnabled());
  expect(screen.getByRole("checkbox", { name: "Mina Patel" })).toBeChecked();
  expect(screen.getByRole("checkbox", { name: "Owen Cole" })).not.toBeChecked();
  expect(fetcher).toHaveBeenCalledTimes(2);
  press(button("Publish"));

  expect(await screen.findByText(/server refused this revision/u)).toBeVisible();
  expect(parseRequestBody(fetcher.mock.calls[2]?.[1])).toEqual({
    rev: restrictedDraft.rev,
    operation_id: expect.any(String) as unknown,
    intended_audience: [authorId],
    eligible_rows_only: false,
    preview_digest: proof.previewDigest,
  });
  const editor = screen.getByRole("textbox", { name: "Note text" });
  expect(editor).toHaveValue(restrictedDraft.text);
  expect(editor).not.toHaveAttribute("readonly");
  expect(onNoteUnavailable).not.toHaveBeenCalled();
});

it("clears the edition when the withdrawal reply contains only its status", async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ status: "withdrawn" }));
  vi.stubGlobal("fetch", fetcher);
  const onNoteUnavailable = vi.fn();
  const note = {
    id: 23,
    rev: 4,
    status: "published",
    title: "Restricted edition title",
    text: "Restricted edition body",
    mnpi_label: "private",
    entries: [],
    session_id: null,
  } as const;
  render(<NoteEditorMode note={note} noteWritesEnabled onNoteUnavailable={onNoteUnavailable} />);
  expect(screen.getByText(note.text)).toBeVisible();
  press(button("Withdraw"));
  expect(await screen.findByText("This note is unavailable.")).toBeVisible();
  expect(onNoteUnavailable).toHaveBeenCalledWith(note.id);
  expect(screen.queryByText(note.title)).toBeNull();
  expect(screen.queryByText(note.text)).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
});

it.each([
  ["withheld", true],
  ["suspended", true],
  ["unavailable", true],
  ["unknown", true],
  ["fresh", false],
] as const)("withholds observation status %s with display %s", async (status, display) => {
  const observation = {
    connectorId: "desk",
    observationId: "one",
    period: "2026-11",
    status,
    definition: "Restricted series",
    limitations: "Restricted note",
    rights: { ...rights, display },
    valueText: "999",
    displayText: "999 bp",
    unit: "bp",
    scale: "",
    currency: null,
  };
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValue(Response.json({ observation })));
  render(<IqChat search="?source=desk&obs=one" />);
  expect(await screen.findByRole("heading", { name: "Unavailable" })).toBeVisible();
  expect(screen.getByText("This item is unavailable.")).toBeVisible();
  for (const secret of ["999 bp", observation.definition, observation.limitations]) {
    expect(screen.queryByText(secret)).toBeNull();
  }
});
