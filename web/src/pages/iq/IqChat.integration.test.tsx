import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { SessionReply } from "./api";
import { checkEvidence } from "./apiV2";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";

const sessionPath = `/connected/iq/sessions/${H.TEST_SID}`;
const messagePath = `${sessionPath}/messages`;
const notesPath = "/connected/iq/notes";
const notesListPath = `${notesPath}?optional=1`;
const notePath = `${notesPath}/17`;
const answer = "Liquidity is adequate.";
const draftContent = { title: "Liquidity review", text: "Original draft.", mnpi_label: "public" };
const publicDraft = { id: 17, rev: 1, status: "draft", ...draftContent };
const publishedNote = { ...publicDraft, id: 19, title: "Published view", status: "published" };
const absent = "not_supplied";
const omitted = { event_id: absent, event_date: absent, instrument: absent } as const;
const checks = { scope: "verified", period: "mismatch", terms_version: "not_applicable" } as const;
const dimensions = { ...omitted, ...checks };

H.installIqTestCleanup();
afterEach(() => {
  window.history.replaceState(null, "", "/");
});

function openChat(session?: Partial<SessionReply>, list = () => [publicDraft, publishedNote]) {
  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    if (path === "/connected/iq/sessions" && init?.method === "POST")
      return H.jsonReply(H.makeSession(), 201);
    if (path === sessionPath) return H.jsonReply(H.makeSession(session));
    if (path === messagePath && init?.method === "POST")
      return H.jsonReply({ rev: 2, messageId: 4, lastSeq: 2 }, 202);
    if (path === notesListPath) return H.jsonReply({ notes: list() });
    if (path === notePath) return H.jsonReply(publicDraft);
    return H.pendingResponse();
  });
  return render(<IqChat sessionId={session ? H.TEST_SID : undefined} />);
}

const calls = (path: string) =>
  vi.mocked(fetch).mock.calls.filter(([input]) => H.urlOf(input) === path);
const button = (name: string) => screen.getByRole("button", { name });
const select = (name: string) => fireEvent.click(screen.getByRole("tab", { name }));

