import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { IqChat } from "./IqChat";
import {
  eventBatchReply,
  installIqTestCleanup,
  type IqMsgBody,
  jsonReply,
  makeDeferred,
  makeMessage,
  makeSession,
  mockFetch,
  NO_SPEND_MONEY,
  parseMsgBody,
  pendingResponse,
  TEST_SID,
  urlOf,
} from "./iqTestHelpers";
import { LABEL_WOULD_RISE_NOTICE } from "./refusals";

function servePrivateFlow(opts: {
  sent?: IqMsgBody[];
  acceptReply?: { rev: number; messageId: number; lastSeq: number };
  serveSessionGet?: boolean;
  onRoute?: (url: string) => Promise<Response> | undefined;
}) {
  mockFetch((input, init) => {
    const url = urlOf(input);
    const custom = opts.onRoute?.(url);
    if (custom) return custom;
    if ((opts.serveSessionGet ?? true) && url === `/connected/iq/sessions/${TEST_SID}`) {
      return jsonReply(makeSession({ rev: 2 }));
    }
    if (url === "/connected/iq/topics?q=Ex") {
      const r = { status: "ready", items: [] };
      return jsonReply({
        issuers: [{ key: "XQ", name: "Example Q", asOf: "2026-09-30", hasRun: true }],
        watchlists: [],
        sectors: r,
        industries: r,
        markets: { available: false, reason: "market_topics_disabled", items: [] },
      });
    }
    if (url === `/connected/iq/sessions/${TEST_SID}/messages`) {
      opts.sent?.push(parseMsgBody(init));
      if (opts.sent && opts.sent.length > 1 && opts.acceptReply) {
        return jsonReply(opts.acceptReply, 202);
      }
      return jsonReply({ error: "label_would_rise", message: LABEL_WOULD_RISE_NOTICE }, 409);
    }
    return pendingResponse();
  });
}

async function pickAndSend(prompt: string) {
  fireEvent.change(screen.getByRole("textbox"), { target: { value: prompt } });
  fireEvent.click(await screen.findByRole("option", { name: /Example Q/ }));
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
}

installIqTestCleanup();

describe("PrivateCard (1a-7)", () => {
  it("opens PrivateCard on 409 label_would_rise and accepts private on existing chat", async () => {
    const sent: IqMsgBody[] = [];
    servePrivateFlow({ sent, acceptReply: { rev: 3, messageId: 11, lastSeq: 2 } });
    const { container } = render(<IqChat sessionId={TEST_SID} />);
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
    expect(sent[0]).toEqual({
      rev: 2,
      text: "Check risk",
      topicIds: ["XQ"],
      operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
    });
    expect(sent[1]).toEqual({
      rev: 2,
      text: "Check risk",
      topicIds: ["XQ"],
      acceptPrivate: true,
      operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
    });
    const [initial, confirmed] = sent as (IqMsgBody & { operationId: string })[];
    expect(confirmed?.operationId).not.toBe(initial?.operationId);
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
    const sent: IqMsgBody[] = [];
    servePrivateFlow({
      sent,
      acceptReply: { rev: 2, messageId: 12, lastSeq: 1 },
      serveSessionGet: false,
      onRoute: (url) =>
        url === "/connected/iq/sessions"
          ? jsonReply({ id: TEST_SID, label: "public", rev: 1 }, 201)
          : undefined,
    });
    render(<IqChat navigate={navigate} />);
    await pickAndSend("Summarize @Ex");
    expect(await screen.findByText(LABEL_WOULD_RISE_NOTICE)).toBeVisible();
    expect(navigate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Turn this chat private" }));
    await waitFor(() => {
      expect(navigate).toHaveBeenCalledWith(`/iq/s/${TEST_SID}`);
    });
    expect(sent[1]).toEqual({
      rev: 1,
      text: "Summarize",
      topicIds: ["XQ"],
      acceptPrivate: true,
      operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
    });
    const [initial, confirmed] = sent as (IqMsgBody & { operationId: string })[];
    expect(confirmed?.operationId).not.toBe(initial?.operationId);
    expect(screen.queryByText(LABEL_WOULD_RISE_NOTICE)).toBeNull();
    expect(screen.getByText("Private")).toBeVisible();
  });

  it("preserves original rev if SessionPoller advances rev while card is open", async () => {
    const pollGate = makeDeferred();
    const sent: IqMsgBody[] = [];
    let gets = 0;
    let polls = 0;
    servePrivateFlow({
      sent,
      acceptReply: { rev: 6, messageId: 15, lastSeq: 3 },
      onRoute: (url) => {
        if (url === `/connected/iq/sessions/${TEST_SID}`) {
          gets += 1;
          const messages =
            gets === 1 ? [] : [makeMessage({ id: 9, seq: 2, body: "Reloaded turn" })];
          return jsonReply(makeSession({ rev: gets === 1 ? 2 : 5, lastSeq: gets, messages }));
        }
        if (url.startsWith(`/connected/iq/sessions/${TEST_SID}/events`)) {
          polls += 1;
          return polls === 1 ? pollGate.promise : pendingResponse();
        }
        return undefined;
      },
    });
    render(<IqChat sessionId={TEST_SID} />);
    await screen.findByRole("textbox");
    await pickAndSend("Check debt @Ex");
    expect(await screen.findByText(LABEL_WOULD_RISE_NOTICE)).toBeVisible();
    const body = JSON.stringify({ state: "complete", rev: 5 });
    pollGate.resolve(eventBatchReply([{ seq: 2, messageId: 9, kind: "state", body }], 2));
    expect(await screen.findByText("Reloaded turn")).toBeVisible();
    expect(gets).toBe(2);
    fireEvent.click(screen.getByRole("button", { name: "Turn this chat private" }));
    await waitFor(() => {
      expect(sent).toHaveLength(2);
    });
    expect(sent[1]).toEqual({
      rev: 2,
      text: "Check debt",
      topicIds: ["XQ"],
      acceptPrivate: true,
      operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
    });
    const [initial, confirmed] = sent as (IqMsgBody & { operationId: string })[];
    expect(confirmed?.operationId).not.toBe(initial?.operationId);
  });

  it("closes PrivateCard and navigates to /iq when Start a separate chat is clicked", async () => {
    const navigate = vi.fn<(path: string) => void>();
    servePrivateFlow({});
    render(<IqChat sessionId={TEST_SID} navigate={navigate} />);
    await screen.findByRole("textbox");
    await pickAndSend("Private question @Ex");
    expect(await screen.findByText(LABEL_WOULD_RISE_NOTICE)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Start a separate chat" }));
    expect(navigate).toHaveBeenCalledWith("/iq");
    expect(screen.queryByText(LABEL_WOULD_RISE_NOTICE)).toBeNull();
  });
});
