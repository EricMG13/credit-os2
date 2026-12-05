import { act, cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunProgress } from "./RunProgress";

const UNREADABLE =
  "this run's record cannot be read; ask whoever runs the service to check its log";

/** Mounts the page on a service that answers every read with the 500 above; counts the reads. */
async function open() {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  const read = vi.fn(() => Promise.resolve(Response.json({ error: UNREADABLE }, { status: 500 })));
  vi.stubGlobal("fetch", read);
  render(<RunProgress id="20261124-210000-01" mode="live" />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  return read;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("E-RN-04 the run page says why the run could not be loaded", () => {
  it("shows the service's sentence, capitalised and closed, before the retry note", async () => {
    await open();
    const alert = screen.getByRole("alert");
    expect(within(alert).getByText("The run could not be loaded")).toBeVisible();
    expect(alert).toHaveTextContent(
      "This run's record cannot be read; ask whoever runs the service to check its log. " +
        "This page retries automatically. You can also retry now.",
    );
  });
});

describe("S2.2 Low: the 2 s retry waits while the tab is hidden", () => {
  it("does not retry a failed read in a hidden tab, and reads once when shown", async () => {
    const read = await open();
    const tab = vi.spyOn(document, "visibilityState", "get");
    tab.mockReturnValue("hidden");
    document.dispatchEvent(new Event("visibilitychange"));
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(read).toHaveBeenCalledTimes(1);
    tab.mockReturnValue("visible");
    document.dispatchEvent(new Event("visibilitychange"));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(read).toHaveBeenCalledTimes(2);
  });
});
