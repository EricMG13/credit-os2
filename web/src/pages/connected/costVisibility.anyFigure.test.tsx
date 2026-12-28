// WEBAPP-Q-009 (ruling 2026-12-16, coverage/F-5): the service sends cap, spend and hold figures with
// every run; Run progress draws none of them in any state. Expected: no price-like text at all.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { pricesDrawn } from "../run/noPrice.testkit";
import { RunProgress } from "./RunProgress";

const ID = "20261124-210000-01";
const NEW_ID = "20261124-220000-02";

const run = (over: Record<string, unknown> = {}) => ({
  id: ID,
  status: "running",
  issuer_name: "Northbridge",
  as_of: "2025-03-31",
  pathway: "credit_snapshot",
  modules: [
    ["CP-0", "done"],
    ["CP-1", "running"],
    ["Report", "waiting"],
  ],
  cap: "30",
  spent: "8.38",
  settled_spent: "7.31",
  held: "1.07",
  started_at: "2026-11-24T21:00:00Z",
  observed_at: "2026-11-24T21:05:00Z",
  events: [],
  ...over,
});
const stopped = {
  status: "failed",
  ended_at: "2026-11-24T21:05:00Z",
  reason: "Draft rejected.",
  resumable: true,
};
const preview = {
  run_id: ID,
  issuer_id: "northbridge",
  issuer_name: "Northbridge",
  as_of: "2025-03-31",
  pathway: "credit_snapshot",
  model: "gpt-5.4",
  effort: "medium",
  status: "failed",
  reason: "Draft rejected.",
  accepted_modules: ["CP-0"],
  remaining_modules: ["CP-1"],
  ordered_modules: ["CP-0", "CP-1"],
  cap: "20",
  cap_ceiling: "30",
  previous_cap: "30",
  hold: "2.5",
  estimated_remaining: "6.25",
  estimate_note: "Estimated from remaining module benchmarks.",
  previous_spent: "6.4",
  previous_unsettled: "1.2",
  prior: null,
  prior_choice: "auto",
  web_lookup: true,
  web_search: true,
  actor_locked: false,
  submitted_by: "Eric G",
  digest: "sha256:abc123",
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function serve(runs: Record<string, unknown>) {
  vi.stubGlobal("fetch", (input: RequestInfo | URL) => {
    const url =
      typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
    const body = url.startsWith("/connected/activity/")
      ? runs[url.slice("/connected/activity/".length)]
      : url === `/api/runs/${ID}/resume`
        ? preview
        : undefined;
    return Promise.resolve(
      body === undefined ? new Response(null, { status: 404 }) : Response.json(body),
    );
  });
}

describe("Run progress carries cap, spend and hold figures and draws none", () => {
  it.each([
    ["live", run()],
    ["finished", run({ status: "finished", reason: "", ended_at: "2026-11-24T21:09:00Z" })],
    ["stopped", run(stopped)],
    [
      "resumed",
      run({ id: NEW_ID, resumed_from: ID, retained_modules: ["CP-0"], resumable: false }),
    ],
  ])("%s: no price, spend or cap", async (_state, payload) => {
    const id = (payload as { id: string }).id;
    serve({ [id]: payload });
    render(<RunProgress id={id} mode="live" />);
    await screen.findByText("Module pipeline");
    expect(pricesDrawn()).toEqual([]);
  });

  it("the Resume dialog, open: no price, spend or cap", async () => {
    serve({ [ID]: run(stopped) });
    render(<RunProgress id={ID} mode="live" />);
    fireEvent.click(await screen.findByRole("button", { name: "Resume stopped run" }));
    const dialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
    await screen.findByRole("checkbox");
    expect(pricesDrawn(dialog)).toEqual([]);
    expect(pricesDrawn()).toEqual([]);
  });
});
