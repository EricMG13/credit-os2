// Reported EBITDA to Adj. EBITDA as a waterfall. Unrealised and unclassified add-backs sit below,
// apart from Adj. EBITDA, with Structuring EBITDA.
import { useContext } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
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
}

const total = (label: string, value: number): Step => ({
  label,
  range: [Math.min(0, value), Math.max(0, value)],
  amount: value,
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
      tone: amount < 0 ? "var(--color-waterfall-down)" : "var(--color-waterfall-up)",
    });
    running += amount;
  }
  const adj = parseNum(bridge.adjEbitda);
  if (adj !== null) out.push(total("Adj. EBITDA", adj));
  return out;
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

export function EbitdaBridgeChart({ bridge }: { bridge: SnapshotPayload["ebitdaBridge"] }) {
  const { mode } = useContext(TraceContext);
  const data = bars(bridge);
  const gapText =
    mode === "reader" && bridge.gapReason === NEEDS_ADD_BACK_IDS
      ? "The split between realised and unrealised add-backs is unavailable."
      : (bridge.gapReason ?? "EBITDA bridge unavailable");
  const gap = <Empty>{gapText}</Empty>;
  const ok = data.length > 0 && bridge.gapReason === null;
  return (
    <ChartPanel
      title={`EBITDA bridge${bridge.unit === null ? "" : ` (${bridge.unit})`}`}
      traceId={bridge.traceId}
      figure={
        ok ? (
          <div className={CHART_HEIGHT}>
            <ResponsiveContainer width="100%" height="100%" minWidth={240} minHeight={220}>
              <BarChart data={data} margin={{ top: 8, right: 12, bottom: 8, left: 4 }}>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis
                  dataKey="label"
                  tick={AXIS}
                  tickFormatter={compact}
                  padding={{ left: 16, right: 16 }}
                />
                <YAxis tick={AXIS} width={44} />
                <Tooltip />
                <Bar
                  dataKey="range"
                  isAnimationActive={false}
                  shape={(props: BarShapeProps) => (
                    <Rectangle {...props} fill={(props.payload as Step).tone} />
                  )}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          gap
        )
      }
      table={
        ok ? (
          <DataTable
            caption="EBITDA bridge"
            head={["Step", "Amount"]}
            rows={data.map((d) => [d.label, fmtNum(d.amount)])}
          />
        ) : (
          gap
        )
      }
      footer={ok ? <Memo bridge={bridge} /> : null}
    />
  );
}
