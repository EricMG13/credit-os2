import { ChevronDown, Columns03, Sliders04 } from "@untitledui/icons";
import { MotionConfigContext, MotionGlobalConfig, motion } from "motion/react";
import {
  createElement as h,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ReactNode,
} from "react";
import { Segmented } from "@/components/kit/Segmented";
import { ENVELOPE } from "@/motion/tokens";
import { cx } from "@/utils/cx";
import * as P from "./screenerPacks";
import type { ScreenerMode } from "./screenerPacks";

export const FOCUS = "outline-focus focus-visible:outline-2 focus-visible:outline-offset-2";
export const BTN = `min-h-8 min-w-8 rounded-ds-sm border px-2.5 text-small font-medium ${FOCUS}`;
export const pill = (on: boolean) =>
  `${BTN} ${on ? "border-success-edge bg-surface-selected text-pastel-blue-ink" : "border-border-hairline bg-surface-card text-text-small-strong hover:bg-surface-subtle"}`;
type PillAttrs = ButtonHTMLAttributes<HTMLButtonElement> & { key?: string };
export function pillButton(label: string, attrs: PillAttrs) {
  const className = pill(attrs["aria-pressed"] === true);
  return h("button", { type: "button", className, ...attrs }, label);
}

const QUIET_TRIGGER = `inline-flex min-h-8 min-w-8 shrink-0 cursor-pointer items-center gap-1.5 rounded-ds-sm border border-border-hairline bg-surface-card px-2.5 py-1 text-small font-medium whitespace-nowrap text-text-primary hover:bg-surface-subtle ${FOCUS}`;
const POPOVER_PANEL =
  "absolute right-0 z-40 mt-1 rounded-ds-sm border border-border-hairline bg-surface-raised p-2 shadow-2";
const POPOVER_HEAD =
  "mb-1 border-b border-border-hairline px-1 pb-1 text-caption font-semibold text-text-small-strong";
const ICON_CLS = "size-4 shrink-0 text-text-small-strong";
const Chevron = () => <ChevronDown aria-hidden="true" className={ICON_CLS} />;

type DisplayOption = {
  id: string;
  label: string;
  checked: boolean;
  onToggle: () => void;
};

type ColumnProps = {
  mode: ScreenerMode;
  activeIds: readonly string[];
  /** True when the columns no longer match a named pack. */
  custom?: boolean;
  onToggleCol: (id: string) => void;
};

const columnGroups = (columns: readonly P.ScreenerColumn[]) => {
  const groups = new Map<string, P.ScreenerColumn[]>();
  for (const column of columns) {
    groups.set(column.group, [...(groups.get(column.group) ?? []), column]);
  }
  return [...groups];
};

type ChooserState = "closed" | "open" | "closing";
const columnOpacity = { open: { opacity: 1 }, closed: { opacity: 0 } };

function PopoverMenu({
  hostClassName,
  title,
  triggerContent,
  panelClassName,
  heading,
  children,
}: {
  hostClassName: string;
  title: string;
  triggerContent: ReactNode;
  panelClassName: string;
  heading: string;
  children: ReactNode;
}) {
  const id = useId();
  const host = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [state, setState] = useState<ChooserState>("closed");
  const { reducedMotion } = useContext(MotionConfigContext);
  const instant = MotionGlobalConfig.skipAnimations || reducedMotion === "always";
  if (instant && state === "closing") setState("closed");
  const closedState = instant ? "closed" : "closing";
  const open = state === "open";
  const hidden = !open && (instant || state === "closed");

  useEffect(() => {
    const container = host.current;
    if (!open || !container) return;
    const outside = (event: MouseEvent) => {
      if (event.target instanceof Node && !container.contains(event.target)) setState(closedState);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      event.preventDefault();
      setState(closedState);
      trigger.current?.focus({ preventScroll: true });
    };
    container.ownerDocument.addEventListener("click", outside, true);
    container.addEventListener("keydown", escape);
    return () => {
      container.ownerDocument.removeEventListener("click", outside, true);
      container.removeEventListener("keydown", escape);
    };
  }, [open, closedState]);

  return (
    <div
      ref={host}
      className={hostClassName}
      onBlur={(event) => {
        const next = event.relatedTarget instanceof Node ? event.relatedTarget : null;
        if (open && next && !host.current?.contains(next)) setState(closedState);
      }}
    >
      <button
        ref={trigger}
        type="button"
        className={QUIET_TRIGGER}
        title={title}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => {
          setState((previous) => (previous === "open" ? closedState : "open"));
        }}
      >
        {triggerContent}
      </button>
      {/* Keep the controlled inputs mounted when closed, as in the native disclosure. */}
      <motion.ul
        id={id}
        className={`${panelClassName} ${instant ? "opacity-100!" : ""}`}
        data-motion={!open && !hidden ? "leaving" : ""}
        hidden={hidden}
        inert={!open}
        aria-hidden={!open || undefined}
        initial={false}
        variants={columnOpacity}
        animate={instant ? undefined : open ? "open" : "closed"}
        transition={ENVELOPE}
        onAnimationComplete={(target) => {
          if (target === "closed") {
            setState((previous) => (previous === "closing" ? "closed" : previous));
          }
        }}
      >
        <li className={POPOVER_HEAD}>{heading}</li>
        {children}
      </motion.ul>
    </div>
  );
}

