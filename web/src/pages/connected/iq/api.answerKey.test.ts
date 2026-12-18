import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { assignTopic, getInputs, getMarks, getUnmatched, postInput, withdrawInput } from "./api";
import type {
  AssignBody,
  Conflict,
  InputsReply,
  IssuerMark,
  MarksReply,
  PublishedInput,
  Refusal,
  RunMark,
  UnmatchedReply,
  WithdrawnInput,
  WriteFailure,
} from "./api";

const author = { name: "Analyst A", initials: "AA" };
const committedAt = "2026-12-17T09:00:00Z";
const mark = { id: "r1" as const, rev: 1, author, committedAt, mine: true };
const noteBody = {
  kind: "note" as const,
  run: "P1",
  text: "Leverage is 6.2x",
  publicConfirmed: true,
};
const note = {
  ...mark,
  id: 1,
  runAsOf: "2025-06-30",
  runAvailable: true,
  onThisRun: false,
  text: noteBody.text,
  figuresUnchecked: true,
} satisfies PublishedInput;
const assign = {
  run: "P0",
  reason: "Issuer ID confirmed",
  sourceRev: 2,
  targetKey: "id:x1",
  targetTopicId: null,
  targetRev: null,
} satisfies AssignBody;
const signal = new AbortController().signal;

