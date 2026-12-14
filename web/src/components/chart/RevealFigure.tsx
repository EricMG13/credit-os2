import { MotionConfigContext, MotionGlobalConfig, motion } from "motion/react";
import { useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { CrossFadeSwapContext } from "@/motion/CrossFade";
import { mountInitial } from "@/motion/mountInitial";
import { REVEAL } from "@/motion/tokens";
import { ChartPrintContext } from "./ChartPrintContext";

const CLIPPED = { clipPath: "inset(0% 100% 0% 0%)" };
const DRAWN = { clipPath: "inset(0% 0% 0% 0%)", transitionEnd: { clipPath: "none" } };
const REST = { clipPath: "none" };

export function RevealFigure({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const seenRef = useRef(false);
  const [seen, setSeen] = useState(false);
  const swapped = useContext(CrossFadeSwapContext);
  const [fromCrossFade] = useState(swapped);
  const print = Boolean(useContext(ChartPrintContext));
  const { reducedMotion } = useContext(MotionConfigContext);
  const immediate =
    print ||
    fromCrossFade ||
    typeof IntersectionObserver === "undefined" ||
    MotionGlobalConfig.skipAnimations ||
    reducedMotion === "always";

  useEffect(() => {
    if (immediate || seenRef.current || !ref.current) return;
    let connected = true;
    const observer = new IntersectionObserver((entries) => {
      if (!entries.some((entry) => entry.isIntersecting)) return;
      seenRef.current = true;
      setSeen(true);
      connected = false;
      observer.disconnect();
    });
    observer.observe(ref.current);
    return () => {
      if (connected) observer.disconnect();
    };
  }, [immediate]);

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
