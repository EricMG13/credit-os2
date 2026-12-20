import { setImmediate } from "node:timers/promises";
import { cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useEvents } from "./api";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const empty = () => Response.json({ events: [], lastSeq: 1, more: false });
const flush = async (ms: number) => {
  await vi.advanceTimersByTimeAsync(ms);
};

it("backs off 1 s, 2 s, 4 s when empty batches come back before the server wait", async () => {
  vi.useFakeTimers();
  const fetchMock = vi.fn<typeof fetch>().mockImplementation(() => Promise.resolve(empty()));
  vi.stubGlobal("fetch", fetchMock);
  renderHook(() => useEvents("s1", 1));
  await flush(0);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  await flush(999);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  await flush(1);
  expect(fetchMock).toHaveBeenCalledTimes(2);
  await flush(1999);
  expect(fetchMock).toHaveBeenCalledTimes(2);
  await flush(1);
  expect(fetchMock).toHaveBeenCalledTimes(3);
  await flush(4000);
  expect(fetchMock).toHaveBeenCalledTimes(4);
});

type Ev = { seq: number; messageId: number; kind: string; body: string };
const state = (seq: number, messageId: number, name: string): Ev => ({
  seq,
  messageId,
  kind: "state",
  body: JSON.stringify({ state: name, rev: seq }),
});
const delta = (seq: number, messageId: number): Ev => ({
  seq,
  messageId,
  kind: "delta",
  body: "x",
});
const batch = (events: Ev[], lastSeq: number) => Response.json({ events, lastSeq, more: false });
const afterFullWait = (r: () => Response) => () =>
  new Promise<Response>((resolve) => {
    setTimeout(() => {
      resolve(r());
    }, 25_000);
  });

it("keeps polling after message 1 ends and a full-length wait comes back empty", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date", "performance"] });
  const fetchMock = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(batch([state(2, 1, "complete")], 2))
    .mockImplementationOnce(afterFullWait(() => batch([], 2))) // analyst reads for 25 s
    .mockResolvedValueOnce(batch([delta(3, 2)], 3)) // analyst sends message 2
    .mockImplementation(() => new Promise<Response>(() => {}));
  vi.stubGlobal("fetch", fetchMock);
  const onEvent = vi.fn();
  renderHook(() => useEvents("s1", 1, { onEvent }));
  await vi.advanceTimersByTimeAsync(60_000);
  expect(onEvent.mock.calls.map(([e]) => (e as Ev).seq)).toContain(3);
});

it("keeps polling message 2 through a 25 s tool silence after message 1 ended", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date", "performance"] });
  const fetchMock = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(batch([state(2, 1, "complete")], 2))
    .mockResolvedValueOnce(batch([delta(3, 2)], 3))
    .mockImplementationOnce(afterFullWait(() => batch([], 3))) // tool runs, no events
    .mockResolvedValueOnce(batch([state(4, 2, "complete")], 4))
    .mockImplementation(() => new Promise<Response>(() => {}));
  vi.stubGlobal("fetch", fetchMock);
  const onReload = vi.fn();
  renderHook(() => useEvents("s1", 1, { onReload }));
  await vi.advanceTimersByTimeAsync(60_000);
  // Reloads once for message 1's end and once for message 2's end after the 25 s silence.
  expect(onReload).toHaveBeenCalledTimes(2);
});

it("backs off 1 s, 2 s, 4 s when batch.more is true with no cursor progress", async () => {
  vi.useFakeTimers();
  const more = () => Response.json({ events: [], lastSeq: 1, more: true });
  const fetchMock = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(more())
    .mockResolvedValueOnce(Response.json({ events: [delta(1, 1)], lastSeq: 1, more: true }))
    .mockImplementation(() => Promise.resolve(more()));
  vi.stubGlobal("fetch", fetchMock);
  renderHook(() => useEvents("s1", 1));
  await flush(0);
  for (const [step, expected] of [
    [999, 1],
    [1, 2],
    [1999, 2],
    [1, 3],
    [4000, 4],
  ] as const) {
    await flush(step);
    expect(fetchMock).toHaveBeenCalledTimes(expected);
  }
});

it("backs off 1 s, 2 s, 4 s when batch.more is false with only stale events", async () => {
  vi.useFakeTimers();
  const fetchMock = vi
    .fn<typeof fetch>()
    .mockImplementation(() => Promise.resolve(batch([delta(1, 1)], 1)));
  vi.stubGlobal("fetch", fetchMock);
  renderHook(() => useEvents("s1", 1));
  await flush(0);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  for (const [step, expected] of [
    [999, 1],
    [1, 2],
    [1999, 2],
    [1, 3],
    [4000, 4],
  ] as const) {
    await flush(step);
    expect(fetchMock).toHaveBeenCalledTimes(expected);
  }
});

it("polls immediately without backoff when an empty poll returns after 24.9 s", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  let now = 0;
  vi.spyOn(performance, "now").mockImplementation(() => now);
  const fetchMock = vi
    .fn<typeof fetch>()
    .mockImplementationOnce(
      () =>
        new Promise<Response>((resolve) => {
          setTimeout(() => {
            now = 24_900;
            resolve(empty());
          }, 24_900);
        }),
    )
    .mockImplementation(() => new Promise<Response>(() => {}));
  vi.stubGlobal("fetch", fetchMock);
  renderHook(() => useEvents("s1", 1));
  await flush(0);
  await flush(24_900);
  await setImmediate();
  // sinonjs fake-timers clamps setTimeout(poll, 0) to +1 ms while duringTick is true.
  await flush(1);
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it("ignores malformed JSON in a state event without stopping polling", async () => {
  vi.useFakeTimers();
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  const badState: Ev = { seq: 2, messageId: 1, kind: "state", body: "{bad-json" };
  const fetchMock = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(batch([badState], 2))
    .mockImplementation(() => new Promise<Response>(() => {}));
  vi.stubGlobal("fetch", fetchMock);
  const [onError, onReload, onEvent] = [vi.fn(), vi.fn(), vi.fn()];
  renderHook(() => useEvents("s1", 1, { onError, onReload, onEvent }));
  await flush(0);
  expect(onEvent).toHaveBeenCalledExactlyOnceWith(badState);
  expect(onReload).not.toHaveBeenCalled();
  expect(onError).not.toHaveBeenCalled();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});
