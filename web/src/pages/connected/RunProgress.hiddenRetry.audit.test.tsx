import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RunProgress } from "./RunProgress";

const RUN_ID = "20261124-210000-02";
const run = (over: Record<string, unknown> = {}) => ({
  id: RUN_ID,
  status: "running",
  issuer_name: "Harbour",
  pathway: "credit_snapshot",
  modules: [],
  cap: "20",
  spent: "1",
  events: [],
  ...over,
});

// Each read answers with the next entry: a body, or "fail" for a dropped connection.
function reads(answers: unknown[]) {
  const fetchMock = vi.fn(() => {
    const next = answers.length > 1 ? answers.shift() : answers[0];
    return next === "fail"
      ? Promise.reject(new TypeError("Failed to fetch"))
      : Promise.resolve(Response.json(next));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
  cleanup();
});

describe("E-RN-03 a failed read retries by what the last good read showed", () => {
  it("a running run retries within the poll interval while the tab is hidden", async () => {
    const fetchMock = reads([run(), "fail", run()]);
    render(<RunProgress id={RUN_ID} mode="live" />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");

    await act(() => vi.advanceTimersByTimeAsync(2000)); // the poll that fails
    expect(fetchMock).toHaveBeenCalledTimes(2);
    await act(() => vi.advanceTimersByTimeAsync(2000)); // the retry, still hidden
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("an ended resumable run does not retry while the tab is hidden", async () => {
    const ended = run({ status: "failed", resumable: true, active_resume: false });
    const fetchMock = reads([ended, "fail"]);
    render(<RunProgress id={RUN_ID} mode="live" />);
    await act(() => vi.advanceTimersByTimeAsync(0));

    await act(() => vi.advanceTimersByTimeAsync(30_000)); // the watch read that fails
    expect(fetchMock).toHaveBeenCalledTimes(2);
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    await act(() => vi.advanceTimersByTimeAsync(600_000));
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
