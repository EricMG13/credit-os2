import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { copyFile, mkdir, mkdtemp, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";

test("rejects the review's Motion and Animate UI policy violations", async (t) => {
  const web = path.resolve(import.meta.dirname, "..");
  const root = await mkdtemp(path.join(tmpdir(), "motion-policy-regression-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  const scanner = "scripts/motion-policy.test.mjs";
  const probe = "src/motion/probe";
  await mkdir(path.join(root, probe), { recursive: true });
  await mkdir(path.join(root, "scripts"));
  await symlink(path.join(web, "node_modules"), path.join(root, "node_modules"), "junction");
  for (const file of [scanner, "connected.html", `${probe}/index.html`]) {
    await copyFile(path.join(web, file), path.join(root, file));
  }

  const react = 'from "motion/react"';
  const fixtures = {
    PresenceAlias: [
      `import { AnimatePresence as Presence } ${react}; <Presence mode="popLayout" />;`,
      /popLayout/,
    ],
    PresenceSpread: [
      `import { AnimatePresence } ${react}; <AnimatePresence {...props} />;`,
      /spread/,
    ],
    MotionAlias: [
      `import { motion as animated } ${react}; <animated.div data-motion initial={{ opacity: 0 }} />;`,
      /mountInitial/,
    ],
    MotionSpread: [
      `import { motion } ${react}; const fade = { initial: { opacity: 0 } }; <motion.div data-motion {...fade} />;`,
      /D723.*spread/,
    ],
    MotionSpreadOverride: [
      `import { motion } ${react}; const fade = { initial: { opacity: 0 } }; <motion.div data-motion initial={mountInitial({ opacity: 0 })} {...fade} />;`,
      /D723.*spread/,
    ],
    UnmarkedAlias: [`import { motion as animated } ${react}; <animated.div />;`, /data-motion/],
    UnmarkedMinimal: [`import { m } ${react}; <m.div initial={{ opacity: 0 }} />;`, /data-motion/],
    MinimalInitial: [
      `import * as animation ${react}; <animation.m.div data-motion initial={{ opacity: 0 }} />;`,
      /D723/,
    ],
    MotionCreate: [`import { motion } ${react}; motion.create(Component);`, /motion\.create/],
    MinimalCreate: [`import { m as animated } ${react}; animated.create(Component);`, /m\.create/],
    NamespaceCreate: [
      `import * as animation ${react}; animation.motion.create(Component);`,
      /motion\.create/,
    ],
    ShorthandTiming: [
      `import { motion } ${react}; const duration = 0.35; <motion.div data-motion transition={{ duration }} />;`,
      /duration literal/,
    ],
    UnrelatedInitial: [
      `import { motion } ${react}; import { mountInitial as guard } from "./motion/mountInitial"; <motion.div data-motion initial={other({ opacity: 0 })} />;`,
      /D723/,
    ],
    SkipAlias: [
      `import { MotionGlobalConfig as G } ${react}; G.skipAnimations = false;`,
      /skipAnimations/,
    ],
    NamespacePresenceSpread: [
      `import * as animation ${react}; const drawer = { mode: "wait" as const }; <animation.AnimatePresence {...drawer} />;`,
      /spread/,
    ],
    NamespacePresenceMode: [
      `import * as animation ${react}; <animation.AnimatePresence mode="wait" />;`,
      /mode/,
    ],
    NamespaceMotion: [`import * as animation ${react}; <animation.motion.div />;`, /data-motion/],
    NamespaceConfig: [
      `import * as animation ${react}; animation.MotionGlobalConfig.skipAnimations = false;`,
      /skipAnimations/,
    ],
    ConstTiming: ["const transition = { duration: 0.6 as const };", /duration/],
    DelayChildren: ["const transition = { delayChildren: 0.3 };", /delayChildren/],
    RepeatDelay: ["const transition = { repeatDelay: 1 };", /repeatDelay/],
    RootImport: ['import "/src/motion/probe/main.tsx";', /motion\/probe/],
    ThemeToggler: ['import "@animate-ui/react/primitives/effects/theme-toggler";', /theme-toggler/],
    TagGroup: ['import "@animate-ui/react/primitives/react-aria/tag-group";', /tag-group/],
  };
  for (const name of ["animateView", "ViewTransitionBuilder"]) {
    const diagnostic = new RegExp(`${name} is forbidden`, "u");
    fixtures[`${name}Named`] = [`import { ${name} } ${react};`, diagnostic];
    fixtures[`${name}Renamed`] = [`import { ${name} as renamed } ${react};`, diagnostic];
    fixtures[`${name}Namespace`] = [`import * as ns ${react}; ns.${name};`, diagnostic];
  }
  for (const [name, [source]] of Object.entries(fixtures)) {
    await writeFile(path.join(root, "src", `${name}.tsx`), source);
  }
  await writeFile(
    path.join(root, "src", "GuardedMotion.tsx"),
    `import { motion } ${react}; <motion.div data-motion initial={mountInitial({ opacity: 0 })} animate={{ opacity: 1 }} />;`,
  );
  await writeFile(
    path.join(root, "src", "AliasedGuard.tsx"),
    `import { motion } ${react}; import { mountInitial as guard } from "./motion/mountInitial"; <motion.div data-motion initial={guard({ opacity: 0 })} />;`,
  );
  await writeFile(
    path.join(root, "src", "ShorthandToken.tsx"),
    `import { motion } ${react}; const duration = motionTokens.x; <motion.div data-motion transition={{ duration }} />;`,
  );
  const env = { ...process.env };
  delete env.NODE_TEST_CONTEXT;
  const result = spawnSync(process.execPath, ["--test", scanner], {
    cwd: root,
    env,
    encoding: "utf8",
    timeout: 10_000,
  });
  if (result.error) throw result.error;
  const output = result.stdout + result.stderr;
  assert.equal(result.status, 1, output);
  for (const [name, [, diagnostic]] of Object.entries(fixtures)) {
    await t.test(name, () => {
      const lines = output.split("\n").filter((line) => line.includes(`${name}.tsx:`));
      assert.match(lines.join("\n"), new RegExp(`${name}\\.tsx:1: [^\\n]*${diagnostic.source}`));
    });
  }
  for (const name of ["GuardedMotion", "AliasedGuard", "ShorthandToken"]) {
    await t.test(`accepts ${name}`, () => {
      assert.doesNotMatch(output, new RegExp(`${name}\\.tsx:\\d+:`, "u"));
    });
  }
});
