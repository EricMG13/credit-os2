import { AnimateUIProvider } from "@animate-ui/react/provider";
import { MotionConfig, MotionGlobalConfig } from "motion/react";
import { useSyncExternalStore, type PropsWithChildren } from "react";
import "./motion.css";

const browser: { matchMedia?: typeof globalThis.matchMedia } = globalThis;
const preference = browser.matchMedia?.("(prefers-reduced-motion: reduce)");
const prefersReducedMotion = () => preference?.matches ?? false;

function syncSkipAnimations() {
  if (prefersReducedMotion()) MotionGlobalConfig.skipAnimations = true;
}

syncSkipAnimations();

function subscribe(notify: () => void) {
  const change = () => {
    syncSkipAnimations();
    notify();
  };
  preference?.addEventListener("change", change);
  syncSkipAnimations();
  return () => {
    preference?.removeEventListener("change", change);
  };
}

export function MotionRoot({ children }: PropsWithChildren) {
  const reducedMotion = useSyncExternalStore(subscribe, prefersReducedMotion) ? "always" : "user";
  return (
    <MotionConfig reducedMotion={reducedMotion}>
      <AnimateUIProvider reducedMotion={reducedMotion}>{children}</AnimateUIProvider>
    </MotionConfig>
  );
}
