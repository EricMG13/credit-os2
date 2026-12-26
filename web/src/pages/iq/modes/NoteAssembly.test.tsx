import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { notesApi, type Note } from "../../connected/api/notesApi";
import {
  installIqTestCleanup,
  jsonReply,
  makeDeferred,
  parseRequestBody,
  urlOf,
} from "../iqTestHelpers";
import NoteEditorMode from "./NoteEditorMode";
import {
  dismissItem,
  enqueueKeep,
  getItems,
  resetKeepQueueForTests,
  retryKeep,
  subscribe,
} from "./keepQueue";

installIqTestCleanup();
afterEach(() => {
  resetKeepQueueForTests();
  Reflect.deleteProperty(window.navigator, "clipboard");
});

const NOTES = "/connected/iq/notes";
const entry = {
  id: 16,
  author_id: 3,
  source_session_id: "S-1",
  source_message_id: 1,
  source_label: "private",
  verification_state: "unchecked",
  body: "Kept recovery analysis.",
  created_at: "2026-12-26T12:00:00Z",
} as const;
const note: Note = {
  id: 5,
  issuer_id: "issuer-a",
  author_id: 3,
  session_id: "S-1",
  status: "draft",
  rev: 1,
  title: "Recovery",
  text: "Previously saved analysis.",
  mnpi_label: "private",
  supersedes_id: null,
  snapshot_revision_id: null,
  snapshot_html_sha256: null,
};
const keep = {
  operationId: "OP-K5",
  sourceSessionId: "S-1",
  sourceMessageId: 1,
  targetNoteId: 5,
  expectedRev: 1,
  text: "Kept recovery analysis.",
};
const keepWire = {
  operation_id: "OP-K5",
  source_session_id: "S-1",
  source_message_id: 1,
  expected_rev: 1,
  text: "Kept recovery analysis.",
};

