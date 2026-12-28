// D-WRP3-001 edge: a run lookup the service answers with an error is a failure with a retry too.
// The unknown-run 404 case stays in ReportLibrary.frame.test.tsx.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportReader } from "./ReportLibrary";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

it("a run lookup answered with a 500 is a report that could not be loaded", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        url === "/connected/activity/acme"
          ? Response.json({ error: "the run record could not be read" }, { status: 500 })
          : Response.json({ error: "unknown report" }, { status: 404 }),
      ),
    ),
  );
  window.history.replaceState(null, "", "/#overview");
  render(<ReportReader id="acme" mode="synthetic" />);
  await screen.findByText("The report could not be loaded");
  expect(screen.queryByText("No report at this address")).toBeNull();
  expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
});
