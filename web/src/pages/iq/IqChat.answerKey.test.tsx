import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../connected/ConnectedApp";
import type { SessionReply } from "./api";
import { IqChat } from "./IqChat";

const SID = "0123456789abcdef0123456789abcdef";
const FORBIDDEN = /stage|idea|issuer|publish|view first/i;
type Msg = SessionReply["messages"][number];
type Ev = { seq: number; messageId: number | null; kind: string; body: string };

const msg = (over: Partial<Msg> = {}): Msg => ({
  id: 2,
  seq: 1,
  role: "assistant",
  kind: "turn",
  body: "",
  state: "complete",
  cause: null,
  draft: false,
  cites: [],
  pins: [],
  flags: [],
  ...over,
});
const sess = (over: Partial<SessionReply> = {}): SessionReply => ({
  id: SID,
  label: "public",
  state: "open",
  rev: 1,
  lastSeq: 1,
  messages: [],
  files: [],
  budget: { percent: 0, state: "OK", cause: null, since: null, remedy: null },
  adminReads: [],
  ...over,
});
const urlOf = (i: RequestInfo | URL) =>
  typeof i === "string" ? i : i instanceof URL ? i.href : i.url;
const pending = () => new Promise<Response>(() => undefined);
const json = (data: unknown, status = 200) => Promise.resolve(Response.json(data, { status }));
const mockFetch = (fn: typeof fetch) => vi.stubGlobal("fetch", vi.fn<typeof fetch>(fn));
const serveSession = (data: SessionReply) =>
  mockFetch((i) => (urlOf(i) === `/connected/iq/sessions/${SID}` ? json(data) : pending()));
const ev = (events: Ev[], lastSeq: number) => json({ events, lastSeq, more: false });
const delta = (seq: number, messageId: number, body: string): Ev => ({
  seq,
  messageId,
  kind: "delta",
  body,
});
const stateEv = (seq: number, messageId: number, state: string, rev: number) =>
  ev([{ seq, messageId, kind: "state", body: JSON.stringify({ state, rev }) }], seq);

