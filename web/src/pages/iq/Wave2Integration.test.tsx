import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { CleanShell } from "../../clean-sheet/CleanShell";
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
import { resetKeepQueueForTests } from "./modes/keepQueue";
import type { WorkspaceFlagsReply } from "./selectionTypes";

installIqTestCleanup();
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
const click = (element: HTMLElement) =>
  flush(() => {
    element.focus();
    fireEvent.click(element);
  });
const noteUrl = (id: number) => `/iq?mode=note&noteId=${String(id)}`;
const setNoteUrl = (id: number) => {
  window.history.replaceState(null, "", noteUrl(id));
};
const postBodies = (path: string) =>
  vi
    .mocked(fetch)
    .mock.calls.filter(([url, init]) => urlOf(url) === path && init?.method === "POST")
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
    expect(screen.getByRole("tab", { name: "Note", selected: true })).toBeVisible();
    if (enabled !== true) {
      expect(
        await screen.findByText(/Drafting and editing research notes are unavailable/),
      ).toBeVisible();
      expect(bound).not.toHaveBeenCalled();
      return;
    }
    const title = await screen.findByRole("textbox", { name: "Note title" });
    await flush(() => fireEvent.change(title, { target: { value: "Margin review" } }));
    await click(button("Start a bound note"));
    await click(button("Retry"));
    const posts = postBodies(`${NOTES}/bound`);
    const operation_id = operation(posts[0]);
    expect(posts).toEqual([{ operation_id, title: "Margin review" }, posts[0]]);
    expect(navigate).toHaveBeenCalledWith(`/iq/s/${TEST_SID}?mode=note&noteId=42`);
    expect(await screen.findByText("Draft 42")).toBeVisible();
    expect(fetch).toHaveBeenCalledWith(`/connected/iq/sessions/${TEST_SID}`, expect.anything());
  },
);

const SECOND_SID = "b".repeat(32);
const answer = "Liquidity is supported by existing cash.";
const source = { source_session_id: TEST_SID, source_message_id: 11, text: answer };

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

test.each(["committed", "stale", "revoked", "editing"] as const)(
  "Keep stays tied to the source and destination after switching (%s)",
  async (outcome) => {
    const pending = makeDeferred();
    let destination = draft(5);
    const second = draft(6);
    const session1 = makeSession({ ideaId: 5, messages: [makeMessage({ id: 11, body: answer })] });
    const session2 = makeSession({ id: SECOND_SID, ideaId: 6 });
    const requests: string[] = [];
    mockFetch((url, init) => {
      const path = urlOf(url);
      if (path === `${NOTES}/5/keep`) return pending.promise;
      if (path === `${NOTES}/keep`) {
        const request = parseRequestBody(init) as { operation_id: string };
        return jsonReply(
          { operation_id: request.operation_id, replayed: false, note: draft(7) },
          201,
        );
      }
      if (path === `${NOTES}/5` || path === `${NOTES}/6`) {
        requests.push(path);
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
    const { rerender } = await mount(page(TEST_SID));
    expect(await screen.findByText("Draft 5")).toBeVisible();
    await click(screen.getByRole("tab", { name: "Ask" }));
    await click(button("Keep to note"));
    const requestsToKeep = postBodies(`${NOTES}/5/keep`);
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
    } else {
      setNoteUrl(6);
      await flush(() => {
        rerender(page(SECOND_SID));
      });
      expect(await screen.findByDisplayValue(second.text)).toBeVisible();
    }
    const requestsBefore = [...requests];
    if (outcome === "committed" || outcome === "editing") {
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
      expect(screen.getByRole("link", { name: "Open draft" })).toHaveAttribute("href", noteUrl(5));
      if (outcome === "editing") {
        expect(requests).toEqual([...requestsBefore, `${NOTES}/5`]);
        expect(screen.getByDisplayValue(unsaved)).toBeVisible();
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
      const retries = postBodies(`${NOTES}/keep`);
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
    expect(postBodies(`${NOTES}/6/keep`)).toEqual([]);

    if (outcome === "committed") {
      setNoteUrl(5);
      await flush(() => {
        rerender(page(TEST_SID));
      });
      expect(await screen.findByDisplayValue(answer)).toBeVisible();
      expect(screen.getByRole("list", { name: "Kept passages" })).toHaveTextContent(/unchecked/i);
    }
  },
);

const selectionRef = "q".repeat(43);
test.each([
  ["/coverage", `/coverage?returnSelectionRef=${selectionRef}`],
  [
    "/signal#/signal/live/issuer/xp",
    `/signal?returnSelectionRef=${selectionRef}#/signal/live/issuer/xp`,
  ],
  ["/report/Run#modules/cp-3", `/report/Run?returnSelectionRef=${selectionRef}#modules/cp-3`],
  ["/report/Run#overview", `/report/Run?returnSelectionRef=${selectionRef}#overview`],
  [null, null],
])("activates the authorized selection return (%s)", async (originatingRoute, destination) => {
  const navigate = vi.fn();
  mockFetch((url) => {
    const path = urlOf(url);
    if (path.endsWith("/resolve"))
      return jsonReply({
        selectionRef,
        selectionVersion: 1,
        outcome: "ready",
        summary: { subjectIssuerId: "xp", members: [], metric: "Leverage" },
      });
    if (path.endsWith("/return"))
      return originatingRoute
        ? jsonReply({ returnView: { originatingRoute }, viewChanged: false })
        : jsonReply({ error: "not_found" }, 404);
    return jsonReply(empty);
  });
  await mount(<IqChat flags={flags} selectionRef={selectionRef} navigate={navigate} />);
  await click(button("Return"));
  expect(postBodies("/connected/iq/selections/return")).toEqual([{ selectionRef }]);
  if (destination) expect(navigate).toHaveBeenCalledExactlyOnceWith(destination);
  else {
    expect(navigate).not.toHaveBeenCalled();
    expect(screen.getByRole("heading", { name: "Unavailable" })).toHaveFocus();
  }
});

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
