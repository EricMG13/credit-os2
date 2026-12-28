import { MotionConfigContext, MotionGlobalConfig, motion } from "motion/react";
import { useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { CrossFadeSwapContext } from "@/motion/CrossFade";
import { mountInitial } from "@/motion/mountInitial";
import { REVEAL } from "@/motion/tokens";
import { ChartPrintContext } from "./ChartPrintContext";

const CLIPPED = { clipPath: "inset(0% 100% 0% 0%)" };
const DRAWN = { clipPath: "inset(0% 0% 0% 0%)", transitionEnd: { clipPath: "none" } };
const REST = { clipPath: "none" };

/**
 * Clips a chart until it first scrolls into view, then draws it in once. The owner keeps `played`
 * across a Figure/Table switch (where this unmounts) and sets it from `onPlayed`: a figure
 * mounted with `played` draws at rest instead of drawing in again. Without them, each mount
 * draws in once.
 */
export function RevealFigure({
  children,
  played = false,
  onPlayed,
}: {
  children: ReactNode;
  played?: boolean;
  onPlayed?: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const seenRef = useRef(false);
  const [seen, setSeen] = useState(false);
  const swapped = useContext(CrossFadeSwapContext);
  const [fromCrossFade] = useState(swapped);
  const [alreadyPlayed] = useState(played);
  const print = Boolean(useContext(ChartPrintContext));
  const { reducedMotion } = useContext(MotionConfigContext);
  const immediate =
    print ||
    fromCrossFade ||
    alreadyPlayed ||
    typeof IntersectionObserver === "undefined" ||
    MotionGlobalConfig.skipAnimations ||
    reducedMotion === "always";

  useEffect(() => {
    if (immediate || seenRef.current || !ref.current) return;
    let connected = true;
    const observer = new IntersectionObserver((entries) => {
      if (!entries.some((entry) => entry.isIntersecting)) return;
      seenRef.current = true;
      onPlayed?.();
      setSeen(true);
      connected = false;
      observer.disconnect();
    });
    observer.observe(ref.current);
    return () => {
      if (connected) observer.disconnect();
    };
  }, [immediate, onPlayed]);

  return (
    <motion.div
      ref={ref}
      data-motion
      initial={mountInitial(immediate ? false : CLIPPED)}
      animate={immediate ? REST : seen ? DRAWN : CLIPPED}
      transition={REVEAL}
    >
      {children}
    </motion.div>
  );
}