export function ScreenerControls(
  p: ColumnProps & {
    totalCount: number;
    displayOptions?: readonly DisplayOption[];
    extraControls?: ReactNode;
    onMode: (m: ScreenerMode) => void;
  },
) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-small font-semibold text-text-primary tabular-nums">
          {p.totalCount}{" "}
          {p.totalCount === 1 ? (p.mode === "issuers" ? "issuer" : "instrument") : p.mode}
        </span>
        {p.custom && (
          <span className="rounded-ds-xs bg-surface-subtle px-1.5 py-0.5 text-caption font-semibold text-text-small-strong">
            Custom columns
          </span>
        )}
        <Segmented
          label="Screener mode"
          current={p.mode}
          onSelect={(key) => {
            p.onMode(key as ScreenerMode);
          }}
          segments={[
            { key: "issuers", label: "Issuers" },
            { key: "instruments", label: "Instruments" },
          ]}
        />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <PopoverMenu
          hostClassName="cs-cov-chooser"
          title="Customize columns"
          heading="Customize columns"
          panelClassName={`${POPOVER_PANEL} max-h-80 w-64 overflow-y-auto`}
          triggerContent={
            <>
              <Columns03 aria-hidden="true" className={ICON_CLS} />
              <span>Columns</span>{" "}
              <span className="inline-flex min-w-5 items-center justify-center rounded-ds-xs bg-surface-subtle px-1.5 py-0.5 text-caption font-semibold text-text-small-strong tabular-nums">
                {p.activeIds.length}
              </span>
              <Chevron />
            </>
          }
        >
          {columnGroups(P.availableColumnsForMode(p.mode)).map(([group, columns]) => (
            <li key={group}>
              <div
                aria-hidden="true"
                className="px-1 pt-1 text-caption font-semibold text-text-small-strong"
              >
                {group}
              </div>
              <ul role="group" aria-label={group}>
                {columns.map((column) => (
                  <li key={column.id}>
                    <label title={P.DESK_RV_IDS.includes(column.id) ? P.DESK_RV_HELP : undefined}>
                      <input
                        type="checkbox"
                        checked={p.activeIds.includes(column.id)}
                        onChange={() => {
                          p.onToggleCol(column.id);
                        }}
                      />
                      {column.label}
                    </label>
                  </li>
                ))}
              </ul>
            </li>
          ))}
              </div>
            </li>
          ))}
        </PopoverMenu>
        {p.displayOptions && p.displayOptions.length > 0 && (
          <PopoverMenu
            hostClassName="relative text-small"
            title="Display options"
            heading="Display"
            panelClassName={`${POPOVER_PANEL} w-56`}
            triggerContent={
              <>
                <Sliders04 aria-hidden="true" className={ICON_CLS} />
                <span>Display</span>
                <Chevron />
              </>
            }
          >
            {p.displayOptions.map((opt) => (
              <li key={opt.id}>
                <button
                  type="button"
                  role="switch"
                  aria-checked={opt.checked}
                  onClick={opt.onToggle}
                  className={cx(
                    "flex min-h-8 w-full cursor-pointer items-center justify-between gap-3 rounded-ds-xs px-1 py-1 text-small font-medium text-text-primary hover:bg-surface-subtle",
                    FOCUS,
                  )}
                >
                  <span>{opt.label}</span>
                  <span
                    aria-hidden="true"
                    className={cx(
                      "flex h-5 w-9 shrink-0 rounded-ds-full p-0.5 transition-colors duration-150 motion-reduce:transition-none",
                      opt.checked ? "bg-action" : "bg-border-control",
                    )}
                  >
                    <span
                      className={cx(
                        "size-4 rounded-ds-full transition-transform duration-150 motion-reduce:transition-none",
                        opt.checked ? "translate-x-4 bg-text-on-action" : "bg-surface-card",
                      )}
                    />
                  </span>
                </button>
              </li>
            ))}
          </PopoverMenu>
        )}
        {p.extraControls}
      </div>
    </div>
  );
}
