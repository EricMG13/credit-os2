// S8a (AK-34/36/41) browser proof on the real launcher and delivery, with one synthetic handoff
// variant (synthetic text only, see `writeVariant`): CP-4 carries `module_status: Blocked` and CP-6
// has no posture line. The library must draw CP-4 as Not assessable (its word for status `blocked`,
// never "candidate") and the call band withheld with the reason delivery wrote, never "pending".
// Not proved here: a populated band. The library draws no written posture on the call row (only a
// hold), and a synthetic-case run cites with S refs, so delivery refuses a posture line there.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { cp, stat, writeFile } from "node:fs/promises";
import path from "node:path";

export const BLOCKED = "CP-4";
const FRONT = `---\nmodule_id: ${BLOCKED}\nmodule_status: Blocked\n---\n`;
const REASON = /withheld because the .* has no "Final Action Bias:" line\./u;
const FORBIDDEN = /Assessment pending|pending/iu;

/** Writes the variant handoff directory: CP-4 blocked, CP-6 as the proof has it (no posture line). */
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

/** CP-4 is drawn Blocked and CP-6's call band is withheld with its written reason. */
export async function checkWithheldAndBlocked({ context, endpoint, run, artifacts, channel }) {
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  await page.setViewportSize({ width: 1440, height: 900 });
  try {
    await open(page, endpoint, run, "");
    const call = page.getByRole("region", { name: "The call" });
    await call.waitFor();
    const text = await call.innerText();
    assert.match(text, REASON, `the withheld band states its reason: ${text}`);
    assert.doesNotMatch(text, FORBIDDEN, "the withheld band never reads pending");
    const withheld = await shot(call, artifacts, channel, "withheld-call");

    // The library words a module the delivery marked `blocked` as "Not assessable".
    await open(page, endpoint, run, `#modules/${BLOCKED}`);
    const module = page.locator("main");
    await module.getByText("Not assessable", { exact: true }).first().waitFor();
    const rowText = await module.innerText();
    assert.doesNotMatch(rowText, /candidate/iu, "the Blocked module is never drawn candidate");
    assert.match(rowText, /Legal & covenants|CP-4/u, "the page is the blocked module's");
    const row = module;
    const blocked = await shot(row, artifacts, channel, "blocked-module");
    return {
      observed: { call: text, module_page: rowText },
      captures: [withheld, blocked],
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
      "synthetic Northbridge run through the real launcher and delivery; handoff variant: CP-4 blocked, CP-6 without a posture line",
    expected: { blocked: BLOCKED, withheld_reason: String(REASON) },
    observed: result.observed,
    captures: result.captures,
  };
  await writeFile(
    path.join(artifacts, `${channel}-qa-s8a.json`),
    JSON.stringify(record, null, 2) + "\n",
  );
  return record;
}
