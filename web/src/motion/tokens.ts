import type { Transition } from "motion/react";

export const ENVELOPE = { duration: 0.2, ease: [0.2, 0, 0, 1] } satisfies Transition;
export const SPRING = { type: "spring", duration: 0.5, bounce: 0.2 } satisfies Transition;
export const REVEAL = { duration: 0.2, ease: ENVELOPE.ease } satisfies Transition;
export const STAGGER = {
  fade: { duration: 0.12, ease: ENVELOPE.ease } satisfies Transition,
  starts: [0, 0.04, 0.08] as const,
};

export function staggerDelay(index: number) {
  return STAGGER.starts[Math.min(index, STAGGER.starts.length - 1)];
}