function mockFetch(serve: typeof fetch) {
  const fetch = vi.fn(serve);
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

it("posts the canonical Keep wire DTO and normalizes its receipt", async () => {
  mockFetch((input, init) => {
    expect(urlOf(input)).toBe(`${NOTES}/keep`);
    expect(init?.method).toBe("POST");
    expect(parseRequestBody(init)).toEqual({
      operation_id: "OP-K5",
      source_session_id: "S-1",
      source_message_id: 1,
      text: "Kept recovery analysis.",
      title: "Recovery",
      issuer_id: "issuer-a",
      mnpi_label: "private",
    });
    return jsonReply(
      { operation_id: "OP-K5", replayed: false, note: { ...note, entries: [entry] } },
      201,
    );
  });
  expect(
    await notesApi.keepToNewNote({
      ...keep,
      title: "Recovery",
      issuerId: "issuer-a",
      mnpiLabel: "private",
    }),
  ).toEqual({
    operationId: "OP-K5",
    replayed: false,
    note: { ...note, entries: [entry] },
    authorId: 3,
    sessionId: "S-1",
    entries: [
      {
        id: 16,
        authorId: 3,
        sourceSessionId: "S-1",
        sourceMessageId: 1,
        sourceLabel: "private",
        verificationState: "unchecked",
        body: "Kept recovery analysis.",
        createdAt: "2026-12-26T12:00:00Z",
      },
    ],
  });
});

it("retries an unconfirmed bound start with the same payload and receives the original draft", async () => {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  const created = vi.fn();
  const post = mockFetch(() => Promise.reject(new TypeError("Connection closed")));
  render(
    <NoteEditorMode
      noteWritesEnabled
      issuerId="issuer-a"
      boundSessionId="S-1"
      onBoundNoteCreated={created}
    />,
  );
  fireEvent.change(screen.getByRole("textbox", { name: "Note title" }), {
    target: { value: "Recovery" },
  });
  fireEvent.change(screen.getByRole("textbox", { name: "Draft text (optional)" }), {
    target: { value: "New draft text" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Start a bound note" }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  const [path, init] = post.mock.calls[0] ?? [];
  expect(path).toBe(`${NOTES}/bound`);
  const committed = parseRequestBody(init) as { operation_id: string };
  expect(committed.operation_id).toMatch(/^[a-f0-9-]{36}$/u);
  expect(committed).toEqual({
    operation_id: committed.operation_id,
    title: "Recovery",
    text: "New draft text",
    issuer_id: "issuer-a",
    session_id: "S-1",
  });
  post.mockImplementationOnce((_input, init) => {
    expect(parseRequestBody(init)).toEqual(committed);
    return jsonReply({ operation_id: committed.operation_id, replayed: true, note });
  });
  fireEvent.click(retry);
  expect(await screen.findByText("Your draft is ready.")).toBeVisible();
  expect(post.mock.calls[1]).toEqual(post.mock.calls[0]);
  expect(created).toHaveBeenCalledTimes(1);
  expect(created.mock.lastCall?.[0]).toMatchObject({
    operationId: committed.operation_id,
    replayed: true,
    note,
  });
});

it("sends no writes when the flag is omitted or false", () => {
  const post = mockFetch(() => jsonReply({}, 500));
  const { rerender } = render(<NoteEditorMode />);
  const unavailable = "Drafting and editing research notes are unavailable in this view.";
  expect(screen.getByText(unavailable)).toBeVisible();
  rerender(<NoteEditorMode noteWritesEnabled={false} />);
  expect(screen.getByText(unavailable)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Start a bound note" })).toBeNull();
  expect(enqueueKeep(keep)).toBeUndefined();
  expect(enqueueKeep(keep, false)).toBeUndefined();
  expect(post).toHaveBeenCalledTimes(0);
  expect(getItems()).toEqual([]);
});

it("preserves stale edits for compare and copy until the analyst loads the latest revision", async () => {
  const latest = { ...note, rev: 2, text: "The other analyst’s saved changes." };
  const unsaved = "My unsaved recovery analysis.";
  const clipboard = { writeText: vi.fn(() => Promise.resolve()) };
  Object.defineProperty(window.navigator, "clipboard", { configurable: true, value: clipboard });
  mockFetch((_input, init) =>
    init?.method === "PATCH" ? jsonReply({ error: "revision_conflict" }, 409) : jsonReply(latest),
  );
  render(<NoteEditorMode note={note} />);
  const editor = screen.getByRole("textbox", { name: "Note text" });
  fireEvent.change(editor, { target: { value: unsaved } });
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
  const compare = await screen.findByRole("button", { name: "Compare with latest" });
  expect(editor).toHaveValue(unsaved);
  fireEvent.click(compare);
  expect(screen.getByText("Your unsaved edits")).toBeVisible();
  expect(screen.getByText(unsaved, { selector: "dd" })).toBeVisible();
  expect(screen.getByText("Latest saved revision (rev 2)")).toBeVisible();
  expect(screen.getByText(latest.text)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Copy unsaved edits" }));
  expect(await screen.findByText("Unsaved edits copied.")).toBeVisible();
  expect(clipboard.writeText).toHaveBeenCalledExactlyOnceWith(unsaved);
  fireEvent.click(screen.getByRole("button", { name: "Load latest" }));
  expect(editor).toHaveValue(latest.text);
});

it("settles the original target after leaving its chat and opening another note", async () => {
  const deferred = makeDeferred();
  const fetch = mockFetch(() => deferred.promise);
  const active = render(<NoteEditorMode note={note} boundSessionId="S-1" />);
  const observer = vi.fn();
  const unsubscribe = subscribe(observer);
  const pending = enqueueKeep(keep, true);
  expect(getItems()).toEqual([{ ...keep, status: "pending" }]);
  dismissItem(keep.operationId);
  expect(enqueueKeep({ ...keep, targetNoteId: 6 }, true)).toBeUndefined();
  active.unmount();
  render(<NoteEditorMode note={{ ...note, id: 6, text: "Note six." }} boundSessionId="S-2" />);
  const updated = { ...note, rev: 2, entries: [entry] };
  deferred.resolve(Response.json({ operation_id: "OP-K5", replayed: false, note: updated }));
  await pending;
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls[0]?.[0]).toBe(`${NOTES}/5/keep`);
  expect(parseRequestBody(fetch.mock.calls[0]?.[1])).toEqual(keepWire);
  expect(getItems()[0]).toMatchObject({
    status: "completed",
    targetNoteId: 5,
    receipt: { note: updated },
  });
  expect(screen.getByRole("textbox", { name: "Note text" })).toHaveValue("Note six.");
  unsubscribe();
  dismissItem(keep.operationId);
});

it("retries a lost Keep response using the original snapshot and a fresh write flag", async () => {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  const fetch = mockFetch(() => Promise.reject(new TypeError("Connection closed")));
  const editable = { ...keep };
  await enqueueKeep(editable, true);
  expect(getItems()).toEqual([{ ...keep, status: "failed" }]);
  editable.text = "Different answer";
  editable.expectedRev = 5;
  expect(retryKeep("OP-K5")).toBeUndefined();
  fetch.mockImplementationOnce(() => jsonReply({ operation_id: "OP-K5", replayed: true, note }));
  await retryKeep("OP-K5", true);
  expect(fetch.mock.calls[1]).toEqual(fetch.mock.calls[0]);
  expect(getItems()[0]).toMatchObject({ status: "completed", receipt: { replayed: true } });
});

it("retains the answer and the server revision on a stale Keep without retrying it", async () => {
  const conflict = { error: "revision_conflict", current_rev: 5, current_text: "Later revision." };
  const fetch = mockFetch(() => jsonReply(conflict, 409));
  await enqueueKeep(keep, true);
  expect(getItems()).toEqual([
    { ...keep, status: "stale", currentRev: 5, currentText: "Later revision." },
  ]);
  expect(retryKeep("OP-K5", true)).toBeUndefined();
  expect(fetch).toHaveBeenCalledTimes(1);
});

it.each([
  [404, "not_found", "This answer couldn’t be kept."],
  [422, "audience_restriction", "This answer can’t be shared with the note’s audience."],
])(
  "discards refused source prose and sends no fallback after HTTP %i",
  async (status, error, message) => {
    const fetch = mockFetch(() =>
      jsonReply({ error, detail: "Private issuer and run details" }, status),
    );
    await enqueueKeep(keep, true);
    expect(getItems()).toEqual([
      { operationId: "OP-K5", targetNoteId: 5, status: "refused", message },
    ]);
    expect(retryKeep("OP-K5", true)).toBeUndefined();
    expect(fetch).toHaveBeenCalledTimes(1);
  },
);

it("shows the unchecked badge alongside kept prose in a reopened note", () => {
  render(<NoteEditorMode note={{ ...note, entries: [entry] }} />);
  const kept = within(screen.getByRole("listitem"));
  expect(kept.getByText("Analyst prose — unchecked")).toBeVisible();
});
