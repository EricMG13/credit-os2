import { setImmediate } from "node:timers/promises";
import { cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useEvents } from "./api";
import type { EventBatch, EventReply, Failure, ToolEventReply } from "./api";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

type Event = EventReply;
const delta = (seq: number): Event => ({ seq, messageId: 1, kind: "delta", body: "x" });
const state = (seq: number, name: string, rev: number): Event => ({
  seq,
  messageId: 1,
  kind: "state",
  body: JSON.stringify({ state: name, rev }),
});
const batch = (events: Event[], lastSeq: number, more = false) =>
  Response.json({ events, lastSeq, more } satisfies EventBatch);
const pending = new Promise<Response>(() => {});

function fetcher() {
  const fetchMock = vi.fn<typeof fetch>().mockReturnValue(pending);
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function deferredResponse() {
  let release!: (response: Response) => void;
  const promise = new Promise<Response>((resolve) => {
    release = resolve;
  });
  return { promise, release };
}

it("draws an event delivered twice only once", async () => {
  const fetchMock = fetcher()
    .mockResolvedValueOnce(batch([delta(2)], 2))
    .mockResolvedValueOnce(batch([delta(2)], 2));
  const onEvent = vi.fn();
  renderHook(() => useEvents("s1", 1, { onEvent }));
  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
  expect(onEvent).toHaveBeenCalledExactlyOnceWith(delta(2));
  expect(fetchMock.mock.calls[0]?.[0]).toContain("after=1&wait=25");
  expect(fetchMock.mock.calls[2]?.[0]).toContain("after=2&wait=25");
});

it.each(["complete", "stopped", "capped", "failed", "interrupted", "refused"])(
  "reloads once on a contiguous %s state event with a revision",
  async (terminal) => {
    const fetchMock = fetcher().mockResolvedValueOnce(batch([state(2, terminal, 4)], 2));
    const onReload = vi.fn();
    renderHook(() => useEvents("s1", 1, { onReload }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(2);
    });
    expect(onReload).toHaveBeenCalledTimes(1);
  },
);

it("reloads once on a gap without a terminal state event", async () => {
  const fetchMock = fetcher().mockResolvedValueOnce(batch([delta(3)], 3));
  const onReload = vi.fn();
  renderHook(() => useEvents("s1", 1, { onReload }));
  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
  expect(onReload).toHaveBeenCalledTimes(1);
});

it("reloads once for a terminal event with a gap and once for the next gap", async () => {
  const fetchMock = fetcher()
    .mockResolvedValueOnce(batch([state(3, "complete", 7)], 3))
    .mockResolvedValueOnce(batch([delta(6)], 6));
  const onReload = vi.fn();
  const onEvent = vi.fn();
  renderHook(() => useEvents("s1", 1, { onReload, onEvent }));
  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
  expect(onEvent).toHaveBeenCalledTimes(2);
  expect(onReload).toHaveBeenCalledTimes(2);
});

it("keeps the highest drawn sequence after a stale transcript for the same session", async () => {
  const replay = deferredResponse();
  const fetchMock = fetcher()
    .mockResolvedValueOnce(batch([delta(2), delta(3)], 3))
    .mockReturnValueOnce(replay.promise);
  const onEvent = vi.fn();
  const { rerender } = renderHook(({ seq }) => useEvents("s1", seq, { onEvent }), {
    initialProps: { seq: 1 },
  });
  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
  expect(onEvent).toHaveBeenCalledTimes(2);
  rerender({ seq: 2 });
  replay.release(batch([delta(3)], 3));
  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
  expect(fetchMock.mock.calls[1]?.[0]).toContain("after=3&wait=25");
  expect(fetchMock.mock.calls[2]?.[0]).toContain("after=3&wait=25");
  expect(onEvent.mock.calls).toEqual([[delta(2)], [delta(3)]]);
});

it("reports a drawing exception without retrying or moving past the undrawn event", async () => {
  vi.useFakeTimers();
  const fetchMock = fetcher().mockResolvedValueOnce(batch([delta(2)], 2));
  const onError = vi.fn<(failure: Failure) => void>();
  const onEvent = vi.fn(() => {
    throw new Error("draw failed");
  });
  renderHook(() => useEvents("s1", 1, { onEvent, onError }));
  await vi.advanceTimersByTimeAsync(8000);
  expect(onEvent).toHaveBeenCalledExactlyOnceWith(delta(2));
  expect(onError.mock.calls.map(([failure]) => ({ ...failure }))).toStrictEqual([
    { status: 0, error: "event_failed", message: "Could not process IQ events." },
  ]);
  expect(fetchMock.mock.calls).toHaveLength(1);
  for (const [url] of fetchMock.mock.calls) expect(url).toContain("after=1&wait=25");
});

it("keeps one request pending and follows more in the same tick", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  const first = deferredResponse();
  const fetchMock = fetcher().mockReturnValueOnce(first.promise);
  renderHook(() => useEvents("s1", 1));
  await vi.advanceTimersByTimeAsync(1000);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  first.release(batch([delta(2)], 2, true));
  await setImmediate();
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(fetchMock.mock.calls[1]?.[0]).toContain("after=2&wait=25");
  await vi.advanceTimersByTimeAsync(1000);
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it("aborts and ignores the old session and starts at the new session's sequence", async () => {
  const old = deferredResponse();
  const fetchMock = fetcher().mockReturnValueOnce(old.promise);
  const onEvent = vi.fn();
  const { rerender } = renderHook(({ id, seq }) => useEvents(id, seq, { onEvent }), {
    initialProps: { id: "s1", seq: 9 },
  });
  rerender({ id: "s2", seq: 2 });
  expect(fetchMock.mock.calls[0]?.[1]?.signal?.aborted).toBe(true);
  expect(fetchMock.mock.calls[1]?.[0]).toBe("/connected/iq/sessions/s2/events?after=2&wait=25");
  old.release(batch([delta(10)], 10));
  await setImmediate();
  expect(onEvent).not.toHaveBeenCalled();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it("retries a dropped request from the highest sequence drawn", async () => {
  vi.useFakeTimers();
  const fetchMock = fetcher()
    .mockResolvedValueOnce(batch([delta(4)], 4))
    .mockRejectedValueOnce(new TypeError("dropped"));
  const onEvent = vi.fn();
  renderHook(() => useEvents("s1", 3, { onEvent }));
  await vi.advanceTimersByTimeAsync(2000);
  expect(onEvent).toHaveBeenCalledExactlyOnceWith(delta(4));
  expect(fetchMock.mock.calls[2]?.[0]).toContain("after=4&wait=25");
});

it("doubles the retry delay to eight seconds and resets it on success", async () => {
  vi.useFakeTimers();
  const delays = [500, 1000, 2000, 4000, 8000, 8000];
  const fetchMock = fetcher();
  for (let index = 0; index < delays.length; index += 1) {
    fetchMock.mockRejectedValueOnce(new TypeError("dropped"));
  }
  const unavailable = Response.json({ error: "server_error", message: "Down" }, { status: 500 });
  fetchMock.mockResolvedValueOnce(batch([delta(2)], 2, true)).mockResolvedValueOnce(unavailable);
  renderHook(() => useEvents("s1", 1));
  for (const [index, delay] of delays.entries()) {
    await vi.advanceTimersByTimeAsync(delay - 1);
    expect(fetchMock).toHaveBeenCalledTimes(index + 1);
    await vi.advanceTimersByTimeAsync(1);
  }
  expect(fetchMock).toHaveBeenCalledTimes(8);
  await vi.advanceTimersByTimeAsync(499);
  expect(fetchMock).toHaveBeenCalledTimes(8);
  await vi.advanceTimersByTimeAsync(1);
  expect(fetchMock).toHaveBeenCalledTimes(9);
});

it.each([400, 403, 404, 409])("reports an events %i once and stops polling", async (status) => {
  vi.useFakeTimers();
  const fetchMock = fetcher().mockImplementation(() =>
    Promise.resolve(Response.json({ error: "blocked", message: "Blocked" }, { status })),
  );
  const onError = vi.fn<(failure: Failure) => void>();
  renderHook(() => useEvents("s1", 0, { onError }));
  await vi.advanceTimersByTimeAsync(5000);
  expect(onError.mock.calls.map(([failure]) => ({ ...failure }))).toStrictEqual([
    { status, error: "blocked", message: "Blocked" },
  ]);
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

it("cancels a queued retry when stopped", async () => {
  vi.useFakeTimers();
  const fetchMock = fetcher().mockRejectedValueOnce(new Error("offline"));
  const { result } = renderHook(() => useEvents("s1", 0));
  await vi.advanceTimersByTimeAsync(499);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  result.current.stop();
  await vi.advanceTimersByTimeAsync(10_000);
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

const activity = (seq: number): Event => ({ ...delta(seq), kind: "notice", body: "tool_activity" });
const tool = (id: number): ToolEventReply => ({
  id,
  messageId: 1,
  seqKey: "invocation",
  toolName: "run_findings",
  phase: "start",
  outcome: null,
  at: "2026-12-22T10:00:00Z",
});
const toolPage = (ids: number[], lastId: number, more = false) =>
  Response.json({ toolEvents: ids.map(tool), lastId, more });

it("stops answer polling and tool paging if a tool events callback throws", async () => {
  vi.useFakeTimers();
  const fetchMock = fetcher()
    .mockResolvedValueOnce(batch([activity(2)], 2, true))
    .mockResolvedValueOnce(toolPage([1], 1, true));
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  const onError = vi.fn<(failure: Failure) => void>();
  const onToolEvents = vi.fn(() => {
    throw new Error("draw failed");
  });
  renderHook(() => useEvents("s1", 1, { onError, onToolEvents }));
  await vi.advanceTimersByTimeAsync(8000);
  expect(onToolEvents).toHaveBeenCalledExactlyOnceWith([tool(1)]);
  expect(onError).toHaveBeenCalledExactlyOnceWith({
    status: 0,
    error: "event_failed",
    message: "Could not process IQ events.",
  });
  expect(warn).not.toHaveBeenCalledWith("Could not load IQ tool activity", 0);
  expect(fetchMock).toHaveBeenCalledTimes(3);
  expect(fetchMock.mock.calls[2]?.[0]).toContain("/events?after=2&wait=25");
  expect(fetchMock.mock.calls[2]?.[1]?.signal?.aborted).toBe(true);
});

it("keeps answer polling live and coalesces tool notices while paging from the seed", async () => {
  const first = deferredResponse();
  const fetchMock = fetcher()
    .mockResolvedValueOnce(batch([activity(2), activity(3)], 3, true))
    .mockReturnValueOnce(first.promise)
    .mockResolvedValueOnce(batch([delta(4), activity(5)], 5, true))
    .mockResolvedValueOnce(batch([delta(6), activity(7)], 7, true))
    .mockReturnValueOnce(pending)
    .mockResolvedValueOnce(toolPage([41, 42], 42))
    .mockResolvedValueOnce(toolPage([43], 43));
  const onEvent = vi.fn();
  const onToolEvents = vi.fn();
  renderHook(() => useEvents("s1", 1, { onEvent, onToolEvents }, 40));
  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledTimes(5);
  });
  expect(onEvent).toHaveBeenNthCalledWith(3, delta(4));
  expect(onEvent).toHaveBeenNthCalledWith(5, delta(6));
  expect(onToolEvents).not.toHaveBeenCalled();
  first.release(toolPage([40, 41, 41], 41, true));
  await waitFor(() => {
    expect(onToolEvents).toHaveBeenCalledTimes(3);
  });
  expect(onToolEvents.mock.calls).toEqual([[[tool(41)]], [[tool(42)]], [[tool(43)]]]);
  expect(fetchMock.mock.calls[1]?.[0]).toContain("/s1/tool-events?after=40&limit=200");
  expect(fetchMock.mock.calls[5]?.[0]).toContain("/s1/tool-events?after=41&limit=200");
  expect(fetchMock.mock.calls[6]?.[0]).toContain("/s1/tool-events?after=42&limit=200");
  expect(fetchMock).toHaveBeenCalledTimes(7);
});

it("aborts an old tool request and starts a new session at its own seed", async () => {
  const old = deferredResponse();
  const fetchMock = fetcher()
    .mockResolvedValueOnce(batch([activity(2)], 2, true))
    .mockReturnValueOnce(old.promise)
    .mockReturnValueOnce(pending)
    .mockResolvedValueOnce(batch([activity(2)], 2))
    .mockResolvedValueOnce(toolPage([8], 8));
  const onToolEvents = vi.fn();
  const { rerender } = renderHook(({ id, seed }) => useEvents(id, 1, { onToolEvents }, seed), {
    initialProps: { id: "s1", seed: 100 },
  });
  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
  rerender({ id: "s2", seed: 7 });
  expect(fetchMock.mock.calls[1]?.[1]?.signal?.aborted).toBe(true);
  old.release(toolPage([101], 101));
  await waitFor(() => {
    expect(onToolEvents).toHaveBeenCalledExactlyOnceWith([tool(8)]);
  });
  expect(fetchMock.mock.calls[4]?.[0]).toContain("/s2/tool-events?after=7&limit=200");
});

it("uses the newer snapshot seed after a failed tool request and keeps polling", async () => {
  const next = deferredResponse();
  const fetchMock = fetcher()
    .mockResolvedValueOnce(batch([activity(2)], 2))
    .mockRejectedValueOnce(new TypeError("offline"))
    .mockReturnValueOnce(next.promise)
    .mockResolvedValueOnce(toolPage([11], 11));
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  const onError = vi.fn();
  const onToolEvents = vi.fn();
  const { rerender } = renderHook(
    ({ seed }) => useEvents("s1", 1, { onError, onToolEvents }, seed),
    { initialProps: { seed: 5 } },
  );
  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
  rerender({ seed: 10 });
  next.release(batch([activity(3)], 3));
  await waitFor(() => {
    expect(onToolEvents).toHaveBeenCalledExactlyOnceWith([tool(11)]);
  });
  expect(fetchMock.mock.calls[3]?.[0]).toContain("after=10&limit=200");
  expect(warn).toHaveBeenCalledExactlyOnceWith("Could not load IQ tool activity", 0);
  expect(onError).not.toHaveBeenCalled();
});

it("limits one notice batch to five tool pages even if more remain", async () => {
  const fetchMock = fetcher()
    .mockResolvedValueOnce(batch([activity(2)], 2, true))
    .mockResolvedValueOnce(toolPage([1], 1, true))
    .mockReturnValueOnce(pending);
  for (let id = 2; id <= 5; id += 1) fetchMock.mockResolvedValueOnce(toolPage([id], id, true));
  const onToolEvents = vi.fn();
  renderHook(() => useEvents("s1", 1, { onToolEvents }));
  await waitFor(() => {
    expect(onToolEvents).toHaveBeenCalledTimes(5);
  });
  expect(fetchMock).toHaveBeenCalledTimes(7);
  expect(fetchMock.mock.calls[2]?.[0]).toContain("/events?after=2&wait=25");
});

it("continues past a page overtaken by a newer transcript snapshot", async () => {
  const first = deferredResponse();
  const fetchMock = fetcher()
    .mockResolvedValueOnce(batch([activity(2)], 2, true))
    .mockReturnValueOnce(first.promise)
    .mockReturnValueOnce(pending)
    .mockResolvedValueOnce(toolPage([11], 11));
  const onToolEvents = vi.fn();
  const { rerender } = renderHook(({ seed }) => useEvents("s1", 1, { onToolEvents }, seed), {
    initialProps: { seed: 5 },
  });
  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
  rerender({ seed: 10 });
  first.release(toolPage([6], 6, true));
  await waitFor(() => {
    expect(onToolEvents).toHaveBeenCalledExactlyOnceWith([tool(11)]);
  });
  expect(fetchMock.mock.calls[3]?.[0]).toContain("after=10&limit=200");
});
