import { createContext, useContext, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { MotionGlobalConfig, motion } from "motion/react";
import { mountInitial } from "./mountInitial";
import { ENVELOPE } from "./tokens";

export const CrossFadeSwapContext = createContext(false);

type Layer = { revision: number; children: ReactNode };
type Swap = Layer & { stateKey: string; leaving: Layer | null };

const visible = { opacity: 1 };
const transparent = { opacity: 0 };

export function CrossFade({
  stateKey,
  children,
  className,
  propagateSwap = true,
}: {
  stateKey: string;
  children: ReactNode;
  className?: string;
  propagateSwap?: boolean;
}) {
  const parent = useContext(CrossFadeSwapContext);
  const [swap, setSwap] = useState<Swap>({ stateKey, children, revision: 0, leaving: null });

  if (swap.stateKey !== stateKey || (swap.children === null) !== (children === null)) {
    // A layer keeps its key as it leaves. A repeated stateKey still gets a fresh layer on return.
    setSwap({
      stateKey,
      children,
      revision: swap.revision + 1,
      leaving: swap.children === null ? null : { revision: swap.revision, children: swap.children },
    });
  } else if (swap.children !== children) {
    setSwap({ ...swap, children });
  }

  if (swap.leaving === null && swap.children === null) return null;
  const layers = [swap.leaving, swap.children === null ? null : swap];

  return (
    <div className={className ? `grid ${className}` : "grid"}>
      {layers.map((layer) => {
        if (layer === null) return null;
        const leaving = layer === swap.leaving;
        // Skipped animations still report completion asynchronously. Collapse in this render.
        const collapsed = leaving && MotionGlobalConfig.skipAnimations;
        return (
          <motion.div
            key={layer.revision}
            className={
              collapsed ? "hidden opacity-0!" : "col-start-1 row-start-1 flow-root min-h-0 min-w-0"
            }
            data-motion={leaving ? "leaving" : ""}
            inert={leaving}
            aria-hidden={leaving || undefined}
            initial={mountInitial(layer.revision === 0 ? false : transparent)}
            animate={leaving ? transparent : visible}
            transition={ENVELOPE}
            onAnimationComplete={(target) => {
              if (target !== transparent) return;
              flushSync(() => {
                setSwap((current) =>
                  current.leaving?.revision === layer.revision
                    ? { ...current, leaving: null }
                    : current,
                );
              });
            }}
          >
            <CrossFadeSwapContext value={parent || (propagateSwap && layer.revision !== 0)}>
              {layer.children}
            </CrossFadeSwapContext>
          </motion.div>
        );
      })}
    </div>
  );
}
