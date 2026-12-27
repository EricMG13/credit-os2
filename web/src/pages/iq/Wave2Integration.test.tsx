import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { CleanShell } from "../../clean-sheet/CleanShell";
import { ConnectedApp } from "../connected/ConnectedApp";
import type { Note } from "../connected/api/notesApi";
import { IqChat as ResearchRoute } from "../connected/connectedRoutes";
import { IqChat } from "./IqChat";
import {
  installIqTestCleanup,
  jsonReply,
  makeDeferred,
  makeMessage,
  makeSession,
  mockFetch,
  parseRequestBody,
  pendingResponse,
  TEST_SID,
  urlOf,
} from "./iqTestHelpers";
import { getItems, resetKeepQueueForTests, setKeepQueueActor } from "./modes/keepQueue";
import type { WorkspaceFlagsReply } from "./selectionTypes";

installIqTestCleanup();
beforeEach(() => {
  setKeepQueueActor(3);
});
afterEach(() => {
  resetKeepQueueForTests();
  window.history.replaceState(null, "", "/");
});

const NOTES = "/connected/iq/notes";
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
const empty = { sessions: [], notes: [], starters: [], chains: [], drafts: [], queries: [] };
const draft = (id: number, over?: Partial<Note>): Note => ({
  id,
  title: `Draft ${String(id)}`,
  text: `Prose for draft ${String(id)}.`,
  status: "draft",
  mnpi_label: "private",
  rev: 1,
  supersedes_id: null,
  snapshot_revision_id: null,
  snapshot_html_sha256: null,
  ...over,
});
const flush = <T,>(work: () => T) => act(async () => Promise.resolve(work()));
const mount = (page: Parameters<typeof render>[0]) => flush(() => render(page));
const button = (name: string) => screen.getByRole("button", { name });
const click = (element: HTMLElement | undefined) =>
  flush(() => {
    if (!element) throw new Error("Expected a clickable control.");
    element.focus();
    fireEvent.click(element);
  });
const noteUrl = (id: number) => `/iq?mode=note&noteId=${String(id)}`;
const setNoteUrl = (id: number) => {
  window.history.replaceState(null, "", noteUrl(id));
};
const postBodies = (path: string, fetchMock = vi.mocked(fetch)) =>
  fetchMock.mock.calls
    .filter(([url, init]) => urlOf(url) === path && init?.method === "POST")
    .map(([, init]) => parseRequestBody(init));
const operation = (body: unknown) => {
  const { operation_id } = body as { operation_id: string };
  expect(operation_id).toMatch(/^[0-9a-f-]{36}$/u);
  return operation_id;
};

test("opens the exact issuer draft from the noteId URL", async () => {
  setNoteUrl(42);
  mockFetch((url) =>
    urlOf(url) === `${NOTES}/42`
      ? jsonReply(draft(42))
      : jsonReply({ ...empty, notes: [draft(90)] }),
  );
  await mount(<IqChat flags={flags} />);
  expect(screen.getByRole("tab", { name: "Note", selected: true })).toBeVisible();
  expect(await screen.findByDisplayValue("Prose for draft 42.")).toBeVisible();
  expect(fetch).not.toHaveBeenCalledWith(`${NOTES}/90`, expect.anything());
});

test("the command palette links directly to an accessible draft", async () => {
  mockFetch(() => jsonReply({ notes: [draft(42), draft(90, { status: "published" })] }));
  await mount(
    <CleanShell iq current="library">
      Issuer page
    </CleanShell>,
  );
  expect(fetch).not.toHaveBeenCalled();
  await click(button("Search, open command palette"));
  const palette = within(screen.getByRole("dialog", { name: "Command palette" }));
  expect(await palette.findByRole("option", { name: /Draft 42/ })).toHaveAttribute(
    "href",
    noteUrl(42),
  );
  expect(palette.queryByRole("option", { name: /Draft 90/ })).toBeNull();
  expect(vi.mocked(fetch).mock.calls.map(([url]) => urlOf(url))).toEqual([NOTES]);
});

