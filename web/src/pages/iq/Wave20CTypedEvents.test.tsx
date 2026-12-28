import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { useEvents, type EventReply, type TypedResultEnvelope } from "./api";
import {
  applyLiveEvent,
  applySavedSession,
  applyWithholdingSignal,
  EMPTY_RESULTS,
  hiddenMessageIds,
  normalizeLegacyMessage,
  redactCachedSession,
} from "./eventReducer";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
H.installIqTestCleanup();
const cohortId = "a".repeat(32);
const jointId = "b".repeat(32);
const cohort = {
  schemaVersion: 1,
  resultId: cohortId,
  resultVersion: 1,
  messageId: 2,
  kind: "comparison",
  reviewState: "current",
  available: true,
  sourcePins: ["A", "B", "C", "D", "E", "F"].map((name) => ({ issuerKey: `ISS-${name}` })),
  payload: { multiple: "4.35x", peers: ["Dogwood Tiles", "4.5x", "5.1x"] },
} as const satisfies TypedResultEnvelope;
const pending = {
  ...cohort,
  resultId: jointId,
  messageId: null,
  stepId: "W-J",
  payload: { executionState: "pending" },
} as const;
const withheld = {
  schemaVersion: 1,
  resultId: cohortId,
  resultVersion: 2,
  available: false,
  status: "unavailable",
} as const;
const current = { requestEpoch: 0, authoritative: true };
const event = (result: TypedResultEnvelope, seq: number, replayed = false): EventReply => ({
  kind: "typed_result",
  body: JSON.stringify(result),
  messageId: result.messageId ?? null,
  seq,
  replayed,
});
const stale = { ...cohort, resultVersion: 2, reviewState: "needs_review" } as const;
const completed = (seq: number) => ({
  seq,
  messageId: 3,
  kind: "state",
  body: '{"state":"complete"}',
});

it("EX-20C-05 reconciles live and saved records across duplicate, stale and reordered delivery", () => {
  const message = H.makeMessage({ typedResult: cohort });
  const snapshot = H.makeSession({ messages: [message], pendingResults: [pending] });
  const started = applyLiveEvent(EMPTY_RESULTS, event(cohort, 12, true));
  const midStream = applySavedSession(started, snapshot, current);
  const live = applyLiveEvent(started, event(pending, 13));
  expect(midStream.byId).toEqual(live.byId);
  expect(live.replayedSeqs).toEqual(new Set([12]));
  expect(applyLiveEvent(live, event(stale, 12))).toBe(live);
  expect(applyLiveEvent(live, event(cohort, 14)).byId).toBe(live.byId);
  const advanced = applyLiveEvent(live, event(stale, 15));
  const reloaded = H.makeSession({ ...snapshot, messages: [{ ...message, typedResult: stale }] });
  expect(applySavedSession(EMPTY_RESULTS, reloaded, current).byId).toEqual(advanced.byId);
  expect(advanced.byId[cohortId]).toEqual(stale);
  expect(applyLiveEvent(advanced, event(cohort, 16)).byId).toBe(advanced.byId);
  expect(applyLiveEvent(advanced, event({ ...cohort, resultVersion: 2 }, 16)).byId).toBe(
    advanced.byId,
  );
  expect(applyLiveEvent(live, { ...event(cohort, 20), body: "{" })).toBe(live);
  expect(applySavedSession(EMPTY_RESULTS, H.makeSession(), current)).toBe(EMPTY_RESULTS);
});

it("EX-20C-05 keeps a withheld result unavailable until a fresh authoritative reload", () => {
  const visible = applyLiveEvent(EMPTY_RESULTS, event(stale, 15));
  const incoming = H.makeSession({ messages: [H.makeMessage({ typedResult: stale })] });
  const signal = applyWithholdingSignal(visible, {
    sessionId: incoming.id,
    withheldResultIds: [cohortId],
  });
  const expected = { ...withheld, messageId: 2 };
  expect(signal.byId[cohortId]).toEqual(expected);
  expect(applyLiveEvent(signal, event(stale, 16)).byId[cohortId]).toEqual(expected);
  expect(applySavedSession(signal, incoming, current)).toBe(signal);
  expect(applySavedSession(signal, incoming, { requestEpoch: 1, authoritative: false })).toBe(
    signal,
  );
  expect(applyLiveEvent(visible, event({ ...withheld, messageId: 2 }, 16)).byId[cohortId]).toEqual(
    expected,
  );
  const restored = applySavedSession(signal, incoming, { ...current, requestEpoch: 1 });
  expect(restored.byId[cohortId]).toEqual(stale);
  expect(restored.withheldSessionIds.size).toBe(0);
});

