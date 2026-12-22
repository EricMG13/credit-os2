import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { SessionReply } from "./api";
import { IqChat } from "./IqChat";
import {
  eventBatchReply,
  expectStoppedAlert,
  installIqTestCleanup,
  type IqTestEvent,
  jsonReply,
  makeDeferred,
  makeMessage,
  makeSession,
  mockFetch,
  parseRequestBody,
  pendingResponse,
  sendChatPrompt,
  urlOf,
} from "./iqTestHelpers";

const SOURCE_ID = "11111111111111111111111111111111";
const DEST_ID = "22222222222222222222222222222222";

const sourceSession = (over: Partial<SessionReply> = {}) => makeSession({ id: SOURCE_ID, ...over });
const parseRev = (init?: RequestInit) => (parseRequestBody(init) as { rev: number }).rev;

function serveContinueChat(
  sessionId: string,
  sessionReply: SessionReply,
  onRoute?: (url: string, init?: RequestInit) => Promise<Response> | undefined,
) {
  mockFetch((input, init) => {
    const url = urlOf(input);
    if (url === `/connected/iq/sessions/${sessionId}`) return jsonReply(sessionReply);
    return onRoute?.(url, init) ?? pendingResponse();
  });
}

installIqTestCleanup();

describe("IqChat continuation (1a-45)", () => {
  it("hides Continue in a new chat on an open session that fits", async () => {
    serveContinueChat(SOURCE_ID, sourceSession(), (url) =>
      url === `/connected/iq/sessions/${SOURCE_ID}/messages`
        ? jsonReply({ rev: 2, messageId: 10, lastSeq: 2 }, 202)
        : undefined,
    );
    render(<IqChat sessionId={SOURCE_ID} />);
    await screen.findByRole("textbox");
    expect(screen.queryByRole("button", { name: "Continue in a new chat" })).toBeNull();
    sendChatPrompt("Short question");
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    });
    expect(screen.queryByRole("button", { name: "Continue in a new chat" })).toBeNull();
  });

  it.each([
    ["will_not_fit", 413, "This chat is too long for its model."],
    ["session_closed", 409, "This chat is closed."],
  ])("shows Continue in a new chat button on %s", async (error, status, message) => {
    serveContinueChat(SOURCE_ID, sourceSession(), (url) =>
      url === `/connected/iq/sessions/${SOURCE_ID}/messages`
        ? jsonReply({ error, message }, status)
        : undefined,
    );
    render(<IqChat sessionId={SOURCE_ID} />);
    await screen.findByRole("textbox");
    sendChatPrompt("Too long");
    const button = await screen.findByRole("button", { name: "Continue in a new chat" });
    expect(button).toBeEnabled();
    expect(screen.getAllByText("Continue in a new chat")).toHaveLength(1);
  });

  it("shows Continue in a new chat on an archived session", async () => {
    serveContinueChat(SOURCE_ID, sourceSession({ state: "archived", rev: 3 }));
    render(<IqChat sessionId={SOURCE_ID} />);
    const button = await screen.findByRole("button", { name: "Continue in a new chat" });
    expect(button).toBeEnabled();
  });

  it("draws Summarising with no link on 202 and navigates on continued:<destId>", async () => {
    const navigate = vi.fn<(path: string) => void>();
    const pollGate = makeDeferred();
    let seenRev: number | undefined;
    const pollQueries: string[] = [];
    serveContinueChat(
      SOURCE_ID,
      sourceSession({ state: "archived", rev: 4, lastSeq: 7 }),
      (url, init) => {
        if (url === `/connected/iq/sessions/${SOURCE_ID}/continue`) {
          seenRev = parseRev(init);
          return jsonReply({ messageId: 12, rev: 5, lastSeq: 8 }, 202);
        }
        if (url.startsWith(`/connected/iq/sessions/${SOURCE_ID}/events`)) {
          pollQueries.push(url);
          if (url.includes("after=7&wait=25")) return pollGate.promise;
        }
        return undefined;
      },
    );
    render(<IqChat sessionId={SOURCE_ID} navigate={navigate} />);
    const continueBtn = await screen.findByRole("button", { name: "Continue in a new chat" });
    fireEvent.click(continueBtn);
    await waitFor(() => {
      expect(seenRev).toBe(4);
    });
    const statusText = await screen.findByText("Summarising the earlier chat");
    expect(statusText).toBeVisible();
    const statusEl = statusText.closest<HTMLElement>('[role="status"]');
    if (!statusEl) throw new Error("Expected summarising status");
    expect(statusEl).toBeVisible();
    expect(within(statusEl).queryByRole("link")).toBeNull();
    expect(screen.getByRole("button", { name: "Continue in a new chat" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    expect(screen.getByRole("textbox")).toBeDisabled();
    await waitFor(() => {
      expect(pollQueries.some((q) => q.includes("after=7&wait=25"))).toBe(true);
    });
    const ev: IqTestEvent = {
      seq: 9,
      messageId: null,
      kind: "notice",
      body: `continued:${DEST_ID}`,
    };
    pollGate.resolve(Response.json({ events: [ev], lastSeq: 9, more: false }));
    await waitFor(() => {
      expect(navigate).toHaveBeenCalledWith(`/iq/s/${DEST_ID}`);
    });
  });

  it("navigates immediately on a 201 continue reply", async () => {
    const navigate = vi.fn<(path: string) => void>();
    serveContinueChat(SOURCE_ID, sourceSession({ state: "archived", rev: 2 }), (url) =>
      url === `/connected/iq/sessions/${SOURCE_ID}/continue`
        ? jsonReply({ id: DEST_ID, label: "public", rev: 1 }, 201)
        : undefined,
    );
    render(<IqChat sessionId={SOURCE_ID} navigate={navigate} />);
    fireEvent.click(await screen.findByRole("button", { name: "Continue in a new chat" }));
    await waitFor(() => {
      expect(navigate).toHaveBeenCalledWith(`/iq/s/${DEST_ID}`);
    });
  });

  it("draws summary opening notice and renders host opening text verbatim", async () => {
    const eventQueries: string[] = [];
    serveContinueChat(
      DEST_ID,
      makeSession({
        id: DEST_ID,
        lastSeq: 1,
        messages: [
          makeMessage({
            id: 1,
            seq: 1,
            role: "host",
            kind: "opening",
            body: "Total debt is USD 1,250m with 4.2x leverage.",
          }),
        ],
      }),
      (url) => {
        if (url.startsWith(`/connected/iq/sessions/${DEST_ID}/events`)) {
          eventQueries.push(url);
        }
        return undefined;
      },
    );
    render(<IqChat sessionId={DEST_ID} />);
    expect(
      await screen.findByText("This chat starts from a summary of the earlier one"),
    ).toBeVisible();
    expect(screen.getByText("Total debt is USD 1,250m with 4.2x leverage.")).toBeVisible();
    expect(eventQueries.some((q) => q.includes("wait=0"))).toBe(false);
  });

  it("draws empty opening notice from events when destination starts empty", async () => {
    serveContinueChat(DEST_ID, makeSession({ id: DEST_ID, lastSeq: 1, messages: [] }), (url) => {
      if (url === `/connected/iq/sessions/${DEST_ID}/events?after=0&wait=0`) {
        const ev: IqTestEvent = { seq: 1, messageId: null, kind: "notice", body: "opening:empty" };
        return eventBatchReply([ev], 1);
      }
      return undefined;
    });
    render(<IqChat sessionId={DEST_ID} />);
    expect(
      await screen.findByText("The earlier chat could not be summarised. This chat starts empty"),
    ).toBeVisible();
  });

  it("draws empty opening notice when opening:empty arrives live via SessionPoller", async () => {
    let polls = 0;
    serveContinueChat(DEST_ID, makeSession({ id: DEST_ID, lastSeq: 0, messages: [] }), (url) => {
      if (url.startsWith(`/connected/iq/sessions/${DEST_ID}/events`)) {
        polls += 1;
        if (polls === 1) {
          const ev: IqTestEvent = {
            seq: 1,
            messageId: null,
            kind: "notice",
            body: "opening:empty",
          };
          return eventBatchReply([ev], 1);
        }
      }
      return undefined;
    });
    render(<IqChat sessionId={DEST_ID} />);
    expect(
      await screen.findByText("The earlier chat could not be summarised. This chat starts empty"),
    ).toBeVisible();
  });

  it("fetches budget once on 402 stopped during continue with zero money", async () => {
    let budgetCalls = 0;
    serveContinueChat(SOURCE_ID, sourceSession({ state: "archived", rev: 2 }), (url) => {
      if (url === `/connected/iq/sessions/${SOURCE_ID}/continue`) {
        return jsonReply(
          { error: "stopped", cause: "monthly budget", message: "Continuation is stopped." },
          402,
        );
      }
      if (url === "/connected/iq/budget") {
        budgetCalls += 1;
        return jsonReply({
          percent: 100,
          state: "Stopped",
          cause: "monthly budget",
          since: "2026-12-20T00:00:00Z",
          remedy: "clear",
        });
      }
      return undefined;
    });
    const { container } = render(<IqChat sessionId={SOURCE_ID} />);
    fireEvent.click(await screen.findByRole("button", { name: "Continue in a new chat" }));
    await expectStoppedAlert(
      container,
      ["Stopped", "monthly budget", "An Admin can clear this"],
      () => budgetCalls,
    );
  });

  it("reloads on 409 revision_conflict, keeps Continue, and retries with new rev", async () => {
    const navigate = vi.fn<(path: string) => void>();
    const sentRevs: number[] = [];
    let continueCalls = 0;
    const current = sourceSession({
      rev: 5,
      lastSeq: 6,
      messages: [makeMessage({ id: 9, seq: 5, role: "assistant", body: "Updated elsewhere." })],
    });
    serveContinueChat(SOURCE_ID, sourceSession({ rev: 1 }), (url, init) => {
      if (url === `/connected/iq/sessions/${SOURCE_ID}/messages`) {
        return jsonReply({ error: "will_not_fit", message: "Too long." }, 413);
      }
      if (url === `/connected/iq/sessions/${SOURCE_ID}/continue`) {
        sentRevs.push(parseRev(init));
        continueCalls += 1;
        if (continueCalls === 1) {
          return jsonReply(
            { error: "revision_conflict", message: "Changed elsewhere.", current },
            409,
          );
        }
        return jsonReply({ id: DEST_ID, label: "public", rev: 1 }, 201);
      }
      return undefined;
    });
    render(<IqChat sessionId={SOURCE_ID} navigate={navigate} />);
    await screen.findByRole("textbox");
    sendChatPrompt("Very long prompt");
    fireEvent.click(await screen.findByRole("button", { name: "Continue in a new chat" }));
    expect(
      await screen.findByText("This chat changed in another tab and has been reloaded"),
    ).toBeVisible();
    expect(screen.getByText("Updated elsewhere.")).toBeVisible();
    const retryContinue = screen.getByRole("button", { name: "Continue in a new chat" });
    expect(retryContinue).toBeEnabled();
    fireEvent.click(retryContinue);
    await waitFor(() => {
      expect(sentRevs).toEqual([1, 5]);
      expect(navigate).toHaveBeenCalledWith(`/iq/s/${DEST_ID}`);
    });
  });
});
