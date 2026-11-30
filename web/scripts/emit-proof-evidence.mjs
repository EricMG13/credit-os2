import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { gzipSync } from "node:zlib";

const filesForCritique = new Set([
  "proof.json",
  "chrome-wip-services.json",
  "msedge-wip-services.json",
  "chrome-calendar-axis-1280.png",
  "chrome-calendar-axis-390.png",
  "chrome-foundation-axis-390.png",
  "chrome-forecast-axis-390.png",
  "chrome-portfolio-wall-390.png",
  "chrome-rv-book.png",
  "chrome-signal-inbound.png",
  "chrome-alternative-recovery.png",
  "chrome-par-bond-checks.png",
]);
const chartFacts =
  /^(?:chrome|msedge)-(?:calendar|foundation|forecast|portfolio)-(?:axis|wall)-(?:1280|390)\.json$/u;

const [manifestPath, expectedCommit, expectedTree] = process.argv.slice(2);
const proof = JSON.parse(await readFile(manifestPath, "utf8"));
assert.equal(proof.source_git_commit, expectedCommit);
assert.equal(proof.source_git_tree, expectedTree);
assert.equal(proof.source_git_clean, true);
assert.deepEqual(
  proof.browser_proofs.map(({ browser }) => browser),
  ["Google Chrome", "Microsoft Edge"],
);

async function emitRenderEvidence(artifacts) {
  const names = (await readdir(artifacts)).filter(
    (name) => filesForCritique.has(name) || chartFacts.test(name),
  );
  assert.ok([...filesForCritique].every((name) => names.includes(name)));
  assert.equal(names.filter((name) => chartFacts.test(name)).length, 16);
  for (const name of names) {
    const bytes = await readFile(path.join(artifacts, name));
    const payload = gzipSync(bytes).toString("base64");
    const digest = createHash("sha256").update(bytes).digest("hex");
    console.log(`CREDIT_OS_RENDER_FILE ${name} ${digest} ${bytes.length}`);
    for (let start = 0; start < payload.length; start += 16384) {
      console.log(`CREDIT_OS_RENDER_CHUNK ${name} ${start} ${payload.slice(start, start + 16384)}`);
    }
  }
}

await emitRenderEvidence(path.dirname(manifestPath));
