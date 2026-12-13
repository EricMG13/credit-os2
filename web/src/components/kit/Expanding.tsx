import { DisclosurePanel as AnimatedPanel } from "@animate-ui/react/primitives/react-aria/disclosure";
import { ChevronRight } from "@untitledui/icons";
import { AnimatePresence, MotionConfigContext, MotionGlobalConfig } from "motion/react";
import { useContext, type PropsWithChildren, type ReactNode } from "react";
import { Button, Disclosure, DisclosurePanel, DisclosureStateContext } from "react-aria-components";
import { ENVELOPE } from "@/motion/tokens";
import { cx } from "@/utils/cx";

type PanelContent = PropsWithChildren<{ id?: string }>;

const browser: { matchMedia?: typeof globalThis.matchMedia } = globalThis;

function Panel({ id, children }: PanelContent) {
  const state = useContext(DisclosureStateContext);
  const { reducedMotion } = useContext(MotionConfigContext);
  const motionState = state?.isExpanded ? "" : "leaving";

  // The wrapper reads matchMedia even when Motion skips animations. React Aria
  // provides the same disclosure behavior when the panel opens instantly.
  if (MotionGlobalConfig.skipAnimations || reducedMotion === "always" || !browser.matchMedia) {
    return (
      <DisclosurePanel id={id} data-motion={motionState}>
        {children}
      </DisclosurePanel>
    );
  }
  return (
    <AnimatePresence initial={false}>
      <AnimatedPanel id={id} data-motion={motionState} data-expanding-panel transition={ENVELOPE}>
        {children}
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
}>;

export function ExpandingPanel({ id, open, onOpenChange, children }: ExpandingPanelProps) {
  return (
    <Disclosure isExpanded={open} onExpandedChange={onOpenChange}>
      <Panel id={id}>{children}</Panel>
    </Disclosure>
  );
}