test.each([true, false, undefined, "true"])(
  "honors the server note write flag (%s)",
  async (enabled) => {
    await ResearchRoute.ask();
    const bound = vi.fn<typeof fetch>();
    const navigate = vi.fn();
    const note = draft(42, { session_id: TEST_SID, text: "" });
    bound.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    bound.mockImplementation((_url, init) => {
      const request = parseRequestBody(init) as { operation_id: string };
      return jsonReply({ operation_id: request.operation_id, replayed: true, note });
    });
    mockFetch((url, init) => {
      const path = urlOf(url);
      if (path.endsWith("/workspace-flags"))
        return jsonReply({ ...flags, iqNoteWritesEnabled: enabled });
      if (path === `${NOTES}/bound`) return bound(url, init);
      if (path === `${NOTES}/42`) return jsonReply(note);
      if (path.endsWith(TEST_SID)) return jsonReply(makeSession({ ideaId: 42 }));
      if (path.includes("/events")) return pendingResponse();
      return jsonReply(empty);
    });
    await mount(<ResearchRoute navigate={navigate} />);
    await click(await screen.findByRole("button", { name: "Start a note" }));
    if (enabled !== true) {
      expect(screen.getByRole("tab", { name: "Note", selected: true })).toBeVisible();
      expect(
        await screen.findByText(/Drafting and editing research notes are unavailable/),
      ).toBeVisible();
      expect(bound).not.toHaveBeenCalled();
      return;
    }
    await click(await screen.findByRole("button", { name: "Retry starting note" }));
    const posts = postBodies(`${NOTES}/bound`);
    const operation_id = operation(posts[0]);
    expect(posts).toEqual([{ operation_id }, posts[0]]);
    expect(navigate).toHaveBeenCalledWith(`/iq/s/${TEST_SID}?mode=note&noteId=42`);
    expect(await screen.findByText("Draft 42")).toBeVisible();
    expect(fetch).toHaveBeenCalledWith(`/connected/iq/sessions/${TEST_SID}`, expect.anything());
  },
);

const SECOND_SID = "b".repeat(32);
const answer = "Liquidity is supported by existing cash.";
const source = { source_session_id: TEST_SID, source_message_id: 11, text: answer };
const accountReply = (id: number, local = false) =>
  jsonReply({
    account: {
      id,
      local,
      display_name: `Analyst ${String(id)}`,
      profile_type: "analyst",
      capabilities: { iq_access: true },
    },
  });

test("preserves unsaved draft edits through delayed and same-account profile checks", async () => {
  await ResearchRoute.ask();
  setNoteUrl(5);
  const profile = makeDeferred();
  mockFetch((url) => {
    const path = urlOf(url);
    if (path === "/auth/me") return profile.promise.then((reply) => reply.clone());
    if (path.endsWith("/workspace-flags"))
      return jsonReply({ ...flags, iqNoteWritesEnabled: true });
    if (path === `${NOTES}/5`) return jsonReply(draft(5));
    return jsonReply(empty);
  });
  const read = vi.mocked(fetch);
  const authCalls = () => read.mock.calls.filter(([url]) => urlOf(url) === "/auth/me").length;
  await mount(<ConnectedApp path="/iq" mode="live" />);
  const editor = await screen.findByRole("textbox", { name: "Note text" });
  await flush(() => fireEvent.change(editor, { target: { value: "Unsaved analyst text" } }));
  await flush(() => {
    profile.resolve(accountReply(3, true));
  });
  expect(screen.getByRole("textbox", { name: "Note text" })).toHaveValue("Unsaved analyst text");
  for (const event of ["focus", "visibilitychange", "pageshow"]) {
    const before = authCalls();
    await flush(() =>
      (event === "visibilitychange" ? document : window).dispatchEvent(new Event(event)),
    );
    expect(authCalls()).toBe(before + 1);
    expect(screen.getByRole("textbox", { name: "Note text" })).toBe(editor);
  }
});

