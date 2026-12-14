// A run in progress with no limit on modules at once, for the run-page proof (AK-20).
// The plan is the Lite credit assessment's real module list (`PATHWAYS` in
// src/pages/connected/api.ts, `lite_credit_assessment`). The files written are what CP-OS and the
// scheduler leave for a live run: the run record under `_engine/state` and `events.jsonl` in the
// run folder. The log is what CP-OS writes with no limit: `launch_started` with `modules_at_once`
// equal to the plan's module count, CP-0 and CP-1 started and accepted, then CP-1A, CP-1B, CP-DR
// and CP-NEWS started and not accepted. Nothing here works out a module's state: the running
// service reads the log (`run_events.progress`) and answers the activity route.
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

export const PARALLEL_RUN_ID = "20261214-090000-01";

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
const STARTED = ["CP-1A", "CP-1B", "CP-DR", "CP-NEWS"];

const stamp = (date) => date.toISOString().replace(/\.\d{3}Z$/u, "Z");

// `pid` is the launcher's process: the scheduler reaps a running record whose process is gone, so
// the proof passes its own, which is alive for as long as the check runs. Event times end just
// before now, so the service does not mark the run stalled (`activity.STALLED_AFTER`).
export async function writeParallelRun(workspace, pid, now = new Date()) {
  const at = (secondsAgo) => stamp(new Date(now.getTime() - secondsAgo * 1000));
  const events = [
    { event: "launch_started", modules_at_once: PLAN.length, at: at(60) },
    ...ACCEPTED.flatMap((module, index) => [
      { event: "module_started", module, at: at(50 - index * 20) },
      { event: "module_accepted", module, at: at(35 - index * 20) },
    ]),
    ...STARTED.map((module, index) => ({ event: "module_started", module, at: at(8 - index) })),
  ];
  const run = path.join(workspace, "_engine", "runs", PARALLEL_RUN_ID);
  await mkdir(path.join(run, "live"), { recursive: true });
  await writeFile(
    path.join(run, "events.jsonl"),
    events.map((event) => JSON.stringify(event)).join("\n") + "\n",
  );
  await mkdir(path.join(workspace, "_engine", "state"), { recursive: true });
  await writeFile(
    path.join(workspace, "_engine", "state", `${PARALLEL_RUN_ID}.json`),
    JSON.stringify(
      {
        id: PARALLEL_RUN_ID,
        pathway: "lite_credit_assessment",
        folder: PARALLEL_RUN_ID,
        status: "running",
        claimed_at: at(70),
        issuer_id: "parallel-fixture-issuer",
        issuer_name: "Parallel Fixture Issuer",
        as_of: "2026-09-30",
        files: [],
        started_at: at(60),
        ended_at: "",
        pid,
        reason: "",
        report: "",
        name_differs: false,
        prepared: true,
        submission: "parallel-fixture",
        modules: [],
        preset_modules: null,
        max_turns: 8,
        level: "",
        model: "gpt",
        effort: "fast",
        submitted_by: "Proof",
        digest: "",
        prior: "none",
        cap: "20",
        approved_summary_limits: null,
        newest_document_date: "",
        config: "",
        resumed_from: "",
        retained_modules: [],
      },
      null,
      2,
    ),
  );
}
