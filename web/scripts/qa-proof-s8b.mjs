// QA root-cause S8b browser proof: the audit marker (AK-37), the compaction line (AK-63) and the
// document date (AK-64). The marker and the dates come from the real launcher and delivery, run on
// a handoff variant written for this proof (synthetic text only, see `writeS8bVariant`).
// The no-cost service cannot write a compaction line, so that one capture is a display proof on a
// patched snapshot, carrying exactly the line tests/test_qa_s8b_marker_compaction_date.py asserts.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { cp, readFile, stat, writeFile } from "node:fs/promises";
import path from "node:path";

const STUB =
  "### T5.9 - Register\n\n| Item | Value |\n| --- | --- |\n| Observed | Not supplied: nothing to report |";
const REGISTER =
  "### T5.9 - Register\n\n" +
  "| Issue ID | Severity | Module | Issue Type | Description | Required Fix | Clearance Impact | Status |\n" +
  "| --- | --- | --- | --- | --- | --- | --- | --- |\n" +
  "| CP5-001 | CRITICAL | Legal & covenants | Calculation | Zebra covenant headroom is overstated by a quarter turn | " +
  "Restate the quebec headroom | Blocks Committee Use | Open |\n" +
  "| CP5-002 | MATERIAL | Covenant capacity; Liquidity | Consistency | Liquidity bridge uses a different basis | " +
  "Reconcile the basis | Restricts Committee Use | Open |";
const STATED = "12 November 2024";
const SOURCES =
  "| Source | Document | Document date | Use |\n| --- | --- | --- | --- |\n" +
  `| \`northbridge-filing.txt\` | Annual report | ${STATED} | Debt |\n` +
  "| `northbridge-credit-agreement.txt` | Credit agreement | Not stated. | Covenants |\n";
const COMPACTION_LINE =
  "Written after the model's context was summarised (259,070 tokens before); check its figures against the earlier modules.";
const FORBIDDEN = [
  "Zebra covenant headroom",
  "Restate the quebec headroom",
  "CP5-001",
  "Liquidity bridge uses a different basis",
  "Reconcile the basis",
  "CP5-002",
];
const AUDITED = "CP-4";
const CLEAN = "CP-1";
const COMPACTED = "CP-2";

/** A copy of proof/handoffs with two T5.9 findings and a Sources table under CP-0's ## Sources. */
export async function writeS8bVariant(project, directory) {
  await cp(path.join(project, "proof", "handoffs"), directory, { recursive: true });
  const cp5 = path.join(directory, "CP-5.md");
  const register = await readFile(cp5, "utf8");
  assert.equal(register.split(STUB).length, 2, "CP-5 must hold one T5.9 stub");
  await writeFile(cp5, register.replace(STUB, REGISTER));
  await writeFile(path.join(directory, "CP-0.sources.md"), SOURCES);
}

async function patchCompaction(page, endpoint, run) {
  await page.route(
    new URL(`/connected/snapshot?run=${encodeURIComponent(run)}`, endpoint).href,
    async (route) => {
      const response = await route.fetch({ maxRedirects: 0 });
      assert.ok(response.ok());
      const snapshot = await response.json();
      const current = Object.values(snapshot.workspace.runs).find(({ folder }) => folder === run);
      assert.ok(current?.modules[COMPACTED], `the run must publish ${COMPACTED}`);
      current.modules[COMPACTED].compactionLine = COMPACTION_LINE;
      await route.fulfill({ response, json: snapshot });
    },
  );
}

async function capture(locator, file, captures) {
  await locator.screenshot({ path: file });
  captures.push({ path: file, mtime: (await stat(file)).mtime.toISOString() });
}

// The destination page is drawn once its module heading (the module's app name) is in main; a hash
// change alone happens before React replaces the previous page's content.
async function onModulePage(page, name) {
  await page.locator("main").getByRole("heading", { name, exact: true, level: 2 }).waitFor();
}

async function bodyText(page) {
  return page.locator("main").innerText();
}

