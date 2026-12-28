import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";

const ID = "20261124-210000-01";
const running = {
  id: ID,
  status: "running",
  issuer_name: "Northbridge",
  as_of: "2025-03-31",
  pathway: "credit_snapshot",
  modules: [
    ["CP-0", "done"],
    ["CP-1", "running"],
    ["CP-4", "waiting"],
    ["Report", "waiting"],
  ],
  cap: "25",
  spent: "7.4",
  settled_spent: "6.1",
  held: "1.3",
  started_at: "2026-11-24T21:00:00Z",
  observed_at: "2026-11-24T21:04:10Z",
  events: [{ kind: "module_started", at: "2026-11-24T21:03:00Z", module: "CP-1" }],
  reason: "",
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("U20-07 names the stage a running run is in before the pipeline draws every stage", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(running))),
  );
  render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
  const pipeline = await screen.findByRole("region", { name: "Pipeline" });
  const firstMention = screen.getAllByText(/Financial foundation/u)[0];
  if (!firstMention) throw new Error("The running module is not named anywhere");
  expect(pipeline.contains(firstMention)).toBe(false);
});
