import { setImmediate } from "node:timers/promises";
import { cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useEvents } from "./api";
import type { Failure } from "./api";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

type Event = { seq: number; messageId: number; kind: string; body: string };
const delta = (seq: number): Event => ({ seq, messageId: 1, kind: "delta", body: "x" });
const state = (seq: number, name: string, rev: number): Event => ({
  seq,
  messageId: 1,
  kind: "state",
  body: JSON.stringify({ state: name, rev }),
});
const batch = (events: Event[], lastSeq: number, more = false) =>
  Response.json({ events, lastSeq, more });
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
