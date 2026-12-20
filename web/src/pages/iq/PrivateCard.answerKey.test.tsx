import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SessionReply } from "./api";
import { IqChat } from "./IqChat";
import { LABEL_WOULD_RISE_NOTICE } from "./refusals";

const SID = "0123456789abcdef0123456789abcdef";
const NO_SPEND_MONEY = /[$£€]|\bUSD\b/i;
type MsgBody = { rev: number; text: string; topicIds?: string[]; acceptPrivate?: boolean };

const baseSess = (over: Partial<SessionReply> = {}): SessionReply => ({
  id: SID,
  label: "public",
  state: "open",
  rev: 2,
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
const parseBody = (init?: RequestInit): MsgBody =>
  JSON.parse(typeof init?.body === "string" ? init.body : "{}") as MsgBody;
const exQReply = () => json({ issuers: [{ key: "XQ", name: "Example Q", asOf: "2026-09-30" }] });

function deferred() {
  let resolve!: (r: Response | PromiseLike<Response>) => void;
  const promise = new Promise<Response>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

async function pickAndSend(prompt: string) {
  fireEvent.change(screen.getByRole("textbox"), { target: { value: prompt } });
  fireEvent.click(await screen.findByRole("option", { name: /Example Q/ }));
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("PrivateCard (1a-7)", () => {
  it("opens PrivateCard on 409 label_would_rise and accepts private on existing chat", async () => {
    const sent: MsgBody[] = [];
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(baseSess());
      if (url === "/connected/iq/picker?q=Ex") return exQReply();
      if (url === `/connected/iq/sessions/${SID}/messages`) {
        sent.push(parseBody(init));
        return sent.length === 1
          ? json({ error: "label_would_rise", message: LABEL_WOULD_RISE_NOTICE }, 409)
          : json({ rev: 3, messageId: 11, lastSeq: 2 }, 202);
      }
      return pending();
    });
    const { container } = render(<IqChat sessionId={SID} />);
    await screen.findByRole("textbox");
    expect(screen.getByText("Public")).toBeVisible();
    await pickAndSend("Check risk @Ex");
    expect(await screen.findByText(LABEL_WOULD_RISE_NOTICE)).toBeVisible();
    const accept = screen.getByRole("button", { name: "Turn this chat private" });
    expect(screen.getByRole("button", { name: "Start a separate chat" })).toBeVisible();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
    fireEvent.click(accept);
    await waitFor(() => {
      expect(sent).toHaveLength(2);
    });
    expect(sent[0]).toEqual({ rev: 2, text: "Check risk", topicIds: ["XQ"] });
    expect(sent[1]).toEqual({ rev: 2, text: "Check risk", topicIds: ["XQ"], acceptPrivate: true });
    await waitFor(() => {
      expect(screen.queryByText(LABEL_WOULD_RISE_NOTICE)).toBeNull();
    });
    expect(screen.getByText("Private")).toBeVisible();
    expect(screen.getByRole("textbox")).toHaveValue("");
    expect(screen.queryByRole("button", { name: "Remove Example Q" })).toBeNull();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("handles 409 label_would_rise on brand-new chat and navigates on 202 accept", async () => {
    const navigate = vi.fn<(path: string) => void>();
    const sent: MsgBody[] = [];
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === "/connected/iq/sessions") return json({ id: SID, label: "public", rev: 1 }, 201);
      if (url === "/connected/iq/picker?q=Ex") return exQReply();
      if (url === `/connected/iq/sessions/${SID}/messages`) {
        sent.push(parseBody(init));
        return sent.length === 1
          ? json({ error: "label_would_rise", message: LABEL_WOULD_RISE_NOTICE }, 409)
          : json({ rev: 2, messageId: 12, lastSeq: 1 }, 202);
      }
      return pending();
    });
    render(<IqChat navigate={navigate} />);
    await pickAndSend("Summarize @Ex");
    expect(await screen.findByText(LABEL_WOULD_RISE_NOTICE)).toBeVisible();
    expect(navigate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Turn this chat private" }));
    await waitFor(() => {
      expect(navigate).toHaveBeenCalledWith(`/iq/s/${SID}`);
    });
    expect(sent[1]).toEqual({ rev: 1, text: "Summarize", topicIds: ["XQ"], acceptPrivate: true });
    expect(screen.queryByText(LABEL_WOULD_RISE_NOTICE)).toBeNull();
    expect(screen.getByText("Private")).toBeVisible();
  });

  it("preserves original rev if SessionPoller advances rev while card is open", async () => {
    const pollGate = deferred();
    const sent: MsgBody[] = [];
    let gets = 0;
    let polls = 0;
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) {
        gets += 1;
        const turn = {
          id: 9,
          seq: 2,
          role: "assistant",
          kind: "turn",
          body: "Reloaded turn",
          state: "complete",
          cause: null,
          draft: false,
          cites: [],
          pins: [],
          flags: [],
        };
        const messages = gets === 1 ? [] : [turn];
        return json(baseSess({ rev: gets === 1 ? 2 : 5, lastSeq: gets, messages }));
      }
      if (url === "/connected/iq/picker?q=Ex") return exQReply();
      if (url.startsWith(`/connected/iq/sessions/${SID}/events`)) {
        polls += 1;
        return polls === 1 ? pollGate.promise : pending();
      }
      if (url === `/connected/iq/sessions/${SID}/messages`) {
        sent.push(parseBody(init));
        return sent.length === 1
          ? json({ error: "label_would_rise", message: LABEL_WOULD_RISE_NOTICE }, 409)
          : json({ rev: 6, messageId: 15, lastSeq: 3 }, 202);
      }
      return pending();
    });
    render(<IqChat sessionId={SID} />);
    await screen.findByRole("textbox");
    await pickAndSend("Check debt @Ex");
    expect(await screen.findByText(LABEL_WOULD_RISE_NOTICE)).toBeVisible();
    const body = JSON.stringify({ state: "complete", rev: 5 });
    pollGate.resolve(
      Response.json({
        events: [{ seq: 2, messageId: 9, kind: "state", body }],
        lastSeq: 2,
        more: false,
      }),
    );
    expect(await screen.findByText("Reloaded turn")).toBeVisible();
    expect(gets).toBe(2);
    fireEvent.click(screen.getByRole("button", { name: "Turn this chat private" }));
    await waitFor(() => {
      expect(sent).toHaveLength(2);
    });
    expect(sent[1]).toEqual({ rev: 2, text: "Check debt", topicIds: ["XQ"], acceptPrivate: true });
  });

  it("closes PrivateCard and navigates to /iq when Start a separate chat is clicked", async () => {
    const navigate = vi.fn<(path: string) => void>();
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(baseSess());
      if (url === "/connected/iq/picker?q=Ex") return exQReply();
      if (url === `/connected/iq/sessions/${SID}/messages`) {
        return json({ error: "label_would_rise", message: LABEL_WOULD_RISE_NOTICE }, 409);
      }
      return pending();
    });
    render(<IqChat sessionId={SID} navigate={navigate} />);
    await screen.findByRole("textbox");
    await pickAndSend("Private question @Ex");
    expect(await screen.findByText(LABEL_WOULD_RISE_NOTICE)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Start a separate chat" }));
    expect(navigate).toHaveBeenCalledWith("/iq");
    expect(screen.queryByText(LABEL_WOULD_RISE_NOTICE)).toBeNull();
  });
});
