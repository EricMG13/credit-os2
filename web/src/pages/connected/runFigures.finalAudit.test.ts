import { describe, expect, it } from "vitest";
import { feedLines } from "./runFigures";
import type { ConnectedRun as Run } from "./api";

const run: Run = {
  id: "run-1",
  status: "running",
  reason: "",
  issuer_name: "Example",
  as_of: "2026-11-16",
  pathway: "credit_snapshot",
  modules: [],
  observed_at: "2026-11-16T12:00:00Z",
  cap: "20.005",
  spent: "3.105",
  settled_spent: "2.675",
  held: "0.435",
  events: [],
};

describe("J2-010 terminal run activity", () => {
  it("puts the run's recorded failure and reason before its earlier Running entry", () => {
    expect(
      feedLines({
        ...run,
        status: "failed",
        reason: "The financial source could not be read.",
        started_at: "2026-11-16T11:00:00Z",
        ended_at: "2026-11-16T11:01:00Z",
      }),
    ).toEqual([
      {
        who: "Run",
        state: "Failed",
        time: "11:01:00 UTC",
        text: "Run failed. The financial source could not be read.",
      },
      { who: "Run", state: "Running", time: "11:00:00 UTC", text: "Run started." },
    ]);
  });

  it("does not claim a terminal event or invent a time for a live run", () => {
    expect(feedLines(run)).toEqual([]);
  });
});

it("keeps the service's stop cause on the public Run contract", () => {
  const stopped: Run = { ...run, status: "failed", stopped_by: "checker" };
  expect(stopped.stopped_by).toBe("checker");
});