export async function checkQaS8b({ context, browser, endpoint, run, artifacts, channel, project }) {
  const captures = [];
  const at = (what) => path.join(artifacts, `${channel}-qa-s8b-${what}.png`);
  const observed = {};
  const page = await context.newPage();
  try {
    await page.setViewportSize({ width: 1440, height: 900 });
    await patchCompaction(page, endpoint, run);

    // AK-37: the audited module's page.
    await page.goto(new URL(`/report/${run}#modules/${AUDITED}`, endpoint).href);
    const notes = page.getByLabel("Delivery notes");
    await notes.waitFor();
    const marker = (await notes.innerText()).replace(/\s+/gu, " ").trim();
    assert.equal(
      await notes.getByText("Audit findings: 1 Critical, 1 Material", { exact: true }).count(),
      1,
    );
    assert.ok(!marker.includes(COMPACTION_LINE.slice(0, 20)), "no compaction line on this page");
    const main = await bodyText(page);
    for (const sentence of FORBIDDEN) assert.ok(!main.includes(sentence), `${sentence} is CP-5's`);
    const link = notes.getByRole("link", { name: "Evidence validation", exact: true });
    assert.equal(await link.count(), 1, "one link, named by CP-5's app name");
    assert.equal(await notes.getByRole("link").count(), 1);
    await capture(notes, at("marker"), captures);
    await capture(page.locator("main"), at("marker-page"), captures);
    observed.marker = marker;
    await link.click();
    await page.waitForFunction(() => location.hash === "#modules/CP-5");
    await onModulePage(page, "Evidence validation");
    observed.linkHash = await page.evaluate(() => location.hash);
    assert.equal(observed.linkHash, "#modules/CP-5");
    assert.equal(await page.getByLabel("Delivery notes").count(), 0, "CP-5 carries no marker");

    // A module without findings: no marker.
    await page.goto(new URL(`/report/${run}#modules/${CLEAN}`, endpoint).href);
    await page.waitForFunction(() => location.hash === "#modules/CP-1");
    await onModulePage(page, "Financial foundation");
    assert.equal(await page.getByLabel("Delivery notes").count(), 0);
    assert.ok(!(await bodyText(page)).includes("Audit findings"));
    await capture(page.locator("main"), at("clean-page"), captures);
    observed.cleanPage = "no delivery notes, no 'Audit findings'";

    // AK-63 (patched snapshot): the line on one module's page only.
    await page.goto(new URL(`/report/${run}#modules/${COMPACTED}`, endpoint).href);
    const line = page.getByText(COMPACTION_LINE, { exact: true });
    await line.waitFor();
    assert.equal(await line.count(), 1);
    await capture(page.getByLabel("Delivery notes"), at("compaction"), captures);
    await page.goto(new URL(`/report/${run}#modules/${AUDITED}`, endpoint).href);
    await onModulePage(page, "Legal & covenants");
    await page.getByLabel("Delivery notes").waitFor();
    assert.equal(await page.getByText(COMPACTION_LINE, { exact: true }).count(), 0);
    observed.compaction = "display proof on a patched snapshot; the line only on " + COMPACTED;

    // AK-64: Evidence > Sources.
    await page.goto(new URL(`/report/${run}#evidence/sources`, endpoint).href);
    const row = (name) => page.getByRole("row").filter({ hasText: name });
    const stated = row("northbridge-filing.txt").first();
    await stated.waitFor();
    assert.match(await stated.innerText(), new RegExp(STATED, "u"));
    assert.ok(!/Document date n\.a\./u.test(await stated.innerText()));
    const unstated = row("northbridge-credit-agreement.txt").first();
    assert.match(await unstated.innerText(), /Document date n\.a\./u);
    assert.ok(!/Not stated/u.test(await unstated.innerText()));
    await capture(stated, at("sources-date"), captures);
    await capture(unstated, at("sources-na"), captures);
    observed.sources = { stated: (await stated.innerText()).replace(/\s+/gu, " ") };
    observed.sources.unstated = (await unstated.innerText()).replace(/\s+/gu, " ");
  } finally {
    await page.close();
  }
  const sha = (args) => execFileSync("git", args, { cwd: project, encoding: "utf8" }).trim();
  const record = {
    candidate: sha(["rev-parse", "HEAD"]),
    base: sha(["merge-base", "HEAD", "origin/main"]),
    browser: { channel, version: browser.version() },
    viewport: { width: 1440, height: 900, deviceScaleFactor: 2 },
    route: `/report/${run}#modules/${AUDITED} | #modules/${CLEAN} | #modules/${COMPACTED} | #evidence/sources`,
    fixture:
      "Northbridge synthetic run through the real launcher and delivery on a handoff variant " +
      "(CP-5 T5.9 Critical on Legal & covenants, Material on Covenant capacity and Liquidity; " +
      "CP-0 Sources table (CP-0.sources.md): dated filing, 'Not stated.' agreement). " +
      "Compaction: display proof on a patched snapshot.",
    expected: {
      marker:
        "Audit findings: 1 Critical, 1 Material + one link 'Evidence validation' to #modules/CP-5, none of CP-5's sentences",
      compaction: COMPACTION_LINE,
      documentDate: {
        "northbridge-filing.txt": STATED,
        "northbridge-credit-agreement.txt": "Document date n.a.",
      },
    },
    observed,
    captures,
  };
  await writeFile(
    path.join(artifacts, `${channel}-qa-s8b.json`),
    JSON.stringify(record, null, 2) + "\n",
  );
  return record;
}
