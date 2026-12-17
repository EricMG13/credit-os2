// Relative value for loans and bonds: 3Y DM against maturity, then the issuer's lines beside the
// index and the selected peers. Valuation peers are a separate table.
import { useContext, type Dispatch, type ReactNode, type SetStateAction } from "react";
import {
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  computeEffectiveMid,
  resetRvQuoteOverride,
  resolveField,
  resolveRvQuote,
  rvFieldKey,
  rvLegacyMeta,
  setRvQuoteOverride,
  type ResolvedField,
  type RvField,
  type RvGroup,
  type RvLegacyMeta,
} from "../engines/editableFields";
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
import { bindField, EditableText } from "./EditableField";
import { orDash } from "./Panel";
import { TraceButton, TraceContext } from "./TraceButton";

type Row = SnapshotPayload["relativeValue"]["peerRows"][number];
const MATURITY_AXIS = "Maturity";
const SPREAD_AXIS = "3Y DM (bps)";
const ISSUER_MARK = "diamond";
const PEER_MARK = "circle";
const SHOWN = 10;
const SLOTS = ["Ratings", "Maturity", "Margin", "3Y DM"] as const;
const SLOT_META: Record<(typeof SLOTS)[number], readonly [RvField, string]> = {
  Ratings: ["ratings", "w-20"],
  Maturity: ["maturity", "w-24"],
  Margin: ["margin", "w-20"],
  "3Y DM": ["dm3y", "w-20"],
};
const HEAD = [
  { label: "Name", align: "pr-2 text-left" },
  ...SLOTS.map((label) => ({ label, align: "px-2 text-left" })),
  { label: "Mid", align: "px-2 text-right" },
  { label: "Bid", align: "px-2 text-left" },
  { label: "Ask", align: "px-2 text-left" },
  { label: "", align: "pl-2 text-left" },
] as const;

