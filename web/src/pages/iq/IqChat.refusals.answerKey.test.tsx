import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SessionReply } from "./api";
import { IqChat } from "./IqChat";

const SID = "0123456789abcdef0123456789abcdef";
const NO_SPEND_MONEY = /[$£€]|\bUSD\b/i;
type Msg = SessionReply["messages"][number];
type Budget = SessionReply["budget"];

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

const bodyOf = (init?: RequestInit) =>
  JSON.parse(typeof init?.body === "string" ? init.body : "{}") as { rev: number; text: string };

function sendQuestion(text: string) {
  fireEvent.change(screen.getByRole("textbox"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
}

function serveStopped(initial: SessionReply, budget: Budget) {
  let budgetCalls = 0;
  mockFetch((input) => {
    const url = urlOf(input);
    if (url === `/connected/iq/sessions/${SID}`) return json(initial);
    if (url === `/connected/iq/sessions/${SID}/messages`) {
      return json(
        { error: "stopped", cause: "monthly budget", message: "Sending is stopped." },
        402,
      );
    }
    if (url === "/connected/iq/budget") {
      budgetCalls += 1;
      return json(budget);
    }
    return pending();
  });
  return () => budgetCalls;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("IqChat refusals (1a-2, Q-17, T-8, 1a-10, R-24, D1474)", () => {
  it("1a-2 fetches budget once on 402 stopped and draws raise with no money", async () => {
    const budget: Budget = {
      percent: 90,
      state: "Stopped",
      cause: "monthly budget",
      since: null,
      remedy: "raise",
    };
    const getBudgetCalls = serveStopped(sess({ budget }), budget);
    const { container } = render(<IqChat sessionId={SID} />);
    await screen.findByRole("textbox");
    sendQuestion("Check covenants");
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Stopped")).toBeVisible();
    expect(within(alert).getByText("monthly budget")).toBeVisible();
    expect(within(alert).getByText("An Admin can raise the budget")).toBeVisible();
    expect(getBudgetCalls()).toBe(1);
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("Q-17 draws clear remedy for a stored monthly stop", async () => {
    const getBudgetCalls = serveStopped(sess(), {
      percent: 100,
      state: "Stopped",
      cause: "monthly budget",
      since: "2026-12-20T00:00:00Z",
      remedy: "clear",
    });
    const { container } = render(<IqChat sessionId={SID} />);
    await screen.findByRole("textbox");
    sendQuestion("Check liquidity");
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Stopped")).toBeVisible();
    expect(within(alert).getByText("monthly budget")).toBeVisible();
    expect(within(alert).getByText("An Admin can clear this")).toBeVisible();
    expect(getBudgetCalls()).toBe(1);
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("Q-17 draws raise remedy for an unaffordable hold with no stop row", async () => {
    const getBudgetCalls = serveStopped(sess(), {
      percent: 90,
      state: "Stopped",
      cause: "monthly budget",
      since: null,
      remedy: "raise",
    });
    const { container } = render(<IqChat sessionId={SID} />);
    await screen.findByRole("textbox");
    sendQuestion("Check cash");
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Stopped")).toBeVisible();
    expect(within(alert).getByText("monthly budget")).toBeVisible();
    expect(within(alert).getByText("An Admin can raise the budget")).toBeVisible();
    expect(getBudgetCalls()).toBe(1);
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("does not guess a stopped remedy when the budget check fails", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(sess());
      if (url === `/connected/iq/sessions/${SID}/messages`) {
        return json(
          { error: "stopped", cause: "monthly budget", message: "Sending is stopped." },
          402,
        );
      }
      if (url === "/connected/iq/budget") return json({ message: "Unavailable" }, 500);
      return pending();
    });
    const { container } = render(<IqChat sessionId={SID} />);
    await screen.findByRole("textbox");
    sendQuestion("Check leverage");
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Stopped")).toBeVisible();
    expect(within(alert).getByText("monthly budget")).toBeVisible();
    expect(within(alert).getByText("Could not check which action is needed.")).toBeVisible();
    expect(within(alert).queryByText("An Admin can raise the budget")).toBeNull();
    expect(within(alert).queryByText("An Admin can clear this")).toBeNull();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
    expect(warn).toHaveBeenCalled();
  });

  it("T-8 draws dearer-model sentences while keeping account state OK and zero money", async () => {
    const budget: Budget = { percent: 15, state: "OK", cause: null, since: null, remedy: null };
    const getBudgetCalls = serveStopped(sess({ budget }), budget);
    const { container } = render(<IqChat sessionId={SID} />);
    await screen.findByRole("textbox");
    sendQuestion("Run deep check");
    const alert = await screen.findByRole("alert");
    expect(
      within(alert).getByText(
        "Stopped: this chat's model needs more than is left of this month's budget.",
      ),
    ).toBeVisible();
    expect(
      within(alert).getByText("An Admin can raise the budget, or start a new chat."),
    ).toBeVisible();
    expect(screen.getByText("OK")).toBeVisible();
    expect(getBudgetCalls()).toBe(1);
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("1a-10 reloads current transcript on revision_conflict and keeps typed text", async () => {
    const current = sess({
      rev: 3,
      lastSeq: 4,
      messages: [
        msg({ id: 1, seq: 1, role: "analyst", body: "Other tab question" }),
        msg({ id: 2, seq: 2, role: "assistant", body: "Other tab answer." }),
      ],
    });
    const sentRevs: number[] = [];
    let sendCount = 0;
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(sess({ rev: 1, lastSeq: 1 }));
      if (url !== `/connected/iq/sessions/${SID}/messages`) return pending();
      sentRevs.push(bodyOf(init).rev);
      sendCount += 1;
      if (sendCount === 1) {
        return json(
          { error: "revision_conflict", message: "This changed elsewhere.", current },
          409,
        );
      }
      return json({ rev: 4, messageId: 3, lastSeq: 5 }, 202);
    });
    render(<IqChat sessionId={SID} />);
    const textbox = await screen.findByRole("textbox");
    fireEvent.change(textbox, { target: { value: "Follow-up question" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(
      await screen.findByText("This chat changed in another tab and has been reloaded"),
    ).toBeVisible();
    expect(screen.getByText("Other tab question")).toBeVisible();
    expect(screen.getByText("Other tab answer.")).toBeVisible();
    expect(screen.getByRole("textbox")).toHaveValue("Follow-up question");
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => {
      expect(sentRevs).toEqual([1, 3]);
    });
  });

  it("marks an interrupted answer and resends its preceding prompt on Retry", async () => {
    let sentBody: { rev: number; text: string } | undefined;
    const data = sess({
      rev: 5,
      lastSeq: 3,
      messages: [
        msg({ id: 1, seq: 1, role: "analyst", body: "What is leverage?" }),
        msg({ id: 2, seq: 2, role: "assistant", body: "Partial reply", state: "interrupted" }),
      ],
    });
    mockFetch((input, init) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(data);
      if (url === `/connected/iq/sessions/${SID}/messages`) {
        sentBody = bodyOf(init);
        return json({ rev: 6, messageId: 3, lastSeq: 4 }, 202);
      }
      return pending();
    });
    render(<IqChat sessionId={SID} />);
    expect(await screen.findByText("Interrupted")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => {
      expect(sentBody).toEqual({ rev: 5, text: "What is leverage?" });
    });
  });

  it.each([
    [
      "not_this_build",
      "The analyst inputs store was not made by this build. Analyst inputs are off",
    ],
    [
      "unknown_version",
      "The analyst inputs store has a version this build does not know. Analyst inputs are off",
    ],
    [
      "not_private",
      "The analyst inputs folder or file is open to other users. Analyst inputs are off",
    ],
    ["cannot_open", "The analyst inputs store could not be opened. Analyst inputs are off"],
  ])("R-24 draws iq_unavailable and Admin sentence for %s", async (reason, sentence) => {
    mockFetch(() =>
      json(
        {
          error: "iq_unavailable",
          message: "Analyst inputs are switched off on this service.",
          reason,
        },
        409,
      ),
    );
    render(<IqChat sessionId={SID} />);
    expect(await screen.findByText("IQ is switched off on this service")).toBeVisible();
    expect(screen.getByText(sentence)).toBeVisible();
  });

  it("draws only the iq_unavailable title when no Admin reason is present", async () => {
    mockFetch(() =>
      json({ error: "iq_unavailable", message: "Analyst inputs are switched off." }, 409),
    );
    render(<IqChat sessionId={SID} />);
    expect(await screen.findByText("IQ is switched off on this service")).toBeVisible();
    expect(screen.queryByText(/Analyst inputs are off/)).toBeNull();
  });

  it.each([
    ["will_not_fit", 413, "This chat is too long for its model. Continue in a new chat."],
    ["session_closed", 409, "This chat is closed. Continue in a new chat."],
  ])("draws Continue in a new chat for %s", async (error, status, message) => {
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(sess());
      if (url === `/connected/iq/sessions/${SID}/messages`) return json({ error, message }, status);
      return pending();
    });
    render(<IqChat sessionId={SID} />);
    await screen.findByRole("textbox");
    sendQuestion("Next turn");
    expect(await screen.findByText("Continue in a new chat")).toBeVisible();
  });

  it.each([
    ["runtime_unavailable", "The AI runtime is unavailable right now."],
    ["model_unavailable", "The selected model is not available."],
  ])("draws the reply sentence for %s", async (error, message) => {
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === `/connected/iq/sessions/${SID}`) return json(sess());
      if (url === `/connected/iq/sessions/${SID}/messages`) return json({ error, message }, 409);
      return pending();
    });
    render(<IqChat sessionId={SID} />);
    await screen.findByRole("textbox");
    sendQuestion("Next turn");
    expect(await screen.findByText(message)).toBeVisible();
  });

  it("does not reuse an earlier prompt across a blank analyst turn on Retry", async () => {
    const data = sess({
      rev: 5,
      lastSeq: 5,
      messages: [
        msg({ id: 1, seq: 1, role: "analyst", body: "Earlier question" }),
        msg({ id: 2, seq: 2, role: "assistant", body: "Earlier answer" }),
        msg({ id: 3, seq: 3, role: "analyst", body: "   " }),
        msg({ id: 4, seq: 4, role: "assistant", body: "Partial reply", state: "interrupted" }),
      ],
    });
    serveStopped(data, sess().budget);
    render(<IqChat sessionId={SID} />);
    expect(await screen.findByText("Interrupted")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });

  it("keeps created session and updates budget when a first turn on /iq is stopped", async () => {
    const navigate = vi.fn<(path: string) => void>();
    let createCalls = 0;
    let sendCalls = 0;
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/connected/iq/sessions") {
        createCalls += 1;
        return json({ id: SID, label: "public", rev: 1 }, 201);
      }
      if (url === `/connected/iq/sessions/${SID}/messages`) {
        sendCalls += 1;
        if (sendCalls === 1) {
          return json(
            { error: "stopped", cause: "monthly budget", message: "Sending is stopped." },
            402,
          );
        }
        return json({ rev: 2, messageId: 10, lastSeq: 1 }, 202);
      }
      if (url === "/connected/iq/budget") {
        return json({
          percent: 100,
          state: "Stopped",
          cause: "monthly budget",
          since: "2026-12-20T00:00:00Z",
          remedy: "clear",
        });
      }
      return pending();
    });
    render(<IqChat navigate={navigate} />);
    sendQuestion("First question");
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("An Admin can clear this")).toBeVisible();
    const budgetGroup = screen.getByRole("group", { name: "Account budget" });
    expect(within(budgetGroup).getByText("Stopped")).toBeVisible();
    expect(navigate).toHaveBeenCalledWith(`/iq/s/${SID}`);
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => {
      expect(sendCalls).toBe(2);
    });
    expect(createCalls).toBe(1);
  });

  it.each([
    [404, "not_found"],
    [403, "forbidden"],
    [403, "read_not_logged"],
  ])("draws PageNotFound for status %i (%s)", async (status, error) => {
    mockFetch(() => json({ error, message: "Refused." }, status));
    render(<IqChat sessionId={SID} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
  });
});