it("EX-20C-04 preserves legacy text with explicitly limited verification", () => {
  expect(normalizeLegacyMessage(H.makeMessage({ body: "Maturities are unchanged." }))).toEqual({
    body: "Maturities are unchanged.",
    kind: "legacy_text",
    verification: "limited",
    sourcePins: [],
  });
});
it("EX-20C-03 clears the transcript, sidebar and workflow while older requests settle", async () => {
  vi.stubGlobal("matchMedia", undefined);
  const sessionsPath = "/connected/iq/sessions";
  const path = `${sessionsPath}/${H.TEST_SID}`;
  const messages = [
    H.makeMessage({ id: 1, seq: 1, role: "analyst", body: "Include Dogwood Tiles." }),
    H.makeMessage({
      seq: 2,
      body: "Cohort 4.35x. Peers 4.5x and 5.1x.",
      typedResult: cohort,
      isChainStep: true,
      skillTopicId: "ISS-D",
      cites: [{ source: "Dogwood filing", run: null, asOf: null, fileId: 7 }],
    }),
    H.makeMessage({ id: 3, seq: 3, body: "An unrelated safe answer." }),
  ];
  const session = H.makeSession({ title: "Dogwood Tiles comparison", messages, lastSeq: 12 });
  const newer = { ...session, rev: 2, lastSeq: 14 };
  const chain = {
    id: "chain",
    sessionId: session.id,
    mode: "guided",
    state: "queued",
    planKey: "plan",
    rev: 1,
    thesisVersionId: null,
    evidenceOutcome: "use_run",
    steps: [
      {
        idx: 0,
        state: "queued",
        skillId: "covenants",
        dependsOn: [],
        topicKey: "id:iss-d",
        topicLabel: "Dogwood Tiles",
      },
    ],
  };
  const advance = H.makeDeferred();
  const tick = H.makeDeferred();
  const lateReload = H.makeDeferred();
  const lateChains = H.makeDeferred();
  const lateConflict = H.makeDeferred();
  const revoke = H.makeDeferred();
  const replies = [H.jsonReply(session), H.jsonReply(newer), lateReload.promise];
  const failed = { error: "request_failed", message: "Refresh failed." };
  const summary = { ...session, createdAt: "2026-12-01" };
  let loads = 0;
  let chainLoads = 0;
  H.mockFetch((input) => {
    const url = H.urlOf(input);
    if (url === sessionsPath)
      return H.jsonReply({
        sessions: [
          { ...summary, preview: "4.35x" },
          { ...summary, id: "manual", title: "Desk notes", titleSource: "user" },
        ],
      });
    if (url === path) return replies[loads++] ?? H.jsonReply(failed, 503);
    if (url === `${path}/chains`) {
      chainLoads += 1;
      return chainLoads === 1 ? H.jsonReply({ chains: [chain] }) : lateChains.promise;
    }
    if (url === `${path}/messages`) return lateConflict.promise;
    if (url.startsWith(`${path}/events?after=12&`)) return advance.promise;
    if (url.startsWith(`${path}/events?after=14&`)) return tick.promise;
    if (url.startsWith(`${path}/events?after=15&`)) return revoke.promise;
    return H.pendingResponse();
  });
  const { container } = render(<IqChat sessionId={session.id} />);
  const sidebar = await screen.findByRole("navigation", { name: "Chat sessions" });
  await within(sidebar).findByRole("link", { name: session.title ?? "" });
  expect(await screen.findByText(/Covenants.*Dogwood Tiles/)).toBeInTheDocument();
  fireEvent.change(screen.getByRole("searchbox", { name: "Search chats" }), {
    target: { value: "4.35x" },
  });
  H.sendChatPrompt("Check the next filing.");
  await waitFor(() => {
    expect(fetch).toHaveBeenCalledWith(`${path}/messages`, expect.anything());
  });
  advance.resolve(H.eventBatchReply([event(stale, 13), completed(14)], 14));
  expect(await screen.findByText("Needs review")).toBeVisible();
  await waitFor(() => {
    expect([loads, chainLoads]).toEqual([2, 2]);
  });
  tick.resolve(H.eventBatchReply([completed(15)], 15));
  await waitFor(() => {
    expect([loads, chainLoads]).toEqual([3, 2]);
  });
  revoke.resolve(
    H.jsonReply({
      events: [],
      lastSeq: 15,
      more: false,
      refreshRequired: true,
      withheldResultIds: [cohortId],
    }),
  );
  expect(await screen.findByText("Refresh failed.")).toBeVisible();
  expect(within(sidebar).getByText("No matching chats.")).toBeVisible();
  await act(async () => {
    lateReload.resolve(H.jsonReply(newer));
    lateChains.resolve(H.jsonReply({ chains: [chain] }));
    lateConflict.resolve(H.jsonReply({ error: "revision_conflict", current: newer }, 409));
    await lateConflict.promise;
  });
  await waitFor(() => {
    expect(loads).toBeGreaterThanOrEqual(5);
  });
  fireEvent.change(screen.getByRole("searchbox", { name: "Search chats" }), {
    target: { value: "" },
  });
  expect(within(sidebar).getByRole("link", { name: "Unavailable" })).toBeVisible();
  expect(within(sidebar).getByRole("link", { name: "Desk notes" })).toBeVisible();
  expect(screen.getByText("An unrelated safe answer.")).toBeVisible();
  expect(screen.getAllByText("Unavailable").length).toBeGreaterThanOrEqual(3);
  expect(container).not.toHaveTextContent(/Dogwood|4\.35x|4\.5x|5\.1x|ISS-D/);
});

