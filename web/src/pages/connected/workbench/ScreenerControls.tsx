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
import { ENVELOPE } from "@/motion/tokens";
import * as P from "./screenerPacks";
import type { ScreenerMode } from "./screenerPacks";

export const FOCUS = "outline-focus focus-visible:outline-2 focus-visible:outline-offset-2";
export const BTN = `min-h-8 min-w-8 rounded-ds-sm border px-2.5 text-small font-medium ${FOCUS}`;
export const pill = (on: boolean) =>
  `${BTN} ${on ? "border-border-strong bg-surface-selected text-text-primary" : "border-border-hairline bg-surface-card text-text-small-strong hover:bg-surface-subtle"}`;
type PillAttrs = ButtonHTMLAttributes<HTMLButtonElement> & { key?: string };
export function pillButton(label: string, attrs: PillAttrs) {
  const className = pill(attrs["aria-pressed"] === true);
  return h("button", { type: "button", className, ...attrs }, label);
}
const chooser = `flex min-h-8 min-w-8 items-center ${FOCUS}`;

type ColumnProps = {
  mode: ScreenerMode;
  activeIds: readonly string[];
  onToggleCol: (id: string) => void;
};

type ChooserState = "closed" | "open" | "closing";
const columnOpacity = { open: { opacity: 1 }, closed: { opacity: 0 } };

function ColumnChooser({ mode, activeIds, onToggleCol }: ColumnProps) {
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
      className="cs-cov-chooser"
      onBlur={(event) => {
        const next = event.relatedTarget instanceof Node ? event.relatedTarget : null;
        if (open && next && !host.current?.contains(next)) setState(closedState);
      }}
    >
      <button
        ref={trigger}
        type="button"
        className={chooser}
        title="Customize columns"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => {
          setState((previous) => (previous === "open" ? closedState : "open"));
        }}
      >
        Columns ({activeIds.length})
      </button>
      {/* Keep the controlled inputs mounted when closed, as in the native disclosure. */}
      <motion.ul
        id={id}
        className={`absolute right-0 z-20 ${instant ? "opacity-100!" : ""}`}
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
        <li className="mb-1 border-b border-border-hairline px-1 pb-1 text-caption font-semibold text-text-small-strong">
          Customize columns
        </li>
        {P.availableColumnsForMode(mode).map((column) => (
          <li key={column.id}>
            <label title={P.DESK_RV_IDS.includes(column.id) ? P.DESK_RV_HELP : undefined}>
              <input
                type="checkbox"
                checked={activeIds.includes(column.id)}
                onChange={() => {
                  onToggleCol(column.id);
                }}
              />
              {column.label}
            </label>
          </li>
        ))}
      </motion.ul>
    </div>
  );
}

export function ScreenerControls(
  p: ColumnProps & {
    totalCount: number;
    extraControls?: ReactNode;
    onMode: (m: ScreenerMode) => void;
  },
) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div role="group" aria-label="Screener mode" className="flex flex-wrap items-center gap-2">
        <span className="text-small font-semibold text-text-primary tabular-nums">
          {p.totalCount}{" "}
          {p.totalCount === 1 ? (p.mode === "issuers" ? "issuer" : "instrument") : p.mode}
        </span>
        {(["issuers", "instruments"] as const).map((m) => (
          <button
            key={m}
            type="button"
            aria-pressed={p.mode === m}
            onClick={() => {
              p.onMode(m);
            }}
            className={pill(p.mode === m)}
          >
            {m === "issuers" ? "Issuers" : "Instruments"}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {p.extraControls}
        <ColumnChooser mode={p.mode} activeIds={p.activeIds} onToggleCol={p.onToggleCol} />
      </div>
    </div>
  );
}
