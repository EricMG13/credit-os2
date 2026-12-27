import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { CleanShell } from "../../clean-sheet/CleanShell";
import { IqChat as ResearchRoute } from "../connected/connectedRoutes";
import { sendMessage } from "./api";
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
  expect(
    within(screen.getByRole("region", { name: "Composer" })).getByText(
      "Sending is disabled in this preview.",
    ),
  ).toHaveAttribute("role", "status");
  await screen.findByRole("button", { name: "Ask a question" });
  await press("Ask a question");
  expect(question()).toHaveFocus();
  await flush(() => {
    rerender(<IqChat flags={{ ...flags, workspacePreview: false }} />);
  });
  expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: flags.activeModel.label })).toBeNull();
  expect(screen.queryByText("Sending is disabled in this preview.")).toBeNull();
  await press("Inspector");
  expect(action("Close inspector")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Close panel" })).toBeNull();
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

test("shows the selected model and groups disabled alternatives by their host reason", async () => {
  mockFetch(() => jsonReply(EMPTY));
  const catalogAlternatives = ["Sol Medium", "Sol High", "Opus Medium", "Opus High"].map(
    (label) => ({
      id: label,
      label,
      vendor: label.startsWith("Sol") ? "OpenAI" : "Anthropic",
      route: "via Copilot",
      disabledReason: "Admin approval required" as const,
    }),
  );
  await mount(<IqChat flags={{ ...flags, catalogAlternatives }} />);
  await press(flags.activeModel.label);
  const model = within(screen.getByRole("dialog", { name: "Model selector" }));
  expect(model.getByText("GPT-6 Luna")).toBeVisible();
  expect(model.getByText("OpenAI via Copilot · Extra high thinking")).toBeVisible();
  expect(model.getAllByText("Requires admin approval")).toHaveLength(1);
  for (const { label } of catalogAlternatives)
    expect(model.getByText(label)).toHaveAttribute("aria-disabled", "true");
});

test("compact IQ rail shows active work and Ctrl+K focuses the filter", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(min-width: 1280px)",
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  mockFetch(sessionServer(makeSession({ title: "North review" })));
  await mount(<IqChat flags={flags} sessionId={TEST_SID} />);
  expect(screen.getByRole("progressbar", { name: "Budget used 0%" })).toBeVisible();
  expect(action("Expand research navigation")).toHaveAttribute(
    "title",
    "Expand research navigation",
  );
  expect(action("Expand research navigation")).not.toHaveTextContent("IQ");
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
    expect(work.getAllByRole("button", { name: /close|return to conversation/i })).toEqual([
      work.getByRole("button", { name: "Close panel" }),
    ]);
    if (name === "Note") await press("Close panel");
    else
      await flush(() => fireEvent.keyDown(work.getByRole("heading", { name }), { key: "Escape" }));
    expect(action(name)).toHaveFocus();
    expect(question).toHaveValue("Keep this question");
    expect([question.selectionStart, question.selectionEnd]).toEqual([4, 8]);
  }
});

test("returns focus to the work area when closing navigation on a narrow screen", async () => {
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  mockFetch(() => jsonReply(EMPTY));
  await mount(<IqChat flags={flags} />);
  await press("Evidence");
  const heading = () => screen.getByRole("heading", { name: "Evidence" });
  expect(heading()).toHaveFocus();
  await flush(() => fireEvent.keyDown(heading(), { key: "k", metaKey: true }));
  expect(screen.getByRole("searchbox", { name: "Search research" })).toHaveFocus();
  await press("Collapse research navigation");
  expect(heading()).toHaveFocus();
  await press("Close panel");
  expect(action("Evidence")).toHaveFocus();
});

