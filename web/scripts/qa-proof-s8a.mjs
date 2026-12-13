// S8a (AK-34/35/36/41): the unchanged synthetic handoffs and a withheld-call variant.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { cp, readdir, readFile, stat, writeFile } from "node:fs/promises";
import path from "node:path";

export const BLOCKED = "CP-4";
const FRONT = `---\nmodule_id: ${BLOCKED}\nmodule_status: Blocked\n---\n`;
const QUALIFIED = "Include only if priced wider";
const REASON = /withheld because the Committee decision writes "Include only if priced wider"/u;

export async function writeVariant(project, directory) {
  await cp(path.join(project, "proof", "handoffs"), directory, { recursive: true });
  const file = path.join(directory, `${BLOCKED}.md`);
  // The launcher's own blocked CP-4 body (the source-gate handoff) under module_status: Blocked,
  // with the Capital structure section this run's layout asks CP-4 for (it declares an agreement).
  const body = execFileSync(
    path.join(project, ".venv", "bin", "python"),
    [
      "-c",
      "from proof.launcher import BLOCKED_CP4, capital_structure\n" +
        "print(BLOCKED_CP4.replace('\\n## Calculations', '\\n' + capital_structure() + '\\n## Calculations', 1))",
    ],
    {
      cwd: project,
      encoding: "utf8",
      env: { ...process.env, PYTHONPATH: path.join(project, "src") },
    },
  );
  await writeFile(file, FRONT + body);
  // The launcher requires a sizing line. A qualified value passes its check and withholds delivery.
  const committee = path.join(directory, "CP-6.md");
  const original = await readFile(committee, "utf8");
  assert.match(original, /^Final Sizing Posture: Requires More Work\./mu);
  await writeFile(
    committee,
    original
      .replace(/^Final Action Bias:.*\n/gmu, "")
      .replace(
        /^Final Sizing Posture: Requires More Work\./mu,
        `Final Sizing Posture: ${QUALIFIED}.`,
      ),
  );
}

const git = (...args) => execFileSync("git", args, { encoding: "utf8" }).trim();

async function shot(locator, artifacts, channel, what) {
  const capture = path.join(artifacts, `${channel}-qa-s8a-${what}.png`);
  await locator.scrollIntoViewIfNeeded();
  await locator.screenshot({ path: capture, scale: "device" });
  return { path: capture, mtime: (await stat(capture)).mtime.toISOString() };
}

async function open(page, endpoint, run, hash) {
  await page.goto(new URL(`/report/${encodeURIComponent(run)}${hash}`, endpoint).href);
  await page.locator("main").waitFor();
}

export async function checkCall({
  context,
  endpoint,
  workspace,
  run,
  artifacts,
  channel,
  variant,
}) {
  const deliveries = path.join(workspace, "_engine", "runs", run, "deliveries");
  const [folder, ...extra] = await readdir(deliveries);
  assert.ok(folder && extra.length === 0);
  const read = async (file) =>
    JSON.parse(await readFile(path.join(deliveries, folder, file), "utf8"));
  const report = await read("report-view.json");
  const view = await read("view.json");
  assert.equal(report.call_withheld, variant ? "unknown_posture" : null);
  assert.deepEqual(
    report.call.map(({ kind, label, value_text }) => [kind, label, value_text]),
    variant
      ? [["na", "Assessment", "Call withheld"]]
      : [["fact", "Portfolio posture", "Requires More Work"]],
  );
  assert.equal(
    view.modules.find(({ module_id }) => module_id === BLOCKED)?.status,
    variant ? "blocked" : "candidate",
  );
  const reason = report.call_withheld_reason;
  if (variant) {
    assert.match(reason, REASON);
    assert.doesNotMatch(reason, /CP-/u);
  } else {
    assert.equal(reason, undefined);
  }

  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  await page.setViewportSize({ width: 1440, height: 900 });
  try {
    await open(page, endpoint, run, "");
    const call = page.getByRole("region", { name: "The call" });
    const decision = call.locator("[data-trace-item]").filter({
      has: page.getByText("Committee action and size", { exact: true }),
    });
    await decision.waitFor();
    const text = await call.innerText();
    assert.doesNotMatch(text, /pending/iu);
    const decisionText = await decision.innerText();
    if (variant) {
      assert.ok(decisionText.includes(`Withheld: ${reason}`), decisionText);
      assert.doesNotMatch(decisionText, /CP-/u);
    } else {
      assert.doesNotMatch(decisionText, /withheld/iu);
    }
    const callCapture = await shot(
      call,
      artifacts,
      channel,
      variant ? "withheld-call" : "written-call",
    );

    await open(page, endpoint, run, `#modules/${variant ? BLOCKED : "CP-6"}`);
    const module = page.locator("main");
    await (
      variant
        ? module.getByText("Not assessable", { exact: true }).first()
        : module.getByText(/Final Sizing Posture: Requires More Work\./u).first()
    ).waitFor();
    const rowText = await module.innerText();
    if (variant) {
      assert.doesNotMatch(rowText, /candidate/iu);
      assert.match(rowText, /Legal & covenants|CP-4/u);
    }
    return {
      observed: { run, call: text, module_page: rowText, delivered: report.call, reason },
      captures: [
        callCapture,
        await shot(module, artifacts, channel, variant ? "blocked-module" : "committee-module"),
      ],
    };
  } finally {
    await page.close();
  }
}

export async function writeRecord({ artifacts, channel, base, browser, result }) {
  const record = {
    commit: git("rev-parse", "HEAD"),
    base,
    browser: browser.browserType().name(),
    version: browser.version(),
    viewport: { width: 1440, height: 900, deviceScaleFactor: 2 },
    route: "/report/<run> (Overview call row; Module page)",
    fixture:
      "Synthetic Northbridge, unchanged and with blocked Legal & covenants and qualified sizing",
    expected: { posture: "Requires More Work", blocked: BLOCKED, withheld_reason: String(REASON) },
    observed: result.map((run) => run.observed),
    captures: result.flatMap((run) => run.captures),
  };
  await writeFile(
    path.join(artifacts, `${channel}-qa-s8a.json`),
    JSON.stringify(record, null, 2) + "\n",
  );
  return record;
}
