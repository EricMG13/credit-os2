import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RunProgress } from "./RunProgress";

const RUN_ID = "20261124-210000-01";

const run = (over: Record<string, unknown> = {}) => ({
  id: RUN_ID,
  status: "running",
  issuer_name: "Northbridge",
  pathway: "credit_snapshot",
  modules: [["CP-2", "running"]],
  cap: "30",
  spent: "6.4",
  events: [],
  ...over,
});

const tab = (state: "visible" | "hidden") => {
  vi.spyOn(document, "visibilityState", "get").mockReturnValue(state);
  document.dispatchEvent(new Event("visibilitychange"));
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("RN-028 a running run keeps updating in a background tab", () => {
  it("shows the ended state in the tab title while the tab stays hidden", async () => {
    const current: { body: unknown } = { body: run() };
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(current.body))),
    );
    render(<RunProgress id={RUN_ID} mode="live" />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(document.title).toBe("Running · Northbridge run — Credit OS");

    tab("hidden");
    current.body = run({ status: "failed", reason: "Draft rejected for CP-2.", resumable: false });
    await act(() => vi.advanceTimersByTimeAsync(600_000));

    expect(document.title).toBe("Failed · Northbridge run — Credit OS");
  });
});
