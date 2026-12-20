// Reported EBITDA to Adj. EBITDA as a waterfall. Unrealised and unclassified add-backs sit below,
// apart from Adj. EBITDA, with Structuring EBITDA.
import { useContext } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  Rectangle,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { BarShapeProps } from "recharts";
import { NEEDS_ADD_BACK_IDS, type SnapshotPayload } from "../types";
import {
  AXIS,
  CHART_HEIGHT,
  ChartPanel,
  DataTable,
  Empty,
  fmtNum,
  GRID,
  parseNum,
} from "./ChartPrimitives";
import { TraceContext } from "./TraceButton";

// One ranged bar per step. The tone is never called `fill`: Recharts copies a datum's own `fill`
// onto its bar.
interface Step {
  label: string;
  range: [number, number];
  tone: string;
  amount: number;
  // Add-backs print a sign, totals do not.
  signed: boolean;
}

const total = (label: string, value: number): Step => ({
  label,
  range: [Math.min(0, value), Math.max(0, value)],
  amount: value,
  signed: false,
  tone: "var(--color-waterfall-total)",
});

function bars(bridge: SnapshotPayload["ebitdaBridge"]): Step[] {
  const open = parseNum(bridge.reported);
  if (open === null) return [];
  const out: Step[] = [total("Reported EBITDA", open)];
  let running = open;
  for (const step of bridge.realisedAddBacks) {
    const amount = parseNum(step.value);
    if (amount === null) continue;
    out.push({
      label: step.label,
      range: [Math.min(running, running + amount), Math.max(running, running + amount)],
      amount,
      signed: true,
      tone: amount < 0 ? "var(--color-waterfall-down)" : "var(--color-waterfall-up)",
    });
    running += amount;
  }
  const adj = parseNum(bridge.adjEbitda);
  if (adj !== null) out.push(total("Adj. EBITDA", adj));
  return out;
}

const barLabel = (step: Step): string => {
  const text = fmtNum(step.amount);
  if (!step.signed) return text;
  // The sign follows the rounded value shown: an amount that rounds to 0 carries none.
  if (Number(text.replace(/,/g, "")) === 0) return fmtNum(0);
  return step.amount > 0 ? `+${text}` : text;
};

const LEGEND = [
  { name: "Increase", tone: "var(--color-waterfall-up)" },
  { name: "Decrease", tone: "var(--color-waterfall-down)" },
  { name: "Total", tone: "var(--color-waterfall-total)" },
] as const;

function Legend() {
  return (
    <ul className="mb-1 flex gap-4 text-xs text-text-secondary">
      {LEGEND.map((item) => (
        <li key={item.name} className="flex items-center gap-1">
          <span
            aria-hidden="true"
            className="inline-block size-2.5 rounded-ds-xs"
            style={{ backgroundColor: item.tone }}
          />
          {item.name}
        </li>
      ))}
    </ul>
  );
}

const SHORT = 12;
const compact = (label: string) => (label.length > SHORT ? `${label.slice(0, SHORT - 1)}…` : label);

function Memo({ bridge }: { bridge: SnapshotPayload["ebitdaBridge"] }) {
  const rows = [
    ...bridge.unrealisedAddBacks.map((s) => ({ ...s, label: `Unrealised: ${s.label}` })),
    ...bridge.unclassifiedAddBacks.map((s) => ({ ...s, label: `Unclassified: ${s.label}` })),
    { label: "Structuring EBITDA", value: bridge.structuringEbitda },
  ];
  return (
    <dl className="mt-2 grid grid-cols-2 gap-x-6 border-t border-border-hairline pt-1 lg:grid-cols-3">
      {rows.map((row, index) => (
        <div key={`${String(index)}:${row.label}`}>
          <dt className="text-xs text-text-secondary">{row.label}</dt>
          <dd className="text-sm text-text-primary tabular-nums">
            {fmtNum(parseNum(row.value), 1)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function finiteProp(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function bridgeLabel(
  step: Step | undefined,
  props: { x?: unknown; y?: unknown; width?: unknown; height?: unknown },
) {
  if (step === undefined) return null;
  const x = finiteProp(props.x);
  const y = finiteProp(props.y);
  const width = finiteProp(props.width);
  if (x === null || y === null || width === null) return null;
  const negative = step.amount < 0;
  let labelY = y - 4;
  if (negative) {
    const height = finiteProp(props.height);
    if (height === null) return null;
    labelY = y + height + 14;
  }
  return (
    <text
      x={x + width / 2}
      y={labelY}
      textAnchor="middle"
      fontSize={12}
      fill="var(--color-text-primary)"
    >
      {barLabel(step)}
    </text>
  );
}

export function EbitdaBridgeChart({ bridge }: { bridge: SnapshotPayload["ebitdaBridge"] }) {
  const { mode } = useContext(TraceContext);
  const data = bars(bridge);
  const gapText =
    mode === "reader" && bridge.gapReason === NEEDS_ADD_BACK_IDS
      ? "The split between realised and unrealised add-backs is unavailable."
      : (bridge.gapReason ?? "EBITDA bridge unavailable");
  const gap = <Empty>{gapText}</Empty>;
  const ok = data.length > 0 && bridge.gapReason === null;
  const pad = data.some((step) => step.amount < 0) ? { bottom: 20 } : undefined;
  return (
    <ChartPanel
      title={`EBITDA bridge${bridge.unit === null ? "" : ` (${bridge.unit})`}`}
      traceId={bridge.traceId}
      figure={
        ok ? (
          <>
            <Legend />
            <div className={CHART_HEIGHT}>
              <ResponsiveContainer width="100%" height="100%" minWidth={240} minHeight={220}>
                <BarChart data={data} margin={{ top: 24, right: 12, bottom: 8, left: 4 }}>
                  <CartesianGrid stroke={GRID} vertical={false} />
                  <XAxis
                    dataKey="label"
                    tick={AXIS}
                    tickFormatter={compact}
                    padding={{ left: 16, right: 16 }}
                  />
                  <YAxis tick={AXIS} width={44} padding={pad} />
                  <Tooltip />
                  <Bar
                    dataKey="range"
                    isAnimationActive={false}
                    shape={(props: BarShapeProps) => (
                      <Rectangle {...props} fill={(props.payload as Step).tone} />
                    )}
                  >
                    <LabelList
                      dataKey="amount"
                      content={(props) => bridgeLabel(data[props.index ?? -1], props)}
                    />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </>
        ) : (
          gap
        )
      }
      table={
        ok ? (
          <DataTable
            caption="EBITDA bridge"
            head={["Step", "Amount"]}
            rows={data.map((d) => [d.label, barLabel(d)])}
          />
        ) : (
          gap
        )
      }
      footer={ok ? <Memo bridge={bridge} /> : null}
    />
  );
}
