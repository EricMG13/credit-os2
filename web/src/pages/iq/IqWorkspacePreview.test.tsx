import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { IqChat } from "./IqChat";
import {
  installIqTestCleanup,
  jsonReply,
  makeMessage,
  makeSession,
  mockFetch,
  parseRequestBody,
  pendingResponse,
  TEST_SID,
  urlOf,
} from "./iqTestHelpers";
import type { SelectionChangedReply, WorkspaceFlagsReply } from "./selectionTypes";

installIqTestCleanup();

const flags: WorkspaceFlagsReply = {
  workspacePreview: true,
  previewSendEnabled: false,
  selectionWritesEnabled: false,
  activeModel: {
    id: "copilot-luna-xhigh",
    label: "Luna · Extra high",
    vendor: "OpenAI",
    family: "GPT-6 Luna",
    route: "via Copilot",
    thinking: "Extra high",
  },
  catalogAlternatives: [],
};

test("private preview gates send and rolls back to current IQ", async () => {
  mockFetch(() => jsonReply({ starters: [], sessions: [] }));
  const { rerender } = await mount(<IqChat flags={flags} />);
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  expect(screen.getByRole("button", { name: flags.activeModel.label })).toBeVisible();
  await flush(() => {
    rerender(<IqChat flags={{ ...flags, workspacePreview: false }} />);
  });
  expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: flags.activeModel.label })).toBeNull();
});

test("O-04 resolves from the body and focuses the unavailable heading", async () => {
  mockFetch((url, init) => {
    if (!urlOf(url).includes("/selections/")) return jsonReply({ starters: [], sessions: [] });
    expect(urlOf(url)).toBe("/connected/iq/selections/resolve");
    expect(init?.body).toBe('{"selectionRef":"opaque"}');
    return jsonReply({ error: "not_found", message: "Not found." }, 404);
  });
  const { container } = await mount(<IqChat flags={flags} selectionRef="opaque" />);
  expect(await screen.findByRole("heading", { name: "Unavailable" })).toHaveFocus();
  expect(container.querySelector("h1 + a")).toHaveTextContent("Open research workspace");
});

const taskData = { chains: [], drafts: [], queries: [] };
const EMPTY = { sessions: [], starters: [], notes: [], ...taskData };
const sessionServer =
  (session: ReturnType<typeof makeSession>): typeof fetch =>
  (url) => {
    const path = urlOf(url);
    if (path.includes("/events")) return pendingResponse();
    return jsonReply(path.endsWith(TEST_SID) ? session : EMPTY);
  };
const action = (name: string) => screen.getByRole("button", { name });
function flush<T>(perform: () => T) {
  return act(async () => Promise.resolve(perform()));
}
const mount = (page: Parameters<typeof render>[0]) => flush(() => render(page));
const press = (name: string) =>
  flush(() => {
    const button = action(name);
    button.focus();
    fireEvent.click(button);
  });

test("compact IQ rail shows active work and Ctrl+K focuses the filter", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(min-width: 1280px)",
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  mockFetch(sessionServer(makeSession({ title: "North review" })));
  await mount(<IqChat flags={flags} sessionId={TEST_SID} />);
  expect(action("Expand research navigation")).toHaveTextContent("IQ");
  expect(screen.getByRole("link", { name: "New research" })).toBeVisible();
  const active = screen.getByRole("link", { name: "North review" });
  expect(active).toHaveAttribute("aria-current", "page");
  await flush(() => fireEvent.keyDown(document, { key: "k", ctrlKey: true }));
  expect(screen.getByRole("searchbox", { name: "Search research" })).toHaveFocus();
});

test("Note, Evidence and Tasks open directly and Escape preserves the question", async () => {
  const messages = [
    makeMessage({ cites: [{ source: "Filing", run: null, asOf: null, fileId: null }] }),
  ];
  const item = { id: 4, position: 1, topicIds: [], acceptPrivate: false, createdAt: "" };
  const queued = {
    paused: false,
    pauseCause: null,
    items: [{ ...item, body: "Check leverage" }],
  };
  mockFetch(sessionServer(makeSession({ messages, queued })));
  await mount(<IqChat flags={flags} sessionId={TEST_SID} />);
  const question = screen.getByRole<HTMLTextAreaElement>("textbox");
  await flush(() => fireEvent.change(question, { target: { value: "Keep this question" } }));
  question.setSelectionRange(4, 8);
  expect(screen.queryByRole("region", { name: "Work area" })).toBeNull();
  const objects = { Note: "No note selected.", Evidence: "Filing", Tasks: "Check leverage" };
  for (const [name, content] of Object.entries(objects)) {
    await press(name);
    const work = within(screen.getByRole("region", { name: "Work area" }));
    expect(work.getByText(content)).toBeVisible();
    fireEvent.keyDown(work.getByRole("heading", { name }), { key: "Escape" });
    expect(action(name)).toHaveFocus();
    expect(question).toHaveValue("Keep this question");
    expect([question.selectionStart, question.selectionEnd]).toEqual([4, 8]);
  }
});

