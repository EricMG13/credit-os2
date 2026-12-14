import {
  Fragment,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import { flushSync } from "react-dom";
import { Expanding } from "@/components/kit/Expanding";

/**
 * Table parts that stack into labelled blocks on a phone. Explicit roles keep the table's
 * semantics when the parts are drawn as blocks; each cell carries `data-label` for its caption.
 */
export const STACK = {
  table: "w-full border-collapse text-left text-small max-md:block",
  head: "bg-surface-subtle text-text-secondary max-md:sr-only",
  body: "max-md:block",
  row: "border-t border-border-hairline align-top max-md:grid max-md:gap-1.5 max-md:p-4",
  cell: "px-4 py-3 wrap-anywhere max-md:p-0 max-md:before:mb-0.5 max-md:before:block max-md:before:text-caption max-md:before:text-text-tertiary max-md:before:content-[attr(data-label)]",
} as const;

function DisclosureBody({
  rootRef,
  title,
  hint,
  defaultOpen,
  children,
}: {
  rootRef: RefObject<HTMLDivElement | null>;
  title: string;
  hint: string;
  defaultOpen: boolean;
  children: ReactNode;
}) {
  const [expanded, setExpanded] = useState(defaultOpen);
  // A change of `open` resyncs the block without a remount, so nested panels and focus stay;
  // closing it also collapses what was opened inside (`closes` keys the children).
  const [seenOpen, setSeenOpen] = useState(defaultOpen);
  const [closes, setCloses] = useState(0);
  if (seenOpen !== defaultOpen) {
    setSeenOpen(defaultOpen);
    setExpanded(defaultOpen);
    if (!defaultOpen) setCloses(closes + 1);
  }
  const expandedRef = useRef(defaultOpen);
  const contentRef = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    expandedRef.current = expanded;
  }, [expanded]);

  useEffect(() => {
    const root = rootRef.current;
    const content = contentRef.current;
    if (!root || !content) return;

    // React Aria toggles on beforematch and schedules a frame that can restore hidden.
    // Capture a redundant match on the open panel before either action runs.
    const guardOpenMatch = (event: Event) => {
      const target = event.target;
      if (
        expandedRef.current &&
        target instanceof Node &&
        target !== root &&
        !content.contains(target)
      ) {
        event.stopPropagation();
      }
    };

    // The inner panel removes hidden during beforematch, so Chromium can finish
    // ancestor reveal without dispatching on the outer panel. Open it in this event.
    // Stopped here so this block's panel is not toggled twice; resent for a closed group above.
    const handleNestedMatch = (event: Event) => {
      event.stopPropagation();
      if (!expandedRef.current) {
        flushSync(() => {
          setExpanded(true);
        });
      }
      if (root.parentElement?.closest('[hidden="until-found"]')) {
        root.dispatchEvent(new Event("beforematch", { bubbles: true }));
      }
    };

    root.addEventListener("beforematch", guardOpenMatch, { capture: true });
    content.addEventListener("beforematch", handleNestedMatch);
    return () => {
      root.removeEventListener("beforematch", guardOpenMatch, { capture: true });
      content.removeEventListener("beforematch", handleNestedMatch);
    };
  }, [rootRef]);

  return (
    <Expanding
      open={expanded}
      onOpenChange={setExpanded}
      triggerClassName="min-h-8 w-full flex-wrap items-baseline gap-x-3 rounded-ds-lg border border-border-subtle bg-surface-card px-5 py-3 text-h4 font-medium text-text-primary focus-visible:outline-offset-2 focus-visible:outline-focus max-[480px]:min-h-11"
      summary={
        <>
          {title} <span className="text-small font-normal text-text-secondary">{hint}</span>
        </>
      }
    >
      <div ref={contentRef} className="mt-4 grid min-w-0 grid-cols-1 gap-4">
        <Fragment key={closes}>{children}</Fragment>
      </div>
    </Expanding>
  );
}

/**
 * A block a reviewer opens on purpose: a boxed summary row, and the records beneath it as the
 * cards they are, not nested in a second card. It takes an address (`id`) so a link can land on it,
 * and `open` to start open.
 */
export function Disclosure({
  id,
  title,
  hint,
  open = false,
  children,
}: {
  id: string;
  title: string;
  hint: string;
  open?: boolean;
  children: ReactNode;
}) {
  const rootRef = useRef<HTMLDivElement>(null);

  return (
    <div id={id} ref={rootRef} tabIndex={-1} className="min-w-0 outline-none lg:col-span-12">
      <DisclosureBody rootRef={rootRef} title={title} hint={hint} defaultOpen={open}>
        {children}
      </DisclosureBody>
    </div>
  );
}
