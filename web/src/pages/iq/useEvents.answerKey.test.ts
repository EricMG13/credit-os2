import { afterEach, expect, it, vi } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";
import { useEvents } from "./api";

afterEach(() => vi.unstubAllGlobals());

it("draws an event delivered twice only once and resumes after the highest sequence", async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(Response.json({ events: [{ seq: 2, kind: "delta", body: "x" }], lastSeq: 2, more: false }))
    .mockResolvedValueOnce(Response.json({ events: [{ seq: 2, kind: "delta", body: "x" }], lastSeq: 2, more: false }));
  vi.stubGlobal("fetch", fetchMock);
  const onEvent = vi.fn();
  const { result } = renderHook(() => useEvents("s1", 1, { onEvent }));
  await waitFor(() => expect(onEvent).toHaveBeenCalledTimes(1));
  expect(fetchMock.mock.calls[0]?.[0]).toContain("after=1");
  expect(fetchMock.mock.calls[1]?.[0]).toContain("after=2");
  result.current.stop();
});

it("reloads on terminal events and sequence gaps", async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(Response.json({ events: [{ seq: 3, kind: "state", body: "complete" }], lastSeq: 3, more: false }))
    .mockResolvedValueOnce(Response.json({ events: [{ seq: 6, kind: "delta", body: "x" }], lastSeq: 6, more: false }));
  vi.stubGlobal("fetch", fetchMock);
  const onReload = vi.fn();
  const { result } = renderHook(() => useEvents("s1", 1, { onReload }));
  await waitFor(() => expect(onReload).toHaveBeenCalledTimes(2));
  result.current.stop();
});

it("keeps only one poll active, immediately follows more pages and cancels on session change", async () => {
  let resolveFirst: ((value: Response) => void) | undefined;
  const first = new Promise<Response>((resolve) => { resolveFirst = resolve; });
  const fetchMock = vi.fn()
    .mockReturnValueOnce(first)
    .mockResolvedValueOnce(Response.json({ events: [], lastSeq: 2, more: true }))
    .mockResolvedValueOnce(Response.json({ events: [], lastSeq: 2, more: false }));
  vi.stubGlobal("fetch", fetchMock);
  const { rerender, result } = renderHook(({ id }) => useEvents(id, 0), { initialProps: { id: "s1" } });
  expect(fetchMock).toHaveBeenCalledTimes(1);
  rerender({ id: "s2" });
  expect((fetchMock.mock.calls[0]?.[1] as RequestInit).signal?.aborted).toBe(true);
  resolveFirst?.(Response.json({ events: [], lastSeq: 0, more: false }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
  result.current.stop();
});

it("backs off after a failed poll and stops polling when stopped", async () => {
  vi.useFakeTimers();
  const fetchMock = vi.fn()
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValue(Response.json({ events: [], lastSeq: 0, more: false }));
  vi.stubGlobal("fetch", fetchMock);
  const { result } = renderHook(() => useEvents("s1", 0));
  await Promise.resolve();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(500);
  expect(fetchMock).toHaveBeenCalledTimes(2);
  result.current.stop();
  vi.useRealTimers();
});
