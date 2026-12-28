import { MotionGlobalConfig } from "motion/react";
import { afterEach, expect, it } from "vitest";
import { mountInitial } from "./mountInitial";

const saved = MotionGlobalConfig.skipAnimations;
afterEach(() => {
  MotionGlobalConfig.skipAnimations = saved;
});

it("renders a mount's target directly when animations are skipped (D723)", () => {
  MotionGlobalConfig.skipAnimations = true;
  expect(mountInitial({ opacity: 0 })).toBe(false);
});

it("keeps a mount's initial when animations run", () => {
  MotionGlobalConfig.skipAnimations = false;
  const initial = { opacity: 0 };
  expect(mountInitial(initial)).toBe(initial);
});
