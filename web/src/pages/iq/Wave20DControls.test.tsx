import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { QueueStateReply } from "./api";
import type { ChainMode, ChainReply, ViewFirstRequired } from "./apiV2";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
import { WorkflowCards } from "./WorkflowCards";

const base = `/connected/iq/sessions/${H.TEST_SID}`;
const continuePath = `${base}/chains/chain/continue`;
const operationId = expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown;
const button = (name: string) => screen.getByRole("button", { name });
const click = (name: string) => fireEvent.click(button(name));
const change = (input: HTMLElement, value: string) =>
  fireEvent.change(input, { target: { value } });
function requests(path: string, method: string) {
  return vi
    .mocked(fetch)
    .mock.calls.filter(([input, init]) => H.urlOf(input) === path && init?.method === method);
}
const continueBodies = () =>
  requests(continuePath, "POST").map(([, init]) => H.parseRequestBody(init));
const turnEvent = (rev: number, state = "complete") =>
  H.eventBatchReply(
    [{ seq: 2, messageId: 31, kind: "state", body: JSON.stringify({ state, rev }) }],
    2,
  );

const names = ["ISS-A", "ISS-B", "ISS-C"];
function chainAt(
  idx: number,
  mode: ChainMode = "guided",
  state: ChainReply["state"] = "needs_you",
): ChainReply {
  return {
    id: "chain",
    sessionId: H.TEST_SID,
    planKey: "six-step",
    mode,
    state,
    rev: idx + 2,
    thesisVersionId: null,
    evidenceOutcome: "use_run",
    steps: Array.from({ length: 6 }, (_, step) => {
      return {
        idx: step,
        skillId: step % 2 === 0 ? "covenants" : "liquidity",
        dependsOn: step === 0 ? [] : [step - 1],
        topicKey: `id:${names[Math.floor(step / 2)]?.toLowerCase() ?? ""}`,
        state: step < idx ? "ready" : step === idx ? state : "queued",
      };
    }),
  };
}

const points = ["direction", "what_would_change"] as const;
function viewFirstRequired(chain: ChainReply, idx: number) {
  return H.jsonReply(
    {
      error: "view_first_required",
      missingPoints: points,
      topicKey: chain.steps[idx]?.topicKey,
      topicLabel: names[Math.floor(idx / 2)],
      chain,
    },
    409,
  );
}

H.installIqTestCleanup();

it("EX-20D-03 offers Stop after send acknowledgement and scopes it to that turn", async () => {
  const send = H.makeDeferred();
  const stop = H.makeDeferred();
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base) return H.jsonReply(H.makeSession());
    if (path === `${base}/messages`) return send.promise;
    if (path === `${base}/stop`) return stop.promise;
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  await screen.findByRole("textbox", { name: "Question" });
  H.sendChatPrompt("Check maturity headroom");
  expect(requests(`${base}/messages`, "POST")).toHaveLength(1);
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  expect(requests(`${base}/stop`, "POST")).toHaveLength(0);
  send.resolve(Response.json({ messageId: 42, rev: 2, lastSeq: 2 }, { status: 202 }));
  fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
  const [[, init] = []] = requests(`${base}/stop`, "POST");
  expect(H.parseRequestBody(init)).toEqual({ messageId: 42 });
  expect(button("Stop")).toBeDisabled();
  await act(async () => {
    stop.resolve(Response.json({ stopped: true }));
    await stop.promise;
  });
  expect(button("Stop")).toBeDisabled();
});

