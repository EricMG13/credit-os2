// Relative value for loans and bonds: 3Y DM against maturity, then the issuer's lines beside the
// index and the selected peers. Valuation peers are a separate table.
import { useContext, type Dispatch, type ReactNode, type SetStateAction } from "react";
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
import { FIELD_BASE, orDash } from "./Panel";
import { TraceButton, TraceContext } from "./TraceButton";

type Row = SnapshotPayload["relativeValue"]["peerRows"][number];
const SHOWN = 10;
const SLOTS = ["Ratings", "Maturity", "Margin", "3Y DM"] as const;
const HEAD = [
  { label: "Name", align: "pr-2 text-left" },
  ...SLOTS.map((label) => ({ label, align: "px-2 text-left" })),
  { label: "Mid", align: "px-2 text-right" },
  { label: "Bid", align: "px-2 text-left" },
  { label: "Ask", align: "px-2 text-left" },
  { label: "", align: "pl-2 text-left" },
] as const;

// The RV extract writes `31-Mar-31`; the two-year pivot matches the builder's `%y` (68).
const yearOf = (row: Row): number | null => {
  const text = row.figures["Maturity"] ?? "";
  const four = /\b(\d{4})\b/u.exec(text)?.[1];
  if (four !== undefined) return Number(four);
  const two = /(?:^|[-\s/])(\d{2})$/u.exec(text.trim())?.[1];
  return two === undefined ? null : Number(two) + (Number(two) <= 68 ? 2000 : 1900);
};

// Real extracts name these columns `Mid 3Y DM` and `Rating`.
const figure = (row: Row, slot: (typeof SLOTS)[number]): string | null => {
  const f = row.figures;
  if (slot === "3Y DM") return f[slot] ?? f["Mid 3Y DM"] ?? null;
  if (slot === "Ratings") return f[slot] ?? f["Rating"] ?? f["Rating bucket"] ?? null;
  return f[slot] ?? null;
};

function points(rows: readonly Row[]) {
  return rows.flatMap((row) => {
    const x = yearOf(row);
    const y = parseNum(figure(row, "3Y DM"));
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
  const { traceById } = useContext(TraceContext);
  if (
    !rv.hasLoans &&
    !rv.hasBonds &&
    rv.peerRows.length === 0 &&
    rv.valuationPeers.length === 0 &&
    rv.marketGap === null
  )
    return null;
  const peers = rv.peerRows.slice(0, SHOWN);
  const issuer = points(rv.issuerRows);
  const others = points(peers);
  const plotted = issuer.length + others.length >= 2;
  const edit = mode === "edit";
  const quote = (row: Row, side: "bid" | "ask", index: number): ReactNode => {
    const key = `${side}:${row.name}:${row.figures["FIGI"] ?? ""}:${String(index)}`;
    return edit && row[side] === null ? (
      <input
        aria-label={`${side === "bid" ? "Bid" : "Ask"} ${row.name}`}
        className={`${FIELD_BASE} w-20`}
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
  const line = (row: Row, keyPrefix: string, className: string, withQuotes: boolean, index = 0) => (
    <tr
      key={`${keyPrefix}:${row.traceId}:${String(index)}`}
      className={`border-t border-border-hairline ${className}`}
    >
      <th scope="row" className="py-1 pr-2 text-left font-normal">
        {row.name}
      </th>
      {SLOTS.map((slot) => (
        <td key={slot} className="px-2">
          {orDash(figure(row, slot))}
        </td>
      ))}
      <td className="px-2 text-right tabular-nums">
        {orDash(row.mid)}
        {row.mid !== null && traceById[row.traceId]?.kind === "computed" && (
          <span className="ml-1 text-xs text-text-secondary">computed</span>
        )}
      </td>
      <td className="px-2">{withQuotes ? quote(row, "bid", index) : orDash(row.bid)}</td>
      <td className="px-2">{withQuotes ? quote(row, "ask", index) : orDash(row.ask)}</td>
      <td className="pl-2">
        <TraceButton traceId={row.traceId} label={row.name} />
      </td>
    </tr>
  );
  const hasRows = rv.indexRow !== null || rv.issuerRows.length > 0 || peers.length > 0;
  const table = (rows: ReactNode, label: string) => (
    <ScrollRegion label={label}>
      <table className="w-full text-sm text-text-primary">
        <caption className="sr-only">{label}</caption>
        <thead>
          <tr>
            {HEAD.map((h, i) => (
              <th
                key={i}
                scope="col"
                className={`py-1 ${h.align} text-xs font-medium text-text-secondary`}
              >
                {h.label === "" ? <span className="sr-only">Trace</span> : h.label}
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
                <ScatterChart margin={{ top: 8, right: 12, bottom: 8, left: 4 }}>
                  <CartesianGrid stroke={GRID} />
                  <XAxis
                    type="number"
                    dataKey="x"
                    name="Maturity"
                    domain={["dataMin - 1", "dataMax + 1"]}
                    tick={AXIS}
                    tickFormatter={String}
                    padding={{ left: 20, right: 20 }}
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
          plotted ? (
            <DataTable
              caption="3Y DM by maturity"
              head={["Name", "Maturity", "3Y DM (bps)"]}
              rows={[
                ...issuer.map((p) => ["Issuer: " + p.name, String(p.x), fmtNum(p.y)]),
                ...others.map((p) => [p.name, String(p.x), fmtNum(p.y)]),
              ]}
            />
          ) : (
            <p className="py-2 text-sm text-text-secondary">
              Fewer than two priced points to plot.
            </p>
          )
        }
        footer={
          <div className="mt-2 border-t border-border-hairline pt-2">
            {rv.marketGap !== null && (
              <p className="flex items-center gap-1 text-sm text-text-secondary">
                {rv.marketGap}
                <TraceButton traceId={rv.traceId} label="Market data gap" />
              </p>
            )}
            {hasRows &&
              table(
                <>
                  {rv.indexRow !== null && line(rv.indexRow, "index", "", false)}
                  {rv.issuerRows.map((r, i) => line(r, "issuer", "bg-surface-selected", true, i))}
                  {peers.map((r, i) => line(r, "peer", "", true, rv.issuerRows.length + i))}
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
                  rv.valuationPeers.map((r, i) => line(r, "valuation", "", false, i)),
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