// The RV extract writes `31-Mar-31`; the two-year pivot matches the builder's `%y` (68).
const yearOf = (maturity: string | null): number | null => {
  const text = maturity ?? "";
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

function points(
  inputs: Readonly<Record<string, string>>,
  rows: readonly Row[],
  group: "issuer" | "peer",
) {
  const val = (i: number, f: RvField, base: string | null) =>
    resolveField(inputs, rvFieldKey(group, i, f), base).effective;
  return rows.flatMap((row, i) => {
    const x = yearOf(val(i, "maturity", figure(row, "Maturity")));
    const y = parseNum(val(i, "dm3y", figure(row, "3Y DM")));
    return x === null || y === null ? [] : [{ x, y, name: orDash(val(i, "name", row.name)) }];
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
  const issuer = points(analyst.inputs, rv.issuerRows, "issuer");
  const others = points(analyst.inputs, peers, "peer");
  const plotted = issuer.length + others.length >= 2;
  const edit = mode === "edit";
  const heads = edit ? HEAD : HEAD.slice(0, -1);
  const patchInputs = (fn: (i: AnalystState["inputs"]) => Record<string, string>) => {
    setAnalyst((s) => ({ ...s, inputs: fn(s.inputs) }));
  };
  const quoteBox = (
    row: Row,
    group: RvGroup,
    index: number,
    side: "bid" | "ask",
    field: ResolvedField,
    legacy: RvLegacyMeta | null,
  ) => (
    <EditableText
      label={`${side === "bid" ? "Bid" : "Ask"} ${row.name}`}
      mode={mode}
      inputClassName="w-20"
      field={field}
      onChange={(next) => {
        patchInputs((i) => setRvQuoteOverride(i, group, index, side, next, row[side], legacy));
      }}
      onReset={() => {
        patchInputs((i) => resetRvQuoteOverride(i, group, index, side, legacy));
      }}
    />
  );
  const line = (row: Row, group: RvGroup, className: string, index = 0, legacyIndex?: number) => {
    const legacy = legacyIndex === undefined ? null : rvLegacyMeta(row, legacyIndex);
    const bid = resolveRvQuote(analyst.inputs, group, index, "bid", row.bid, legacy);
    const ask = resolveRvQuote(analyst.inputs, group, index, "ask", row.ask, legacy);
    const quoteOverridden = bid.overridden || ask.overridden;
    const mid = computeEffectiveMid(bid.effective, ask.effective, row.mid, quoteOverridden);
    const baselineComputed =
      !quoteOverridden && mid.mid !== null && traceById[row.traceId]?.kind === "computed";
    const quoteSource =
      bid.overridden && ask.overridden
        ? "analyst quotes"
        : bid.overridden
          ? "analyst bid and run ask"
          : "run bid and analyst ask";
    const term = (labelPrefix: string, f: RvField, width: string, baseline: string | null) => (
      <EditableText
        label={`${labelPrefix} ${row.name}`}
        mode={mode}
        inputClassName={width}
        {...bindField(analyst.inputs, setAnalyst, rvFieldKey(group, index, f), baseline)}
      />
    );
    return (
      <tr
        key={`${group}:${row.traceId}:${String(index)}`}
        className={`border-t border-border-hairline ${className}`}
      >
        <th scope="row" className="py-1 pr-2 text-left font-normal">
          {term("Name", "name", "w-36", row.name)}
        </th>
        {SLOTS.map((slot) => (
          <td key={slot} className="px-2">
            {term(slot, SLOT_META[slot][0], SLOT_META[slot][1], figure(row, slot))}
          </td>
        ))}
        <td
          className={`px-2 text-right tabular-nums ${mid.computed ? "text-pastel-amber-ink" : ""}`}
        >
          {orDash(mid.mid)}
          {mid.computed && <span className="ml-1 text-xs">computed from {quoteSource}</span>}
          {baselineComputed && <span className="ml-1 text-xs text-text-secondary">computed</span>}
        </td>
        <td className="px-2">{quoteBox(row, group, index, "bid", bid, legacy)}</td>
        <td className="px-2">{quoteBox(row, group, index, "ask", ask, legacy)}</td>
        {edit && (
          <td className="pl-2">
            <TraceButton
              traceId={row.traceId}
              label={quoteOverridden ? `${row.name} run baseline` : row.name}
            />
          </td>
        )}
      </tr>
    );
  };
  const hasRows = rv.indexRow !== null || rv.issuerRows.length > 0 || peers.length > 0;
  const table = (rows: ReactNode, label: string) => (
    <ScrollRegion label={label}>
      <table className="w-full text-sm text-text-primary">
        <caption className="sr-only">{label}</caption>
        <thead>
          <tr>
            {heads.map((h, i) => (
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
                    name={MATURITY_AXIS}
                    domain={["dataMin - 1", "dataMax + 1"]}
                    tick={AXIS}
                    tickFormatter={String}
                    padding={{ left: 20, right: 20 }}
                    height={44}
                    label={{ value: MATURITY_AXIS, position: "insideBottom", offset: 4, ...AXIS }}
                  />
                  <YAxis
                    type="number"
                    dataKey="y"
                    name={SPREAD_AXIS}
                    tick={AXIS}
                    width={64}
                    label={{
                      value: SPREAD_AXIS,
                      angle: -90,
                      position: "insideLeft",
                      offset: 10,
                      textAnchor: "middle",
                      ...AXIS,
                    }}
                  />
                  <Tooltip />
                  <Legend
                    verticalAlign="top"
                    iconSize={12}
                    formatter={(name: string) => (
                      <span className="text-xs text-text-secondary">{name}</span>
                    )}
                  />
                  <Scatter
                    name="Issuer"
                    data={issuer}
                    fill="var(--color-chart-1)"
                    shape={ISSUER_MARK}
                    legendType={ISSUER_MARK}
                    isAnimationActive={false}
                  />
                  <Scatter
                    name="Peers"
                    data={others}
                    fill="var(--color-chart-2)"
                    shape={PEER_MARK}
                    legendType={PEER_MARK}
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
              head={["Name", MATURITY_AXIS, SPREAD_AXIS]}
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
                  {rv.indexRow !== null && line(rv.indexRow, "index", "")}
                  {rv.issuerRows.map((r, i) => line(r, "issuer", "bg-surface-selected", i, i))}
                  {peers.map((r, i) => line(r, "peer", "", i, rv.issuerRows.length + i))}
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
                  rv.valuationPeers.map((r, i) => line(r, "valuation", "", i)),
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