test.each([
  { signIn: false, trigger: "focus" },
  { signIn: true, trigger: "focus" },
  { signIn: true, trigger: "draft jump" },
])(
  "preserves unsaved edits on a profile 503 ($trigger, sign-in $signIn)",
  async ({ signIn, trigger }) => {
    await ResearchRoute.ask();
    setNoteUrl(5);
    let status = 200;
    mockFetch((url) => {
      const path = urlOf(url);
      if (path === "/auth/me")
        return status === 200 ? accountReply(3, !signIn) : jsonReply({}, status);
      if (path === "/connected/activity") return jsonReply({ runs: [] });
      if (path === "/connected/reports") return jsonReply({ reports: [] });
      if (path === "/connected/notifications") return jsonReply({ notifications: [] });
      if (path.endsWith("/workspace-flags"))
        return jsonReply({ ...flags, iqNoteWritesEnabled: true });
      if (path === NOTES) return jsonReply({ notes: [draft(6)] });
      if (path === `${NOTES}/5`) return jsonReply(draft(5));
      return jsonReply(empty);
    });
    const read = vi.mocked(fetch);
    const authCalls = () => read.mock.calls.filter(([url]) => urlOf(url) === "/auth/me").length;
    await mount(<ConnectedApp path="/iq" mode="live" signIn={signIn} />);
    const editor = await screen.findByRole("textbox", { name: "Note text" });
    const unsaved = "Only unsaved working text";
    await flush(() => fireEvent.change(editor, { target: { value: unsaved } }));
    if (trigger === "draft jump") {
      await click(button("Search, open command palette"));
      const nextDraft = await screen.findByRole("option", { name: /Draft 6/ });
      status = 503;
      const before = authCalls();
      await click(nextDraft);
      expect(authCalls()).toBeGreaterThanOrEqual(before + 1);
    } else {
      const before = authCalls();
      for (status of [503, 200]) await flush(() => window.dispatchEvent(new Event("focus")));
      expect(authCalls()).toBeGreaterThanOrEqual(before + 2);
    }
    expect(`${location.pathname}${location.search}`).toBe(noteUrl(5));
    expect(screen.getByRole("textbox", { name: "Note text" })).toHaveValue(unsaved);
  },
);

