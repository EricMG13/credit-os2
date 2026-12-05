import { Maximize01, Minimize01 } from "@untitledui/icons";
import { type ReactElement, type ReactNode, useEffect, useRef } from "react";
import { BentoCard } from "@/components/kit/Bento";
import { ToggleChips } from "@/components/kit/ToggleChips";
import {
  COVERAGE_PANELS,
  layoutSpans,
  type LayoutAction,
  type LayoutState,
  type PanelDepth,
  type PanelId,
} from "../coverageBento/layoutModel";

const DEPTHS: readonly { value: PanelDepth; label: string }[] = [
  { value: "compact", label: "Compact" },
  { value: "detailed", label: "Detailed" },
];
const BUTTON =
  "inline-flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-ds-xs text-text-small-strong outline-focus-ring hover:text-text-primary focus-visible:outline-2 focus-visible:outline-offset-2";

const TITLES = Object.fromEntries(COVERAGE_PANELS.map((item) => [item.id, item.title])) as Record<
  PanelId,
  string
>;

/**
 * The frame of one side card (plan 3.4, S6-Q1): its title, its own Expand / Collapse button and the
 * Compact / Detailed chips, all driven by `layoutModel`. Focus (S6-Q2): a card that becomes the
 * expanded one takes focus on its heading; one collapsed by its own button returns focus to that
 * button; one collapsed because another expanded takes none. Null children draw nothing.
 */
export function PanelCard({
  panel,
  layout,
  dispatch,
  rows,
  children,
}: {
  panel: PanelId;
  layout: LayoutState;
  dispatch: (action: LayoutAction) => void;
  rows?: number;
  children: ReactNode;
}): ReactElement {
  const title = TITLES[panel];
  const expanded = layout.expanded === panel;
  const heading = useRef<HTMLHeadingElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const was = useRef(expanded);
  const pressedCollapse = useRef(false);
  useEffect(() => {
    if (expanded === was.current) return;
    was.current = expanded;
    if (expanded) heading.current?.focus();
    else if (pressedCollapse.current) button.current?.focus();
    pressedCollapse.current = false;
  }, [expanded]);
  const Icon = expanded ? Minimize01 : Maximize01;
  const empty = children === null || children === undefined || children === false;
  return (
    <BentoCard size="chart" title={title} span={layoutSpans(layout).panels[panel]} rows={rows}>
      {empty ? null : (
        <div className="flex h-full min-h-0 flex-col gap-3">
          <div className="flex items-center justify-between gap-2">
            <h2
              ref={heading}
              tabIndex={-1}
              className="scroll-mt-16 font-display text-h3 focus:outline-none"
            >
              {title}
            </h2>
            <button
              ref={button}
              type="button"
              aria-expanded={expanded}
              aria-label={`${expanded ? "Collapse" : "Expand"} ${title}`}
              className={BUTTON}
              onClick={() => {
                pressedCollapse.current = expanded;
                dispatch(expanded ? { type: "collapse" } : { type: "expand", panel });
              }}
            >
              <Icon aria-hidden="true" className="size-4" />
            </button>
          </div>
          <ToggleChips
            label={`${title} depth`}
            options={DEPTHS}
            value={layout.depth[panel]}
            onChange={(depth) => {
              dispatch({ type: "setDepth", panel, depth });
            }}
          />
          <div className="min-h-0 flex-1 overflow-auto">{children}</div>
        </div>
      )}
    </BentoCard>
  );
}