it("EX-20D-04 reuses an unconfirmed operation only for an identical send", async () => {
  let sends = 0;
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base)
      return H.jsonReply(
        H.makeSession({
          capabilities: { queue: true, fork: false, memory: true, webSearch: true },
        }),
      );
    if (path === `${base}/messages`) {
      sends += 1;
      return sends < 3
        ? Promise.reject(new TypeError("Connection interrupted"))
        : H.jsonReply({ messageId: 42, rev: 2, lastSeq: 2 }, 202);
    }
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  const prompt = "Check maturity headroom";
  await screen.findByRole("textbox", { name: "Question" });
  H.sendChatPrompt(prompt);
  expect(await screen.findByText("The connection to the server failed.")).toBeVisible();
  click("Send");
  expect(await screen.findByText("The connection to the server failed.")).toBeVisible();
  vi.stubGlobal("crypto", { getRandomValues: crypto.getRandomValues.bind(crypto) });
  click("Web search");
  click("Send");
  expect(await screen.findByRole("button", { name: "Stop" })).toBeEnabled();
  const bodies = requests(`${base}/messages`, "POST").map(
    ([, init]) => H.parseRequestBody(init) as { operationId: string },
  );
  expect(bodies).toEqual([
    { rev: 1, text: prompt, operationId },
    { rev: 1, text: prompt, operationId: bodies[0]?.operationId },
    { rev: 1, text: prompt, operationId, webEnabled: true },
  ]);
  expect(bodies[2]?.operationId).not.toBe(bodies[0]?.operationId);
});

it("FE-M3 preserves an unconfirmed composer operation when a queue edit blocks Retry", async () => {
  const edit = H.makeDeferred();
  const prompt = "Check maturity headroom";
  const item = {
    id: 31,
    position: 1,
    body: "Original Q1",
    topicIds: [],
    acceptPrivate: false,
    createdAt: "2026-12-27T02:00:00Z",
  };
  const messages = [
    H.makeMessage({ id: 10, role: "analyst", body: prompt }),
    H.makeMessage({ id: 11, seq: 2, state: "interrupted" }),
  ];
  let queued: QueueStateReply = { items: [item], paused: true, pauseCause: "interrupted" };
  const sendBodies = () =>
    requests(`${base}/messages`, "POST").map(([, init]) => H.parseRequestBody(init));
  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    if (path === base) return H.jsonReply(H.makeSession({ rev: 2, lastSeq: 2, messages, queued }));
    if (path === `${base}/queue/31` && init?.method === "PATCH") return edit.promise;
    if (path === `${base}/messages`)
      return sendBodies().length === 1
        ? Promise.reject(new TypeError("Connection interrupted"))
        : H.jsonReply({ messageId: 42, rev: 3, lastSeq: 3 }, 202);
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  const composer = await screen.findByRole("textbox", { name: "Question" });
  H.sendChatPrompt(prompt);
  expect(await screen.findByText("The connection to the server failed.")).toBeVisible();
  expect(sendBodies()).toEqual([{ rev: 2, text: prompt, operationId }]);
  const [original] = sendBodies();

  click("Edit follow-up 1");
  change(screen.getByRole("textbox", { name: "Edit follow-up 1" }), "Edited Q1");
  click("Save");
  expect(requests(`${base}/queue/31`, "PATCH")).toHaveLength(1);
  expect(button("Send")).toBeDisabled();
  expect(button("Retry")).toBeEnabled();
  click("Retry");
  expect(sendBodies()).toEqual([original]);

  const edited = { ...item, body: "Edited Q1" };
  queued = { ...queued, items: [edited] };
  edit.resolve(Response.json({ item: edited, queued }));
  expect(await screen.findByText("Edited Q1", { selector: "span" })).toBeVisible();
  expect(composer).toHaveValue(prompt);
  click("Send");
  expect(await screen.findByRole("button", { name: "Stop" })).toBeEnabled();
  expect(sendBodies()).toEqual([original, original]);
});

