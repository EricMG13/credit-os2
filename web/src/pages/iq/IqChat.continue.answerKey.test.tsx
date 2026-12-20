import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SessionReply } from "./api";
import { IqChat } from "./IqChat";

const SOURCE_ID = "11111111111111111111111111111111";
const DEST_ID = "22222222222222222222222222222222";
const NO_SPEND_MONEY = /[$£€]|\bUSD\b/i;

type ChatMsg = SessionReply["messages"][number];
type ChatEvent = { seq: number; messageId: number | null; kind: string; body: string };

function makeMessage(over: Partial<ChatMsg> = {}): ChatMsg {
  return {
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
  };
}

function makeSession(over: Partial<SessionReply> = {}): SessionReply {
  return {
    id: SOURCE_ID,
    label: "public",
    state: "open",
    rev: 1,
    lastSeq: 1,
    messages: [],
    files: [],
    budget: { percent: 0, state: "OK", cause: null, since: null, remedy: null },
    adminReads: [],
    ...over,
  };
}

const requestUrl = (input: RequestInfo | URL) =>
  typeof input === "string" ? input : input instanceof URL ? input.href : input.url;

const waitForever = () => new Promise<Response>(() => undefined);
const jsonReply = (data: unknown, status = 200) => Promise.resolve(Response.json(data, { status }));
const parseRev = (init?: RequestInit) =>
  (JSON.parse(typeof init?.body === "string" ? init.body : "{}") as { rev: number }).rev;