it.each([
  [null, null, true],
  [null, "Web search is not enabled in this workbench.", false],
  ["File scan incomplete", "File scan incomplete"],
  ["mnpi_marker_hit", "An attachment was flagged as confidential"],
  ["future_scan_code", "Web search locked"],
] as const)(
  "honors search choices and web lock %s",
  async (webLockReason, lockMessage, webSearch = true) => {
    const webLocked = webLockReason !== null;
    const capabilities = { queue: true, fork: false, memory: false, webSearch };
    const webBlocked = webLocked || !webSearch;
    openChat({ webLocked, webLockReason, capabilities });
    const web = await screen.findByRole("button", { name: "Web search" });
    expect(web).toHaveAttribute("aria-pressed", "false");
    expect(web).toHaveProperty("disabled", webBlocked);
    if (lockMessage !== null) expect(screen.getByText(lockMessage)).toBeVisible();
    fireEvent.click(web);
    fireEvent.click(button("Credit OS"));
    expect(button("Credit OS")).toHaveAttribute("aria-pressed", "false");
    expect(web).toHaveAttribute("aria-pressed", String(!webBlocked));
    H.sendChatPrompt("How much cash is available?");
    expect(await screen.findByText(/Custom search settings can’t be queued/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Queue" })).toBeNull();
    expect(H.parseRequestBody(calls(messagePath)[0]?.[1])).toEqual({
      rev: 1,
      text: "How much cash is available?",
      cosEnabled: false,
      ...(webBlocked ? {} : { webEnabled: true }),
    });
  },
);

it("renders retained provenance and evidence breakdowns and focuses Sources", async () => {
  const provenance = [{ id: "claim-1", kind: "Cited" }] as const;
  const message = H.makeMessage({ body: answer, provenance, hasUncheckedProse: true });
  const tool = { id: 3, messageId: 2, seqKey: "2:1", toolName: "run_figures" };
  const completion = { phase: "end", outcome: "ok", at: "2026-12-23T00:00:00Z" } as const;
  const toolEvents = [{ ...tool, ...completion, evidenceBreakdown: { dimensions } }];
  openChat({ messages: [message], toolEvents });
  expect(await screen.findByText("Analyst prose — unchecked")).toBeVisible();
  fireEvent.click(button("Used 1 tool"));
  const evidence = screen.getByRole("region", { name: "Evidence breakdown" });
  expect(within(evidence).getByText("Mismatch")).toBeVisible();
  fireEvent.click(button("Cited"));
  expect(screen.getByRole("tab", { name: "Sources", selected: true })).toHaveFocus();
});

it.each(["public", "private"] as const)("handles a %s selection for a draft", async (label) => {
  const staleness = { deltaBps: "45", summary: "Spread widened from 340 to 385 bps." };
  openChat({ label, ideaId: 17, messages: [H.makeMessage({ body: answer })], staleness });
  const add = await screen.findByRole("button", { name: "Add to note" });
  expect(calls(notePath)).toHaveLength(0);
  select("Note");
  expect(await screen.findByRole("heading", { name: "Review suggested (+45 bps)" })).toBeVisible();
  const draft = screen.getByRole("textbox", { name: "Note text" });
  fireEvent.change(draft, { target: { value: "Unsaved edit." } });
  select("Ask");
  expect(screen.queryByRole("textbox", { name: "Note text" })).toBeNull();
  fireEvent.click(add);
  expect(screen.getByRole("textbox", { name: "Note text" })).toBe(draft);
  if (label === "private") {
    const message = "The selection could not be added to this draft.";
    expect(screen.getByText(message)).toHaveAttribute("role", "alert");
  }
  expect(draft).toHaveValue(label === "private" ? "Unsaved edit." : `Unsaved edit.\n\n${answer}`);
  expect(button("Save draft")).toBeEnabled();
  expect(calls(notePath)).toHaveLength(1);
});

it("opens a sidebar draft over the linked note and refreshes the shared list", async () => {
  vi.stubGlobal("matchMedia", undefined);
  const staleness = { deltaBps: "45", summary: "The linked note needs review." };
  const session = { ideaId: 18, messages: [H.makeMessage({ body: answer })], staleness };
  openChat(session, () => (calls(notesListPath).length === 1 ? [publicDraft] : [publishedNote]));
  await screen.findByText(answer);
  const sidebar = screen.getByRole("navigation", { name: "Chat sessions" });
  const draft = await within(sidebar).findByRole("button", { name: publicDraft.title });
  expect(calls(notesListPath)).toHaveLength(1);
  expect(calls(notePath)).toHaveLength(0);
  fireEvent.click(draft);
  expect(screen.getByRole("tab", { name: "Note", selected: true })).toBeVisible();
  expect(await screen.findByRole("textbox", { name: "Note text" })).toHaveValue(draftContent.text);
  expect(screen.queryByRole("heading", { name: /Review suggested/ })).toBeNull();
  expect(calls(notePath)).toHaveLength(1);
  expect(calls(`${notesPath}/18`)).toHaveLength(0);
  expect(
    within(sidebar).getByRole("button", { name: publicDraft.title, hidden: true }),
  ).toHaveAttribute("aria-current", "true");
  select("Published");
  const published = await screen.findByRole("region", { name: "Published notes" });
  expect(await within(published).findByText(publishedNote.title)).toBeVisible();
  expect(within(published).queryByText(publicDraft.title)).toBeNull();
  expect(
    within(sidebar).queryByRole("button", { name: publicDraft.title, hidden: true }),
  ).toBeNull();
  expect(calls(notesListPath)).toHaveLength(2);
});

it("does not request Research Notes when a read-only chat opens with its sidebar", async () => {
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input) => {
    if (H.urlOf(input) !== sessionPath) return H.pendingResponse();
    return H.jsonReply(H.makeSession({ messages: [H.makeMessage({ body: answer })] }));
  });
  render(<IqChat readOnly sessionId={H.TEST_SID} />);
  expect(await screen.findByText(answer)).toBeVisible();
  expect(calls(notesListPath)).toHaveLength(0);
  expect(calls(notesPath)).toHaveLength(0);
});

it.each(["private", "public"])("gates Assess impact for an unlinked %s note", async (label) => {
  window.history.replaceState(null, "", "/iq?note=17");
  const staleness = { deltaBps: "45", summary: "Spread widened by 45 bps." };
  H.mockFetch((input) =>
    H.urlOf(input) === notePath
      ? H.jsonReply({ ...publicDraft, mnpi_label: label, staleness })
      : H.pendingResponse(),
  );
  render(<IqChat />);
  expect(await screen.findByText(staleness.summary)).toBeVisible();
  expect(button("Assess impact in note")).toHaveProperty("disabled", label === "private");
});