it.each(["complete", "interrupted"] as const)(
  "handles an unconfirmed send after polling reveals a %s turn",
  async (state) => {
    const poll = H.makeDeferred();
    const prompt = "Check maturity headroom";
    let session = H.makeSession();
    H.mockFetch((input) => {
      const path = H.urlOf(input);
      if (path === base) return H.jsonReply(session);
      if (path === `${base}/messages`) {
        if (session.rev === 1) return Promise.reject(new TypeError("Connection interrupted"));
        return H.jsonReply(
          state === "complete"
            ? { messageId: 31, rev: 2, lastSeq: 2 }
            : { messageId: 32, rev: 4, lastSeq: 4 },
          202,
        );
      }
      if (path.startsWith(`${base}/events?after=1&`)) return poll.promise;
      return H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    const composer = await screen.findByRole("textbox", { name: "Question" });
    H.sendChatPrompt(prompt);
    expect(await screen.findByText("The connection to the server failed.")).toBeVisible();
    session = H.makeSession({
      rev: 3,
      lastSeq: 2,
      messages: [
        H.makeMessage({ id: 30, role: "analyst", body: prompt }),
        H.makeMessage({ id: 31, seq: 2, body: "Retained answer", state }),
      ],
    });
    poll.resolve(turnEvent(3, state));
    expect(await screen.findByText("Retained answer")).toBeVisible();
    expect(composer).toHaveValue(prompt);
    if (state === "complete") {
      click("Send");
      await waitFor(() => {
        expect(composer).toHaveValue("");
      });
    } else {
      click("Retry");
      expect(await screen.findByRole("button", { name: "Stop" })).toBeEnabled();
    }
    const [first, second] = requests(`${base}/messages`, "POST").map(
      ([, init]) => H.parseRequestBody(init) as { operationId: string },
    );
    expect(first).toEqual({ rev: 1, text: prompt, operationId });
    expect(second).toEqual({ rev: 3, text: prompt, operationId });
    if (state === "complete") expect(second?.operationId).toBe(first?.operationId);
    else expect(second?.operationId).not.toBe(first?.operationId);
  },
);

it("EX-20D-06 remounts view-first inputs when the issuer changes with identical required points", () => {
  const onAction = vi.fn();
  const target = (topic: string, stepIdx: number, rev: number): ViewFirstRequired => ({
    chainId: "chain",
    missingPoints: points,
    topicKey: `id:${topic.toLowerCase()}`,
    topicLabel: topic,
    stepIdx,
    rev,
  });
  const { rerender } = render(
    <WorkflowCards viewFirstTarget={target("ISS-A", 1, 3)} onAction={onAction} />,
  );
  expect(screen.getByRole("heading", { name: "Your view first — ISS-A" })).toBeVisible();
  change(screen.getByLabelText("Direction"), "Constructive");
  change(screen.getByLabelText("What would change the view"), "Weaker coverage");
  rerender(<WorkflowCards viewFirstTarget={target("ISS-B", 2, 4)} onAction={onAction} />);
  expect(screen.getByRole("heading", { name: "Your view first — ISS-B" })).toBeVisible();
  expect(screen.getByLabelText("Direction")).toHaveValue("");
  expect(screen.getByLabelText("What would change the view")).toHaveValue("");
  change(screen.getByLabelText("Direction"), "Cautious");
  change(screen.getByLabelText("What would change the view"), "Better liquidity");
  click("Save view-first");
  expect(onAction).toHaveBeenCalledExactlyOnceWith({
    kind: "vf",
    chainId: "chain",
    stepIdx: 2,
    rev: 4,
    topicKey: "id:iss-b",
    values: { direction: "Cautious", what_would_change: "Better liquidity" },
  });
});

it.each([
  [null, "Save view-first"],
  ["private_figure_warning", "Send anyway"],
  ["label_would_rise", "Turn this chat private"],
])("EX-20D-06 rejects stale view-first after %s", async (refusal, confirmation) => {
  const poll = H.makeDeferred();
  const next = chainAt(2);
  let chain = chainAt(1);
  let attempts = 0;
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base)
      return H.jsonReply(H.makeSession({ rev: chain.rev, lastSeq: chain === next ? 2 : 1 }));
    if (path === `${base}/chains`) return H.jsonReply({ chains: [chain] });
    if (path === continuePath) {
      if (++attempts === 2 && refusal) return H.jsonReply({ error: refusal, matchedCount: 1 }, 409);
      return viewFirstRequired(chain, chain === next ? 2 : 1);
    }
    if (path.startsWith(`${base}/events?`) && path.includes("after=1")) return poll.promise;
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
  expect(await screen.findByRole("heading", { name: "Your view first — ISS-A" })).toBeVisible();
  change(screen.getByLabelText("Direction"), "Constructive");
  change(screen.getByLabelText("What would change the view"), "Weaker coverage");
  if (refusal) {
    click("Save view-first");
    expect(await screen.findByRole("button", { name: confirmation })).toBeEnabled();
  }
  expect(continueBodies()).toEqual([
    { rev: 3 },
    ...(refusal
      ? [{ rev: 3, viewFirst: { direction: "Constructive", what_would_change: "Weaker coverage" } }]
      : []),
  ]);
  chain = next;
  poll.resolve(turnEvent(4));
  expect(await screen.findByText("Step 3 of 6")).toBeVisible();
  if (!refusal) expect(screen.getByLabelText("Direction")).toHaveValue("Constructive");
  click(confirmation);
  expect(await screen.findByRole("alert")).toHaveTextContent("The workflow step changed.");
  expect(continueBodies()).toHaveLength(refusal ? 2 : 1);
  expect(requests(`${base}/view-first`, "POST")).toHaveLength(0);
  click("Continue");
  expect(await screen.findByRole("heading", { name: "Your view first — ISS-B" })).toBeVisible();
  expect(screen.getByLabelText("Direction")).toHaveValue("");
});

it.each(["guided", "auto"] as const)("protects an open %s view-first draft", async (mode) => {
  const chain = chainAt(1, mode);
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base) return H.jsonReply(H.makeSession());
    if (path === `${base}/chains`) return H.jsonReply({ chains: [chain] });
    if (path === continuePath) return viewFirstRequired(chain, 1);
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
  const direction = await screen.findByLabelText("Direction");
  change(direction, "Constructive");
  expect(button("Continue")).toBeDisabled();
  click("Continue");
  expect(direction).toHaveValue("Constructive");
  expect(continueBodies()).toEqual([{ rev: 3 }]);
  expect(requests(`${base}/view-first`, "POST")).toHaveLength(0);
});