const path = "/connected/iq/sessions/" + H.TEST_SID;
const restricted = H.makeMessage({ body: "Dogwood multiple 4.35x", typedResult: cohort });
const safe = H.makeMessage({ id: 4, seq: 4, body: "Safe issuer answer" });
const authorized = H.makeSession({
  title: "Dogwood chat",
  messages: [restricted, safe],
  lastSeq: 12,
});
const redacted = H.makeSession({
  ...authorized,
  rev: 2,
  title: "Unavailable",
  messages: [{ ...restricted, body: "Unavailable", typedResult: withheld }, safe],
});
const refresh = (events: EventReply[] = [], ids = [cohortId], messageIds: number[] = []) =>
  H.jsonReply({
    events,
    lastSeq: events.at(-1)?.seq ?? 12,
    more: false,
    refreshRequired: true,
    withheldResultIds: ids,
    withheldMessageIds: messageIds,
  });

it("advances the epoch for a renewed withholding but not for a repeated one", () => {
  const signal = { sessionId: authorized.id, withheldResultIds: [cohortId] };
  const held = applyWithholdingSignal(EMPTY_RESULTS, signal);
  expect(applyWithholdingSignal(held, signal)).toBe(held);
  const renewed = applyWithholdingSignal(held, { ...signal, renewed: true });
  expect(renewed.entitlementEpoch).toBe(held.entitlementEpoch + 1);
  const delayed = { ...current, requestEpoch: held.entitlementEpoch };
  expect(applySavedSession(renewed, authorized, delayed)).toBe(renewed);
});

it.each([[[jointId]], [[]]])("flags only IDs that left the signal and returned", async (middle) => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  try {
    const onWithholding = vi.fn();
    const both = [cohortId, jointId];
    const signals = [both, both, middle, both, both];
    H.mockFetch(() => {
      const ids = signals.shift();
      if (!ids) return H.pendingResponse();
      return ids.length ? refresh([], ids) : H.eventBatchReply([], 12);
    });
    renderHook(() => useEvents(H.TEST_SID, 12, { onWithholding }));
    await vi.advanceTimersByTimeAsync(12000);
    const flags = onWithholding.mock.calls.map((call): unknown => call[2]);
    expect(flags).toEqual(
      middle.length ? [false, false, false, true, false] : [false, false, true, false],
    );
  } finally {
    vi.useRealTimers();
  }
});

const issuerA = { ...cohort, sourcePins: [{ issuerKey: "ISS-A" }], payload: { multiple: "3x" } };
const issuerAMessage = { ...restricted, body: "Issuer A multiple 3x", typedResult: issuerA };
const dogwoodPrompt = H.makeMessage({ id: 3, seq: 3, role: "analyst", body: "Review Dogwood" });
const unfinished = { ...safe, body: "Dogwood working figures", isChainStep: true, draft: true };
const mixed = { ...authorized, messages: [issuerAMessage, dogwoodPrompt, unfinished] };

it("deduplicates message-only and legacy withholding after reconciliation", () => {
  const initial = applySavedSession(EMPTY_RESULTS, mixed, current);
  const signal = { sessionId: mixed.id, withheldResultIds: [], withheldMessageIds: [4] };
  const next = applyWithholdingSignal(initial, signal);
  expect(next.withheldIds.size).toBe(0);
  expect(redactCachedSession(mixed, next).messages).toMatchObject([
    { body: issuerAMessage.body },
    { body: "Unavailable" },
    { body: "Unavailable" },
  ]);
  const projected = redactCachedSession(mixed, next);
  const reconciled = applySavedSession(next, projected, { ...current, requestEpoch: 1 });
  expect(applyWithholdingSignal(reconciled, signal)).toBe(reconciled);
  const restored = applySavedSession(reconciled, mixed, { ...current, requestEpoch: 1 });
  expect(redactCachedSession(mixed, restored)).toBe(mixed);
  const legacy = { ...signal, withheldMessageIds: [] };
  const unscoped = applyWithholdingSignal(initial, legacy);
  expect(redactCachedSession(mixed, unscoped).messages).toEqual(projected.messages);
  const liveOnly = { ...mixed, messages: [{ ...issuerAMessage, typedResult: undefined }] };
  expect(redactCachedSession(liveOnly, unscoped).messages).toEqual(liveOnly.messages);
  const loaded = applySavedSession(unscoped, projected, { ...current, requestEpoch: 1 });
  expect(applyWithholdingSignal(loaded, legacy)).toBe(loaded);
});