it("logs a notes list failure and retries from Published", async () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  H.mockFetch((input) => {
    if (H.urlOf(input) !== notesListPath) return H.pendingResponse();
    return calls(notesListPath).length === 1
      ? H.jsonReply({ error: "notes_unavailable" }, 503)
      : H.jsonReply({ notes: [publishedNote] });
  });
  render(<IqChat />);
  select("Published");
  const retry = await screen.findByRole("button", {
    name: "Could not load published notes. Retry",
  });
  expect(warn).toHaveBeenCalledWith("Failed to load Research Notes", "notes_unavailable");
  fireEvent.click(retry);
  expect(await screen.findByText(publishedNote.title)).toBeVisible();
  expect(calls(notesListPath)).toHaveLength(2);
});

it.each(["direct", "sidebar"])("keeps a %s draft after the first message", async (origin) => {
  vi.stubGlobal("matchMedia", undefined);
  if (origin === "direct") window.history.replaceState(null, "", "/iq?note=17");
  const { rerender } = openChat();
  if (origin === "sidebar") {
    const sidebar = screen.getByRole("navigation", { name: "Chat sessions" });
    fireEvent.click(await within(sidebar).findByRole("button", { name: publicDraft.title }));
  }
  await waitFor(() => {
    expect(calls(notePath)).toHaveLength(1);
  });
  const draft = await screen.findByRole("textbox", { name: "Note text" });
  fireEvent.change(draft, { target: { value: "Unsaved edit." } });
  fireEvent.click(button("Show Ask beside note"));
  const question = screen.getByRole("textbox", { name: "Question" });
  fireEvent.change(question, { target: { value: "What changed?" } });
  fireEvent.click(button("Send"));
  await waitFor(() => {
    expect(window.location.pathname).toBe(`/iq/s/${H.TEST_SID}`);
  });
  rerender(<IqChat sessionId={H.TEST_SID} />);
  expect(screen.getByRole("tab", { name: "Note", selected: true })).toBeVisible();
  expect(screen.getByRole("textbox", { name: "Note text" })).toBe(draft);
  expect(draft).toHaveValue("Unsaved edit.");
});

it("prefills a contextual question without submitting or looking up the issuer", () => {
  window.history.replaceState(null, "", "/iq?issuer=Cafe%20Holdings&prompt=What%20changed%3F");
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  H.mockFetch(H.pendingResponse);
  render(<IqChat />);
  expect(screen.getByRole("textbox", { name: "Question" })).toHaveValue("What changed?");
  const paths = vi.mocked(fetch).mock.calls.map(([input]) => H.urlOf(input));
  expect(paths).toEqual(["/connected/iq/sessions"]);
});

it("uses the structured evidence endpoint when a dimension is supplied", async () => {
  H.mockFetch(() => H.jsonReply({ dimensions }));
  const query = { issuerKey: "id:cafe", period: "FY 2026", terms_version: "1" };
  expect(await checkEvidence(H.TEST_SID, query)).toEqual({ dimensions });
  const [post] = calls("/connected/iq/evidence");
  expect(H.parseRequestBody(post?.[1])).toEqual(query);
});

it("hides sidebar notes when Research Notes are unconfigured", async () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  H.mockFetch((input) => {
    if (H.urlOf(input) !== notesListPath) return H.pendingResponse();
    return H.jsonReply({ available: false });
  });
  render(<IqChat />);
  await waitFor(() => {
    expect(calls(notesListPath)).toHaveLength(1);
  });
  const sidebar = screen.getByRole("navigation", { name: "Chat sessions" });
  expect(within(sidebar).queryByRole("group", { name: "Research note filters" })).toBeNull();
  expect(warn).not.toHaveBeenCalled();
  select("Published");
  expect(
    await screen.findByText("Browsing published research notes is unavailable in this view."),
  ).toBeVisible();
  expect(
    screen.queryByRole("button", { name: "Could not load published notes. Retry" }),
  ).toBeNull();
  expect(calls(notesPath)).toHaveLength(0);
});