it("EX-20D-06 submits Grill view-first before sending explicit step confirmation", async () => {
  const queued = chainAt(2, "grill", "queued");
  const needsYou = { ...chainAt(2, "grill"), rev: 5 };
  const staged = { ...needsYou, rev: 6 };
  let attempts = 0;
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base) return H.jsonReply(H.makeSession());
    if (path === `${base}/chains`) return H.jsonReply({ chains: [queued] });
    if (path === continuePath) {
      attempts += 1;
      if (attempts === 1) return viewFirstRequired(needsYou, 2);
      if (attempts === 2)
        return H.jsonReply({ status: "needs_you", cause: "confirm", chain: staged });
      return H.jsonReply({
        status: "running",
        chain: { ...chainAt(2, "grill", "running"), rev: 7 },
      });
    }
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
  expect(await screen.findByRole("heading", { name: "Your view first — ISS-B" })).toBeVisible();
  const chain = within(screen.getByRole("region", { name: "Chain" }));
  expect(chain.getByText("Grill")).toBeVisible();
  expect(chain.getByText("Step 3 of 6")).toBeVisible();
  expect(button("Confirm step")).toBeDisabled();
  change(screen.getByLabelText("Direction"), "Cautious");
  change(screen.getByLabelText("What would change the view"), "Better liquidity");
  click("Save view-first");
  await waitFor(() => {
    expect(screen.queryByLabelText("Direction")).toBeNull();
  });
  expect(continueBodies()).toEqual([
    { rev: 4 },
    { rev: 5, viewFirst: { direction: "Cautious", what_would_change: "Better liquidity" } },
  ]);
  fireEvent.click(await screen.findByRole("button", { name: "Confirm step" }));
  await waitFor(() => {
    expect(continueBodies()).toHaveLength(3);
  });
  expect(continueBodies()[2]).toEqual({ rev: 6, confirmStepIdx: 2 });
});

