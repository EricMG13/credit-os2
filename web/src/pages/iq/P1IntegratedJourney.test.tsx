import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi, type Mock } from "vitest";
import { ConnectedApp } from "../connected/ConnectedApp";
import type { Note } from "../connected/api/notesApi";
import { folder, publication } from "../connected/export/purposeReport.fixture";
import { resetIqCapabilityForTests } from "../connected/iq/api";
import { createSurfaceSelection } from "../connected/selectionReturn";
import { envelope, workbenchMeta } from "../connected/workbench/invariantFixture";
import { format2With } from "../signal/live/test-helpers";
import {
  installIqTestCleanup,
  jsonReply,
  makeMessage,
  makeSession,
  parseRequestBody,
  pendingResponse,
  TEST_SID,
  urlOf,
} from "./iqTestHelpers";
import { resetKeepQueueForTests } from "./modes/keepQueue";
import type { WorkspaceFlagsReply } from "./selectionTypes";

const IQ = "/connected/iq";
const NOTES = IQ + "/notes";
const SESSION = IQ + "/sessions/" + TEST_SID;
const SELECTIONS = IQ + "/selections";
const DRAFT_URL = "/iq?mode=note&noteId=5";
const SESSION_URL = "/iq/s/" + TEST_SID + "?mode=ask&noteId=5";
const HOLD = "Publication is on hold until the owner’s publication policy is approved.";
const HEADER = "Liquidity review";
const ANSWER = "Existing cash covers the next maturities.";
const UNSAVED = HEADER + "\nAnalyst working view.";
const LATEST = HEADER + "\nLatest saved view.";
const empty = { sessions: [], notes: [], starters: [], chains: [], drafts: [], queries: [] };
const flags: WorkspaceFlagsReply & { iqNoteWritesEnabled: boolean } = {
  workspacePreview: true,
  previewSendEnabled: false,
  selectionWritesEnabled: true,
  iqNoteWritesEnabled: true,
  activeModel: {
    id: "copilot-luna-xhigh",
    label: "Luna · Extra high",
    vendor: "OpenAI",
    family: "GPT-6 Luna",
    route: "via Copilot",
    thinking: "Extra high",
  },
  catalogAlternatives: [
    {
      id: "sol",
      label: "Sol High",
      vendor: "OpenAI",
      route: "via Copilot",
      disabledReason: "Admin approval required",
    },
  ],
};
const account = {
  id: 3,
  display_name: "Analyst",
  profile_type: "analyst",
  capabilities: { iq_access: true },
};

installIqTestCleanup();
const clipboardProperty = Object.getOwnPropertyDescriptor(navigator, "clipboard");
afterEach(() => {
  resetKeepQueueForTests();
  resetIqCapabilityForTests();
  window.history.replaceState(null, "", "/");
  if (clipboardProperty) Object.defineProperty(navigator, "clipboard", clipboardProperty);
  else Reflect.deleteProperty(navigator, "clipboard");
});

const address = () => location.pathname + location.search + location.hash;
const changePage = (href: string) => {
  window.history.pushState(null, "", href);
};
const flush = <T,>(work: () => T) => act(async () => Promise.resolve(work()));
const mount = (href: string) => {
  changePage(href);
  return flush(() => render(<ConnectedApp path={location.pathname} mode="live" signIn signal />));
};
const button = (name: string) => screen.getByRole("button", { name });
const strip = () => within(screen.getByRole("tablist", { name: "Research Notes modes" }));
const tab = (name: string) => strip().getByRole("tab", { name });
const click = (element: HTMLElement) =>
  flush(() => {
    element.focus();
    fireEvent.click(element);
  });
const edit = (element: HTMLElement, value: string) =>
  flush(() => fireEvent.change(element, { target: { value } }));
const iqActions = (fetchMock: Mock<typeof globalThis.fetch>) =>
  fetchMock.mock.calls.flatMap(([url, init]) => {
    const path = urlOf(url);
    const method = init?.method ?? "GET";
    return path.startsWith(IQ + "/") && method !== "GET"
      ? [{ method, path, body: parseRequestBody(init) }]
      : [];
  });

