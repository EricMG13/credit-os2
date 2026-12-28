import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunProgress } from "./RunProgress";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  cleanup();
});

describe("WEBAPP-Q-004 a run reply without modules is a failed read", () => {
  it("shows the read-failure state instead of a blank page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          Response.json({
            id: "r1",
            status: "running",
            issuer_name: "Northbridge",
            as_of: "2025-03-31",
            pathway: "credit_snapshot",
            events: [],
          }),
        ),
      ),
    );
    render(<RunProgress id="r1" mode="live" />);
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    expect(await screen.findByText("The run could not be loaded")).toBeTruthy();
  });
});