test("IF-44 requires an explicit choice and sends the exact refresh capability", async () => {
  const changed: SelectionChangedReply = {
    selectionRef: "opaque",
    selectionVersion: 2,
    outcome: "changed",
    summary: {
      subjectIssuerId: "north",
      metric: "Leverage",
      periodKind: "Fiscal year",
      cutOff: "2026-12-20",
      members: [{ issuerId: "north", displayName: "North Credit", instrumentIds: ["Bond 2029"] }],
    },
    offers: ["usePinned", "refresh", "return"],
    viewRevisionRef: "view-3",
    refreshOperationId: "refresh-3",
  };
  const refresh = vi.fn();
  const navigate = vi.fn();
  mockFetch((url, init) => {
    const path = urlOf(url);
    if (path.endsWith("/resolve")) return jsonReply(changed);
    if (path.endsWith("/refresh")) {
      refresh(parseRequestBody(init));
      return jsonReply({ ...changed, outcome: "ready", selectionVersion: 3 });
    }
    if (path.endsWith("/return"))
      return jsonReply({ returnView: { originatingRoute: "/coverage" } });
    return jsonReply(EMPTY);
  });
  const writable = { ...flags, selectionWritesEnabled: true };
  await mount(<IqChat flags={writable} selectionRef="opaque" navigate={navigate} />);
  expect(screen.getByText("North Credit · Bond 2029")).toBeVisible();
  expect(action("Use pinned")).toHaveAttribute("aria-pressed", "false");
  for (const name of ["Refresh", "Return"]) expect(action(name)).toBeEnabled();
  await press("Use pinned");
  expect(action("Use pinned")).toHaveAttribute("aria-pressed", "true");
  expect(refresh).not.toHaveBeenCalled();
  await press("Refresh");
  expect(refresh).toHaveBeenCalledWith({
    selectionRef: "opaque",
    operationId: "refresh-3",
    expectedSelectionVersion: 2,
    expectedViewRevision: "view-3",
  });
  await press("Return");
  expect(navigate).toHaveBeenCalledWith("/coverage");
});

test("O-10 renders the unsaved-view message without creating a selection", async () => {
  mockFetch(() => jsonReply(EMPTY));
  const request = { sourceRef: "view", operationId: "op", memberChoices: [] };
  await mount(<IqChat flags={flags} savedView={{ request }} />);
  expect(screen.getByText("Save this view before creating a selection.")).toBeVisible();
  expect(fetch).not.toHaveBeenCalledWith("/connected/iq/selections/create", expect.anything());
});

test("IF-104 distinguishes matching names and leaves missing context blank", async () => {
  const issuer = { displayName: "North", instruments: [] };
  const entries = ["UK", "US"].map((distinguisher) => ({
    issuerId: distinguisher,
    distinguisher,
    ...issuer,
  }));
  mockFetch((url) => {
    if (urlOf(url).endsWith("/resolve"))
      return jsonReply({
        selectionRef: "opaque",
        selectionVersion: 1,
        outcome: "needsIndependentSelection",
        pickerContext: { metric: "Leverage" },
      });
    if (urlOf(url).endsWith("/chooser")) return jsonReply({ entries });
    return jsonReply(EMPTY);
  });
  await mount(<IqChat flags={flags} selectionRef="opaque" />);
  await press("Choose an independent selection");
  const picker = within(screen.getByRole("dialog"));
  for (const name of ["North · UK", "North · US"])
    expect(picker.getByRole("group", { name })).toBeVisible();
  expect(picker.getByText("Leverage")).toBeVisible();
  expect(picker.getByText("Currency").nextElementSibling).toBeEmptyDOMElement();
});
