import { afterEach, expect, it, vi } from "vitest";
import { LIBRARY_ADDRESS, requestAhead, trackAhead } from "./ahead";

afterEach(() => {
  vi.unstubAllGlobals();
});

it("trackAhead eviction aborts the unclaimed fetch signal and removes the cached promise", () => {
  const fetchSpy = vi.fn<(address: string, init?: RequestInit) => Promise<Response>>(
    () => new Promise<Response>(() => undefined),
  );
  vi.stubGlobal("fetch", fetchSpy);

  const drop = trackAhead(LIBRARY_ADDRESS);
  const init = fetchSpy.mock.calls[0]?.[1];
  expect(init?.cache).toBe("no-store");
  expect(init?.signal).toBeInstanceOf(AbortSignal);
  expect(init?.signal?.aborted).toBe(false);

  drop();

  expect(init?.signal?.aborted).toBe(true);
  // Eviction removed the entry so requestAhead starts a fresh fetch with the caller's signal.
  const consumerController = new AbortController();
  void requestAhead(LIBRARY_ADDRESS, consumerController.signal);
  expect(fetchSpy).toHaveBeenCalledTimes(2);
  expect(fetchSpy.mock.calls[1]).toEqual([
    LIBRARY_ADDRESS,
    { cache: "no-store", signal: consumerController.signal },
  ]);
});

it("trackAhead eviction does not abort once requestAhead has already claimed the entry", () => {
  const fetchSpy = vi.fn<(address: string, init?: RequestInit) => Promise<Response>>(() =>
    Promise.resolve(new Response("{}")),
  );
  vi.stubGlobal("fetch", fetchSpy);

  const drop = trackAhead(LIBRARY_ADDRESS);
  const prefetchSignal = fetchSpy.mock.calls[0]?.[1]?.signal;
  expect(prefetchSignal?.aborted).toBe(false);

  const claimed = requestAhead(LIBRARY_ADDRESS, new AbortController().signal);
  expect(claimed).toBeDefined();
  expect(fetchSpy).toHaveBeenCalledOnce();

  drop();

  expect(prefetchSignal?.aborted).toBe(false);
});
