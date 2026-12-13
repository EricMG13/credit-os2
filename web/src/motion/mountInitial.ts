import { MotionGlobalConfig } from "motion/react";

// D723: Motion 14.14.0 paints a mount animation's `initial` for a frame even when it skips the
// animation, so under reduced motion a mount renders its target directly. skipAnimations is set
// synchronously from the reduced-motion query before the first render (the probe page now,
// MotionRoot in step 2) and is never reset to false.
export function mountInitial<T>(initial: T): T | false {
  return MotionGlobalConfig.skipAnimations ? false : initial;
}
