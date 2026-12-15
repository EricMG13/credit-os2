// Relative value for loans and bonds: 3Y DM against maturity, then the issuer's lines beside the
// index and the selected peers. Valuation peers are a separate table.
import type { Dispatch, ReactNode, SetStateAction } from "react";
import {
  CartesianGrid,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { AnalystState, SnapshotPayload, ViewMode } from "../types";
import {
  AXIS,
  CHART_HEIGHT,
  ChartPanel,
  ScrollRegion,
  DataTable,
  fmtNum,
  GRID,
  parseNum,
} from "./ChartPrimitives";
import { FIELD, orDash } from "./Panel";
import { TraceButton } from "./TraceButton";

type Row = SnapshotPayload["relativeValue"]["peerRows"][number];
const SHOWN = 10;
const SLOTS = ["Ratings", "Maturity", "Margin", "3Y DM"] as const;

const yearOf = (row: Row): number | null => {
  const match = /\b(\d{4})\b/u.exec(row.figures["Maturity"] ?? "");
  return match?.[1] === undefined ? null : Number(match[1]);
};

function points(rows: readonly Row[]) {
  return rows.flatMap((row) => {
    const x = yearOf(row);
    const y = parseNum(row.figures["3Y DM"] ?? null);
    return x === null || y === null ? [] : [{ x, y, name: row.name }];
  });
}

export function RelativeValueSection({
  rv,
  mode,
  analyst,
  setAnalyst,
}: {
  rv: SnapshotPayload["relativeValue"];
  mode: ViewMode;
  analyst: AnalystState;
  setAnalyst: Dispatch<SetStateAction<AnalystState>>;
}) {
  if (!rv.hasLoans && !rv.hasBonds && rv.peerRows.length === 0 && rv.marketGap === null)
    return null;
  const peers = rv.peerRows.slice(0, SHOWN);
  const issuer = points(rv.issuerRows);
  const others = points(peers);
  const plotted = issuer.length + others.length >= 2;
  const edit = mode === "edit";
  const quote = (row: Row, side: "bid" | "ask"): ReactNode => {
    const key = `${side}:${row.name}`;
    return edit && row[side] === null ? (
      <input
        aria-label={`${side === "bid" ? "Bid" : "Ask"} ${row.name}`}
        className={`${FIELD} w-20`}
        value={analyst.inputs[key] ?? ""}
        onChange={(e) => {
          const { value } = e.target;
          setAnalyst((s) => ({ ...s, inputs: { ...s.inputs, [key]: value } }));
        }}
      />
    ) : (
      orDash(row[side] ?? analyst.inputs[key] ?? null)
    );
  };
  const line = (row: Row, className: string, withQuotes: boolean) => (
    <tr key={`${className}${row.name}`} className={`border-t border-border-hairline ${className}`}>
      <th scope="row" className="py-1 text-left font-normal">
        {row.name}
      </th>
      {SLOTS.map((slot) => (
        <td key={slot}>{orDash(row.figures[slot] ?? null)}</td>
      ))}
      <td className="text-right tabular-nums">
        {orDash(row.mid)}
        {row.mid !== null && <span className="ml-1 text-xs text-text-secondary">computed</span>}
      </td>
      <td>{withQuotes ? quote(row, "bid") : orDash(row.bid)}</td>
      <td>{withQuotes ? quote(row, "ask") : orDash(row.ask)}</td>
      <td>
        <TraceButton traceId={row.traceId} label={row.name} />
      </td>
    </tr>
  );
  const head = ["Name", ...SLOTS, "Mid", "Bid", "Ask", ""];
  const table = (rows: ReactNode, label: string) => (
    <ScrollRegion label={label}>
      <table className="w-full text-sm text-text-primary">
        <caption className="sr-only">{label}</caption>
        <thead>
          <tr>
            {head.map((h, i) => (
              <th
                key={i}
                scope="col"
                className="py-1 text-left text-xs font-medium text-text-secondary"
              >
                {h === "" ? <span className="sr-only">Trace</span> : h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
    </ScrollRegion>
  );
  return (
    <>
      <ChartPanel
        title="Relative value"
        traceId={rv.traceId}
        figure={
          plotted ? (
            <div className={CHART_HEIGHT}>
              <ResponsiveContainer width="100%" height="100%" minWidth={320} minHeight={220}>
                <ScatterChart>
                  <CartesianGrid stroke={GRID} />
                  <XAxis
                    type="number"
                    dataKey="x"
                    name="Maturity"
                    domain={["dataMin - 1", "dataMax + 1"]}
                    tick={AXIS}
                    tickFormatter={String}
                  />
                  <YAxis type="number" dataKey="y" name="3Y DM (bps)" tick={AXIS} width={44} />
                  <Tooltip />
                  <Scatter
                    name="Issuer"
                    data={issuer}
                    fill="var(--color-chart-1)"
                    isAnimationActive={false}
                  />
                  <Scatter
                    name="Peers"
                    data={others}
                    fill="var(--color-chart-2)"
                    isAnimationActive={false}
                  />
                </ScatterChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="py-2 text-sm text-text-secondary">
              Fewer than two priced points to plot.
            </p>
          )
        }
        table={
          <DataTable
            caption="3Y DM by maturity"
            head={["Name", "Maturity", "3Y DM (bps)"]}
            rows={[
              ...issuer.map((p) => ["Issuer: " + p.name, String(p.x), fmtNum(p.y)]),
              ...others.map((p) => [p.name, String(p.x), fmtNum(p.y)]),
            ]}
          />
        }
        footer={
          <div className="mt-2 border-t border-border-hairline pt-2">
            {rv.marketGap !== null && (
              <p className="flex items-center gap-1 text-sm text-text-secondary">
                {rv.marketGap}
                <TraceButton traceId={rv.traceId} label="Market data gap" />
              </p>
            )}
            {table(
              <>
                {rv.indexRow !== null && line(rv.indexRow, "", false)}
                {rv.issuerRows.map((r) => line(r, "bg-surface-selected", true))}
                {peers.map((r) => line(r, "", true))}
              </>,
              "Relative value table",
            )}
            {rv.totalSelectedPeers > peers.length && (
              <p className="mt-1 text-xs text-text-secondary">
                {`Showing top ${String(SHOWN)} of ${String(rv.totalSelectedPeers)} selected peers; full set on Evidence.`}
              </p>
            )}
            {rv.valuationPeers.length > 0 && (
              <div className="mt-3 border-t border-border-hairline pt-2">
                <h3 className="text-xs font-medium text-text-secondary">Valuation peers</h3>
                {table(
                  rv.valuationPeers.map((r) => line(r, "", false)),
                  "Valuation peers",
                )}
              </div>
            )}
          </div>
        }
      />
    </>
  );
}
