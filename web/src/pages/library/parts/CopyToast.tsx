import {
  AnimatePresence,
  MotionConfigContext,
  MotionGlobalConfig,
  motion,
  useIsPresent,
} from "motion/react";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { StatusShape } from "@/components/status/shapes";
import { mountInitial } from "@/motion/mountInitial";
import { ENVELOPE, SPRING } from "@/motion/tokens";
import { cx } from "@/utils/cx";

/** How long the toast stays: one timer, started by the copy and cleared when the page leaves. */
const TOAST_MS = 4000;

type Outcome = { ok: boolean; title: string; text: string };

type Copy = (text: string, what: string) => Promise<void>;

const CopyContext = createContext<Copy | null>(null);

/**
 * Copies `text` for the snippet that asks and says what happened in the toast: "Copied", or
 * "Could not copy" in the error form when the browser refuses or has no clipboard (a page opened
 * from disk may). `what` names the thing, for example "The hash of annual-report-2026.pdf".
 */
export function useCopy(): Copy {
  const copy = useContext(CopyContext);
  if (copy === null) throw new Error("a snippet was drawn outside a CopyProvider");
  return copy;
}

function Toast({ outcome }: { outcome: Outcome }) {
  const present = useIsPresent();
  const tone = outcome.ok
    ? "border-success-edge bg-success-fill text-success-text"
    : "border-error-edge bg-error-fill text-error-text";
  return (
    <motion.div
      role={present ? (outcome.ok ? "status" : "alert") : undefined}
      aria-hidden={!present || undefined}
      inert={!present}
      data-motion={present ? "" : "leaving"}
      initial={mountInitial({ opacity: 0 })}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0, transition: SPRING }}
      transition={ENVELOPE}
      className={cx(
        "fixed right-4 bottom-20 left-4 z-50 flex max-w-md items-start gap-4 rounded-md border p-4 shadow-md min-[768px]:right-8 min-[768px]:bottom-8 min-[768px]:left-auto",
        tone,
      )}
    >
      <span
        className={cx("mt-0.5 flex-none", outcome.ok ? "text-success-mark" : "text-error-mark")}
      >
        <StatusShape shape={outcome.ok ? "filled circle" : "diamond"} />
      </span>
      <div>
        <strong className="block text-md font-medium">{outcome.title}</strong>
        <p className="mt-0.5 text-sm">{outcome.text}</p>
      </div>
    </motion.div>
  );
}

/** Holds the one toast of a page and the one timer that removes it. */
export function CopyProvider({ children }: { children: ReactNode }) {
  const [{ id, outcome }, setToast] = useState<{ id: number; outcome: Outcome | null }>({
    id: 0,
    outcome: null,
  });
  const { reducedMotion } = useContext(MotionConfigContext);
  const instant = MotionGlobalConfig.skipAnimations || reducedMotion === "always";
  const timer = useRef<number | undefined>(undefined);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      window.clearTimeout(timer.current);
    };
  }, []);
  const show = useCallback((next: Outcome) => {
    // A copy can settle after the page has gone; nothing is drawn and no timer starts then.
    if (!mounted.current) return;
    window.clearTimeout(timer.current);
    setToast(({ id }) => ({ id: id + 1, outcome: next }));
    timer.current = window.setTimeout(() => {
      setToast(({ id }) => ({ id, outcome: null }));
    }, TOAST_MS);
  }, []);
  const copy = useCallback<Copy>(
    async (text, what) => {
      try {
        await navigator.clipboard.writeText(text);
      } catch {
        // Shown, not swallowed: the reader is told nothing was copied.
        show({
          ok: false,
          title: "Could not copy",
          text: `${what} was not copied. Select it and copy it by hand.`,
        });
        return;
      }
      show({ ok: true, title: "Copied", text: `${what} is on your clipboard.` });
    },
    [show],
  );
  return (
    <CopyContext.Provider value={copy}>
      {children}
      {/* A new copy replaces the presence boundary, including any toast still exiting. */}
      {(outcome !== null || !instant) && (
        <AnimatePresence key={id}>
          {outcome !== null && <Toast outcome={outcome} />}
        </AnimatePresence>
      )}
    </CopyContext.Provider>
  );
}