function draft(id: number, title: string, text: string): Note {
  return {
    id,
    title,
    text,
    status: "draft",
    mnpi_label: "private",
    author_id: account.id,
    rev: 1,
    supersedes_id: null,
    snapshot_revision_id: null,
    snapshot_html_sha256: null,
  };
}

function noteService(
  workspacePreview = true,
  hostReply?: (path: string) => Promise<Response> | undefined,
) {
  const report = publication("credit_snapshot");
  report.run.issuerKey = "id:example";
  let note: Note = {
    ...draft(5, "Untitled note", HEADER),
    issuer_id: "example",
    session_id: TEST_SID,
  };
  const first = draft(2, "Example Q Covenant Watch", "Covenants under review.");
  const second = draft(1, "Example P Credit Note", "Credit recommendation under review.");
  const fetchMock = vi.fn<typeof globalThis.fetch>((url, init) => {
    const path = urlOf(url);
    if (path === "/auth/me") return jsonReply({ account });
    if (path === "/connected/context") return jsonReply({ iq_inputs: true });
    if (path === "/connected/snapshot?run=" + folder) return jsonReply(report.snapshot);
    if (path === "/connected/iq/inputs?run=" + folder)
      return jsonReply({
        canNote: true,
        notes: [],
        reviewed: [],
        withdrawn: [],
        leading: {
          leader: {
            id: 7,
            author: { name: "Desk analyst" },
            committedAt: "2026-12-02T11:00:00Z",
            grade: "Hold",
            runAvailable: true,
          },
          comparison: null,
          followers: [],
          withdrawn: [],
        },
      });
    if (path === NOTES + "?issuer_id=example") return jsonReply({ notes: [note] });
    if (path === IQ + "/workspace-flags") return jsonReply({ ...flags, workspacePreview });
    if (path === NOTES) return jsonReply({ notes: [first, second] });
    if (path === NOTES + "/1") return jsonReply(second);
    if (path === NOTES + "/5") {
      if (init?.method !== "PATCH") return jsonReply(note);
      note = { ...note, rev: 3, text: LATEST };
      return jsonReply({ error: "revision_conflict" }, 409);
    }
    if (path === NOTES + "/5/keep") {
      const { operation_id } = parseRequestBody(init) as { operation_id: string };
      note = {
        ...note,
        rev: 2,
        text: HEADER + "\n\n" + ANSWER,
        entries: [
          {
            id: 80,
            author_id: account.id,
            source_session_id: TEST_SID,
            source_message_id: 11,
            source_label: "private",
            verification_state: "unchecked",
            body: ANSWER,
            created_at: "2026-12-26T12:00:00Z",
          },
        ],
      };
      return jsonReply({ operation_id, replayed: false, note });
    }
    if (path === SESSION)
      return jsonReply(
        makeSession({ label: "private", messages: [makeMessage({ id: 11, body: ANSWER })] }),
      );
    if (path === SESSION + "/events") return pendingResponse();
    const host = hostReply?.(path);
    if (host) return host;
    if (init?.method && init.method !== "GET") return jsonReply({ error: "unexpected_write" }, 400);
    return jsonReply(empty);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

test("opens the issuer draft, restores the bound answer, and keeps it in that draft", async () => {
  const writeText = vi.fn(() => Promise.resolve());
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  const fetchMock = noteService();
  const view = await mount("/report/" + folder + "#overview");
  const link = await screen.findByRole("link", { name: "Untitled note" });
  expect(link).toHaveAttribute("href", DRAFT_URL);
  const search = button("Search, open command palette");
  await click(link);
  expect(await screen.findByRole("textbox", { name: "Note text" })).toHaveValue(HEADER);
  expect(address()).toBe(DRAFT_URL);
  expect(tab("Note")).toHaveAttribute("aria-selected", "true");
  expect(screen.getByText(HOLD)).toBeVisible();
  expect(button("Publish")).toHaveAccessibleDescription(HOLD);
  expect(button("Publish")).toBeDisabled();
  expect(screen.getByText("Editing draft")).toBeVisible();
  expect(iqActions(fetchMock)).toEqual([]);
  expect(fetchMock).not.toHaveBeenCalledWith(SESSION, expect.anything());

  await click(button("Back to session"));
  expect(address()).toBe(SESSION_URL);
  expect(tab("Ask")).toHaveAttribute("aria-selected", "true");
  expect(await screen.findByText(ANSWER)).toBeVisible();
  expect(button("Search, open command palette")).toBe(search);
  expect(iqActions(fetchMock)).toEqual([]);
  await click(await screen.findByRole("button", { name: "Keep to note" }));
  expect(await screen.findByText("Answer kept.")).toBeVisible();
  const keep = {
    operation_id: expect.stringMatching(/^[0-9a-f-]{36}$/u) as unknown,
    source_session_id: TEST_SID,
    source_message_id: 11,
    expected_rev: 1,
    text: ANSWER,
  };
  expect(iqActions(fetchMock)).toEqual([{ method: "POST", path: NOTES + "/5/keep", body: keep }]);

  await click(tab("Note"));
  const editor = await screen.findByRole("textbox", { name: "Note text" });
  await waitFor(() => expect(editor).toHaveValue(HEADER + "\n\n" + ANSWER));
  expect(screen.getByRole("heading", { level: 3, name: "Kept passages" })).toBeVisible();
  const kept = within(screen.getByRole("list", { name: "Kept passages" }));
  expect(kept.getByText("Analyst prose — unchecked")).toBeVisible();
  expect(button("Publish")).toBeDisabled();
  await edit(editor, UNSAVED);
  await click(button("Save draft"));
  const warning = await screen.findByText(/Your edits are still here/u);
  expect(warning.closest("section")).toHaveClass("border-warning-edge", "bg-warning-fill");
  expect(iqActions(fetchMock)).toContainEqual({
    method: "PATCH",
    path: NOTES + "/5",
    body: { rev: 2, title: "Untitled note", text: UNSAVED, mnpi_label: "private" },
  });
  expect(editor).toHaveValue(UNSAVED);
  await click(button("Compare with latest"));
  expect(screen.getByText(UNSAVED.replace("\n", " "), { selector: "dd" })).toBeVisible();
  expect(screen.getByText(LATEST.replace("\n", " "), { selector: "dd" })).toBeVisible();
  const diff = within(screen.getByRole("region", { name: "Line differences" }));
  expect(diff.getByText("+ Analyst working view.")).toBeVisible();
  expect(diff.getByText("− Latest saved view.")).toBeVisible();
  expect(diff.queryByText(/Liquidity review/u)).toBeNull();
  await click(button("Copy unsaved edits"));
  expect(writeText).toHaveBeenCalledExactlyOnceWith(UNSAVED);
  await click(button("Load latest"));
  expect(editor).toHaveValue(LATEST);
  expect(editor).toHaveFocus();

  await click(tab("Compare"));
  expect(await screen.findByText(/held for a later wave/u)).toBeVisible();
  expect(screen.queryByRole("table", { name: "Issuer comparison matrix" })).toBeNull();
  await click(tab("Model"));
  expect(screen.getByRole("heading", { name: "GPT-6 Luna" })).toBeVisible();
  expect(button("Sol High")).toBeDisabled();
  expect(button("Sol High")).toHaveAttribute("aria-disabled", "true");

  await click(search);
  const input = screen.getByRole("combobox");
  await screen.findByRole("option", { name: /Example Q Covenant Watch/u });
  await edit(input, "Example P");
  expect(screen.getAllByRole("option")[0]).toHaveAccessibleName(/Example P Credit Note/u);
  await flush(() => fireEvent.keyDown(input, { key: "Enter", code: "Enter" }));
  expect(await screen.findByDisplayValue("Credit recommendation under review.")).toBeVisible();
  expect(address()).toBe("/iq?mode=note&noteId=1");
  expect(button("Search, open command palette")).toBe(search);
  expect(screen.queryByRole("button", { name: "Back to session" })).toBeNull();
  expect(iqActions(fetchMock).map(({ method, path }) => [method, path])).toEqual([
    ["POST", NOTES + "/5/keep"],
    ["PATCH", NOTES + "/5"],
  ]);

  view.unmount();
  const rollbackFetch = noteService(false);
  await mount(DRAFT_URL);
  expect(await screen.findByDisplayValue(HEADER)).toBeVisible();
  expect(
    strip()
      .getAllByRole("tab")
      .map(({ textContent }) => textContent),
  ).toEqual(["Ask", "Note", "Compare", "Published"]);
  expect(button("Publish")).toBeEnabled();
  expect(screen.queryByRole("button", { name: "Back to session" })).toBeNull();
  await click(tab("Ask"));
  await click(tab("Compare"));
  expect(iqActions(rollbackFetch)).toEqual([]);
});

test("a direct bound Ask link retains the draft even without a session ideaId", async () => {
  const fetchMock = noteService();
  await mount(SESSION_URL);
  expect(await screen.findByText(ANSWER)).toBeVisible();
  expect(tab("Ask")).toHaveAttribute("aria-selected", "true");
  await click(await screen.findByRole("button", { name: "Keep to note" }));
  expect(await screen.findByText("Answer kept.")).toBeVisible();
  expect(iqActions(fetchMock).map(({ path }) => path)).toEqual([NOTES + "/5/keep"]);
});

const order = ["D", "A", "F", "B", "E", "C"];
const saved = {
  id: "screen-1",
  revisionToken: "revision-1",
  name: "Desk order",
  scope: { kind: "all" },
  recommendationReference: { kind: "none" },
  period: { mode: "latest" },
  sort: [{ field: "issuer.name", dir: "desc" }],
  filter: { op: "and", children: [] },
};
const signalRoom = "/signal#/signal/live/issuer/1";
const reportOverview = "/report/" + folder + "#overview";
const ref = "a".repeat(43);

test.each(["coverage", "signal", "report"] as const)(
  "%s exchanges host context for an opaque URL and restores it through IQ Return",
  async (host) => {
    const originatingRoute =
      host === "coverage" ? "/coverage" : host === "signal" ? signalRoom : reportOverview;
    const issuerId = host === "signal" ? "tessaly" : "example";
    const focusTarget =
      host === "coverage"
        ? { role: "row", rowId: "F" }
        : { role: "action", rowId: host === "signal" ? "1" : "overview" };
    const returnContext = { originatingRoute, focusTarget };
    const returnView =
      host === "coverage"
        ? { ...returnContext, screenId: saved.id, rowOrder: order, selectedRows: ["D", "F", "C"] }
        : returnContext;
    const rows = [...order].sort().map((key) => ({ key, name: "Issuer " + key }));
    const fetchMock = noteService(true, (path) => {
      switch (path) {
        case SELECTIONS + "/chooser":
          return jsonReply({
            chooserRef: "chooser-ref",
            operationId: "chooser-operation",
            entries: [{ issuerId }],
          });
        case SELECTIONS + "/create":
          return jsonReply({ selectionRef: ref });
        case SELECTIONS + "/resolve":
          return jsonReply({
            selectionRef: ref,
            selectionVersion: 1,
            outcome: "needsIndependentSelection",
          });
        case SELECTIONS + "/return":
          return jsonReply({ returnView, viewLabel: "Desk", viewChanged: false });
        case "/connected/coverage/meta":
          return Promise.resolve(envelope({ ...workbenchMeta, totalCount: rows.length }));
        case "/connected/coverage/query":
          return Promise.resolve(
            envelope({
              rows,
              totalCount: rows.length,
              excludedCounts: { unverified: 0, preview: 0, missing: 0 },
              cohortStats: { count: 6, median: "4.35", q3: "4.5" },
            }),
          );
        case "/connected/screens?schema=2":
          return jsonReply({ screens: [saved] });
        case "/signal/api/snapshot?format=2":
          return jsonReply(format2With());
        case "/connected/signal-linked":
          return jsonReply({ linked: [{ name: "Tessaly Telecom", libraryKey: "id:tessaly" }] });
        case "/connected/library":
          return jsonReply({ catalogue: { real: [] }, workspace: { runs: {} } });
      }
    });
    const request = {
      sourceRef: saved.id,
      operationId: "screen-operation",
      expectedSourceRevision: saved.revisionToken,
      subjectIssuerId: "D",
      memberChoices: order.map((issuerId) => ({ issuerId, instrumentIds: [] })),
      returnContext,
    };
    // jsdom cannot leave the document. Use the production handoff's navigation callback.
    changePage(originatingRoute);
    expect(
      await createSurfaceSelection(
        flags,
        () =>
          host === "coverage"
            ? { kind: "coverage", request }
            : { kind: "chooser", issuerId: "id:" + issuerId, returnContext },
        changePage,
      ),
    ).toBe(true);
    const iqUrl = "/iq?selectionRef=" + ref;
    expect(address()).toBe(iqUrl);
    const iq = await mount(iqUrl);
    const returnButton = await screen.findByRole("button", { name: "Return" });
    expect(screen.getByText(/Returned from a linked view/u)).toBeVisible();
    expect(iq.container).not.toHaveTextContent(/4\.35|4\.5x|Issuer [A-F]|Tessaly Telecom/u);
    const push = vi.spyOn(window.history, "pushState");
    await click(returnButton);
    const returned = new URL(originatingRoute, location.origin);
    returned.searchParams.set("returnSelectionRef", ref);
    const destination = returned.pathname + returned.search + returned.hash;
    expect(push).toHaveBeenCalledWith(null, "", destination);

    if (host === "coverage") {
      const table = within(await screen.findByRole("table", { name: "Monitor Summary Table" }));
      await waitFor(() => {
        expect(address()).toBe(originatingRoute);
      });
      expect(table.getAllByRole("row").flatMap(({ dataset }) => dataset.returnRow ?? [])).toEqual(
        order,
      );
      expect(
        table
          .getAllByRole("checkbox", { checked: true })
          .map((box) => box.closest("tr")?.dataset.returnRow),
      ).toEqual(["D", "F", "C"]);
      expect(document.activeElement).toHaveAttribute("data-return-row", "F");
      expect(table.getByText("4.35x")).toBeVisible();
    } else {
      const action = await screen.findByRole("button", { name: "Ask in IQ" });
      await waitFor(() => expect(action).toHaveFocus());
      expect(action.closest("[data-return-row]")).toHaveAttribute(
        "data-return-row",
        focusTarget.rowId,
      );
      if (host === "signal")
        expect(screen.getByRole("heading", { level: 1, name: "Tessaly Telecom" })).toBeVisible();
      expect(address()).toBe(originatingRoute);
    }
    const actions = iqActions(fetchMock);
    const selectionBody =
      host === "coverage"
        ? request
        : {
            operationId: "chooser-operation",
            sourceRef: "chooser-ref",
            subjectIssuerId: issuerId,
            memberChoices: [{ issuerId, instrumentIds: [] }],
            returnContext,
          };
    const created = { method: "POST", path: SELECTIONS + "/create", body: selectionBody };
    const returnedRef = {
      method: "POST",
      path: SELECTIONS + "/return",
      body: { selectionRef: ref },
    };
    expect(actions).toContainEqual(created);
    expect(actions.filter(({ path }) => path === returnedRef.path)).toEqual([
      returnedRef,
      returnedRef,
    ]);
    expect(actions.every(({ path }) => path.startsWith(SELECTIONS + "/"))).toBe(true);
  },
);
