// Audit E-RN-02: the workspace strip reads /connected/activity too; a body of the wrong shape is a
// failed read there as well (counts unknown, not drawn from the malformed rows).
import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useWorkspaceStats } from "./opsData";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const row = { id: "r", status: "running" };
it.each([
  ["a run row whose modules is not a list", { runs: [{ ...row, modules: "x" }], ended: [] }],
  ["a run row with no modules", { runs: [row], ended: [] }],
  ["runs not a list", { runs: "x", ended: [] }],
  ["ended not a list", { runs: [], ended: "x" }],
])("%s is a failed read in useWorkspaceStats", async (_name, body) => {
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) =>
      Promise.resolve(
        path === "/connected/activity"
          ? Response.json({ updated: "2026-11-17T08:00:00Z", ...body })
          : new Response(null, { status: 404 }),
      ),
    ),
  );
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  const { result } = renderHook(() => useWorkspaceStats(true));
  await waitFor(() => {
    expect(result.current.activityUnavailable).toBe(true);
  });
  expect(result.current.activeRuns).toBeNull();
});
