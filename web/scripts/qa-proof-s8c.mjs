// S8c (AK-38) browser proof: the Evidence run record draws the delivered scope line, whose last
// sentence names who wrote each handoff, exactly as the real delivery wrote it to delivery.json.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readdir, readFile, stat, writeFile } from "node:fs/promises";
import path from "node:path";

const SENTENCE = /Handoffs written by: .*\.$/u;
const MODULE_ID = /CP-[0-9A-Z]+/gu;

async function deliveryFiles(root) {
  const found = [];
  for (const entry of await readdir(root, { withFileTypes: true, recursive: true })) {
    if (entry.isFile() && entry.name === "delivery.json")
      found.push(path.join(entry.parentPath, entry.name));
  }
  return found;
}

/** The scope lines the real delivery wrote for the run, and the modules it delivered. */
async function delivered(workspace, run) {
  const scopes = [];
  for (const file of await deliveryFiles(workspace)) {
    if (!file.includes(run)) continue;
    const record = JSON.parse(await readFile(file, "utf8"));
    if (typeof record.scope === "string" && SENTENCE.test(record.scope.trim()))
      scopes.push({ file, scope: record.scope.trim() });
  }
  return scopes;
}

const git = (...args) => execFileSync("git", args, { encoding: "utf8" }).trim();

export async function checkQaS8c({ context, endpoint, workspace, run, artifacts, channel, base }) {
  const written = await delivered(workspace, run);
  assert.ok(
    written.length > 0,
    "the real delivery wrote a scope with the Handoffs written by sentence",
  );
  const expected = [...new Set(written.map(({ scope }) => scope))];
  assert.equal(expected.length, 1, "one delivered scope for the run");
  const [scope] = expected;
  const sentence = SENTENCE.exec(scope)[0];
  const listed = sentence.match(MODULE_ID);
  assert.ok(listed.length > 0);
  assert.equal(new Set(listed).size, listed.length, "every delivered module is named once");

  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  await page.setViewportSize({ width: 1440, height: 900 });
  try {
    const route = `/report/${encodeURIComponent(run)}#evidence/audit`;
    await page.goto(new URL(route, endpoint).href);
    const report = page.locator("main");
    const records = report.locator("summary").filter({ hasText: /^Audit records$/u });
    await records.waitFor();
    if (!(await records.evaluate((el) => el.parentElement.open))) await records.click();
    const opener = report.locator("summary").filter({ hasText: /^Show the run record/u });
    await opener.waitFor();
    if (!(await opener.evaluate((el) => el.parentElement.open))) await opener.click();
    const summary = report.locator("section").filter({
      has: page.getByRole("heading", { name: "Run record", exact: true }),
    });
    const line = summary.locator("p").filter({ hasText: /^Scope:/u });
    await line.waitFor();
    assert.equal(await line.count(), 1, "the scope is drawn once in the run record");
    const drawn = (await line.innerText()).replace(/^Scope:\s*/u, "").trim();
    assert.equal(drawn, scope, "the drawn scope is exactly what delivery.json holds");
    const body = await page.locator("body").innerText();
    assert.equal(body.split("Handoffs written by:").length - 1, 1, "the sentence appears once");
    const sentenceModules = drawn.match(MODULE_ID).filter((_, i, all) => all.indexOf(_) === i);
    assert.deepEqual(sentenceModules, [...new Set(listed)]);
    await line.scrollIntoViewIfNeeded();
    const capture = path.join(artifacts, `${channel}-qa-s8c-evidence-scope.png`);
    await summary.screenshot({ path: capture, scale: "device" });

    const record = {
      commit: git("rev-parse", "HEAD"),
      base,
      browser: context.browser().browserType().name(),
      version: context.browser().version(),
      viewport: { width: 1440, height: 900, deviceScaleFactor: 2 },
      route,
      fixture: "synthetic Northbridge run through the real launcher and delivery",
      delivery_json: written.map(({ file }) => path.relative(workspace, file)),
      expected: { scope, modules: listed },
      observed: { scope: drawn, count: await line.count(), sentence_count: 1 },
      captures: [{ path: capture, mtime: (await stat(capture)).mtime.toISOString() }],
    };
    await writeFile(
      path.join(artifacts, `${channel}-qa-s8c.json`),
      JSON.stringify(record, null, 2) + "\n",
    );
    return record;
  } finally {
    await page.close();
  }
}
