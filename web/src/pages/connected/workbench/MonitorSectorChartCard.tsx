import { useState, type ReactNode } from "react";
import { Chip } from "@/components/kit/Chip";
import { displayNumber, fractionUnit } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { dec, stats } from "../coverage/coverageMath";
import { useWidth } from "../coverage/useWidth";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { WorkbenchBentoCard } from "./WorkbenchBentoCard";
import { isEligibleRun, monitorSector } from "./workbenchApi";
import { MonitorTrace } from "./IssuerInspector";
import type { QueryPayload, QueryRow, TraceAction } from "./workbenchTypes";

type ModeId = "net_lev" | "ebitda_margin" | "market_1m";
type Item = { v: string | null; u: string; c: string; k: string | null };
const MODES = [
  ["net_lev", "Median Net Leverage (×)", "x"],
  ["ebitda_margin", "Median EBITDA Margin (%)", "%"],
  ["market_1m", "Market Δ1M Price (pts)", "pts"],
] as const;
const M = "text-text-small-strong";
const PLOT_COLUMNS =
  "grid grid-cols-[minmax(5rem,1.2fr)_minmax(3rem,1.4fr)_auto_auto] gap-x-3";
export const fmtGrid = (v: string | number | null | undefined, u: string) =>
  serviceText(displayNumber(v == null ? null : String(v), u, "grid"));
export const rowCcy = (r: QueryRow) =>
  String(r.rv?.Currency ?? r.rv?.currency ?? r.currency ?? "")
    .trim()
    .toUpperCase();
const shift2 = (d: string) => {
  const [s, b] = d.startsWith("-") ? ["-", d.slice(1)] : ["", d];
  const [w = "0", f = ""] = b.split(".");
  return dec(`${s}${w}${f.padEnd(2, "0").slice(0, 2)}${f.slice(2) ? `.${f.slice(2)}` : ""}`);
};
const RATIO_KEYS = new Map([
  ["net_debt_to_ebitda", ["net_lev", "net_leverage"]],
  ["total_debt_to_ebitda", ["gross_lev", "gross_leverage"]],
  ["ebitda_to_cash_interest", ["int_cov", "interest_cover"]],
]);
const dottedRatio = (key: string) => `cp1.ratio.${key}` as const;
export function readRatio(
  r: QueryRow,
  p: string | null,
  ks: readonly string[],
  exp: "x" | "%",
): Item | null {
  const [written = "", ...others] = ks;
  const [metric = written, ...aliases] = RATIO_KEYS.get(written) ?? [written, ...others];
  const keys = [written, metric, ...aliases];
  const top = !p
    ? [metric, written, ...aliases].map(dottedRatio).find((key) => Object.hasOwn(r, key))
    : undefined;
  const period = p ?? "null";
  const fallback = p ? r.cp1?.ratios?.[p] : r.cp1?.ratio;
  const src = r.ratios && Object.hasOwn(r.ratios, period) ? r.ratios[period] : fallback;
  const nested = src && keys.find((key) => Object.hasOwn(src, key));
  const c = top ? r[top] : nested ? src[nested] : undefined;
  const grain = c?.cohort_key;
  if (!c?.value || grain?.length !== 5 || !grain.every((part) => part?.trim())) return null;
  const parts = p ? p.split(":") : null;
  if (parts && (parts.length !== 2 || grain[0] !== parts[0] || grain[1] !== parts[1])) return null;
  const [raw, u] = [c.value.trim(), (c.unit ?? "").trim().toLowerCase()];
  const f = exp === "%" && fractionUnit(u);
  const d = dec(exp === "%" ? raw.replace(/%$/, "") : raw);
  const v = d === null ? null : f ? shift2(d) : !u || u === exp ? d : null;
  return { v, u: f ? "%" : u || exp, c: grain[4] ?? "", k: JSON.stringify(grain) };
}
export function cohortMedian(xs: readonly Item[], u: string) {
  const uq = (fn: (x: Item) => string | null) => new Set(xs.map(fn)).size > 1;
  const ks = xs.flatMap((x) => (x.k ? [x.k] : []));
  const mixK = new Set(ks).size > 1 || (ks.length > 0 && ks.length < xs.length);
  const bad = xs.length < 3 || uq((x) => x.u) || uq((x) => x.c) || mixK || xs.some((x) => !x.v);
  const s = bad ? null : stats(xs.flatMap((x) => (x.v ? [x.v] : [])));
  return {
    count: xs.length,
    median: s?.median ?? null,
    display: s ? displayNumber(s.median, u, "grid") : "–",
    minDisplay: s ? displayNumber(s.min, u, "grid") : "–",
    maxDisplay: s ? displayNumber(s.max, u, "grid") : "–",
  };
}
export function historyAvailability(
  history?: { historyRetained?: boolean | null; snapshotCount?: number | null } | null,
) {
  if (history?.historyRetained === false) return "Retain RV history is off";
  return history?.historyRetained === true
    ? "No stored RV history yet"
    : "Stored RV history is unavailable";
}

