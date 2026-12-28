// D-WRP3-001 (T-WRP3-001-E05). The service answers the snapshot with its 404 for an unknown report
// (react_frontend/__init__.py `_admitted_scope`); the run lookup then never reaches the service.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReportReader } from "./ReportLibrary";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("F-WRP3-001 ReportLibrary", () => {
  it("a failed run lookup is a failure with a retry, not an absent report", async () => {
    const fetch = vi.fn((url: string) => {
      if (url === "/connected/snapshot?run=acme")
        return Promise.resolve(Response.json({ error: "unknown report" }, { status: 404 }));
      if (url === "/connected/activity/acme")
        return Promise.reject(new TypeError("Failed to fetch"));
      return Promise.resolve(Response.json({ error: "not found" }, { status: 404 }));
    });
    vi.stubGlobal("fetch", fetch);
    window.history.replaceState(null, "", "/#overview");
    render(<ReportReader id="acme" mode="synthetic" />);
    await screen.findByText(/No report at this address|could not be reached|could not be loaded/);
    expect(fetch.mock.calls.map(([url]) => url)).toContain("/connected/activity/acme");
    expect(
      screen.queryByText("No published report or run record was found for this address."),
    ).toBeNull();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
