import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import {
  copyFile,
  mkdir,
  mkdtemp,
  readdir,
  readFile,
  rm,
  symlink,
  writeFile,
} from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";

const web = path.resolve(import.meta.dirname, "..");
const probe = "src/motion/probe";
const scanner = "scripts/motion-policy.test.mjs";

async function scan(t, fixture) {
  assert.ok(existsSync(path.join(web, scanner)), `Missing policy scanner ${scanner}`);
  const root = await mkdtemp(path.join(tmpdir(), "motion-policy-key-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  await mkdir(path.join(root, probe), { recursive: true });
  await mkdir(path.join(root, "scripts"));
  await symlink(path.join(web, "node_modules"), path.join(root, "node_modules"), "junction");
  for (const file of [scanner, "connected.html", `${probe}/index.html`]) {
    await copyFile(path.join(web, file), path.join(root, file));
  }
  await writeFile(path.join(root, "src/Fixture.tsx"), fixture);
  const result = spawnSync(process.execPath, ["--test", scanner], {
    cwd: root,
    encoding: "utf8",
    timeout: 10_000,
  });
  if (result.error) throw result.error;
  return { status: result.status, output: result.stdout + result.stderr };
}

const bans = [
  ["popLayout", '<AnimatePresence mode="popLayout" />', /popLayout/i],
  ["wait mode", '<AnimatePresence mode="wait" />', /mode[^\n]*wait|wait[^\n]*mode/i],
  ["AnimateView", "<AnimateView />", /AnimateView/i],
  ["cursor", 'import "@animate-ui/react/primitives/cursor";', /primitives\/cursor/i],
  ["Radix UI", 'import "@animate-ui/react/primitives/radix-ui/dialog";', /radix-ui/i],
  ["Base UI", 'import "@animate-ui/react/primitives/base-ui/dialog";', /base-ui/i],
  ["React Aria barrel", 'import "@animate-ui/react/primitives/react-aria";', /react-aria/i],
  ["resetting the skip flag", "MotionGlobalConfig.skipAnimations = false;", /skipAnimations/],
  ["missing print marker", "<motion.div />", /data-motion/],
  ["probe in a product import", 'import "./motion/probe/main";', /motion\/probe|probe import/i],
  ["duration literal", "<motion.div data-motion transition={{ duration: 0.2 }} />", /duration/i],
  ["delay literal", "<motion.div data-motion transition={{ delay: 0.04 }} />", /delay/i],
  ["ease literal", 'const effect = { ease: "easeIn" };', /ease/i],
  [
    "D723 unguarded initial",
    "<motion.div data-motion initial={{ opacity: 0 }} />",
    /mountInitial|D723/i,
  ],
];

for (const [name, fixture, diagnostic] of bans) {
  test(`rejects ${name} and names the rule`, async (t) => {
    const { status, output } = await scan(t, fixture);
    assert.equal(status, 1, output);
    assert.match(output, diagnostic);
  });
}

test("accepts marked elements, allowed imports and both D723 initial forms", async (t) => {
  const { status, output } = await scan(
    t,
    `
    import { AnimatePresence, motion, MotionGlobalConfig } from "motion/react";
    import { Disclosure } from "@animate-ui/react/primitives/react-aria/disclosure";
    import { mountInitial } from "./motion/mountInitial";
    import { ENVELOPE } from "./motion/tokens";
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      MotionGlobalConfig.skipAnimations = true;
    }
    <AnimatePresence><Disclosure>
      <motion.div data-motion initial={false} />
      <motion.div data-motion initial={mountInitial({ opacity: 0 })} transition={ENVELOPE} />
    </Disclosure></AnimatePresence>;
  `,
  );
  assert.equal(status, 0, output);
});

test("keeps the dependency and probe HTML CSP pinned", () => {
  const read = (file) => readFileSync(path.join(web, file), "utf8");
  assert.equal(JSON.parse(read("package.json")).dependencies.motion, "14.14.0");
  const meta = /<meta\s+http-equiv="Content-Security-Policy"[^>]*>/g;
  const connected = read("connected.html").match(meta);
  assert.equal(connected?.length, 1);
  assert.deepEqual(read(`${probe}/index.html`).match(meta), connected);
});

test("the two built product entries ship no probe files or mount marker", async () => {
  const dist = path.join(web, "dist");
  for (const entry of ["index.html", "connected.html"]) {
    assert.ok(existsSync(path.join(dist, entry)), `Run npm run build before checking ${entry}`);
  }
  const entries = await readdir(dist, { recursive: true, withFileTypes: true });
  for (const entry of entries) {
    assert.doesNotMatch(entry.name, /motion-probe|^probe$/i);
    if (!entry.isFile()) continue;
    const file = path.join(entry.parentPath, entry.name);
    assert.ok(!(await readFile(file)).includes("data-motion-probe-page"), file);
  }
});
