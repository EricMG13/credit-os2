import { useLayoutEffect, useState } from "react";
import { flushSync } from "react-dom";
import { AnimatePresence, MotionGlobalConfig, motion, useIsPresent } from "motion/react";
import { cx } from "@/utils/cx";
import { CHANGE_MARK_TRANSITION, MARK_HOLD } from "./tokens";

type Props = {
  signal: number | string | null | undefined;
  /**
   * Opt in only when an already mounted parent identifies this newly mounted item as a post-mount
   * arrival (never on first load or reload). Default `false` never fires on mount.
   */
  appear?: boolean;
  variant?: "edge" | "backing";
  className?: string;
};

function hasSignal(signal: Props["signal"]) {
  return signal != null && signal !== "";
}

function Mark({
  variant,
  className,
}: {
  variant: NonNullable<Props["variant"]>;
  className?: string;
}) {
  const present = useIsPresent();
  if (!present && MotionGlobalConfig.skipAnimations) return null;
  return (
    <motion.span
      data-motion="mark"
      aria-hidden="true"
      className={cx(
        "pointer-events-none absolute",
        variant === "edge"
          ? "inset-y-0 left-0 w-0.5 border-l-2 border-action bg-action forced-colors:border-[Highlight] forced-colors:bg-transparent forced-colors:[forced-color-adjust:none]"
          : "inset-0 z-0 rounded-[inherit] border border-transparent bg-action/10 forced-colors:border-[Highlight] forced-colors:bg-transparent forced-colors:[forced-color-adjust:none]",
        className,
      )}
      initial={false}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={CHANGE_MARK_TRANSITION}
    />
  );
}

export function ChangeMark({ signal, appear = false, variant = "edge", className }: Props) {
  const [mark, setMark] = useState({
    signal,
    generation: 0,
    visible: appear && hasSignal(signal),
  });

  if (!Object.is(mark.signal, signal)) {
    setMark({ signal, generation: mark.generation + 1, visible: hasSignal(signal) });
  }

  useLayoutEffect(() => {
    if (!mark.visible) return;
    const timer = setTimeout(() => {
      flushSync(() => {
        setMark((current) =>
          current.generation === mark.generation ? { ...current, visible: false } : current,
        );
      });
    }, MARK_HOLD * 1000);
    return () => {
      clearTimeout(timer);
    };
  }, [mark.generation, mark.visible]);

  // Restart a hold with one opaque mark, even when a previous mark was already fading.
  return (
    <AnimatePresence key={mark.generation}>
      {mark.visible ? <Mark variant={variant} className={className} /> : null}
    </AnimatePresence>
  );
}