it("conceals unfinished messages through a failed reload and processes newly withheld messages", async () => {
  const revoke = H.makeDeferred();
  const revokeAnother = H.makeDeferred();
  const messages = [...mixed.messages, H.makeMessage({ id: 5, seq: 5, body: safe.body })];
  let loads = 0;
  H.mockFetch((input) => {
    const url = H.urlOf(input);
    if (url === path)
      return ++loads === 1
        ? H.jsonReply({ ...mixed, messages })
        : H.jsonReply({ error: "offline", message: "Reload unavailable." }, 503);
    if (url.startsWith(path + "/events?after=12&")) return revoke.promise;
    if (url.startsWith(path + "/events?after=13&")) return revokeAnother.promise;
    return H.pendingResponse();
  });
  const { container } = render(<IqChat sessionId={H.TEST_SID} />);
  await screen.findByText(unfinished.body);
  revoke.resolve(refresh([{ seq: 13, kind: "delta", messageId: 4, body: " restricted" }], [], [4]));
  expect(await screen.findByText("Reload unavailable.")).toBeVisible();
  expect(container).not.toHaveTextContent(/Review Dogwood|Dogwood working|restricted/);
  expect(screen.getByText(issuerAMessage.body)).toBeVisible();
  expect(screen.getByText(safe.body)).toBeVisible();
  revokeAnother.resolve(refresh([], [], [4, 5]));
  await waitFor(() => {
    expect(loads).toBe(3);
  });
  expect(screen.queryByText(safe.body)).toBeNull();
  expect(screen.getByText(issuerAMessage.body)).toBeVisible();
});

it("opens an already-withheld chat at the saved cursor without replaying continuation", async () => {
  const navigate = vi.fn();
  const polls: string[] = [];
  H.mockFetch((input) => {
    const url = H.urlOf(input);
    if (url === path) return H.jsonReply(redacted);
    if (url.startsWith(path + "/events?")) {
      const after = new URLSearchParams(url.split("?")[1]).get("after") ?? "";
      polls.push(after);
      if (after === "0")
        return H.eventBatchReply(
          [{ seq: 12, messageId: 2, kind: "notice", body: "continued:next" }],
          12,
        );
    }
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} navigate={navigate} />);
  await waitFor(() => {
    expect(polls).toEqual(["12"]);
  });
  expect(navigate).not.toHaveBeenCalled();
});

it("restores both saved siblings to the same records and transcript as a fresh client", () => {
  const sibling = { ...stale, resultId: jointId };
  const live = applyLiveEvent(applyLiveEvent(EMPTY_RESULTS, event(stale, 13)), event(sibling, 14));
  const revoked = applyWithholdingSignal(live, {
    sessionId: authorized.id,
    withheldResultIds: [cohortId, jointId],
  });
  const denied = {
    ...restricted,
    body: "Unavailable",
    typedResult: withheld,
    typedResults: [withheld, { ...withheld, resultId: jointId }],
  };
  const epoch = { ...current, requestEpoch: revoked.entitlementEpoch };
  const reconciled = applySavedSession(revoked, { ...redacted, messages: [denied] }, epoch);
  const saved = {
    ...authorized,
    messages: [{ ...restricted, typedResult: stale, typedResults: [stale, sibling] }],
  };
  const restored = applySavedSession(reconciled, saved, epoch);
  expect([...restored.withheldIds]).toEqual([]);
  expect(restored.byId).toEqual(applySavedSession(EMPTY_RESULTS, saved, current).byId);
  expect(redactCachedSession(saved, restored)).toEqual(saved);
});