it("EX-20D-07 resumes the interrupted fourth step with the three ready steps still visible", async () => {
  const interrupted = chainAt(3, "guided", "stopped");
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base) return H.jsonReply(H.makeSession());
    if (path === `${base}/chains`) return H.jsonReply({ chains: [interrupted] });
    if (path === continuePath)
      return H.jsonReply({
        status: "running",
        chain: { ...chainAt(3, "guided", "running"), rev: 6 },
      });
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  expect(await screen.findByText("Step 4 of 6")).toBeVisible();
  fireEvent.click(button("Resume step"));
  const list = within(screen.getByRole("list", { name: "Chain progress" }));
  await waitFor(() => {
    expect(list.getByText("Running")).toBeVisible();
  });
  expect(list.getAllByText("Ready")).toHaveLength(3);
  expect(continueBodies()).toEqual([{ rev: 5 }]);
  expect(requests(`${base}/messages`, "POST")).toHaveLength(0);
});

it("EX-20D-08 edits the queued body via PATCH and still cancels another follow-up", async () => {
  const first = {
    id: 31,
    position: 1,
    body: "Original Q1",
    topicIds: [],
    acceptPrivate: false,
    createdAt: "2026-12-27T02:00:00Z",
  };
  const second = { ...first, id: 32, position: 2, body: "Cancel me" };
  let queue: QueueStateReply = { items: [first, second], paused: true, pauseCause: "stopped" };
  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    if (path === base) return H.jsonReply(H.makeSession({ queued: queue }));
    if (path === `${base}/queue/31` && init?.method === "PATCH") {
      const { text } = H.parseRequestBody(init) as { text: string };
      const item = { ...first, body: text };
      queue = { ...queue, items: [item, second] };
      return H.jsonReply({ item, queued: queue });
    }
    if (path === `${base}/queue/32` && init?.method === "DELETE") {
      queue = { ...queue, items: queue.items.filter(({ id }) => id !== 32) };
      return H.jsonReply(queue);
    }
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  const tray = within(await screen.findByRole("region", { name: "Queued follow-ups" }));
  expect(tray.getByText("Queue paused")).toBeVisible();
  const edit = () => {
    fireEvent.click(tray.getByRole("button", { name: "Edit follow-up 1" }));
    return tray.getByRole("textbox", { name: "Edit follow-up 1" });
  };
  const discarded = edit();
  expect(discarded).toHaveFocus();
  change(discarded, "Discard this edit");
  fireEvent.click(tray.getByRole("button", { name: "Cancel" }));
  expect(tray.getByText("Original Q1")).toBeVisible();
  expect(tray.getByRole("button", { name: "Edit follow-up 1" })).toHaveFocus();
  expect(
    vi
      .mocked(fetch)
      .mock.calls.filter(([, init]) => init?.method === "PATCH" || init?.method === "DELETE"),
  ).toHaveLength(0);
  const editor = edit();
  expect(editor).toHaveValue("Original Q1");
  change(editor, "Edited Q1");
  fireEvent.click(tray.getByRole("button", { name: "Save" }));
  expect(await tray.findByText("Edited Q1", { selector: "span" })).toBeVisible();
  expect(tray.getByRole("button", { name: "Edit follow-up 1" })).toHaveFocus();
  expect(tray.queryByText("Original Q1")).toBeNull();
  expect(requests(`${base}/queue/31`, "PATCH").map(([, init]) => H.parseRequestBody(init))).toEqual(
    [{ text: "Edited Q1" }],
  );
  fireEvent.click(tray.getByRole("button", { name: "Cancel follow-up 2" }));
  await waitFor(() => {
    expect(tray.queryByText("Cancel me")).toBeNull();
  });
  expect(requests(`${base}/queue/32`, "DELETE")).toHaveLength(1);
  expect(tray.getByText("Edited Q1")).toBeVisible();
});
