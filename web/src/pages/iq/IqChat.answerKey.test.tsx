import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../connected/ConnectedApp";
import type { SessionReply } from "./api";
import { IqChat } from "./IqChat";
import {
  eventBatchReply,
  installIqTestCleanup,
  type IqTestEvent,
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

const FORBIDDEN = /stage|idea|issuer|publish|view first/i;

const serveSession = (data: SessionReply) => {
  mockFetch((i) =>
    urlOf(i) === `/connected/iq/sessions/${TEST_SID}` ? jsonReply(data) : pendingResponse(),
  );
};
const delta = (seq: number, messageId: number, body: string): IqTestEvent => ({
  seq,
  messageId,
  kind: "delta",
  body,
});
const stateEv = (seq: number, messageId: number, state: string, rev: number) =>
  eventBatchReply([{ seq, messageId, kind: "state", body: JSON.stringify({ state, rev }) }], seq);

installIqTestCleanup();

describe("IqChat (1a-1, 1a-11, 1a-19, D1200, U-1)", () => {
  it("1a-1 creates a session, navigates, sends, and streams deltas live", async () => {
    const navigate = vi.fn<(path: string) => void>();
    const hold = makeDeferred();
    let polls = 0;
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/connected/iq/sessions") {
        return jsonReply({ id: TEST_SID, label: "public", rev: 1 }, 201);
      }
      if (url === `/connected/iq/sessions/${TEST_SID}/messages`) {
        return jsonReply({ rev: 2, messageId: 10, lastSeq: 1 }, 202);
      }
      if (!url.startsWith(`/connected/iq/sessions/${TEST_SID}/events`)) return pendingResponse();
      polls += 1;
      if (polls === 1) {
        return eventBatchReply([delta(2, 10, "A covenant "), delta(3, 10, "protects lenders.")], 3);
      }
      return polls === 2 ? hold.promise : pendingResponse();
    });
    render(<IqChat navigate={navigate} />);
    const textbox = screen.getByRole("textbox");
    for (const role of ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const) {
      for (const el of screen.queryAllByRole(role)) expect(el).not.toHaveAccessibleName(FORBIDDEN);
    }
    fireEvent.change(textbox, { target: { value: "What is a covenant?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => {
      expect(navigate).toHaveBeenCalledWith(`/iq/s/${TEST_SID}`);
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
    const data = makeSession({
      label: "private",
      rev: 3,
      lastSeq: 5,
      messages: [
        makeMessage({ id: 1, role: "analyst", body: "Summarize leverage." }),
        makeMessage({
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
    render(<IqChat sessionId={TEST_SID} />);
    const answer = await screen.findByText("Net leverage is 4.2x.");
    const source = screen.getByText("Q3 Credit Package");
    expect(screen.getByText("Private")).toBeVisible();
    expect(screen.getByText("run-2026-11")).toBeVisible();
    expect(screen.getByText("2026-09-30")).toBeVisible();
    expect(screen.getByText("A file this answer used was replaced")).toBeVisible();
    expect(answer.compareDocumentPosition(source) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("1a-19 avoids duplicate delta text and reloads cites and rev on terminal state", async () => {
    const ask = makeMessage({ id: 1, seq: 1, role: "analyst", body: "Check ratio." });
    const initial = makeSession({
      rev: 2,
      lastSeq: 1,
      messages: [ask, makeMessage({ seq: 2, body: "First ", state: "streaming", draft: true })],
    });
    const cite = { source: "Indenture", run: "run-9", asOf: "2026-10-01", fileId: null };
    const reloaded = makeSession({
      rev: 3,
      lastSeq: 3,
      messages: [ask, makeMessage({ seq: 2, body: "First second.", cites: [cite] })],
    });
    const secondPoll = makeDeferred();
    let gets = 0;
    let polls = 0;
    let sentRev: number | undefined;
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${TEST_SID}`) {
        gets += 1;
        return jsonReply(gets === 1 ? initial : reloaded);
      }
      if (url.startsWith(`/connected/iq/sessions/${TEST_SID}/events`)) {
        polls += 1;
        if (polls === 1) {
          return eventBatchReply([delta(2, 2, "second."), delta(2, 2, "second.")], 2);
        }
        return polls === 2 ? secondPoll.promise : pendingResponse();
      }
      if (url === `/connected/iq/sessions/${TEST_SID}/messages`) {
        sentRev = (parseRequestBody(init) as { rev: number }).rev;
        return jsonReply({ rev: 4, messageId: 3, lastSeq: 4 }, 202);
      }
      return pendingResponse();
    });
    render(<IqChat sessionId={TEST_SID} />);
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
    const draft = makeMessage({ seq: 2, body: "Working…", state: "streaming", draft: true });
    const running = makeSession({ rev: 2, lastSeq: 1, messages: [draft] });
    const end = { ...draft, state: "stopped", draft: false };
    const stopped = makeSession({ rev: 3, lastSeq: 2, messages: [end] });
    const gate = makeDeferred();
    let gets = 0;
    let polls = 0;
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${TEST_SID}`) {
        gets += 1;
        return jsonReply(gets === 1 ? running : stopped);
      }
      if (url === `/connected/iq/sessions/${TEST_SID}/stop`) return jsonReply({ stopped: true });
      if (url.startsWith(`/connected/iq/sessions/${TEST_SID}/events`)) {
        polls += 1;
        return polls === 1 ? gate.promise : pendingResponse();
      }
      return pendingResponse();
    });
    render(<IqChat sessionId={TEST_SID} />);
    const stop = await screen.findByRole("button", { name: "Stop" });
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    fireEvent.click(stop);
    await waitFor(() => expect(stop).toBeDisabled());
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    gate.resolve(stateEv(2, 2, "stopped", 3));
    await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeEnabled());
  });

  it("renders <b>x</b> literally as seven characters with no HTML element", async () => {
    const data = makeSession({ messages: [makeMessage({ body: "<b>x</b>" })] });
    serveSession(data);
    const { container } = render(<IqChat sessionId={TEST_SID} />);
    expect(await screen.findByText("<b>x</b>")).toBeVisible();
    expect(container.querySelector("b")).toBeNull();
  });

  it("clears previous session and badge when switching from a session back to /iq", async () => {
    const data = makeSession({
      label: "private",
      messages: [makeMessage({ body: "Loaded once." })],
    });
    serveSession(data);
    const { rerender } = render(<IqChat sessionId={TEST_SID} />);
    expect(await screen.findByText("Loaded once.")).toBeVisible();
    expect(screen.getByText("Private")).toBeVisible();
    rerender(<IqChat sessionId={undefined} />);
    expect(screen.queryByText("Loaded once.")).toBeNull();
    expect(screen.queryByText("Private")).toBeNull();
  });

  it("draws the page-not-found state on a 404", async () => {
    mockFetch(() => jsonReply({ error: "not_found", message: "Not found." }, 404));
    render(<IqChat sessionId={TEST_SID} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
  });

  it.each(["admin", "analyst"] as const)(
    "shows the Research Notes rail link for Admin only (profile=%s)",
    async (profile) => {
      let meCalls = 0;
      mockFetch((i) => {
        if (urlOf(i) !== "/auth/me") {
          return jsonReply({ catalogue: { real: [] }, workspace: { runs: {} }, runs: [] });
        }
        meCalls += 1;
        return jsonReply({ account: { id: 7, display_name: "Ada", profile_type: profile } });
      });
      render(<ConnectedApp path="/" mode="live" signIn />);
      await screen.findByText("No reports yet");
      await waitFor(() => {
        expect(meCalls).toBe(1);
      });
      const rail = within(screen.getByRole("navigation", { name: "Areas" }));
      if (profile === "admin") {
        expect(await rail.findByRole("link", { name: "Research Notes" })).toHaveAttribute(
          "href",
          "/iq",
        );
      } else {
        await new Promise((resolve) => setTimeout(resolve, 30));
        expect(rail.queryByRole("link", { name: "Research Notes" })).toBeNull();
      }
    },
  );
});