function deferred() {
  let resolve!: (r: Response | PromiseLike<Response>) => void;
  const promise = new Promise<Response>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("IqChat (1a-1, 1a-11, 1a-19, D1200, U-1)", () => {
  it("1a-1 creates a session, navigates, sends, and streams deltas live", async () => {
    const navigate = vi.fn<(path: string) => void>();
    const hold = deferred();
    let polls = 0;
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/connected/iq/sessions") return json({ id: SID, label: "public", rev: 1 }, 201);
      if (url === `/connected/iq/sessions/${SID}/messages`)
        return json({ rev: 2, messageId: 10, lastSeq: 1 }, 202);
      if (!url.startsWith(`/connected/iq/sessions/${SID}/events`)) return pending();
      polls += 1;
      if (polls === 1)
        return ev([delta(2, 10, "A covenant "), delta(3, 10, "protects lenders.")], 3);
      return polls === 2 ? hold.promise : pending();
    });
    render(<IqChat navigate={navigate} />);
    const textbox = screen.getByRole("textbox");
    for (const role of ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const) {
      for (const el of screen.queryAllByRole(role)) expect(el).not.toHaveAccessibleName(FORBIDDEN);
    }
    fireEvent.change(textbox, { target: { value: "What is a covenant?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => {
      expect(navigate).toHaveBeenCalledWith(`/iq/s/${SID}`);
    });
    expect(await screen.findByText("A covenant protects lenders.")).toBeVisible();
    expect(screen.getByText("Draft")).toBeVisible();
    expect(screen.getByText("Public")).toBeVisible();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Stop" })).toBeEnabled();
    expect(screen.getByText("An answer is running. Stop it to send another.")).toBeVisible();
    hold.resolve(Response.json({ events: [], lastSeq: 3, more: false }));
  });

  it("1a-11 renders answer text before cites and flags replaced-file answers", async () => {
    const data = sess({
      label: "private",
      rev: 3,
      lastSeq: 5,
      messages: [
        msg({ id: 1, role: "analyst", body: "Summarize leverage." }),
        msg({
          seq: 2,
          body: "Net leverage is 4.2x.",
          cites: [
            { source: "Q3 Credit Package", run: "run-2026-11", asOf: "2026-09-30", fileId: 7 },
          ],
          flags: ["file replaced"],
        }),
      ],
    });
    serveSession(data);
    render(<IqChat sessionId={SID} />);
    const answer = await screen.findByText("Net leverage is 4.2x.");
    const source = screen.getByText("Q3 Credit Package");
    expect(screen.getByText("Private")).toBeVisible();
    expect(screen.getByText("run-2026-11")).toBeVisible();
    expect(screen.getByText("2026-09-30")).toBeVisible();
    expect(screen.getByText("A file this answer used was replaced")).toBeVisible();
    expect(answer.compareDocumentPosition(source) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("1a-19 avoids duplicate delta text and reloads cites and rev on terminal state", async () => {
    const ask = msg({ id: 1, seq: 1, role: "analyst", body: "Check ratio." });
    const initial = sess({
      rev: 2,
      lastSeq: 1,
      messages: [ask, msg({ seq: 2, body: "First ", state: "streaming", draft: true })],
    });
    const cite = { source: "Indenture", run: "run-9", asOf: "2026-10-01", fileId: null };
    const reloaded = sess({
      rev: 3,
      lastSeq: 3,
      messages: [ask, msg({ seq: 2, body: "First second.", cites: [cite] })],
    });
    const secondPoll = deferred();
    let gets = 0;
    let polls = 0;
    let sentRev: number | undefined;
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) {
        gets += 1;
        return json(gets === 1 ? initial : reloaded);
      }
      if (url.startsWith(`/connected/iq/sessions/${SID}/events`)) {
        polls += 1;
        if (polls === 1) return ev([delta(2, 2, "second."), delta(2, 2, "second.")], 2);
        return polls === 2 ? secondPoll.promise : pending();
      }
      if (url === `/connected/iq/sessions/${SID}/messages`) {
        const raw = typeof init?.body === "string" ? init.body : "{}";
        sentRev = (JSON.parse(raw) as { rev: number }).rev;
        return json({ rev: 4, messageId: 3, lastSeq: 4 }, 202);
      }
      return pending();
    });
    render(<IqChat sessionId={SID} />);
    expect(await screen.findByText("First second.")).toBeVisible();
    expect(screen.getAllByText("First second.")).toHaveLength(1);
    secondPoll.resolve(stateEv(3, 2, "complete", 3));
    expect(await screen.findByText("Indenture")).toBeVisible();
    expect(screen.getAllByText("First second.")).toHaveLength(1);
    expect(screen.queryByText("Draft")).toBeNull();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Follow-up?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => {
      expect(sentRev).toBe(3);
    });
  });

  it("D1200 / U-1 keeps Send disabled after Stop until terminal state reload draws", async () => {
    const draft = msg({ seq: 2, body: "Working…", state: "streaming", draft: true });
    const running = sess({ rev: 2, lastSeq: 1, messages: [draft] });
    const end = { ...draft, state: "stopped", draft: false };
    const stopped = sess({ rev: 3, lastSeq: 2, messages: [end] });
    const gate = deferred();
    let gets = 0;
    let polls = 0;
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) {
        gets += 1;
        return json(gets === 1 ? running : stopped);
      }
      if (url === `/connected/iq/sessions/${SID}/stop`) return json({ stopped: true });
      if (url.startsWith(`/connected/iq/sessions/${SID}/events`)) {
        polls += 1;
        return polls === 1 ? gate.promise : pending();
      }
      return pending();
    });
    render(<IqChat sessionId={SID} />);
    const stop = await screen.findByRole("button", { name: "Stop" });
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    fireEvent.click(stop);
    await waitFor(() => expect(stop).toBeDisabled());
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    gate.resolve(stateEv(2, 2, "stopped", 3));
    await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeEnabled());
  });

  it("renders <b>x</b> literally as seven characters with no HTML element", async () => {
    const data = sess({ messages: [msg({ body: "<b>x</b>" })] });
    serveSession(data);
    const { container } = render(<IqChat sessionId={SID} />);
    expect(await screen.findByText("<b>x</b>")).toBeVisible();
    expect(container.querySelector("b")).toBeNull();
  });

  it("clears previous session and badge when switching from a session back to /iq", async () => {
    const data = sess({ label: "private", messages: [msg({ body: "Loaded once." })] });
    serveSession(data);
    const { rerender } = render(<IqChat sessionId={SID} />);
    expect(await screen.findByText("Loaded once.")).toBeVisible();
    expect(screen.getByText("Private")).toBeVisible();
    rerender(<IqChat sessionId={undefined} />);
    expect(screen.queryByText("Loaded once.")).toBeNull();
    expect(screen.queryByText("Private")).toBeNull();
  });

  it("draws the page-not-found state on a 404", async () => {
    mockFetch(() => json({ error: "not_found", message: "Not found." }, 404));
    render(<IqChat sessionId={SID} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
  });

  it.each(["admin", "analyst"] as const)(
    "shows the IQ rail link for Admin only (profile=%s)",
    async (profile) => {
      let meCalls = 0;
      mockFetch((i) => {
        if (urlOf(i) !== "/auth/me") {
          return json({ catalogue: { real: [] }, workspace: { runs: {} }, runs: [] });
        }
        meCalls += 1;
        return json({ account: { id: 7, display_name: "Ada", profile_type: profile } });
      });
      render(<ConnectedApp path="/" mode="live" signIn />);
      await screen.findByText("No reports yet");
      await waitFor(() => {
        expect(meCalls).toBe(1);
      });
      const rail = within(screen.getByRole("navigation", { name: "Areas" }));
      if (profile === "admin") {
        expect(await rail.findByRole("link", { name: "IQ" })).toHaveAttribute("href", "/iq");
      } else {
        await new Promise((resolve) => setTimeout(resolve, 30));
        expect(rail.queryByRole("link", { name: "IQ" })).toBeNull();
      }
    },
  );
});
