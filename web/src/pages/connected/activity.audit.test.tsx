// Audit E-RN-02: a 200 body of the wrong shape at /connected/activity is a failed read for every
// consumer. The expected texts come from SPEC-targets.md (RN-008), not from the code.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { NotificationsBell } from "../../clean-sheet/NotificationsDrawer";
import { getActivity } from "./api";
import { ConnectedApp } from "./ConnectedApp";

const liveRow = {
  id: "20261117-000000-01",
  issuer_name: "Alpha",
  pathway: "credit_snapshot",
  status: "running",
  reason: "",
  submitted_by: "",
  started_at: "2026-11-17T07:00:00Z",
  name_differs: false,
  stalled: false,
  files: 2,
  modules: [["CP-0", "done"]],
};
const base = { updated: "2026-11-17T08:00:00Z", held: "", unreadable: 0, ended_total: 0 };

const MALFORMED: [string, unknown][] = [
  ["runs not a list", { ...base, runs: "x", ended: [] }],
  ["runs null", { ...base, runs: null, ended: [] }],
  ["ended present and not a list", { ...base, runs: [], ended: "x" }],
  ["a run row whose modules is not a list", { ...base, runs: [{ ...liveRow, modules: "x" }] }],
  ["a run row with no modules", { ...base, runs: [{ ...liveRow, modules: undefined }], ended: [] }],
];

function serve(body: unknown) {
  const mock = vi.fn((input: RequestInfo | URL) => {
    const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
    if (path === "/connected/activity") return Promise.resolve(Response.json(body));
    return Promise.resolve(Response.json({ notifications: [], unread: 0 }));
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}
const settle = () => act(() => vi.advanceTimersByTimeAsync(50));

beforeAll(async () => {
  await import("./RunActivity");
  await import("../../clean-sheet/NotificationsPanel");
});
beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["setTimeout", "clearTimeout", "Date", "requestAnimationFrame", "cancelAnimationFrame"],
  });
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe.each(MALFORMED)("activity body: %s", (_name, body) => {
  it("is a failed read where it is read", async () => {
    serve(body);
    await expect(getActivity(new AbortController().signal)).rejects.toThrow();
  });

  it("shows the run notifications drawer's failed-read state, not the error boundary", async () => {
    serve(body);
    render(<NotificationsBell readOnly={false} signal={false} watch={false} />);
    fireEvent.click(screen.getByRole("button", { name: /^Notifications/ }));
    await settle();
    expect(screen.getByText("Could not load run notifications")).toBeVisible();
  });

  it("shows one /runs failure alert and keeps polling", async () => {
    const mock = serve(body);
    render(<ConnectedApp path="/runs" mode="synthetic" />);
    await settle();
    const alert = screen.getByRole("alert");
    expect(within(alert).getByText("Run activity could not be read")).toBeVisible();
    expect(alert).toHaveTextContent("Run status is unknown. This page retries every few seconds.");
    expect(within(alert).getByRole("link", { name: "Open the library" })).toHaveAttribute(
      "href",
      "/",
    );
    expect(screen.queryByLabelText("Runs unknown")).toBeNull();
    const calls = () => mock.mock.calls.filter(([p]) => p === "/connected/activity").length;
    const before = calls();
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(calls()).toBeGreaterThan(before);
  });
});
