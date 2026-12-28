import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RunProgress } from "./RunProgress";

const RUN_ID = "20261124-210000-01";
const NEW_RUN_ID = "20261124-220000-02";
const RUN_URL = `/connected/activity/${RUN_ID}`;

const run = (over: Record<string, unknown> = {}) => ({
  id: RUN_ID,
  status: "failed",
  issuer_name: "Northbridge",
  pathway: "credit_snapshot",
  modules: [["CP-2", "stopped"]],
  cap: "30",
  spent: "6.4",
  reason: "Draft rejected for CP-2.",
  events: [],
  resumable: true,
  ...over,
});

/** Answers the run URL from `current.body`, which a test may change between reads. */
function serve(current: { body: unknown }) {
  const counts = { run: 0 };
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url =
        typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url === RUN_URL) {
        counts.run += 1;
        return Promise.resolve(Response.json(current.body));
      }
      throw new Error(`Unexpected fetch ${url}`);
    }),
  );
  return counts;
}

const advance = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

function setVisibility(state: "visible" | "hidden") {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  document.dispatchEvent(new Event("visibilitychange"));
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
});
afterEach(() => {
  cleanup();
  setVisibility("visible");
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("E-RN-03 an ended run's page learns of another session's resume", () => {
  it("re-reads a resumable run within 30 s and swaps Resume stopped run for Open resumed run, with no reload", async () => {
    const current: { body: unknown } = { body: run() };
    const counts = serve(current);
    render(<RunProgress id={RUN_ID} mode="live" />);
    await advance(0);
    expect(screen.getByRole("button", { name: "Resume stopped run" })).toBeVisible();
    expect(counts.run).toBe(1);
    current.body = run({ active_resume: NEW_RUN_ID });
    await advance(30_000);
    expect(counts.run).toBe(2);
    expect(screen.getByRole("link", { name: "Open resumed run" })).toHaveAttribute(
      "href",
      `/run/${NEW_RUN_ID}`,
    );
    expect(screen.queryByRole("button", { name: "Resume stopped run" })).toBeNull();
    // An active resume stops the re-reading.
    await advance(120_000);
    expect(counts.run).toBe(2);
  });

  it.each([
    ["is not resumable", { resumable: false }],
    ["already has an active resume", { active_resume: NEW_RUN_ID }],
  ])("does not re-read a run that %s", async (_name, over) => {
    const counts = serve({ body: run(over) });
    render(<RunProgress id={RUN_ID} mode="live" />);
    await advance(0);
    await advance(120_000);
    expect(counts.run).toBe(1);
  });

  it("does not poll while the tab is hidden, and reads again once it is visible", async () => {
    const counts = serve({ body: run() });
    render(<RunProgress id={RUN_ID} mode="live" />);
    await advance(0);
    expect(counts.run).toBe(1);
    setVisibility("hidden");
    await advance(120_000);
    expect(counts.run).toBe(1);
    setVisibility("visible");
    await advance(0);
    expect(counts.run).toBe(2);
  });
});
