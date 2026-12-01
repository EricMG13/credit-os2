import { createContext, useContext, useEffect, useId, type ReactNode } from "react";
import { MissingMark } from "@/components/gap/MissingValue";
import { cx } from "@/utils/cx";
import { GapPattern } from "../../../overview/figureParts";
import { useFigureWidth } from "../useWidth";
import { LINE, SIZE, svgId, textWidth, wrap } from "./text";

const CHIP_PAD = 4;
const chipLines = (text: string, width: number) => wrap(text, Math.max(40, width - 4 * CHIP_PAD));

export const FigureGaps = createContext<((key: string, reason: string | null) => void) | null>(
  null,
);

function useFigureGap(reason: string | null) {
  const register = useContext(FigureGaps);
  const key = useId();
  useEffect(() => {
    if (!register || !reason) return;
    register(key, reason);
    return () => {
      register(key, null);
    };
  }, [key, reason, register]);
  return register !== null;
}

/**
 * Legacy chart geometry still reserves the height of its reason label. In a FigureTile the
 * reason moves to the pane, without changing the scale of existing marks.
 */
export function gapSlotHeight(width: number, height: number, text?: string) {
  return text ? Math.max(height, chipLines(text, width).length * LINE + 4 * CHIP_PAD) : height;
}

/** Gap reasons move to the pane in a lead figure; standalone marks keep their text. */
export function GapSlot({
  x,
  y,
  width,
  height,
  reason,
  text,
}: {
  x: number;
  y: number;
  width: number;
  height: number;
  reason?: string;
  text?: string;
}) {
  const id = svgId(useId(), "gap");
  const detail = [reason, text !== reason ? text : undefined].filter(Boolean).join("\n");
  const integrated = useFigureGap(detail || null);
  if (integrated && detail) {
    const center = x + width / 2;
    const mid = y + height / 2;
    return (
      <g data-gap={reason}>
        <line
          x1={center - 5}
          x2={center + 5}
          y1={mid}
          y2={mid}
          strokeWidth={1.5}
          className="stroke-error-mark"
        />
      </g>
    );
  }
  const wide = Math.max(width, 8);
  const lines = text ? chipLines(text, wide) : [];
  const tall = gapSlotHeight(wide, height, text);
  const chipWidth = Math.min(
    wide - 2 * CHIP_PAD,
    Math.max(...lines.map((line) => textWidth(line))) + 2 * CHIP_PAD,
  );
  return (
    <g data-gap={reason}>
      <defs>
        <GapPattern id={id} />
      </defs>
      <rect
        x={x}
        y={y}
        width={wide}
        height={tall}
        rx="2"
        fill={`url(#${id})`}
        strokeWidth="1"
        strokeDasharray="3 2"
        className="stroke-border-gap"
      />
      {lines.length > 0 && (
        <g data-part="gap-chip">
          <rect
            x={x + CHIP_PAD}
            y={y + CHIP_PAD}
            width={chipWidth}
            height={tall - 2 * CHIP_PAD}
            rx="2"
            className="fill-surface-card"
          />
          <text
            data-part="reason"
            x={x + 2 * CHIP_PAD}
            y={y + 2 * CHIP_PAD + 10}
            fontSize={SIZE.label}
            className="fill-gap-text font-body"
          >
            {lines.map((line, at) => (
              <tspan
                key={`${String(at)}-${line}`}
                x={x + 2 * CHIP_PAD}
                y={y + 2 * CHIP_PAD + 10 + at * LINE}
              >
                {line}
              </tspan>
            ))}
          </text>
        </g>
      )}
    </g>
  );
}

/**
 * An unavailable value in a list or stat. Use the figure's source control when available.
 */
export function GapChip({ reason, className }: { reason: string; className?: string }) {
  const integrated = useFigureGap(reason);
  if (integrated)
    return (
      <span data-gap={reason} className={cx("text-text-tertiary", className)}>
        <MissingMark />
      </span>
    );
  return (
    <span
      data-gap={reason}
      className={cx(
        "gap-hatch inline-flex min-h-8 max-w-full items-center rounded-ds-xs border border-dashed border-border-gap p-1",
        className,
      )}
    >
      <span className="rounded-ds-xs bg-surface-card px-1.5 py-0.5 text-caption font-normal text-pretty text-gap-text wrap-anywhere">
        {reason}
      </span>
    </span>
  );
}

/**
 * A measured box for one mark: `children` gets the box's pixel width (the fallback before the
 * first measure and in jsdom) and draws at it.
 */
export function Measured({
  fallback,
  children,
}: {
  fallback: number;
  children: (width: number) => ReactNode;
}) {
  const [ref, width] = useFigureWidth(fallback);
  return (
    <div ref={ref} className="w-full min-w-0">
      {children(width)}
    </div>
  );
}