test.each(["focus", "draft jump", "401 focus"])(
  "purges the previous account’s Keep recovery on %s",
  async (trigger) => {
    await ResearchRoute.ask();
    const sessionPath = `/iq/s/${TEST_SID}`;
    window.history.replaceState(null, "", `${sessionPath}?mode=note&noteId=5`);
    const nextProfile = makeDeferred();
    let actor = 3;
    mockFetch((url) => {
      const path = urlOf(url);
      if (path === "/auth/me" && actor === 0) return jsonReply({}, 401);
      if (path === "/auth/me")
        return actor === 4
          ? nextProfile.promise.then((reply) => reply.clone())
          : accountReply(actor);
      if (path === "/connected/activity") return jsonReply({ runs: [] });
      if (path === "/connected/reports") return jsonReply({ reports: [] });
      if (path === "/connected/notifications") return jsonReply({ notifications: [] });
      if (path.endsWith("/workspace-flags"))
        return jsonReply({ ...flags, iqNoteWritesEnabled: true });
      if (path === NOTES) return jsonReply({ notes: [draft(actor === 3 ? 5 : 6)] });
      if (path === `${NOTES}/5` || path.endsWith(TEST_SID)) {
        if (actor === 4) return jsonReply({ error: "not_found" }, 404);
        return path === `${NOTES}/5`
          ? jsonReply(draft(5))
          : jsonReply(makeSession({ ideaId: 5, messages: [makeMessage({ body: answer })] }));
      }
      if (path === `${NOTES}/6`) return jsonReply(draft(6));
      if (path === `${NOTES}/5/keep`)
        return jsonReply(
          { error: "revision_conflict", current_rev: 2, current_text: "Private revision" },
          409,
        );
      if (path.includes("/events")) return pendingResponse();
      return jsonReply(empty);
    });
    await mount(<ConnectedApp path={location.pathname} mode="live" signIn />);
    await screen.findByDisplayValue(draft(5).text);
    await click(screen.getByRole("tab", { name: "Ask" }));
    await click(button("Keep to note"));
    expect(
      within(screen.getByRole("region", { name: "Keep to note" })).getByText(answer),
    ).toBeVisible();

    actor = trigger === "401 focus" ? 0 : 4;
    if (trigger !== "draft jump") {
      await flush(() => {
        window.dispatchEvent(new Event("focus"));
        nextProfile.resolve(accountReply(4));
      });
      expect(screen.queryByText(answer)).toBeNull();
      if (actor === 0) expect(getItems()).toEqual([]);
    }
    if (actor === 0) return;
    await click(button("Search, open command palette"));
    await click(await screen.findByRole("option", { name: /Draft 6/ }));
    if (trigger === "draft jump") {
      expect(location.pathname).toBe(sessionPath);
      await flush(() => {
        nextProfile.resolve(accountReply(4));
      });
    }
    expect(await screen.findByDisplayValue(draft(6).text)).toBeVisible();
    expect(screen.queryByText(answer)).toBeNull();
  },
);

test("reopens the same draft from the command palette after switching to Ask", async () => {
  await ResearchRoute.ask();
  setNoteUrl(5);
  mockFetch((url) => {
    const path = urlOf(url);
    if (path === "/auth/me") return accountReply(3, true);
    if (path.endsWith("/workspace-flags")) return jsonReply(flags);
    if (path === NOTES) return jsonReply({ notes: [draft(5)] });
    if (path === `${NOTES}/5`) return jsonReply(draft(5));
    return jsonReply(empty);
  });
  await mount(<ConnectedApp path="/iq" mode="live" />);
  await screen.findByDisplayValue(draft(5).text);
  await click(screen.getByRole("tab", { name: "Ask" }));
  await click(button("Search, open command palette"));
  await click(await screen.findByRole("option", { name: /Draft 5/ }));
  expect(screen.getByRole("tab", { name: "Note", selected: true })).toBeVisible();
  expect(screen.getByDisplayValue(draft(5).text)).toBeVisible();
});

