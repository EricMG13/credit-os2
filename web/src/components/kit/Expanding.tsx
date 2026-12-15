import { DisclosurePanel as AnimatedPanel } from "@animate-ui/react/primitives/react-aria/disclosure";
import { ChevronRight } from "@untitledui/icons";
import { AnimatePresence, motion, MotionConfigContext, MotionGlobalConfig } from "motion/react";
import {
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type PropsWithChildren,
  type ReactNode,
} from "react";
import { flushSync } from "react-dom";
import { Button, Disclosure, DisclosurePanel, DisclosureStateContext } from "react-aria-components";
import { ENVELOPE } from "@/motion/tokens";
import { cx } from "@/utils/cx";

type PanelContent = PropsWithChildren<{ id?: string }>;

const browser: { matchMedia?: typeof globalThis.matchMedia } = globalThis;

function usePanelMotion(open: boolean | undefined) {
  const { reducedMotion } = useContext(MotionConfigContext);
  const instant = MotionGlobalConfig.skipAnimations || reducedMotion === "always";
  // Keep the same panel tree for its lifetime. MotionRoot disables animations
  // when the preference changes, so the mounted controls keep focus and state.
  const [animated] = useState(() => !!browser.matchMedia && !instant);
  const motionState = open ? "" : "leaving";
  // Motion skips new animations. Show the target immediately if one is already running.
  const instantStyle = open ? "h-auto! opacity-100! filter-none! mask-none!" : "h-0! opacity-0!";
  return { instant, animated, motionState, instantStyle };
}

function Panel({ id, children }: PanelContent) {
  const state = useContext(DisclosureStateContext);
  const open = state?.isExpanded;
  const { instant, animated, motionState, instantStyle } = usePanelMotion(open);
  const body = useRef<HTMLDivElement>(null);
  // React Aria closes an open panel on a bubbled beforematch; stop it, then resend it above.
  useEffect(() => {
    const node = body.current;
    if (!node || !open) return;
    const keepOpen = (event: Event) => {
      event.stopPropagation();
      const root = node.parentElement?.parentElement;
      if (root?.parentElement?.closest('[hidden="until-found"]')) {
        root.dispatchEvent(new Event("beforematch", { bubbles: true }));
      }
    };
    node.addEventListener("beforematch", keepOpen);
    return () => {
      node.removeEventListener("beforematch", keepOpen);
    };
  }, [open]);

  if (!animated) {
    return (
      <DisclosurePanel id={id} data-motion={motionState}>
        <div ref={body} className="contents">
          {children}
        </div>
      </DisclosurePanel>
    );
  }
  return (
    <AnimatePresence initial={false}>
      <AnimatedPanel
        id={id}
        className={cx("[@media_screen]:overflow-clip! filter-none!", instant && instantStyle)}
        data-motion={motionState}
        data-expanding-panel
        transition={ENVELOPE}
      >
        {/* Leave space for the report's 2px outline and 2px offset inside the panel mask. */}
        <div ref={body} style={{ padding: 4 }}>
          {children}
        </div>
      </AnimatedPanel>
    </AnimatePresence>
  );
}

type ExpandingProps = PropsWithChildren<{
  summary: ReactNode;
  className?: string;
  triggerClassName?: string;
  defaultOpen?: boolean;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
}>;

export function Expanding({
  summary,
  className,
  triggerClassName,
  defaultOpen,
  open,
  onOpenChange,
  children,
}: ExpandingProps) {
  return (
    <Disclosure
      className={className}
      defaultExpanded={defaultOpen}
      isExpanded={open}
      onExpandedChange={onOpenChange}
    >
      <Button
        slot="trigger"
        className={cx(
          "group/disclosure flex w-fit cursor-pointer items-center gap-1 rounded-ds-xs px-1 text-left text-small font-medium text-text-link outline-focus-ring focus-visible:outline-2",
          triggerClassName,
        )}
      >
        <ChevronRight
          aria-hidden="true"
          className="size-3 shrink-0 group-aria-expanded/disclosure:rotate-90"
        />
        {summary}
      </Button>
      <Panel>{children}</Panel>
    </Disclosure>
  );
}

type ExpandingPanelProps = PropsWithChildren<{
  id: string;
  open: boolean;
  onOpenChange?: (open: boolean) => void;
  labelledBy?: string;
}>;

export function ExpandingPanel({
  id,
  open,
  onOpenChange,
  labelledBy,
  children,
}: ExpandingPanelProps) {
  const { instant, animated, motionState, instantStyle } = usePanelMotion(open);
  const panelRef = useRef<HTMLDivElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const openRef = useRef(open);
  const onOpenChangeRef = useRef(onOpenChange);
  const prevOpenRef = useRef<boolean | null>(null);

  useLayoutEffect(() => {
    onOpenChangeRef.current = onOpenChange;
  }, [onOpenChange]);

  useLayoutEffect(() => {
    openRef.current = open;
    const panel = panelRef.current;
    if (!panel) return;
    const initialMount = prevOpenRef.current === null;
    prevOpenRef.current = open;
    if (open) {
      panel.removeAttribute("hidden");
    } else if (
      initialMount ||
      !animated ||
      instant ||
      typeof panel.getAnimations !== "function"
    ) {
      panel.setAttribute("hidden", "until-found");
    }
  }, [animated, instant, open]);

  useEffect(() => {
    const panel = panelRef.current;
    const body = bodyRef.current;
    if (!panel || !body) return;

    const handlePanelBeforeMatch = () => {
      const notify = onOpenChangeRef.current;
      if (!openRef.current && notify) {
        flushSync(() => {
          notify(true);
        });
      }
    };

    const handleOpenNestedMatch = (event: Event) => {
      if (!openRef.current) return;
      event.stopPropagation();
      if (panel.parentElement?.closest('[hidden="until-found"]')) {
        panel.dispatchEvent(new Event("beforematch", { bubbles: true }));
      }
    };

    panel.addEventListener("beforematch", handlePanelBeforeMatch);
    body.addEventListener("beforematch", handleOpenNestedMatch);
    return () => {
      panel.removeEventListener("beforematch", handlePanelBeforeMatch);
      body.removeEventListener("beforematch", handleOpenNestedMatch);
    };
  }, []);

  if (!animated) {
    return (
      <div
        ref={panelRef}
        id={id}
        role={labelledBy ? "group" : undefined}
        aria-labelledby={labelledBy}
        aria-hidden={!open}
        data-motion={motionState}
      >
        <div ref={bodyRef} className="contents">
          {children}
        </div>
      </div>
    );
  }

  return (
    <motion.div
      ref={panelRef}
      id={id}
      role={labelledBy ? "group" : undefined}
      aria-labelledby={labelledBy}
      aria-hidden={!open}
      className={cx("[@media_screen]:overflow-clip! filter-none!", instant && instantStyle)}
      data-motion={motionState}
      data-expanding-panel
      initial={false}
      animate={open ? { height: "auto", opacity: 1 } : { height: 0, opacity: 0 }}
      transition={ENVELOPE}
      onAnimationComplete={() => {
        if (!openRef.current) {
          panelRef.current?.setAttribute("hidden", "until-found");
        }
      }}
    >
      {/* Leave space for the report's 2px outline and 2px offset inside the panel mask. */}
      <div ref={bodyRef} style={{ padding: 4 }}>
        {children}
      </div>
    </motion.div>
  );
}
