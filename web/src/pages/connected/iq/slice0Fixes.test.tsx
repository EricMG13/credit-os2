import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";
import { resetIqCapabilityForTests, retryIqCapability, useIqInputs } from "./api";

beforeEach(resetIqCapabilityForTests);
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

const ok = (body: unknown) => Promise.resolve(Response.json(body));
const run = { folder: "P2", issuerKey: "P", pathway: "full_credit_assessment" };
const row = { id: "P2", name: "Example P", issuer: "P", title: "A", date: "2025-09-30", period: "P" };
const lib = { catalogue: { real: [{ ...row, metrics: {} }] }, workspace: { runs: { P2: run } } };
const badge = { kind: "reviewed", initials: "AA", name: "Analyst A", dashed: false, others: 0 };

describe("B08-08 and B08-17: Library marks retry and useIqInputs retry", () => {
  it("shows a non-blocking warning alert when marks fail and retries when clicked", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    window.history.replaceState(null, "", "/?analyst=has");
    let fail = true;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url === "/connected/library") return ok(lib);
        if (url === "/connected/context") return ok({ iq_inputs: true });
        if (fail) return Promise.resolve(Response.json({ error: "down" }, { status: 500 }));
        const marks = {
          issuers: { P2: { ...badge, has: false, needs: true } },
          runs: { P2: { ...badge, latestRun: "P2" } },
        };
        return ok(marks);
      }),
    );
    render(<ReportLibrary />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Analyst marks could not be loaded.");
    expect(alert).toHaveTextContent("The analyst-view filter cannot be applied until marks load.");
    expect(screen.getByRole("rowheader", { name: /Example P/ })).toBeVisible();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("button", { name: /Analyst view/u })).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("rowheader", { name: /Example P/ })).toBeNull();
    expect(screen.getByText("No issuers match these filters.")).toBeVisible();
  });

  it("retries /connected/context via retryIqCapability and updates mounted hooks", async () => {
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(Response.json({ iq_inputs: true }));
    vi.stubGlobal("fetch", fetchMock);
    const { result } = renderHook(() => useIqInputs());
    await waitFor(() => {
      expect(errorSpy).toHaveBeenCalledTimes(1);
    });
    expect(result.current).toBeUndefined();
    await act(async () => {
      await retryIqCapability();
    });
    expect(result.current).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("automatically retries /connected/context with bounded backoff without manual retry", async () => {
    vi.useFakeTimers();
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(Response.json({ iq_inputs: true }));
    vi.stubGlobal("fetch", fetchMock);
    const { result } = renderHook(() => useIqInputs());
    await vi.advanceTimersByTimeAsync(0);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    for (const [ms, calls] of [[999, 1], [1, 2], [2000, 3], [4000, 4], [30_000, 4]] as const) {
      await vi.advanceTimersByTimeAsync(ms);
      expect(fetchMock).toHaveBeenCalledTimes(calls);
    }
    expect(result.current).toBeUndefined();
    act(() => {
      window.dispatchEvent(new Event("online"));
    });
    await vi.advanceTimersByTimeAsync(0);
    expect(fetchMock).toHaveBeenCalledTimes(5);
    expect(result.current).toBe(true);
  });
});
