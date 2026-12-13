import { MotionGlobalConfig } from "motion/react";
import { describe, expect, test } from "vitest";

const atModuleLoad = MotionGlobalConfig.skipAnimations;
describe("the real Vitest setup", { concurrent: false }, () => {
  test("starts a worker with animation skipped, even when a test changes the flag", () => {
    MotionGlobalConfig.skipAnimations = false;
    expect(atModuleLoad).toBe(true);
  });

  test("reasserts skipAnimations before the next test", () => {
    expect(MotionGlobalConfig.skipAnimations).toBe(true);
  });
});