export function WorkbenchTable(p: {
  label: string;
  headers: readonly string[];
  rows?: readonly (readonly ReactNode[])[];
  wrapText?: boolean;
  children?: ReactNode;
}) {
  const wrap = p.wrapText ? "[&_td]:wrap-anywhere [&_td]:whitespace-normal" : "";
  return (
    <div className="cs-cov-table-wrap" {...scrollRegion(true, p.label)}>
      <table className={`cs-cov-table tabular-nums ${wrap}`} aria-label={p.label}>
        <thead>
          <tr>
            {p.headers.map((h) => (
              <th key={h} scope="col">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {p.rows?.map(([h, ...cs], i) => (
            <tr key={i}>
              <th scope="row">{h}</th>
              {cs.map((v, j) => (
                <td key={j}>{v}</td>
              ))}
            </tr>
          )) ?? p.children}
        </tbody>
      </table>
    </div>
  );
}
export function Chips<T extends string>(p: {
  label: string;
  items: readonly (readonly [T, string, ...unknown[]])[];
  v: T;
  set: (v: T) => void;
}) {
  return (
    <div role="group" aria-label={p.label} className="flex flex-wrap gap-2">
      {p.items.map(([id, t]) => (
        <Chip key={id} pressed={p.v === id} onPress={p.set.bind(null, id)}>
          {t}
        </Chip>
      ))}
    </div>
  );
}
function readItem(r: QueryRow, p: string | null, mode: ModeId): Item | null {
  if (mode !== "market_1m") {
    const [ks, u] =
      mode === "net_lev" ? [["net_debt_to_ebitda", "net_leverage"], "x"] : [["ebitda_margin"], "%"];
    return readRatio(r, p, ks, u as "x" | "%");
  }
  const v = r.rv?.["Δ1M"] == null ? null : dec(String(r.rv["Δ1M"]).trim());
  return v === null ? null : { v, u: "pts", c: rowCcy(r), k: null };
}
function barEl(mid: string | null, max: number, neg: boolean) {
  const n = mid === null ? NaN : Number(mid);
  if (!Number.isFinite(n)) return null;
  if (n === 0) return <span className="w-0" style={{ width: "0%" }} />;
  const pct = (Math.abs(n) / max) * (neg ? 50 : 100);
  const st = { left: `${String(!neg ? 0 : n < 0 ? 50 - pct : 50)}%`, width: `${String(pct)}%` };
  return (
    <span
      className={`absolute top-0 h-full rounded-full ${n < 0 ? "bg-chart-4" : "bg-chart-1"}`}
      style={st}
    />
  );
}
export function MonitorSectorChartCard(
  p: Record<"rvLoaded" | "expanded", boolean> & {
    rows: readonly QueryRow[];
    periodKey: string | null;
    monitor?: QueryPayload["monitor"];
    onTrace?: TraceAction;
    onToggleExpand: () => void;
  },
) {
  const [mode, setMode] = useState<ModeId>("net_lev");
  const [plotRef, plotWidth] = useWidth<HTMLDivElement>(460);
  const modes = p.rvLoaded ? MODES : MODES.slice(0, 2);
  const active: ModeId = !p.rvLoaded && mode === "market_1m" ? "net_lev" : mode;
  const [, label, unit] = MODES.find((m) => m[0] === active) ?? MODES[0];
  const eligible = p.rows.filter(isEligibleRun);
  const g = new Map<string, Item[]>();
  const groups = p.monitor?.sectors;
  for (const r of groups && !p.expanded ? [] : eligible) {
    const k = monitorSector(r, p.rvLoaded);
    const it = readItem(r, p.periodKey, active);
    const list = g.get(k) ?? [];
    g.set(k, list);
    if (it) list.push(it);
  }
  const items = (
    groups
      ? groups.map(({ sector, medians }) => {
          const cell = medians[active];
          const count = cell?.count ?? 0;
          const rowStats = p.expanded ? cohortMedian(g.get(sector) ?? [], unit) : null;
          const matched =
            rowStats?.count === count &&
            rowStats.median !== null &&
            rowStats.median === dec(String(cell?.value).trim());
          return {
            sector,
            count,
            median: cell?.value == null ? null : String(cell.value),
            display: fmtGrid(cell?.value, unit),
            minDisplay: matched ? rowStats.minDisplay : "–",
            maxDisplay: matched ? rowStats.maxDisplay : "–",
            traceId: cell?.traceId,
          };
        })
      : [...g.entries()].map(([sector, values]) => ({
          sector,
          ...cohortMedian(values, unit),
          traceId: undefined,
        }))
  ).sort(({ sector: a }, { sector: b }) =>
    a === "Unclassified" ? 1 : b === "Unclassified" ? -1 : a.localeCompare(b),
  );
  const noSec = !p.rows.some((r) => r.taxonomy?.l1?.trim() || r.runSector?.trim());
  const hasId = (id: ModeId) =>
    groups
      ? groups.some(({ medians }) => (medians[id]?.count ?? 0) > 0)
      : eligible.some((r) => readItem(r, p.periodKey, id)?.v != null);
  if ((noSec && items.every((i) => !i.median)) || !modes.some(([id]) => hasId(id))) return null;

  const nums = items.flatMap((i) => (i.median ? [Number(i.median)] : [])).filter(Number.isFinite);
  const neg = nums.some((v) => v < 0);
  const maxMag = Math.max(0, ...nums.map(Math.abs));
  const excl = p.monitor?.excludedCount ?? p.rows.length - eligible.length;
  const n1 = !p.rvLoaded && "Grouped by run sector";
  const n2 = excl > 0 && `${String(excl)} unverified or preview excluded`;
  const note = [n1, n2].filter(Boolean).join(" · ");
  const trace = (sector: string, id?: string, detail = "") => (
    <MonitorTrace id={id} label={`${serviceText(sector)} ${label}${detail}`} onTrace={p.onTrace} />
  );
  const lis = items.map(({ sector, count, median: mid, display, traceId }) => (
    <li key={sector} className="col-span-full grid grid-cols-subgrid items-center py-1.5">
      <span className="font-medium wrap-anywhere text-text-primary">{serviceText(sector)}</span>
      <span aria-hidden="true" className="relative h-2 rounded-full bg-surface-subtle">
        {barEl(mid, maxMag, neg)}
        {neg && <span className="absolute inset-y-0 left-1/2 w-px bg-text-small-strong" />}
      </span>
      <span className={`flex items-center justify-end gap-1.5 text-right ${mid ? "" : M}`}>
        {mid ? serviceText(display) : "–"}
        {mid && trace(sector, traceId)}
      </span>
      <span className={`min-w-14 text-right text-caption ${M}`}>
        {`n = ${String(count)}${count < 3 ? " (< 3)" : ""}`}
      </span>
    </li>
  ));
  return (
    <WorkbenchBentoCard
      title="Sector fundamentals"
      subtitle="At least 3 comparable issuers per metric"
      kind="chart"
      expandRevealsDetail
      expanded={p.expanded}
      onToggleExpand={p.onToggleExpand}
    >
      <div className="grid gap-3">
        <Chips label="Sector metric" items={modes} v={active} set={setMode} />
        {note && <p className={`text-caption ${M}`}>{note}</p>}
        <div ref={plotRef} data-plot-width={plotWidth}>
          {neg && <p className={`text-caption ${M}`}>Zero baseline</p>}
          <ul className={`${PLOT_COLUMNS} divide-y divide-border-hairline text-small tabular-nums`}>
            {lis}
          </ul>
        </div>
        {p.expanded && (
          <div className="border-t border-border-hairline pt-3">
            <WorkbenchTable
              label="Sector dispersion"
              headers={["Sector", "n", "Min", "Median", "Max"]}
              rows={items.map((item) => [
                serviceText(item.sector),
                String(item.count),
                serviceText(item.minDisplay),
                item.median ? (
                  <span key="med" className="inline-flex items-center gap-1">
                    {serviceText(item.display)}
                    {trace(item.sector, item.traceId, " dispersion median")}
                  </span>
                ) : (
                  "–"
                ),
                serviceText(item.maxDisplay),
              ])}
            />
          </div>
        )}
      </div>
    </WorkbenchBentoCard>
  );
}
