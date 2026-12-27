import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { EventReply, TypedResultEnvelope } from "./api";
import {
  applyLiveEvent,
  applySavedSession,
  applyWithholdingSignal,
  EMPTY_RESULTS,
  normalizeLegacyMessage,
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