function makeDeferred() {
  let resolve!: (r: Response | PromiseLike<Response>) => void;
  const promise = new Promise<Response>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

function sendPrompt(text: string) {
  fireEvent.change(screen.getByRole("textbox"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("IqChat continuation (1a-45)", () => {
  it("hides Continue in a new chat on an open session that fits", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((input) => {
        const url = requestUrl(input);
        if (url === `/connected/iq/sessions/${SOURCE_ID}`) return jsonReply(makeSession());
        if (url === `/connected/iq/sessions/${SOURCE_ID}/messages`) {
          return jsonReply({ rev: 2, messageId: 10, lastSeq: 2 }, 202);
        }
        return waitForever();
      }),
    );
    render(<IqChat sessionId={SOURCE_ID} />);
    await screen.findByRole("textbox");
    expect(screen.queryByRole("button", { name: "Continue in a new chat" })).toBeNull();
    sendPrompt("Short question");
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    });
    expect(screen.queryByRole("button", { name: "Continue in a new chat" })).toBeNull();
  });

  it.each([
    ["will_not_fit", 413, "This chat is too long for its model."],
    ["session_closed", 409, "This chat is closed."],
  ])("shows Continue in a new chat button on %s", async (error, status, message) => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((input) => {
        const url = requestUrl(input);
        if (url === `/connected/iq/sessions/${SOURCE_ID}`) return jsonReply(makeSession());
        if (url === `/connected/iq/sessions/${SOURCE_ID}/messages`) {
          return jsonReply({ error, message }, status);
        }
        return waitForever();
      }),
    );
    render(<IqChat sessionId={SOURCE_ID} />);
    await screen.findByRole("textbox");
    sendPrompt("Too long");
    const button = await screen.findByRole("button", { name: "Continue in a new chat" });
    expect(button).toBeEnabled();
    expect(screen.getAllByText("Continue in a new chat")).toHaveLength(1);
  });

  it("shows Continue in a new chat on an archived session", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((input) => {
        const url = requestUrl(input);
        if (url === `/connected/iq/sessions/${SOURCE_ID}`) {
          return jsonReply(makeSession({ state: "archived", rev: 3 }));
        }
        return waitForever();
      }),
    );
    render(<IqChat sessionId={SOURCE_ID} />);
    const button = await screen.findByRole("button", { name: "Continue in a new chat" });
    expect(button).toBeEnabled();
  });

  it("draws Summarising with no link on 202 and navigates on continued:<destId>", async () => {
    const navigate = vi.fn<(path: string) => void>();
    const pollGate = makeDeferred();
    let seenRev: number | undefined;
    const pollQueries: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((input, init) => {
        const url = requestUrl(input);
        if (url === `/connected/iq/sessions/${SOURCE_ID}`) {
          return jsonReply(makeSession({ state: "archived", rev: 4, lastSeq: 7 }));
        }
        if (url === `/connected/iq/sessions/${SOURCE_ID}/continue`) {
          seenRev = parseRev(init);
          return jsonReply({ messageId: 12, rev: 5, lastSeq: 8 }, 202);
        }
        if (url.startsWith(`/connected/iq/sessions/${SOURCE_ID}/events`)) {
          pollQueries.push(url);
          if (url.includes("after=7&wait=25")) return pollGate.promise;
          return waitForever();
        }
        return waitForever();
      }),
    );
    render(<IqChat sessionId={SOURCE_ID} navigate={navigate} />);
    const continueBtn = await screen.findByRole("button", { name: "Continue in a new chat" });
    fireEvent.click(continueBtn);
    await waitFor(() => {
      expect(seenRev).toBe(4);
    });
    const statusText = await screen.findByText("Summarising the earlier chat");
    expect(statusText).toBeVisible();
    expect(statusText.closest('[role="status"]')).toBeVisible();
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByRole("button", { name: "Continue in a new chat" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    expect(screen.getByRole("textbox")).toBeDisabled();
    await waitFor(() => {
      expect(pollQueries.some((q) => q.includes("after=7&wait=25"))).toBe(true);
    });
    const ev: ChatEvent = {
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
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((input) => {
        const url = requestUrl(input);
        if (url === `/connected/iq/sessions/${SOURCE_ID}`) {
          return jsonReply(makeSession({ state: "archived", rev: 2 }));
        }
        if (url === `/connected/iq/sessions/${SOURCE_ID}/continue`) {
          return jsonReply({ id: DEST_ID, label: "public", rev: 1 }, 201);
        }
        return waitForever();
      }),
    );
    render(<IqChat sessionId={SOURCE_ID} navigate={navigate} />);
    fireEvent.click(await screen.findByRole("button", { name: "Continue in a new chat" }));
    await waitFor(() => {
      expect(navigate).toHaveBeenCalledWith(`/iq/s/${DEST_ID}`);
    });
  });

  it("draws summary opening notice and renders host opening text verbatim", async () => {
    const eventQueries: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((input) => {
        const url = requestUrl(input);
        if (url === `/connected/iq/sessions/${DEST_ID}`) {
          return jsonReply(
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
          );
        }
        if (url.startsWith(`/connected/iq/sessions/${DEST_ID}/events`)) {
          eventQueries.push(url);
        }
        return waitForever();
      }),
    );
    render(<IqChat sessionId={DEST_ID} />);
    expect(
      await screen.findByText("This chat starts from a summary of the earlier one"),
    ).toBeVisible();
    expect(screen.getByText("Total debt is USD 1,250m with 4.2x leverage.")).toBeVisible();
    expect(eventQueries.some((q) => q.includes("wait=0"))).toBe(false);
  });

  it("draws empty opening notice from events when destination starts empty", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((input) => {
        const url = requestUrl(input);
        if (url === `/connected/iq/sessions/${DEST_ID}`) {
          return jsonReply(makeSession({ id: DEST_ID, lastSeq: 1, messages: [] }));
        }
        if (url === `/connected/iq/sessions/${DEST_ID}/events?after=0&wait=0`) {
          const ev: ChatEvent = { seq: 1, messageId: null, kind: "notice", body: "opening:empty" };
          return jsonReply({ events: [ev], lastSeq: 1, more: false });
        }
        return waitForever();
      }),
    );
    render(<IqChat sessionId={DEST_ID} />);
    expect(
      await screen.findByText("The earlier chat could not be summarised. This chat starts empty"),
    ).toBeVisible();
  });

  it("draws empty opening notice when opening:empty arrives live via SessionPoller", async () => {
    let polls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((input) => {
        const url = requestUrl(input);
        if (url === `/connected/iq/sessions/${DEST_ID}`) {
          return jsonReply(makeSession({ id: DEST_ID, lastSeq: 0, messages: [] }));
        }
        if (url.startsWith(`/connected/iq/sessions/${DEST_ID}/events`)) {
          polls += 1;
          if (polls === 1) {
            const ev: ChatEvent = {
              seq: 1,
              messageId: null,
              kind: "notice",
              body: "opening:empty",
            };
            return jsonReply({ events: [ev], lastSeq: 1, more: false });
          }
        }
        return waitForever();
      }),
    );
    render(<IqChat sessionId={DEST_ID} />);
    expect(
      await screen.findByText("The earlier chat could not be summarised. This chat starts empty"),
    ).toBeVisible();
  });

  it("fetches budget once on 402 stopped during continue with zero money", async () => {
    let budgetCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((input) => {
        const url = requestUrl(input);
        if (url === `/connected/iq/sessions/${SOURCE_ID}`) {
          return jsonReply(makeSession({ state: "archived", rev: 2 }));
        }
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
        return waitForever();
      }),
    );
    const { container } = render(<IqChat sessionId={SOURCE_ID} />);
    fireEvent.click(await screen.findByRole("button", { name: "Continue in a new chat" }));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Stopped")).toBeVisible();
    expect(within(alert).getByText("monthly budget")).toBeVisible();
    expect(within(alert).getByText("An Admin can clear this")).toBeVisible();
    expect(budgetCalls).toBe(1);
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("reloads on 409 revision_conflict, keeps Continue, and retries with new rev", async () => {
    const navigate = vi.fn<(path: string) => void>();
    const sentRevs: number[] = [];
    let continueCalls = 0;
    const current = makeSession({
      rev: 5,
      lastSeq: 6,
      messages: [makeMessage({ id: 9, seq: 5, role: "assistant", body: "Updated elsewhere." })],
    });
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((input, init) => {
        const url = requestUrl(input);
        if (url === `/connected/iq/sessions/${SOURCE_ID}`) {
          return jsonReply(makeSession({ rev: 1 }));
        }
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
        return waitForever();
      }),
    );
    render(<IqChat sessionId={SOURCE_ID} navigate={navigate} />);
    await screen.findByRole("textbox");
    sendPrompt("Very long prompt");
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