test.each([false, true])(
  "Keep stays off when either required flag is off (%s)",
  async (preview) => {
    mockFetch((url) => {
      const path = urlOf(url);
      if (path.endsWith(TEST_SID))
        return jsonReply(makeSession({ messages: [makeMessage({ body: answer })] }));
      if (path.includes("/events")) return pendingResponse();
      return jsonReply(empty);
    });
    await mount(
      <IqChat
        sessionId={TEST_SID}
        flags={{ ...flags, workspacePreview: preview }}
        iqNoteWritesEnabled={!preview}
      />,
    );
    expect(screen.getByText(answer)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Keep to note" })).toBeNull();
    expect(postBodies(`${NOTES}/keep`)).toEqual([]);
  },
);

test.each(["committed", "stale", "revoked", "editing", "clean", "refreshing"] as const)(
  "Keep stays tied to the source and destination after switching (%s)",
  async (outcome) => {
    const pending = makeDeferred();
    const refresh = makeDeferred();
    let destination = draft(5);
    const second = draft(6);
    const session1 = makeSession({
      ideaId: 5,
      messages: [
        makeMessage({ id: 11, body: answer }),
        makeMessage({ id: 12, body: "Another answer" }),
      ],
    });
    const session2 = makeSession({ id: SECOND_SID, ideaId: 6 });
    const requests: string[] = [];
    mockFetch((url, init) => {
      const path = urlOf(url);
      if (path === "/auth/me")
        return jsonReply({
          account: { id: 3, display_name: "Analyst", profile_type: "analyst", local: true },
        });
      if (path.endsWith("/workspace-flags"))
        return jsonReply({ ...flags, iqNoteWritesEnabled: true });
      if (path === NOTES) return jsonReply({ notes: [second] });
      if (path === `${NOTES}/5/keep`) {
        if ((parseRequestBody(init) as { source_message_id: number }).source_message_id === 11)
          return pending.promise;
        return jsonReply({ error: "revision_conflict", current_text: answer, current_rev: 4 }, 409);
      }
      if (path === `${NOTES}/5` && init?.method === "PATCH")
        return jsonReply(draft(5, { rev: 3, text: "Manual edit" }));
      if (path === `${NOTES}/keep`) {
        const request = parseRequestBody(init) as { operation_id: string };
        return jsonReply(
          { operation_id: request.operation_id, replayed: false, note: draft(7) },
          201,
        );
      }
      if (path === `${NOTES}/5` || path === `${NOTES}/6`) {
        requests.push(path);
        if (outcome === "refreshing" && destination.rev === 2) return refresh.promise;
        return jsonReply(path.endsWith("/5") ? destination : second);
      }
      if (path.endsWith(TEST_SID)) return jsonReply(session1);
      if (path.endsWith(SECOND_SID)) return jsonReply(session2);
      if (path.includes("/events")) return pendingResponse();
      return jsonReply(empty);
    });
    const page = (sessionId: string) => (
      <IqChat flags={flags} sessionId={sessionId} iqNoteWritesEnabled />
    );
    setNoteUrl(5);
    const fetchMock = vi.mocked(fetch);
    const paletteCase = outcome === "committed" || outcome === "stale";
    if (paletteCase) window.history.replaceState(null, "", `/iq/s/${TEST_SID}?mode=note&noteId=5`);
    const { rerender } = await mount(
      paletteCase ? <ConnectedApp path={location.pathname} mode="live" /> : page(TEST_SID),
    );
    expect(await screen.findByText("Draft 5")).toBeVisible();
    await click(screen.getByRole("tab", { name: "Ask" }));
    await click(screen.getAllByRole("button", { name: "Keep to note" })[0]);
    const requestsToKeep = postBodies(`${NOTES}/5/keep`, fetchMock);
    const operationId = operation(requestsToKeep[0]);
    expect(requestsToKeep).toEqual([{ ...source, expected_rev: 1, operation_id: operationId }]);

    const unsaved = "My unsaved revisions";
    if (outcome === "editing") {
      await click(screen.getByRole("tab", { name: "Note" }));
      await flush(() =>
        fireEvent.change(screen.getByDisplayValue(destination.text), {
          target: { value: unsaved },
        }),
      );
    } else if (paletteCase) {
      await click(button("Search, open command palette"));
      await click(await screen.findByRole("option", { name: /Draft 6/ }));
      expect(location.pathname + location.search).toBe(noteUrl(6));
      expect(await screen.findByDisplayValue(second.text)).toBeVisible();
    } else if (outcome !== "clean" && outcome !== "refreshing") {
      setNoteUrl(6);
      await flush(() => {
        rerender(page(SECOND_SID));
      });
      expect(await screen.findByDisplayValue(second.text)).toBeVisible();
    }
    const requestsBefore = [...requests];
    if (
      outcome === "committed" ||
      outcome === "editing" ||
      outcome === "clean" ||
      outcome === "refreshing"
    ) {
      destination = draft(5, {
        text: answer,
        rev: 2,
        entries: [
          {
            id: 80,
            author_id: 3,
            source_session_id: TEST_SID,
            source_message_id: 11,
            source_label: "private",
            verification_state: "unchecked",
            body: answer,
            created_at: "2026-12-26T12:00:00Z",
          },
        ],
      });
      await flush(() => {
        pending.resolve(
          jsonReply({
            operation_id: operationId,
            replayed: false,
            note: destination,
          }),
        );
      });
      const notice = within(screen.getByRole("region", { name: "Keep to note" }));
      expect(notice.getByRole("status")).toHaveTextContent("Answer kept.");
      if (outcome === "editing") {
        expect(notice.queryByRole("link", { name: "Open draft" })).toBeNull();
      } else {
        expect(notice.getByRole("link", { name: "Open draft" })).toHaveAttribute(
          "href",
          noteUrl(5),
        );
      }
      if (outcome === "refreshing") {
        expect(requests).toEqual([...requestsBefore, `${NOTES}/5`]);
        await click(screen.getAllByRole("button", { name: "Keep to note" })[1]);
        expect(postBodies(`${NOTES}/5/keep`, fetchMock)).toMatchObject([
          { expected_rev: 1, source_message_id: 11 },
          { expected_rev: 2, source_message_id: 12 },
        ]);
        await flush(() => {
          refresh.resolve(jsonReply(destination));
        });
        return;
      }
      if (outcome === "editing") {
        expect(requests).toEqual([...requestsBefore, `${NOTES}/5`]);
        expect(screen.getByDisplayValue(unsaved)).toBeVisible();
        expect(button("Compare with latest")).toBeVisible();
        return;
      }
      if (outcome === "clean") {
        await click(screen.getByRole("tab", { name: "Note" }));
        expect(screen.getByDisplayValue(answer)).toBeVisible();
        expect(screen.getByRole("list", { name: "Kept passages" })).toHaveTextContent(/unchecked/i);
        await flush(() =>
          fireEvent.change(screen.getByDisplayValue(answer), { target: { value: "Manual edit" } }),
        );
        await click(button("Save draft"));
        await click(screen.getByRole("tab", { name: "Ask" }));
        await click(screen.getAllByRole("button", { name: "Keep to note" })[1]);
        expect(postBodies(`${NOTES}/5/keep`, fetchMock)[1]).toMatchObject({
          expected_rev: 3,
          source_message_id: 12,
        });
        return;
      }
    } else if (outcome === "stale") {
      await flush(() => {
        pending.resolve(
          jsonReply(
            {
              error: "revision_conflict",
              current_rev: 5,
              current_text: "Latest saved analysis",
            },
            409,
          ),
        );
      });
      const notice = within(screen.getByRole("region", { name: "Keep to note" }));
      expect(notice.getByRole("alert")).toHaveTextContent("Your answer is still here.");
      expect(notice.getByText(answer)).toBeVisible();
      expect(notice.getByRole("button", { name: "Copy" })).toBeEnabled();
      await click(notice.getByRole("button", { name: "Keep to a new note" }));
      const retries = postBodies(`${NOTES}/keep`, fetchMock);
      const retryId = operation(retries[0]);
      expect(retries).toEqual([{ ...source, operation_id: retryId }]);
      expect(retryId).not.toBe(operationId);
    } else {
      await flush(() => {
        pending.resolve(jsonReply({ error: "not_found" }, 404));
      });
      expect(screen.getByRole("alert")).toHaveTextContent("This answer couldn’t be kept.");
      expect(screen.queryByText(answer)).toBeNull();
    }
    expect(requests).toEqual(requestsBefore);
    expect(screen.getByDisplayValue(second.text)).toBeVisible();
    expect(postBodies(`${NOTES}/6/keep`, fetchMock)).toEqual([]);

    if (outcome === "committed") {
      await click(screen.getByRole("link", { name: "Open draft" }));
      expect(await screen.findByDisplayValue(answer)).toBeVisible();
      expect(screen.getByRole("list", { name: "Kept passages" })).toHaveTextContent(/unchecked/i);
    }
  },
);

test("New research clears the draft destination for the next Keep", async () => {
  setNoteUrl(5);
  const navigate = (path: string) => {
    window.history.pushState(null, "", path);
  };
  mockFetch((url, init) => {
    const path = urlOf(url);
    if (path === NOTES + "/5") return jsonReply(draft(5));
    if (path.endsWith(SECOND_SID))
      return jsonReply(
        makeSession({
          id: SECOND_SID,
          messages: [makeMessage({ id: 11, body: answer })],
        }),
      );
    if (path.includes("/events")) return pendingResponse();
    if (path === NOTES + "/keep")
      return jsonReply({ ...(parseRequestBody(init) as object), replayed: false, note: draft(7) });
    return jsonReply(empty);
  });
  const page = (sessionId?: string) => (
    <IqChat sessionId={sessionId} flags={flags} iqNoteWritesEnabled navigate={navigate} />
  );
  const { rerender } = await mount(page());
  expect(await screen.findByDisplayValue(draft(5).text)).toBeVisible();
  await click(screen.getByRole("tab", { name: "Ask" }));
  await click(screen.getByRole("link", { name: "New research" }));
  expect(location.search).toBe("");
  await click(screen.getByRole("tab", { name: "Note" }));
  expect(await screen.findByRole("button", { name: "Start a bound note" })).toBeVisible();
  await flush(() => {
    rerender(page(SECOND_SID));
  });
  await click(await screen.findByRole("button", { name: "Keep to note" }));
  expect(postBodies(NOTES + "/keep")).toHaveLength(1);
  expect(postBodies(NOTES + "/5/keep")).toEqual([]);
});

const selectionRef = "q".repeat(43);
test.each([
  ["/coverage", `/coverage?returnSelectionRef=${selectionRef}`, 200],
  [
    "/signal#/signal/live/issuer/xp",
    `/signal?returnSelectionRef=${selectionRef}#/signal/live/issuer/xp`,
    200,
  ],
  ["/report/Run#modules/cp-3", `/report/Run?returnSelectionRef=${selectionRef}#modules/cp-3`, 200],
  ["/report/Run#overview", `/report/Run?returnSelectionRef=${selectionRef}#overview`, 200],
  [null, null, 404],
  [null, null, 409],
])(
  "activates the authorized selection return (%s)",
  async (originatingRoute, destination, status) => {
    const navigate = vi.fn();
    mockFetch((url) => {
      const path = urlOf(url);
      if (path.endsWith("/resolve"))
        return jsonReply({
          selectionRef,
          selectionVersion: 1,
          ...(status === 409
            ? {
                outcome: "ready",
                summary: {
                  members: [{ issuerId: "xp", displayName: "Private issuer", instrumentIds: [] }],
                },
              }
            : { outcome: "needsIndependentSelection" }),
        });
      if (path.endsWith("/return"))
        return originatingRoute
          ? jsonReply({ returnView: { originatingRoute }, viewChanged: false })
          : jsonReply({ error: status === 409 ? "library_unavailable" : "not_found" }, status);
      return jsonReply(empty);
    });
    await mount(<IqChat flags={flags} selectionRef={selectionRef} navigate={navigate} />);
    await click(button("Return"));
    expect(postBodies("/connected/iq/selections/return")).toEqual([{ selectionRef }]);
    if (destination) expect(navigate).toHaveBeenCalledExactlyOnceWith(destination);
    else {
      expect(navigate).not.toHaveBeenCalled();
      expect(screen.queryByText("Private issuer")).toBeNull();
      expect(screen.getByRole("heading", { name: "Unavailable" })).toHaveFocus();
    }
  },
);

test("offers the only navigation toggle at 1024px", async () => {
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  mockFetch(() => jsonReply(empty));
  await mount(<IqChat flags={flags} />);
  expect(button("Research navigation")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Expand research navigation" })).toBeNull();
});
