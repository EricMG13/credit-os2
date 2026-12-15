// Reported EBITDA to Adj. EBITDA as a waterfall. Unrealised and unclassified add-backs sit below,
// apart from Adj. EBITDA, with Structuring EBITDA.
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { SnapshotPayload } from "../types";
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

interface Bar3 {
  label: string;
  start: number;
  size: number;
  fill: string;
  amount: number;
}

function bars(bridge: SnapshotPayload["ebitdaBridge"]): Bar3[] {
  const open = parseNum(bridge.reported);
  if (open === null) return [];
  const out: Bar3[] = [
    {
      label: "Reported EBITDA",
      start: 0,
      size: open,
      amount: open,
      fill: "var(--color-waterfall-total)",
    },
  ];
  let running = open;
  for (const step of bridge.realisedAddBacks) {
    const amount = parseNum(step.value);
    if (amount === null) continue;
    out.push({
      label: step.label,
      start: Math.min(running, running + amount),
      size: Math.abs(amount),
      amount,
      fill: amount < 0 ? "var(--color-waterfall-down)" : "var(--color-waterfall-up)",
    });
    running += amount;
  }
  const adj = parseNum(bridge.adjEbitda);
  if (adj !== null) {
    out.push({
      label: "Adj. EBITDA",
      start: 0,
      size: adj,
      amount: adj,
      fill: "var(--color-waterfall-total)",
    });
  }
  return out;
}

function Memo({ bridge }: { bridge: SnapshotPayload["ebitdaBridge"] }) {
  const rows = [
    ...bridge.unrealisedAddBacks.map((s) => ({ ...s, label: `Unrealised: ${s.label}` })),
    ...bridge.unclassifiedAddBacks.map((s) => ({ ...s, label: `Unclassified: ${s.label}` })),
    { label: "Structuring EBITDA", value: bridge.structuringEbitda },
  ];
  return (
    <dl className="mt-2 grid grid-cols-2 gap-x-6 border-t border-border-hairline pt-1 lg:grid-cols-3">
      {rows.map((row) => (
        <div key={row.label}>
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
  const data = bars(bridge);
  const gap = <Empty>{bridge.gapReason ?? "EBITDA bridge unavailable"}</Empty>;
  const ok = data.length > 0 && bridge.gapReason === null;
  return (
    <ChartPanel
      title={`EBITDA bridge${bridge.unit === null ? "" : ` (${bridge.unit})`}`}
      traceId={bridge.traceId}
      figure={
        ok ? (
          <div className={CHART_HEIGHT}>
            <ResponsiveContainer width="100%" height="100%" minWidth={240} minHeight={220}>
              <BarChart data={data}>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis dataKey="label" tick={AXIS} interval={0} />
                <YAxis tick={AXIS} width={44} />
                <Tooltip />
                <Bar dataKey="start" stackId="w" fill="transparent" isAnimationActive={false} />
                <Bar dataKey="size" stackId="w" isAnimationActive={false} />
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
