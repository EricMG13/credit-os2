// A run in progress with no limit on modules at once, for the run-page proof (AK-20).
// The plan is the Lite credit assessment's real module list (`PATHWAYS` in
// src/pages/connected/api.ts, `lite_credit_assessment`). The log is what CP-OS writes with no
// limit: `launch_started` with `modules_at_once` equal to the plan's module count, CP-0 and CP-1
// started and accepted, then CP-1A, CP-1B, CP-DR and CP-NEWS started and not accepted. The
// `modules` states are what `run_events.progress` reads from that log: two done, four running,
// the rest and the report waiting.

export const PARALLEL_RUN_ID = "parallel-fixture";

const PLAN = [
  "CP-0",
  "CP-1",
  "CP-1A",
  "CP-1B",
  "CP-DR",
  "CP-NEWS",
  "CP-1C",
  "CP-1D",
  "CP-2",
  "CP-2A",
];
const ACCEPTED = ["CP-0", "CP-1"];
const RUNNING = ["CP-1A", "CP-1B", "CP-DR", "CP-NEWS"];

const at = (seconds) => new Date(Date.UTC(2026, 11, 14, 9, 0, seconds)).toISOString();

export function parallelRun() {
  const events = [
    { kind: "launch_started", modules_at_once: PLAN.length, at: at(0) },
    ...ACCEPTED.flatMap((module, index) => [
      { kind: "module_started", module, at: at(10 + index * 20) },
      { kind: "module_accepted", module, at: at(25 + index * 20) },
    ]),
    ...RUNNING.map((module, index) => ({ kind: "module_started", module, at: at(60 + index) })),
  ];
  const state = (code) =>
    ACCEPTED.includes(code) ? "done" : RUNNING.includes(code) ? "running" : "waiting";
  return {
    id: PARALLEL_RUN_ID,
    status: "running",
    reason: "",
    issuer_name: "Parallel Fixture Issuer",
    as_of: "2026-09-30",
    pathway: "lite_credit_assessment",
    modules: [...PLAN.map((code) => [code, state(code)]), ["Report", "waiting"]],
    started_at: at(0),
    claimed_at: at(0),
    submitted_by: "Proof",
    observed_at: at(70),
    execution: "synthetic",
    cap: "20",
    spent: "0",
    settled_spent: "0",
    held: "0",
    events,
  };
}
