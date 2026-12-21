import { Check, ChevronDown, Columns03, Grid01 } from "@untitledui/icons";
import { MotionConfigContext, MotionGlobalConfig, motion } from "motion/react";
import {
  createElement as h,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";
import { Segmented } from "@/components/kit/Segmented";
import { ENVELOPE } from "@/motion/tokens";
import { cx } from "@/utils/cx";
import type { HeatmapMode } from "./screenerHeatmap";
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
const Chevron = ({ active = false }: { active?: boolean }) => (
  <ChevronDown aria-hidden="true" className={active ? "size-4 shrink-0 text-current" : ICON_CLS} />
);
const ACTIVE_TRIGGER =
  "border-success-edge bg-surface-selected text-pastel-blue-ink hover:bg-surface-selected";
const HEAT_OPTS: readonly [HeatmapMode, string, string][] = [
  ["off", "Off", "Plain tabular figures"],
  ["relative", "Relative", "vs selected issuers"],
  ["collective", "Collective", "vs entire coverage"],
];
const HEAT_LABELS: Record<HeatmapMode, string> = {
  off: "Heatmap",
  relative: "Heatmap · Relative",
  collective: "Heatmap · Collective",
};
const RADIO_CLS = `flex min-h-8 w-full cursor-pointer items-center justify-between gap-2 rounded-ds-xs px-1.5 py-1 text-left hover:bg-surface-subtle ${FOCUS}`;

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
  triggerClassName,
  triggerContent,
  panelClassName,
  heading,
  children,
}: {
  hostClassName: string;
  title: string;
  triggerClassName?: string;
  triggerContent: ReactNode;
  panelClassName: string;
  heading: string;
  children: ReactNode | ((close: () => void) => ReactNode);
}) {
  const id = useId();
  const host = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [state, setState] = useState<ChooserState>("closed");
  const [focusSeq, setFocusSeq] = useState(0);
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
  useEffect(() => {
    if (focusSeq > 0) trigger.current?.focus({ preventScroll: true });
  }, [focusSeq]);
  const close = () => {
    setState(closedState);
    setFocusSeq((n) => n + 1);
  };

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
        className={cx(QUIET_TRIGGER, triggerClassName)}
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
        {typeof children === "function" ? children(close) : children}
      </motion.ul>
    </div>
  );
}

function HeatmapMenu({ mode, onSet }: { mode: HeatmapMode; onSet: (m: HeatmapMode) => void }) {
  const groupId = useId();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const on = mode !== "off";
  const onKey = (i: number, close: () => void) => (e: ReactKeyboardEvent) => {
    const [act, n] = [e.key === "Enter" || e.key === " ", HEAT_OPTS.length];
    const nav = { ArrowDown: (i + 1) % n, ArrowUp: (i + n - 1) % n, Home: 0, End: n - 1 };
    const next = act ? i : (nav as Record<string, number>)[e.key];
    const target = next === undefined ? undefined : HEAT_OPTS[next];
    if (next === undefined || !target) return;
    e.preventDefault();
    onSet(target[0]);
    if (act) close();
    else refs.current[next]?.focus();
  };
  return (
    <PopoverMenu
      hostClassName="relative text-small"
      title="Heatmap shading"
      heading="Heatmap"
      triggerClassName={on ? ACTIVE_TRIGGER : undefined}
      panelClassName={`${POPOVER_PANEL} w-56`}
      triggerContent={
        <>
          <Grid01 aria-hidden="true" className={on ? "size-4 shrink-0 text-current" : ICON_CLS} />
          <span>{HEAT_LABELS[mode]}</span>
          <Chevron active={on} />
        </>
      }
    >
      {(close) => (
        <li role="none">
          <div role="radiogroup" aria-label="Heatmap shading" className="grid gap-0.5">
            {HEAT_OPTS.map(([value, label, note], i) => {
              const [l, n] = [`${groupId}-${value}-l`, `${groupId}-${value}-n`];
              return (
                <button
                  key={value}
                  ref={(el) => {
                    refs.current[i] = el;
                  }}
                  type="button"
                  role="radio"
                  aria-checked={mode === value}
                  aria-labelledby={l}
                  aria-describedby={n}
                  tabIndex={mode === value ? 0 : -1}
                  onClick={() => {
                    onSet(value);
                    close();
                  }}
                  onKeyDown={onKey(i, close)}
                  className={RADIO_CLS}
                >
                  <span className="grid">
                    <span id={l} className="text-small font-medium text-text-primary">
                      {label}
                    </span>
                    <span id={n} className="text-caption text-text-small-strong">
                      {note}
                    </span>
                  </span>
                  {mode === value && (
                    <Check aria-hidden="true" className="size-4 shrink-0 text-pastel-blue-ink" />
                  )}
                </button>
              );
            })}
          </div>
        </li>
      )}
    </PopoverMenu>
  );
}

export function ScreenerControls(
  p: ColumnProps & {
    totalCount: number;
    heatmapMode?: HeatmapMode;
    onHeatmapMode?: (mode: HeatmapMode) => void;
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
                {group} columns
              </div>
              <ul role="group" aria-label={`${group} columns`}>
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
        </PopoverMenu>
        {p.onHeatmapMode && <HeatmapMenu mode={p.heatmapMode ?? "off"} onSet={p.onHeatmapMode} />}
        {p.extraControls}
      </div>
    </div>
  );
}
