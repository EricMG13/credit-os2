import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunProgress } from "./RunProgress";
import { ResumedNotice } from "./runProgressParts";

const RUN_ID = "20261124-210000-01";
const NEW_RUN_ID = "20261124-220000-02";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderNotice(retained: string[]) {
  render(<ResumedNotice resumedFrom={RUN_ID} retainedModules={retained} />);
}

describe("ResumedNotice excludes internal layer audits", () => {
  it("counts only analytical modules", () => {
    renderNotice(["CP-0", "CP-1", "CP-5QL1"]);
    expect(screen.getByText(/carrying over 2 accepted modules/u)).toBeVisible();
    expect(document.body.textContent).not.toMatch(/CP-5Q/u);
  });

  it("keeps the singular wording for one module", () => {
    renderNotice(["CP-0"]);
    expect(screen.getByText(/carrying over 1 accepted module without re-running/u)).toBeVisible();
  });

  it("treats an audits-only list as empty", () => {
    renderNotice(["CP-5QL1"]);
    expect(
      screen.getByText(
        "This run resumed from an earlier stopped run without re-running or re-paying for already-accepted modules.",
      ),
    ).toBeVisible();
  });
});

describe("RunProgress resumed notice with audit tasks", () => {
  it("counts accepted modules without the layer audits and shows no audit id", async () => {
    const run = {
      id: NEW_RUN_ID,
      status: "running",
      issuer_name: "Northbridge",
      as_of: "2025-03-31",
      pathway: "credit_snapshot",
      modules: [
        ["CP-0", "done"],
        ["CP-1", "done"],
        ["CP-2", "running"],
        ["Report", "waiting"],
      ],
      cap: "30",
      spent: "6.4",
      settled_spent: "5.2",
      held: "1.2",
      started_at: "2026-11-24T21:00:00Z",
      observed_at: "2026-11-24T21:05:00Z",
      events: [{ kind: "module_started", at: "2026-11-24T21:03:00Z", module: "CP-2" }],
      resumed_from: RUN_ID,
      retained_modules: ["CP-0", "CP-1", "CP-5QL1"],
      resumable: false,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url =
          typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
        if (url === `/connected/activity/${NEW_RUN_ID}`) return Promise.resolve(Response.json(run));
        throw new Error(`Unexpected fetch ${url}`);
      }),
    );
    render(<RunProgress id={NEW_RUN_ID} mode="live" />);
    expect(await screen.findByText(/carrying over 2 accepted modules/u)).toBeVisible();
    expect(document.body.textContent).not.toMatch(/CP-5Q/u);
  });
});