function serve(body: unknown, status = 200) {
  const fetch = vi.fn().mockResolvedValueOnce(Response.json(body, { status }));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

function checkPost(fetch: ReturnType<typeof vi.fn>, path: string, body: unknown) {
  expect(fetch).toHaveBeenCalledExactlyOnceWith(path, {
    cache: "no-store",
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

afterEach(() => vi.unstubAllGlobals());

it("gets the given run's inputs and passes the abort signal", async () => {
  const reply = {
    run: { folder: "P2", asOf: "2025-09-30", latest: true },
    canWrite: true,
    canNote: true,
    notes: [note],
    withdrawn: [],
    reviewed: [{ ...mark, id: 2 }],
  } satisfies InputsReply;
  const fetch = serve(reply);
  expect(await getInputs("Example P&2", signal)).toEqual(reply);
  expect(fetch).toHaveBeenCalledExactlyOnceWith("/connected/iq/inputs?run=Example%20P%262", {
    cache: "no-store",
    signal,
  });
});

it("gets separate issuer and run marks", async () => {
  const badge = { initials: "AA", name: "Analyst A", dashed: true, others: 1 };
  const issuer = { ...badge, kind: "note", has: true, needs: false } satisfies IssuerMark;
  const run = { ...badge, kind: "note", latestRun: "P2" } satisfies RunMark;
  const reply = { issuers: { P2: issuer }, runs: { P2: run } } satisfies MarksReply;
  const fetch = serve(reply);
  expect(await getMarks(signal)).toEqual(reply);
  expect(fetch).toHaveBeenCalledExactlyOnceWith("/connected/iq/marks", {
    cache: "no-store",
    signal,
  });
});

it("gets unmatched topics and the issuer keys, revisions and counts", async () => {
  const reply = {
    topics: [
      {
        id: 1,
        rev: 2,
        key: "name:Example P",
        inputs: [{ ...note, kind: "note", state: "published" }],
      },
    ],
    issuers: [{ run: "P0", key: "id:x1", name: "Example P", topic: { id: 2, rev: 3, inputs: 1 } }],
  } satisfies UnmatchedReply;
  const fetch = serve(reply);
  expect(await getUnmatched(signal)).toEqual(reply);
  expect(fetch).toHaveBeenCalledExactlyOnceWith("/connected/iq/unmatched", {
    cache: "no-store",
    signal,
  });
});

it("posts a confirmed note and returns the published input", async () => {
  const fetch = serve(note, 201);
  expect(await postInput(noteBody)).toEqual(note);
  checkPost(fetch, "/connected/iq/inputs", noteBody);
});

it.each([201, 200])("returns the same Reviewed mark on HTTP %i", async (status) => {
  const body = { kind: "reviewed" as const, run: "Q1" };
  const fetch = serve(mark, status);
  expect(await postInput(body)).toEqual(mark);
  checkPost(fetch, "/connected/iq/inputs", body);
});

it("sends the named run when withdrawing a private mark", async () => {
  const body = { rev: 1, run: "Q1" };
  const reply = {
    id: "r1",
    author,
    committedAt,
    withdrawnBy: author,
    withdrawnAt: committedAt,
    reason: null,
  } satisfies WithdrawnInput;
  const fetch = serve(reply);
  expect(await withdrawInput("r1", body)).toEqual(reply);
  checkPost(fetch, "/connected/iq/inputs/r1/withdraw", body);
});

it("rejects a private mark withdrawal without a run before fetching", async () => {
  const fetch = serve({});
  // @ts-expect-error A private mark requires a run. Exercise untyped callers too.
  const result = withdrawInput("r1", { rev: 1 });
  await expect(result).rejects.toThrow("A run is required to withdraw a private Reviewed mark.");
  expect(fetch).not.toHaveBeenCalled();
});

it("assigns the topic with the exact target key and returns the target revision", async () => {
  const reply = { target: 2, rev: 1 };
  const fetch = serve(reply);
  expect(await assignTopic(1, assign)).toEqual(reply);
  checkPost(fetch, "/connected/iq/unmatched/1/assign", assign);
});

it("returns a revision conflict with the current input or move revisions", async () => {
  const failure = { error: "revision_conflict" as const, message: "This changed elsewhere." };
  const input = { ...failure, current: { id: 1, rev: 2, state: "withdrawn" } } satisfies Conflict;
  const move = {
    ...failure,
    current: { source: { id: 1, rev: 3 }, target: null },
  } satisfies Conflict;
  serve(input, 409);
  expect(await withdrawInput(1, { rev: 1, reason: "Correcting issuer" })).toEqual(input);
  serve(move, 409);
  expect(await assignTopic(1, assign)).toEqual(move);
});

const refusalCases = [
  ["library_unavailable", "The library cannot be read right now."],
  ["private_case", "A note cannot be added to a private case."],
  ["source_matched", "This topic already belongs to a current issuer."],
  ["iq_unavailable", "Analyst inputs are switched off on this service."],
] satisfies [Refusal["error"], string][];

it.each(refusalCases)("returns %s as a refusal without current", async (error, message) => {
  const refusal = { error, message } satisfies WriteFailure;
  serve(refusal, 409);
  const result = await postInput({ ...noteBody, run: "Q1" });
  expect(result).toEqual(refusal);
  expect(result).not.toHaveProperty("current");
});

it("returns the Admin's IQ-off reason from the unmatched read", async () => {
  const refusal = {
    error: "iq_unavailable",
    message: "Analyst inputs are switched off on this service.",
    reason: "not_this_build",
  };
  serve(refusal, 409);
  expect(await getUnmatched(signal)).toEqual(refusal);
});

it.each([
  null,
  { error: "unknown_conflict", message: "Unknown" },
  { error: "revision_conflict", message: "This changed elsewhere." },
  { error: "revision_conflict", message: "This changed elsewhere.", current: {} },
  { error: "private_case", message: "A note cannot be added.", current: {} },
  { error: "private_case" },
])("rejects an unrecognised 409 body %#", async (body) => {
  serve(body, 409);
  await expect(withdrawInput(1, { rev: 1 })).rejects.toMatchObject({ status: 409 });
});

it.each([true, false])("shares one context read and resolves the flag to %s", async (flag) => {
  vi.resetModules();
  const { useIqInputs } = await import("./api");
  const fetch = serve({ iq_inputs: flag });
  const first = renderHook(useIqInputs);
  const second = renderHook(useIqInputs);

  expect(first.result.current).toBeUndefined();
  expect(second.result.current).toBeUndefined();
  await waitFor(() => {
    expect(first.result.current).toBe(flag);
    expect(second.result.current).toBe(flag);
  });
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls[0]?.[0]).toBe("/connected/context");
});
