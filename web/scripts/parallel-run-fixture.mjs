// A run in progress with no limit on modules at once, for the run-page proof (AK-20).
// The plan is the Lite credit assessment's real module list (`PATHWAYS` in
// src/pages/connected/api.ts, `lite_credit_assessment`). The files written are what CP-OS and the
// scheduler leave for a live run: the run record under `_engine/state` and `events.jsonl` in the
// run folder. The log is what CP-OS writes with no limit: `launch_started` with `modules_at_once`
// equal to the plan's module count, CP-0 and CP-1 started and accepted, and CP-1A, CP-1B, CP-DR
// and CP-NEWS started and not accepted. CP-1A (which reads CP-0 only) starts as soon as CP-0 is
// accepted, before CP-1 is: the order a run without a limit starts modules in. Nothing here works out a module's state: the running
// service reads the log (`run_events.progress`) and answers the activity route.
import { createHash } from "node:crypto";
import { mkdir, readFile, rm, writeFile } from "node:fs/promises";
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
const STARTED = ["CP-1A", "CP-1B", "CP-DR", "CP-NEWS"];

const stamp = (date) => date.toISOString().replace(/\.\d{3}Z$/u, "Z");

// `pid` is the launcher's process: the scheduler reaps a running record whose process is gone, so
// the proof passes its own, which is alive for as long as the check runs. Event times end just
// before now, so the service does not mark the run stalled (`activity.STALLED_AFTER`).
export async function writeParallelRun(workspace, pid, now = new Date()) {
  const at = (secondsAgo) => stamp(new Date(now.getTime() - secondsAgo * 1000));
  const events = [
    { event: "launch_started", modules_at_once: PLAN.length, at: at(60) },
    { event: "module_started", module: "CP-0", at: at(50) },
    { event: "module_accepted", module: "CP-0", at: at(35) },
    { event: "module_started", module: "CP-1", at: at(34) },
    { event: "module_started", module: "CP-1A", at: at(33) },
    { event: "module_accepted", module: "CP-1", at: at(15) },
    ...STARTED.slice(1).map((module, index) => ({
      event: "module_started",
      module,
      at: at(14 - index),
    })),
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

const sha = (value) => createHash("sha256").update(value).digest("hex");

// The request receipt hashes Python's sorted JSON form. This fixture contains ASCII objects.
function requestJson(value) {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  const entries = Object.keys(value)
    .sort()
    .map((key) => `${JSON.stringify(key)}: ${requestJson(value[key])}`);
  return `{${entries.join(", ")}}`;
}

async function writeHybridResponses(directory, run, damaged) {
  const graph = {
    "CP-0": [],
    "CP-1": ["CP-0"],
    "CP-1A": ["CP-0"],
    "CP-5QL1": ["CP-0", "CP-1", "CP-1A"],
    "CP-2": ["CP-0", "CP-1", "CP-1A"],
    "CP-5QL2": ["CP-2"],
    "CP-5": ["CP-0", "CP-1", "CP-1A", "CP-2", "CP-5QL1", "CP-5QL2"],
  };
  const pins = {};
  const hashes = {};
  for (const [module, producers] of Object.entries(graph)) {
    const audit = module.startsWith("CP-5QL");
    const instructions = audit ? "CP-5 layer audit contract v1." : "Synthetic response fixture.";
    const inputs = {
      run,
      module_id: module,
      instructions,
      sources: {},
      handoffs: Object.fromEntries(producers.map((producer) => [producer, hashes[producer]])),
      retained_response_sha256: null,
    };
    const folder = path.join(directory, "requests", module, sha(requestJson(inputs)));
    const raw = audit
      ? "### Audit findings\n\n| # | Module | Severity | Finding | Quoted text |\n" +
        "| --- | --- | --- | --- | --- |\n" +
        `| 1 | ${producers.at(-1)} | Minor | Add supporting detail. | Synthetic response. |\n`
      : `# ${module}\n\n## Findings\n\n### Bottom line\nSynthetic response.\n`;
    pins[module] = { sha256: sha(instructions) };
    hashes[module] = sha(raw);
    await mkdir(folder, { recursive: true });
    await writeFile(path.join(folder, "1.request.json"), JSON.stringify({ ...inputs, attempt: 1 }));
    await writeFile(path.join(folder, "1.response.md"), module === damaged ? "changed audit" : raw);
    await writeFile(
      path.join(folder, "1.review.json"),
      JSON.stringify({ response_sha256: hashes[module], issues: [] }),
    );
  }
  await writeFile(path.join(directory, "identity.json"), JSON.stringify({ run }));
  const workflow = { run, instructions: pins, sources: {}, execution: "synthetic" };
  await writeFile(path.join(directory, "workflow.json"), JSON.stringify(workflow));
  return hashes;
}

export async function writeParallelOutcome(workspace, outcome, damaged) {
  const state = path.join(workspace, "_engine", "state", `${PARALLEL_RUN_ID}.json`);
  const directory = path.join(workspace, "_engine", "runs", PARALLEL_RUN_ID);
  const record = JSON.parse(await readFile(state, "utf8"));
  const at = stamp(new Date());
  const events = [{ event: "launch_started", modules_at_once: 2 }];
  const hybrid = outcome === "hybrid";
  if (!hybrid) await rm(path.join(directory, "workflow.json"), { force: true });
  let hashes = {};
  if (hybrid) {
    const run = {
      run_id: `${record.issuer_id}-${record.as_of}-${record.pathway}-copilot-sol-medium`,
      issuer_id: record.issuer_id,
      issuer_name: record.issuer_name,
      pathway: record.pathway,
      as_of: record.as_of,
    };
    hashes = await writeHybridResponses(directory, run, damaged);
    for (const module of Object.keys(hashes)) {
      events.push({ event: "module_started", module }, { event: "module_accepted", module });
    }
  } else if (outcome === "legacy-open-audit") {
    for (const module of ["CP-0", "CP-1", "CP-1A"]) {
      events.push({ event: "module_started", module }, { event: "module_accepted", module });
    }
    events.push(
      { event: "module_started", module: "CP-5QL1" },
      { event: "module_started", module: "CP-2" },
      // A legacy stop did not name the module that failed.
      { event: "stopped", reason: "checker" },
    );
  } else {
    events.push(
      { event: "module_started", module: "CP-0" },
      { event: "module_accepted", module: "CP-0" },
      { event: "module_started", module: "CP-1" },
      { event: "module_started", module: "CP-1A" },
      { event: "draft_rejected", module: "CP-1A" },
      { event: "draft_rejected", module: "CP-1A" },
      ...(outcome === "legacy-cutoff"
        ? Array.from({ length: 76 }, () => ({ event: "changes_not_produced" }))
        : []),
      { event: "stopped", reason: "checker", ...(outcome === "stopped" && { module: "CP-1" }) },
    );
  }
  await writeFile(
    path.join(directory, "events.jsonl"),
    events.map((event) => JSON.stringify({ at, ...event })).join("\n") + "\n",
  );
  record.status = hybrid ? "running" : "failed";
  record.reason = hybrid ? "" : "stopped: checker";
  record.ended_at = hybrid ? "" : at;
  await writeFile(state, JSON.stringify(record));
  return hashes;
}

// The run record and the run folder this fixture wrote, and nothing else.
export async function removeParallelRun(workspace) {
  await rm(path.join(workspace, "_engine", "state", `${PARALLEL_RUN_ID}.json`), { force: true });
  await rm(path.join(workspace, "_engine", "runs", PARALLEL_RUN_ID), {
    recursive: true,
    force: true,
  });
}