test("IF-44 requires an explicit choice and sends the exact refresh capability", async () => {
  const selectionRef = "a".repeat(43);
  const changed: SelectionChangedReply = {
    selectionRef,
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
  await mount(<IqChat flags={writable} selectionRef={selectionRef} navigate={navigate} />);
  expect(screen.getByText("North Credit · Bond 2029")).toBeVisible();
  expect(action("Use pinned")).toHaveAttribute("aria-pressed", "false");
  for (const name of ["Refresh", "Return"]) expect(action(name)).toBeEnabled();
  await press("Use pinned");
  expect(action("Use pinned")).toHaveAttribute("aria-pressed", "true");
  expect(refresh).not.toHaveBeenCalled();
  await press("Refresh");
  expect(refresh).toHaveBeenCalledWith({
    selectionRef,
    operationId: "refresh-3",
    expectedSelectionVersion: 2,
    expectedViewRevision: "view-3",
  });
  await press("Return");
  expect(navigate).toHaveBeenCalledWith(`/coverage?returnSelectionRef=${selectionRef}`);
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

const sessionPath = `/connected/iq/sessions/${TEST_SID}`;
const messagePath = `${sessionPath}/messages`;
const allowed = { ...flags, previewSendEnabled: true };
const binding = { selectionRef: "opaque", selectionVersion: 2 };
const changed: SelectionChangedReply = {
  ...binding,
  outcome: "changed",
  summary: {
    subjectIssuerId: "north",
    metric: "Leverage",
    periodKind: "Fiscal year",
    cutOff: "2026-12-21",
    members: [{ issuerId: "north", displayName: "North Credit", instrumentIds: [] }],
  },
  offers: ["usePinned", "refresh", "return"],
  viewRevisionRef: "view",
};
const starterItem = { text: "Review liquidity", basisKind: "list", starterHandle: "starter" };
const question = () => screen.getByRole("textbox", { name: "Question" });
const typeQuestion = (value: string) =>
  flush(() => fireEvent.change(question(), { target: { value } }));
const postBodies = (path: string) =>
  vi
    .mocked(fetch)
    .mock.calls.filter(([url, init]) => urlOf(url) === path && init?.method === "POST")
    .map(([, init]) => parseRequestBody(init));

test("reloads a cause-free refusal receipt and can send a later turn", async () => {
  const receipt = { id: 9, state: "refused", message: "Couldn’t send" } as const;
  const answer = makeMessage({ body: "Prior answer" });
  const unexpectedMessage = "Rejected material from a malformed response";
  const server = sessionServer(makeSession({ messages: [answer, receipt] }));
  mockFetch((url, init) => {
    const path = urlOf(url);
    if (path === sessionPath)
      return jsonReply({
        ...makeSession(),
        messages: [answer, { ...receipt, message: unexpectedMessage }],
      });
    if (path === messagePath) return jsonReply({ rev: 2, messageId: 11, lastSeq: 2 }, 202);
    if (path.includes("/events?after=1&"))
      return jsonReply({
        events: [{ seq: 2, messageId: 9, kind: "state", body: JSON.stringify(receipt) }],
        lastSeq: 2,
        more: false,
      });
    return server(url, init);
  });
  await mount(<IqChat flags={allowed} sessionId={TEST_SID} />);
  expect(screen.getByText("Prior answer")).toBeVisible();
  const list = within(screen.getByRole("list", { name: "Messages" }));
  const status = list.getByText(/^Couldn’t send$/);
  expect(status).toHaveAttribute("role", "status");
  expect(status).toHaveAttribute("aria-live", "polite");
  expect(screen.queryByText("OK")).toBeNull();
  expect(list.queryByText(unexpectedMessage)).toBeNull();
  expect(list.getByText("IQ")).toBeVisible();
  await typeQuestion("A separate question");
  await press("Send");
  expect(postBodies(messagePath)).toEqual([
    {
      rev: 1,
      text: "A separate question",
      operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
    },
  ]);
});

function withStarter(next: typeof fetch): typeof fetch {
  return (url, init) => {
    const path = urlOf(url);
    if (path.endsWith("/starters")) return jsonReply({ starters: [starterItem] });
    if (path.endsWith("/starters/activate")) return jsonReply({ starterHandle: "starter" });
    if (path.endsWith("/sessions") && init?.method === "POST") return jsonReply(makeSession(), 201);
    return next(url, init);
  };
}

test.each(["accepted", "warning", "transient"])(
  "retains pinned selection and consumes the starter after first-send %s",
  async (first) => {
    let sessionId: string | undefined;
    let rejected = false;
    const server = sessionServer(makeSession({ rev: 2 }));
    mockFetch(
      withStarter((url, init) => {
        const path = urlOf(url);
        if (path.endsWith("/selections/resolve")) return jsonReply(changed);
        if (path === messagePath) {
          if (first !== "accepted" && !rejected) {
            rejected = true;
            return first === "warning"
              ? jsonReply({ error: "private_figure_warning", matchedCount: 1 }, 409)
              : jsonReply({ error: "request_failed" }, 503);
          }
          return jsonReply({ rev: 2, messageId: 6, lastSeq: 2 }, 202);
        }
        if (path === `${sessionPath}/queue`)
          return jsonReply({ queue: { items: [], paused: false, pauseCause: null } }, 201);
        return server(url, init);
      }),
    );
    const navigate = (path: string) => {
      sessionId = path.split("/").at(-1);
    };
    const page = () => (
      <IqChat
        flags={allowed}
        selectionRef={sessionId ? undefined : "opaque"}
        sessionId={sessionId}
        navigate={navigate}
      />
    );
    const { rerender } = await mount(page());
    await press("Use pinned");
    await press(starterItem.text);
    await typeQuestion("Review liquidity and debt");
    await press("Send");
    expect(sessionId).toBe(TEST_SID);
    await flush(() => {
      rerender(page());
    });
    expect(action("Use pinned")).toHaveAttribute("aria-pressed", "true");
    if (first === "warning") await press("Send anyway");
    if (first === "transient") await press("Send");
    const firstPost = {
      rev: 1,
      text: "Review liquidity and debt",
      ...binding,
      starterHandle: "starter",
      operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
    };
    expect(postBodies(messagePath)).toEqual([
      firstPost,
      ...(first === "accepted"
        ? []
        : [
            {
              ...firstPost,
              ...(first === "warning" ? { acknowledgePrivateWarning: true } : {}),
            },
          ]),
    ]);
    const [initial, retried] = postBodies(messagePath) as { operationId: string }[];
    if (first === "warning") expect(retried?.operationId).not.toBe(initial?.operationId);
    if (first === "transient") expect(retried?.operationId).toBe(initial?.operationId);
    await typeQuestion("Follow-up");
    await press("Queue");
    expect(postBodies(`${sessionPath}/queue`)).toEqual([
      { text: "Follow-up", topicIds: [], ...binding },
    ]);
  },
);

test("serializes the complete send binding in the POST body", async () => {
  mockFetch(() => jsonReply({ rev: 2, messageId: 9, lastSeq: 2 }, 202));
  const body = { rev: 1, text: "Review debt", ...binding, starterHandle: "starter" };
  await sendMessage(TEST_SID, body);
  expect(postBodies(messagePath)).toEqual([body]);
});

test("consumes a starter on queue admission and omits it from the next queued question", async () => {
  const queuePath = `${sessionPath}/queue`;
  const queue = { items: [], paused: false, pauseCause: null };
  const running = makeSession({
    rev: 2,
    capabilities: { queue: true, memory: true, fork: false },
    messages: [makeMessage({ draft: true, state: "streaming" })],
    queued: queue,
  });
  const server = sessionServer(running);
  mockFetch(
    withStarter((url, init) => {
      const path = urlOf(url);
      if (path === messagePath)
        return jsonReply({ error: "revision_conflict", current: running }, 409);
      if (path === queuePath) return jsonReply({ queue }, 201);
      return server(url, init);
    }),
  );
  await mount(<IqChat flags={allowed} navigate={vi.fn()} />);
  await press(starterItem.text);
  await press("Send");
  await press("Queue");
  await typeQuestion("Follow-up");
  await press("Queue");
  expect(postBodies(queuePath)).toEqual([
    { text: starterItem.text, topicIds: [], starterHandle: "starter" },
    { text: "Follow-up", topicIds: [] },
  ]);
});

test.each([
  [undefined, 409],
  ["opaque", 409],
  [undefined, 503],
  ["opaque", 0],
] as const)("retries workspace flags before opening IQ (%s, %i)", async (selectionRef, status) => {
  await ResearchRoute.ask();
  const flagsPath = "/connected/iq/workspace-flags";
  let calls = 0;
  mockFetch((url) => {
    if (urlOf(url) === flagsPath) {
      calls += 1;
      if (calls > 1) return jsonReply(flags);
      if (status === 0) return Promise.reject(new TypeError("Failed to fetch"));
      return jsonReply({ error: "library_unavailable" }, status);
    }
    if (urlOf(url).endsWith("/resolve")) return jsonReply({ ...changed, outcome: "ready" });
    return jsonReply(EMPTY);
  });
  await mount(<ResearchRoute selectionRef={selectionRef} />);
  expect(screen.getByRole("alert")).toHaveTextContent("The library cannot be read right now.");
  expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Unavailable" })).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(1);
  await press("Retry");
  expect(calls).toBe(2);
  expect(action("Send")).toBeDisabled();
  expect(postBodies("/connected/iq/selections/resolve")).toEqual(
    selectionRef ? [{ selectionRef }] : [],
  );
});

test("isolates Cmd+K inside IQ and leaves an open dialog in control", async () => {
  mockFetch(() => jsonReply(EMPTY));
  const { container } = await mount(
    <CleanShell current="iq">
      <IqChat flags={flags} />
      <div role="dialog" aria-label="Test dialog" hidden>
        <button type="button">Dialog control</button>
      </div>
    </CleanShell>,
  );
  await flush(() => fireEvent.keyDown(question(), { key: "k", metaKey: true }));
  expect(screen.getByRole("searchbox", { name: "Search research" })).toHaveFocus();
  expect(screen.queryByRole("dialog")).toBeNull();
  const dialog = container.querySelector<HTMLElement>('[aria-label="Test dialog"]');
  if (!dialog) throw new Error("Missing test dialog");
  dialog.hidden = false;
  const control = within(dialog).getByRole("button");
  await flush(() => {
    control.focus();
    fireEvent.keyDown(control, { key: "k", metaKey: true });
  });
  expect(control).toHaveFocus();
  expect(screen.queryByRole("dialog", { name: "Command palette" })).toBeNull();
});

test("stacks expanded rail actions and returns focus on collapse", async () => {
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  mockFetch(() => jsonReply(EMPTY));
  await mount(<IqChat flags={flags} />);
  expect(screen.queryByRole("button", { name: "Research navigation" })).toBeNull();
  const close = action("Collapse research navigation");
  expect(close.parentElement).toHaveClass("flex-col");
  expect(close.parentElement).toContainElement(screen.getByRole("link", { name: "New research" }));
  await press("Collapse research navigation");
  expect(action("Expand research navigation")).toHaveFocus();
  expect(screen.queryByRole("button", { name: "Research navigation" })).toBeNull();
  expect(screen.queryByRole("searchbox", { name: "Search research" })).toBeNull();
});

test("starts the note flow from the welcome screen without a selected note", async () => {
  mockFetch(() => jsonReply(EMPTY));
  await mount(<IqChat flags={flags} />);
  await press("Start a note");
  expect(screen.getByRole("tab", { name: "Note", selected: true })).toBeVisible();
  expect(await screen.findByRole("heading", { name: "Note editor" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Work area" })).toBeNull();
});

test("edits missing picker fields and retries a debounced issuer search", async () => {
  let tries = 0;
  mockFetch((url) => {
    const path = urlOf(url);
    if (path.endsWith("/resolve"))
      return jsonReply({
        selectionRef: "opaque",
        selectionVersion: 2,
        outcome: "needsIndependentSelection",
      });
    if (path.endsWith("/chooser")) {
      tries += 1;
      if (tries === 2) return jsonReply({ error: "not_found" }, 404);
      return jsonReply({
        operationId: "op",
        chooserRef: "chooser",
        more: true,
        entries: [{ issuerId: "north", displayName: "North Credit", instruments: [] }],
      });
    }
    if (path.endsWith("/create")) return jsonReply({ ...changed, outcome: "ready" });
    return jsonReply(EMPTY);
  });
  await mount(<IqChat flags={{ ...flags, selectionWritesEnabled: true }} selectionRef="opaque" />);
  await press("Choose an independent selection");
  const issuer = () => action("Issuer");
  expect(issuer()).toBeDisabled();
  const search = screen.getByRole("textbox", { name: "Search issuers" });
  await flush(() => {
    fireEvent.change(search, { target: { value: "Nor" } });
    fireEvent.change(search, { target: { value: "North" } });
  });
  expect(tries).toBe(1);
  await screen.findByRole("button", { name: "Retry" });
  await press("Retry");
  expect(postBodies("/connected/iq/selections/chooser")).toEqual([
    { query: "" },
    { query: "North" },
    { query: "North" },
  ]);
  expect(screen.getByText("Refine your search to see more issuers.")).toBeVisible();
  const values = { Metric: "Leverage", Period: "Fiscal year", "Cut-off": "2026-12-21" };
  for (const [label, value] of Object.entries(values)) {
    expect(issuer()).toBeDisabled();
    const field = screen.getByRole("textbox", { name: label });
    expect(field).toHaveValue("");
    fireEvent.change(field, { target: { value } });
  }
  expect(issuer()).toBeEnabled();
  await press("Issuer");
  expect(postBodies("/connected/iq/selections/create")).toEqual([
    {
      operationId: "op",
      sourceRef: "chooser",
      continuesRef: "opaque",
      subjectIssuerId: "north",
      memberChoices: [{ issuerId: "north", instrumentIds: [] }],
      metric: "Leverage",
      periodKind: "Fiscal year",
      cutOff: "2026-12-21",
    },
  ]);
});

test.each(["send", "queue"] as const)(
  "opens BlankPicker on HTTP 409 needsIndependentSelection from %s",
  async (mode) => {
    const needsPicker = {
      selectionRef: "needs-ref",
      selectionVersion: 2,
      outcome: "needsIndependentSelection",
      pickerContext: { metric: "Leverage" },
    };
    const running = makeSession({
      rev: 1,
      capabilities: { queue: true, memory: true, fork: false },
      messages: mode === "queue" ? [makeMessage({ draft: true, state: "streaming" })] : [],
      queued: mode === "queue" ? { items: [], paused: false, pauseCause: null } : undefined,
    });
    const server = sessionServer(running);
    mockFetch((url, init) => {
      const path = urlOf(url);
      if (path === messagePath && mode === "send") return jsonReply(needsPicker, 409);
      if (path === `${sessionPath}/queue` && mode === "queue") return jsonReply(needsPicker, 409);
      if (path.endsWith("/chooser")) return jsonReply({ entries: [] });
      return server(url, init);
    });
    await mount(<IqChat flags={allowed} sessionId={TEST_SID} />);
    await typeQuestion("Compare leverage");
    await press(mode === "send" ? "Send" : "Queue");
    const picker = await screen.findByRole("dialog", { name: "Choose an independent selection" });
    expect(picker).toBeVisible();
    expect(within(picker).getByText("Leverage")).toBeVisible();
  },
);

test("hides Return for chooser-only selections and preserves workspace on Return 404", async () => {
  let canReturn = false;
  mockFetch((url) => {
    const path = urlOf(url);
    if (path.endsWith("/selections/resolve"))
      return jsonReply({ ...changed, outcome: "ready", canReturn });
    if (path.endsWith("/selections/return"))
      return jsonReply({ error: "not_found", message: "Missing return view." }, 404);
    return jsonReply(EMPTY);
  });
  const first = await mount(<IqChat flags={flags} selectionRef="opaque" />);
  expect(await screen.findByText("North Credit")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Return" })).toBeNull();
  first.unmount();

  canReturn = true;
  await mount(<IqChat flags={flags} selectionRef="saved-ref" />);
  expect(await screen.findByText("North Credit")).toBeVisible();
  await press("Return");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The library cannot be read right now.",
  );
  expect(screen.queryByRole("heading", { name: "Unavailable" })).toBeNull();
  expect(screen.getByText("North Credit")).toBeVisible();
});

const legacyEmpty: typeof fetch = (url) => {
  const path = urlOf(url);
  if (path.startsWith("/connected/iq/topics")) return jsonReply({ issuers: [] });
  if (path === "/connected/watchlists") return jsonReply({ watchlists: [] });
  return jsonReply(EMPTY);
};

test("does not fetch starters when workspacePreview is false", async () => {
  mockFetch(legacyEmpty);
  await mount(<IqChat flags={{ ...flags, workspacePreview: false }} />);
  await screen.findByRole("heading", { name: "What are you researching?" });
  const starterCalls = vi
    .mocked(fetch)
    .mock.calls.filter(([url]) => urlOf(url).endsWith("/connected/iq/starters"));
  expect(starterCalls).toEqual([]);
});

test("readOnly ResearchRoute renders without fetching workspace flags", async () => {
  await ResearchRoute.ask();
  mockFetch(legacyEmpty);
  await mount(<ResearchRoute readOnly />);
  await screen.findByRole("heading", { name: "What are you researching?" });
  const calls = vi.mocked(fetch).mock.calls.map(([url]) => urlOf(url));
  expect(calls.some((url) => url.endsWith("/connected/iq/workspace-flags"))).toBe(false);
  expect(calls.some((url) => url.endsWith("/connected/iq/starters"))).toBe(false);
});
