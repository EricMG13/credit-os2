// The loading fallback omits "Spend, loading" and a failed read omits "Spend is not known".
import { act, cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RunProgress } from "./RunProgress";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const pending = () => vi.stubGlobal("fetch", () => new Promise<Response>(() => undefined));
const failing = () =>
  vi.stubGlobal("fetch", () => Promise.resolve(new Response("x", { status: 500 })));

it("loading fallback renders pipeline loading with no spend section", async () => {
  pending();
  render(<RunProgress id="r1" mode="live" />);
  await screen.findByLabelText("Pipeline, loading");
  expect(screen.queryByLabelText("Spend, loading")).toBeNull();
});
it("failed read renders progress gap with no 'Spend is not known'", async () => {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  failing();
  const { container } = render(<RunProgress id="r1" mode="live" />);
  await screen.findByText("Progress is not known while this run cannot be read.");
  expect(container.textContent).not.toContain("Spend is not known");
});

it("U20-07 reports an unreadable first response without mounting empty progress tiles", async () => {
  failing();
  render(<RunProgress id="r1" mode="live" />);
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The run could not be loaded");
  expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();
  expect(screen.queryByRole("status", { name: /^Run progress unknown$/u })).toBeNull();
  expect(screen.queryByLabelText("Pipeline, loading")).toBeNull();
  expect(screen.queryByLabelText("Activity, loading")).toBeNull();
  expect(screen.queryByText("Spend is not known.")).toBeNull();
});

it("B07-F14 keeps a named empty role=log mounted before the first event arrives", async () => {
  const baseRun = {
    id: "r-log",
    status: "running",
    issuer_name: "Northbridge",
    pathway: "credit_snapshot",
    modules: [],
    cap: "20",
    spent: "1",
    events: [] as unknown[],
  };
  let answer = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(() => {
      answer += 1;
      const body =
        answer === 1
          ? baseRun
          : {
              ...baseRun,
              events: [{ kind: "module_started", at: "2026-11-24T21:03:00Z", module: "CP-1" }],
            };
      return Promise.resolve(Response.json(body));
    }),
  );
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  try {
    render(<RunProgress id="r-log" mode="live" />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    const log = screen.getByRole("log", { name: "Recent run activity" });
    expect(log).toBeEmptyDOMElement();
    expect(screen.getByText("No activity recorded yet.")).toBeVisible();

    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByRole("log", { name: "Recent run activity" })).toBe(log);
    expect(within(log).getByText("Financial foundation")).toBeVisible();
    expect(screen.queryByText("No activity recorded yet.")).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});
