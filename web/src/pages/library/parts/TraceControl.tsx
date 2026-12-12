import { AlertTriangle, FileSearch02, InfoCircle } from "@untitledui/icons";
import { useContext, useId, type ComponentProps, type ReactNode } from "react";
import { Tooltip, TooltipTrigger } from "@/components/base/tooltip/tooltip";
import { cx } from "@/utils/cx";
import { FindingsTraceOpener, RunContext } from "./RunContext";
import { useSourcedTrace } from "./TraceCitations";
import { traceState, type TraceState } from "./TraceParts";

/** Put on the element that holds a control, so hovering the figure reveals it. */
export const TRACE_HOST = "group/trace relative";

/** What a control and the marker for a missing trace share: one 32 px footprint (44 px to the touch on a phone), so either goes wherever a control goes. */
const FOOTPRINT =
  "relative flex size-8 flex-none items-center justify-center rounded-ds-sm border bg-transparent focus-visible:ring-2 focus-visible:ring-offset-2 max-[480px]:z-10 max-[480px]:after:absolute max-[480px]:after:-inset-[7px]";

/**
 * The one trace control per paragraph, row or figure. Visible at rest at every width; its box border
 * shows on hover of its host, on keyboard focus, and for every control while the frame's Show sources is on.
 * A `null` or absent trace is a figure whose handoff recorded no source: it draws the missing-trace marker
 * in the control's place, with the same footprint, so every paragraph, row or figure shows either a
 * control or a sign that no source was recorded.
 */
export function TraceControl({
  trace,
  label,
}: {
  trace?: string | null;
  /** The accessible name, the mock's own for the item: "Show sources for this figure", "…the bottom line". */
  label: string;
}) {
  const run = useContext(RunContext);
  const opener = useContext(FindingsTraceOpener);
  const openerId = useId();
  const held = useSourcedTrace(
    run && trace != null && Object.hasOwn(run.traces, trace) ? run.traces[trace] : undefined,
  );
  if (run === null) throw new Error("TraceControl was drawn outside a RunFrame");
  if (trace === null || trace === undefined) {
    return <MissingTrace label={label} />;
  }
  if (!Object.hasOwn(run.traces, trace)) {
    throw new RangeError(`the run holds no trace "${trace}"`);
  }
  return (
    <TraceButton
      label={label}
      status={held ? traceState(held) : undefined}
      labelWithState={false}
      expanded={opener === undefined ? undefined : opener === openerId}
      open={() => {
        if (opener === undefined) run.open(trace);
        else run.open(trace, openerId);
      }}
    />
  );
}

/**
 * The tooltip opens under the control, its end at the control's end: a trace sits at the top right
 * of its item, so above or beside it there is often another control, under it the item's own body.
 */
const TIP = "bottom right";

/** The limitation glyph: a rhombus outline drawn here, 16 px, in the ink of its context. */
export function DiamondGlyph(props: ComponentProps<"svg">) {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    >
      <path d="M8 1.5 14.5 8 8 14.5 1.5 8Z" />
    </svg>
  );
}

const LOOK = {
  gap: { Icon: AlertTriangle, shape: "triangle", color: "text-pastel-red-ink", name: "gap" },
  limitation: {
    Icon: DiamondGlyph,
    shape: "diamond",
    color: "text-pastel-amber-ink",
    name: "limitation",
  },
  note: { Icon: InfoCircle, shape: "info", color: "text-pastel-blue-ink", name: "note" },
  source: { Icon: FileSearch02, shape: "file", color: "text-pastel-grey-ink", name: "reference" },
} as const;

function TraceGlyph({ state }: { state: TraceState }) {
  const { Icon, shape, color } = LOOK[state];
  return <Icon aria-hidden="true" data-shape={shape} className={cx("size-4 shrink-0", color)} />;
}

export function TraceLegend() {
  return (
    <ul
      aria-label="Source icon legend"
      className="flex flex-wrap gap-x-4 gap-y-2 border-t border-border-hairline pt-4 text-caption text-text-secondary"
    >
      {(Object.keys(LOOK) as TraceState[]).map((state) => (
        <li key={state} className="flex items-center gap-1.5">
          <TraceGlyph state={state} />
          {state === "source"
            ? "Source only"
            : LOOK[state].name.replace(/^./, (first) => first.toUpperCase())}
        </li>
      ))}
    </ul>
  );
}

export function TraceButton({
  label,
  open,
  status = { state: "source", count: 0 },
  children,
  labelWithState = true,
  opens = "dialog",
  expanded,
}: {
  label: string;
  open: () => void;
  status?: ReturnType<typeof traceState>;
  children?: ReactNode;
  labelWithState?: boolean;
} & (
  | {
      /** What pressing does: open the trace dialog (default). */
      opens?: "dialog";
      expanded?: boolean;
    }
  | {
      /** Toggle an inline row, which announces no popup; `expanded` says whether it is open. */
      opens: "inline";
      expanded: boolean;
    }
)) {
  const { state, count } = status;
  const summary =
    state === "source" && count < 2
      ? label
      : `Sources · ${String(count)} ${LOOK[state].name}${count === 1 ? "" : "s"}`;
  const description = summary === label || children ? undefined : labelWithState ? label : summary;
  return (
    <Tooltip title={summary} placement={TIP}>
      <TooltipTrigger
        type="button"
        aria-label={children ? undefined : labelWithState ? summary : label}
        ref={(button) => {
          if (description) button?.setAttribute("aria-description", description);
          else button?.removeAttribute("aria-description");
        }}
        aria-haspopup={opens === "dialog" ? "dialog" : undefined}
        aria-expanded={expanded}
        data-trace-state={state}
        onPress={open}
        className={cx(
          FOOTPRINT,
          "outline-hidden",
          children
            ? "w-auto gap-1.5 px-2 text-caption font-medium whitespace-nowrap text-text-secondary"
            : "gap-0.5",
          !children && count > 1 && "w-auto min-w-8 px-1",
          "cursor-pointer transition duration-150 motion-reduce:transition-none",
          "border-transparent text-text-tertiary motion-safe:hover:-translate-y-px motion-safe:focus-visible:-translate-y-px hover:border-border-control hover:bg-surface-subtle focus-visible:border-border-control focus-visible:ring-focus group-hover/trace:border-border-control in-data-[sources=on]:border-border-control",
        )}
      >
        <TraceGlyph state={state} />
        {children ??
          (count > 1 && (
            <span
              aria-hidden="true"
              data-count={count}
              className={cx(
                "text-caption font-semibold tabular-nums",
                LOOK[state].color,
                !labelWithState && "before:content-[attr(data-count)]",
              )}
            >
              {labelWithState ? count : null}
            </span>
          ))}
      </TooltipTrigger>
    </Tooltip>
  );
}

/**
 * The control's place where no source was recorded: a dashed outline in the gap treatment and a file with a
 * cross, in the control's footprint. It stays in the tab order, so the tooltip "No source recorded" reaches
 * the keyboard, and it is `aria-disabled`: it opens nothing. The outline shows at rest, as the control's icon does.
 */
function MissingTrace({ label }: { label: string }) {
  return (
    <Tooltip title="No source recorded" placement={TIP}>
      <TooltipTrigger
        aria-label={`${label}: no source recorded`}
        aria-disabled="true"
        className={cx(
          FOOTPRINT,
          "cursor-default border-dashed",
          "border-border-gap text-pastel-red-ink focus-visible:ring-focus",
        )}
      >
        <TraceGlyph state="gap" />
      </TooltipTrigger>
    </Tooltip>
  );
}
