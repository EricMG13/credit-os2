import {
  motion,
  MotionConfigContext,
  MotionGlobalConfig,
  scrollInfo,
  useMotionValue,
} from "motion/react";
import { useContext, useEffect, useRef, type RefObject } from "react";

type ReadingProgressProps = {
  container?: RefObject<HTMLElement | null>;
};

function ProgressBar({ container }: ReadingProgressProps) {
  const track = useRef<HTMLDivElement>(null);
  const width = useMotionValue("0%");
  useEffect(() => {
    if (typeof getComputedStyle !== "function") return;
    const main = track.current?.closest("main");
    const scrollableMain = main && /^(auto|scroll)$/.test(getComputedStyle(main).overflowY);
    return scrollInfo(
      ({ y }) => {
        // Motion reports 100% on a non-scrolling surface. Leave the bar empty there.
        width.set(y.scrollLength > 0 ? `${String(y.progress * 100)}%` : "0%");
      },
      {
        container: container?.current ?? (scrollableMain ? main : undefined),
        trackContentSize: true,
      },
    );
  }, [container, width]);

  return (
    <div
      ref={track}
      className="pointer-events-none fixed inset-x-0 top-(--cs-topbar-h) z-20 hidden lg:block [.cs-root:has(.cs-rail[data-pinned=false])_&]:left-(--cs-rail-narrow) [.cs-root:has(.cs-rail[data-pinned=true])_&]:left-(--cs-rail-wide) print:hidden"
    >
      <motion.div
        aria-hidden="true"
        data-motion="mark"
        className="pointer-events-none h-[2px] bg-pastel-blue-ink print:hidden"
        style={{ width }}
      />
    </div>
  );
}

export function ReadingProgress({ container }: ReadingProgressProps) {
  const { reducedMotion } = useContext(MotionConfigContext);
  if (MotionGlobalConfig.skipAnimations || reducedMotion === "always") return null;
  return <ProgressBar container={container} />;
}