it("reloads when a withholding poll restores one result while another stays withheld", async () => {
  const first = H.makeDeferred();
  const partial = H.makeDeferred();
  const second = { ...safe, typedResult: { ...issuerA, resultId: jointId, messageId: 4 } };
  const hide = (message: typeof second) => ({
    ...message,
    body: "Unavailable",
    typedResult: { ...withheld, resultId: message.typedResult.resultId, resultVersion: 1 },
  });
  const before = { ...authorized, messages: [issuerAMessage, second] };
  const denied = { ...redacted, messages: before.messages.map(hide) };
  const restored = { ...before, rev: 3, messages: [issuerAMessage, hide(second)] };
  let loads = 0;
  H.mockFetch((input) => {
    const url = H.urlOf(input);
    if (url === path) return H.jsonReply([before, denied, restored][loads++] ?? restored);
    if (url.startsWith(path + "/events?after=12&")) return first.promise;
    if (url.startsWith(path + "/events?after=13&")) return partial.promise;
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  await screen.findByText(safe.body);
  first.resolve(
    refresh([{ seq: 13, kind: "notice", body: "updated", messageId: null }], [cohortId, jointId]),
  );
  await waitFor(() => {
    expect(loads).toBe(2);
  });
  expect(screen.queryByText(issuerAMessage.body)).toBeNull();
  partial.resolve(refresh([], [jointId]));
  expect(await screen.findByText(issuerAMessage.body)).toBeVisible();
  expect(screen.queryByText(safe.body)).toBeNull();
  expect(loads).toBe(3);
});

it("keeps a renewed withholding in force when the earlier restoration arrives late", async () => {
  const first = H.makeDeferred();
  const partial = H.makeDeferred();
  const renewed = H.makeDeferred();
  const delayed = H.makeDeferred();
  const second = { ...safe, typedResult: { ...issuerA, resultId: jointId, messageId: 4 } };
  const hide = (message: typeof second) => ({
    ...message,
    body: "Unavailable",
    typedResult: { ...withheld, resultId: message.typedResult.resultId, resultVersion: 1 },
  });
  const before = { ...authorized, messages: [issuerAMessage, second] };
  const denied = { ...redacted, messages: before.messages.map(hide) };
  const restored = { ...before, rev: 3, messages: [issuerAMessage, hide(second)] };
  let loads = 0;
  let laterPolls = 0;
  H.mockFetch((input) => {
    const url = H.urlOf(input);
    if (url === path) {
      loads += 1;
      if (loads === 3) return delayed.promise;
      return H.jsonReply(loads === 1 ? before : denied);
    }
    if (url.startsWith(path + "/events?after=12&")) return first.promise;
    if (url.startsWith(path + "/events?after=13&"))
      return [partial, renewed][laterPolls++]?.promise ?? H.pendingResponse();
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  await screen.findByText(issuerAMessage.body);
  first.resolve(
    refresh([{ seq: 13, kind: "notice", body: "updated", messageId: null }], [cohortId, jointId]),
  );
  await waitFor(() => {
    expect(loads).toBe(2);
  });
  partial.resolve(refresh([], [jointId]));
  await waitFor(() => {
    expect(loads).toBe(3);
  });
  renewed.resolve(refresh([], [cohortId, jointId]));
  await waitFor(
    () => {
      expect(loads).toBe(4);
    },
    { timeout: 2500 },
  );
  await act(async () => {
    delayed.resolve(H.jsonReply(restored));
    await delayed.promise;
  });
  expect(screen.queryByText(issuerAMessage.body)).toBeNull();
  expect(loads).toBe(4);
});

it("blocks an older authorized reload after a withheld conflict", async () => {
  const delayed = H.makeDeferred();
  const poll = H.makeDeferred();
  const conflict = H.makeDeferred();
  let loads = 0;
  H.mockFetch((input) => {
    const url = H.urlOf(input);
    if (url === path) {
      loads += 1;
      if (loads === 1) return H.jsonReply(authorized);
      if (loads === 2) return delayed.promise;
      return H.jsonReply({ error: "offline", message: "Reload unavailable." }, 503);
    }
    if (url === path + "/messages") return conflict.promise;
    if (url.startsWith(path + "/events?after=12&")) return poll.promise;
    if (url === "/connected/iq/sessions")
      return H.jsonReply({ sessions: [{ ...authorized, createdAt: "2026-12-01" }] });
    return H.pendingResponse();
  });
  const { container } = render(<IqChat sessionId={H.TEST_SID} />);
  await screen.findByText(restricted.body);
  H.sendChatPrompt("Check the next filing.");
  await waitFor(() => {
    expect(fetch).toHaveBeenCalledWith(path + "/messages", expect.anything());
  });
  poll.resolve(H.eventBatchReply([completed(13)], 13));
  await waitFor(() => {
    expect(loads).toBe(2);
  });
  await act(async () => {
    conflict.resolve(H.jsonReply({ error: "revision_conflict", current: redacted }, 409));
    await conflict.promise;
  });
  await waitFor(() => {
    expect(loads).toBe(3);
  });
  expect(container).not.toHaveTextContent(/Dogwood|4\.35x/);
  await act(async () => {
    delayed.resolve(H.jsonReply({ ...authorized, rev: 3 }));
    await delayed.promise;
  });
  expect(container).not.toHaveTextContent(/Dogwood|4\.35x/);
  expect(screen.getByText(safe.body)).toBeVisible();
});

it("establishes the boundary when an authoritative GET first reports a withheld pending result", async () => {
  const poll = H.makeDeferred();
  const reconciliation = H.makeDeferred();
  let loads = 0;
  H.mockFetch((input) => {
    const url = H.urlOf(input);
    if (url === path) {
      loads += 1;
      if (loads === 1) return H.jsonReply({ ...authorized, pendingResults: [pending] });
      if (loads === 2)
        return H.jsonReply({
          ...authorized,
          pendingResults: [{ ...withheld, resultId: jointId, messageId: null }],
        });
      return reconciliation.promise;
    }
    if (url.startsWith(path + "/events?after=12&")) return poll.promise;
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  await screen.findByText(restricted.body);
  poll.resolve(H.eventBatchReply([completed(13)], 13));
  expect((await screen.findAllByText("Unavailable")).length).toBeGreaterThan(0);
  await waitFor(() => {
    expect(loads).toBe(3);
  });
  expect(screen.getByText(restricted.body)).toBeVisible();
});

const dogwood = { key: "id:iss-d", name: "Dogwood Tiles", asOf: null, hasRun: false };
const cedar = { ...dogwood, key: "id:iss-a", name: "Cedar Holdings" };
const group = { status: "ready", items: [] };
const topics = {
  issuers: [dogwood, cedar],
  watchlists: [],
  sectors: group,
  industries: group,
  markets: { available: false, reason: null, items: [] },
};
const skill = {
  stage: 3,
  blurb: "Review terms",
  topicScope: "one",
  requiresEvidenceCheck: false,
  viewFirstPoints: [],
  available: true,
  slice: 2,
  unavailableReason: null,
  id: "covenants",
  name: "Covenants",
  mode: "read",
};
const safeChain = {
  id: "safe-chain",
  sessionId: H.TEST_SID,
  mode: "guided",
  state: "queued",
  planKey: "plan",
  rev: 1,
  thesisVersionId: null,
  evidenceOutcome: "use_run",
  steps: [
    {
      idx: 0,
      state: "queued",
      skillId: "covenants",
      dependsOn: [],
      topicKey: cedar.key,
      topicLabel: cedar.name,
    },
  ],
};
const draft = (issuerName: string) => ({
  id: issuerName,
  sessionId: H.TEST_SID,
  issuerName,
  purpose: "lite_credit_assessment",
  label: "public",
  state: "draft",
  deepLink: "/connected/start",
});
async function pick(mention: string, option: string) {
  fireEvent.change(screen.getByRole("textbox"), { target: { value: mention } });
  fireEvent.click(await screen.findByRole("option", { name: new RegExp(option) }));
}

it("evicts issuer caches once and admits filtered workflow data after reconciliation", async () => {
  const terminal = H.makeDeferred();
  const revoke = H.makeDeferred();
  const repeat = H.makeDeferred();
  const repeatAgain = H.makeDeferred();
  const polls = [terminal, revoke, repeat, repeatAgain];
  const lateDraft = H.makeDeferred();
  const reconciled = H.makeDeferred();
  const streaming = H.makeMessage({ id: 3, seq: 3, draft: true, body: "Streaming: " });
  const capabilities = { queue: true, fork: false, memory: true };
  const before = { ...authorized, messages: [...authorized.messages, streaming], capabilities };
  const after = {
    ...redacted,
    messages: [...redacted.messages, streaming],
    lastSeq: 13,
    capabilities,
  };
  let loads = 0;
  let draftLoads = 0;
  let pollCalls = 0;
  H.mockFetch((input, init) => {
    const url = H.urlOf(input);
    if (url === path) {
      const n = ++loads;
      return n === 3 ? reconciled.promise : H.jsonReply(n < 3 ? { ...before, rev: n } : after);
    }
    if (url.startsWith(path + "/events?"))
      return polls[pollCalls++]?.promise ?? H.pendingResponse();
    if (url === path + "/chains") {
      if (init?.method === "POST")
        return H.jsonReply({ ...safeChain, id: "recovery", mode: "grill" }, 201);
      return H.jsonReply({ chains: loads >= 3 ? [safeChain] : [] });
    }
    if (url === path + "/chains/plan")
      return H.jsonReply({ ...safeChain, fitsBudget: true, holdPercent: "0%", steps: [] });
    if (url === path + "/run-drafts") {
      const n = ++draftLoads;
      if (n === 2) return lateDraft.promise;
      return H.jsonReply({ drafts: [draft(n === 1 ? "Dogwood run draft" : "Cedar run draft")] });
    }
    if (url.startsWith("/connected/iq/topics")) return H.jsonReply(topics);
    if (url.startsWith("/connected/iq/skills?")) return H.jsonReply({ skills: [skill] });
    return H.pendingResponse();
  });
  const { container } = render(<IqChat sessionId={H.TEST_SID} />);
  await screen.findByText("Dogwood run draft");
  await pick("@", dogwood.name);
  expect(screen.getByText(dogwood.name)).toBeVisible();
  terminal.resolve(H.eventBatchReply([completed(13)], 13));
  await waitFor(() => {
    expect(draftLoads).toBe(2);
  });
  revoke.resolve(
    refresh([{ seq: 14, kind: "delta", messageId: 3, body: "safe delta" }], [cohortId, jointId]),
  );
  await waitFor(() => {
    expect(loads).toBe(3);
  });
  await act(async () => {
    lateDraft.resolve(H.jsonReply({ drafts: [draft("Dogwood late draft")] }));
    await lateDraft.promise;
  });
  expect(container).not.toHaveTextContent(/Dogwood/);
  expect(screen.queryByText("Cedar run draft")).toBeNull();
  reconciled.resolve(H.jsonReply(after));
  expect(await screen.findByText("Streaming: safe delta")).toBeVisible();
  expect(screen.getByText(safe.body)).toBeVisible();
  expect(await screen.findByText("Cedar run draft")).toBeVisible();
  expect(screen.getByText(/Covenants.*Cedar Holdings/)).toBeVisible();
  await pick("/", "Covenants");
  await pick("@", cedar.name);
  const inspector = screen.getByRole("button", { name: "Inspector" });
  if (inspector.getAttribute("aria-expanded") !== "true") fireEvent.click(inspector);
  const terms = screen.getByLabelText("Terms version");
  expect(terms).toBeVisible();
  fireEvent.change(terms, { target: { value: "2026 terms" } });
  repeat.resolve(refresh([], [cohortId, jointId]));
  await waitFor(
    () => {
      expect(pollCalls).toBe(4);
    },
    { timeout: 2500 },
  );
  repeatAgain.resolve(refresh([], [cohortId, jointId]));
  await waitFor(
    () => {
      expect(pollCalls).toBe(5);
    },
    { timeout: 2500 },
  );
  expect(screen.getByLabelText("Terms version")).toHaveValue("2026 terms");
  expect(screen.getByText("Streaming: safe delta")).toBeVisible();
  expect(loads).toBe(3);
  fireEvent.click(screen.getByRole("button", { name: "Plan workflow" }));
  const plan = await screen.findByRole("region", { name: "Workflow plan" });
  fireEvent.click(within(plan).getByRole("button", { name: "Start" }));
  await waitFor(() => {
    expect(screen.getAllByRole("region", { name: "Chain" })).toHaveLength(2);
  });
});

it.each([
  ["private_figure_warning", "Send anyway", "acknowledgePrivateWarning"],
  ["label_would_rise", "Turn this chat private", "acceptPrivate"],
])("retries scoped view-first after %s with the same decision", async (error, button, flag) => {
  const bodies: unknown[] = [];
  const record = vi.fn(() => H.jsonReply({ id: 1, point: "direction" }));
  H.mockFetch((input, init) => {
    const url = H.urlOf(input);
    if (url === path) return H.jsonReply(authorized);
    if (url === path + "/chains") return H.jsonReply({ chains: [safeChain] });
    if (url === path + "/view-first") return record();
    if (url === path + "/chains/" + safeChain.id + "/continue") {
      bodies.push(H.parseRequestBody(init));
      if (bodies.length === 1)
        return H.jsonReply(
          { error: "view_first_required", missingPoints: ["direction"], chain: safeChain },
          409,
        );
      if (bodies.length === 2) return H.jsonReply({ error, matchedCount: 1 }, 409);
      return H.jsonReply({ status: "confirmed", chain: safeChain });
    }
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
  fireEvent.change(await screen.findByLabelText("Direction"), { target: { value: "Positive" } });
  fireEvent.click(screen.getByRole("button", { name: "Save view-first" }));
  fireEvent.click(await screen.findByRole("button", { name: button }));
  const decision = { rev: 1, viewFirst: { direction: "Positive" } };
  await waitFor(() => {
    expect(bodies.slice(1)).toEqual([decision, { ...decision, [flag]: true }]);
  });
  expect(record).not.toHaveBeenCalled();
});

it("ignores a withholding poll that resolves after changing sessions", async () => {
  const oldPoll = H.makeDeferred();
  const onWithholding = vi.fn();
  H.mockFetch((input) => (H.urlOf(input).startsWith(path) ? oldPoll.promise : H.pendingResponse()));
  const { rerender } = renderHook(({ id }) => useEvents(id, 12, { onWithholding }), {
    initialProps: { id: H.TEST_SID },
  });
  rerender({ id: "next" });
  await act(async () => {
    oldPoll.resolve(refresh());
    await oldPoll.promise;
  });
  expect(onWithholding).not.toHaveBeenCalled();
});

it("reconciles equal-version saved decisions and newer live notices", () => {
  const result = { ...stale, requiresFreshDecision: true };
  const live = applyLiveEvent(EMPTY_RESULTS, event(result, 13));
  const saved = H.makeSession({
    messages: [
      H.makeMessage({ typedResult: { ...cohort, resultVersion: 2, requiresFreshDecision: false } }),
    ],
  });
  const reconciled = applySavedSession(live, saved, current);
  expect(reconciled.byId[cohortId]).toMatchObject({
    reviewState: "needs_review",
    requiresFreshDecision: false,
  });
  const bumped = applyLiveEvent(reconciled, event({ ...result, resultVersion: 3 }, 14));
  expect(bumped.byId[cohortId]).toMatchObject({ resultVersion: 3, requiresFreshDecision: true });
});

it("preserves safe siblings after reconciling an unlisted withheld result", () => {
  const signal = applyWithholdingSignal(EMPTY_RESULTS, {
    sessionId: redacted.id,
    withheldResultIds: [cohortId, jointId],
  });
  const saved = applySavedSession(signal, redacted, { ...current, requestEpoch: 1 });
  expect(redactCachedSession(redacted, saved).messages[1]).toEqual(safe);
  expect(redactCachedSession(authorized, signal).messages[1]).toMatchObject({
    body: "Unavailable",
  });
  expect(saved.withheldIds).toEqual(new Set([cohortId, jointId]));
});

it("delivers an intervening notice after send ack and labels affected results", async () => {
  const poll = H.makeDeferred();
  H.mockFetch((input) => {
    const url = H.urlOf(input);
    if (url === path) return H.jsonReply({ ...authorized, pendingResults: [pending] });
    if (url.startsWith(path + "/events?after=12&")) return poll.promise;
    if (url === path + "/messages") return H.jsonReply({ rev: 2, messageId: 9, lastSeq: 14 }, 202);
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  const message = await screen.findByText(restricted.body);
  const sibling = screen.getByText(safe.body);
  H.sendChatPrompt("Check cash flow.");
  await screen.findByText("Check cash flow.");
  poll.resolve(
    H.eventBatchReply(
      [event(stale, 13), event({ ...pending, reviewState: "needs_review", resultVersion: 2 }, 14)],
      14,
    ),
  );
  expect(
    await within(message.closest("article") as HTMLElement).findByText("Needs review"),
  ).toBeVisible();
  expect(within(sibling.closest("article") as HTMLElement).queryByText("Needs review")).toBeNull();
  expect(screen.getByText("Joint analysis — Needs review")).toBeVisible();
  expect(screen.getByText("A source behind this chat’s joint analysis changed.")).toBeVisible();
  expect(document.body).not.toHaveTextContent("W-J");
});

it("caps withholding backoff and reloads once per message removal or full restoration", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  try {
    const onReload = vi.fn();
    const onWithholding = vi.fn();
    let calls = 0;
    H.mockFetch(() => {
      calls += 1;
      return calls < 4
        ? refresh([], [cohortId], calls === 1 ? [4, 5] : [5])
        : H.eventBatchReply([], 12);
    });
    renderHook(() => useEvents(H.TEST_SID, 12, { onReload, onWithholding }));
    await vi.advanceTimersByTimeAsync(5000);
    expect(onWithholding).toHaveBeenCalledTimes(3);
    expect(onReload).toHaveBeenCalledTimes(2);
    expect(calls).toBe(4);
    await vi.advanceTimersByTimeAsync(8000);
    expect(onReload).toHaveBeenCalledTimes(2);
  } finally {
    vi.useRealTimers();
  }
});

it("drops non-authoritative available results when a saved session withholds", () => {
  const incoming = { ...authorized, withheld: true };
  const opts = { requestEpoch: 0, authoritative: false };
  const next = applySavedSession(EMPTY_RESULTS, incoming, opts);
  expect(next.entitlementEpoch).toBe(1);
  expect(next.unscopedWithholding).toBe(true);
  expect(next.byId).toEqual({});
  expect(hiddenMessageIds(incoming, next, true)).toEqual(new Set([2, 4]));
  expect(redactCachedSession(incoming, next).messages).toMatchObject([
    { body: "Unavailable" },
    { body: "Unavailable" },
  ]);
});

it("redacts messages and pending results on unscoped withholding without a session id", () => {
  const cached = { ...authorized, pendingResults: [pending] };
  const unscoped = applyWithholdingSignal(EMPTY_RESULTS, { withheldResultIds: [] });
  expect(unscoped.withheldSessionIds.size).toBe(0);
  expect(unscoped.unscopedWithholding).toBe(true);
  const view = redactCachedSession(cached, unscoped);
  expect(view.title).toBe("Unavailable");
  expect(view.messages).toMatchObject([{ body: "Unavailable" }, { body: "Unavailable" }]);
  expect(view.pendingResults).toEqual([
    {
      schemaVersion: 1,
      resultId: jointId,
      resultVersion: 1,
      messageId: null,
      available: false,
      status: "unavailable",
    },
  ]);
});
