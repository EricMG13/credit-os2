import { useState, type ReactNode } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Chip } from "@/components/kit/Chip";
import { displayNumber, fractionUnit } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { dec, median } from "../coverage/coverageMath";
import { useWidth } from "../coverage/useWidth";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { WorkbenchBentoCard } from "./WorkbenchBentoCard";
import { isEligibleRun } from "./workbenchApi";
import type { QueryRow } from "./workbenchTypes";

type ModeId = "net_lev" | "ebitda_margin" | "market_1m";
const MODES = [
  { id: "net_lev", label: "Median Net Leverage (×)", unit: "x" },
  { id: "ebitda_margin", label: "Median EBITDA Margin (%)", unit: "%" },
  { id: "market_1m", label: "Market Δ1M Price (pts)", unit: "pts" },
] as const;
export const ratioCell = (r: QueryRow, p: string | null, keys: readonly string[]) =>
  keys.map((k) => (p ? (r.ratios?.[p] ?? r.cp1?.ratios[p]) : r.cp1?.ratio)?.[k]).find(Boolean);
export function cohortMedian(values: readonly string[], unit: string) {
  const m = values.length < 3 ? null : median(values);
  return { count: values.length, median: m, display: m ? displayNumber(m, unit, "grid") : "–" };
}
export function WorkbenchTable(p: {
  label: string;
  headers: readonly string[];
  children: ReactNode;
}) {
  const ths = p.headers.map((h) => (
    <th key={h} scope="col">
      {h}
    </th>
  ));
  return (
    <div className="cs-cov-table-wrap" {...scrollRegion(true, p.label)}>
      <table className="cs-cov-table tabular-nums" aria-label={p.label}>
        <thead>
          <tr>{ths}</tr>
        </thead>
        <tbody>{p.children}</tbody>
      </table>
    </div>
  );
}
function readVal(r: QueryRow, p: string | null, mode: ModeId): string | null {
  if (mode === "market_1m") return r.rv?.["Δ1M"] == null ? null : dec(String(r.rv["Δ1M"]).trim());
  const c = ratioCell(
    r,
    p,
    mode === "net_lev" ? ["net_debt_to_ebitda", "net_leverage"] : ["ebitda_margin"],
  );
  if (!c?.value) return null;
  const raw = c.value.trim();
  if (mode === "net_lev") return !c.unit || c.unit.toLowerCase() === "x" ? dec(raw) : null;
  if (fractionUnit(c.unit)) {
    const n = Number(dec(raw));
    return Number.isFinite(n) ? dec(String(n * 100)) : null;
  }
  return !c.unit || c.unit === "%" ? dec(raw.replace(/%$/, "")) : null;
}
const bCls = (neg: boolean) =>
  `absolute top-0 h-full rounded-full ${neg ? "bg-error-mark" : "bg-text-link"}`;
function barProps(mid: string | null, max: number, neg: boolean) {
  if (mid === null) return null;
  const n = Number(mid);
  const pct = Math.min(100, Math.max(4, Math.round((Math.abs(n) / max) * (neg ? 50 : 100))));
  const style = { left: `${String(!neg ? 0 : n < 0 ? 50 - pct : 50)}%`, width: `${String(pct)}%` };
  return <span className={bCls(n < 0)} style={style} />;
}
const LI =
  "grid grid-cols-[minmax(7rem,1.2fr)_minmax(6rem,1.4fr)_auto_auto] items-center gap-3 py-1.5";

export function MonitorSectorChartCard(p: {
  rows: readonly QueryRow[];
  periodKey: string | null;
  rvLoaded: boolean;
  expanded: boolean;
  onToggleExpand: () => void;
}) {
  const [mode, setMode] = useState<ModeId>("net_lev");
  const [plotRef, plotWidth] = useWidth<HTMLDivElement>(460);
  const active: ModeId = !p.rvLoaded && mode === "market_1m" ? "net_lev" : mode;
  const { label, unit } = MODES.find((m) => m.id === active) ?? MODES[0];
  const eligible = p.rows.filter(isEligibleRun);
  const grouped = new Map<string, string[]>();
  for (const row of eligible) {
    const l1 = row.taxonomy?.l1?.trim();
    const sec =
      (p.rvLoaded && l1 && l1 !== "Unclassified" ? l1 : null) ||
      row.runSector?.trim() ||
      "Unclassified";
    const val = readVal(row, p.periodKey, active);
    grouped.set(sec, [...(grouped.get(sec) ?? []), ...(val === null ? [] : [val])]);
  }
  const items = [...grouped.entries()]
    .sort(([a], [b]) => (a === "Unclassified" ? 1 : b === "Unclassified" ? -1 : a.localeCompare(b)))
    .map(([sector, values]) => ({ sector, ...cohortMedian(values, unit) }));
  if (
    !p.rows.some((r) => r.taxonomy?.l1?.trim() || r.runSector?.trim()) &&
    items.every((i) => i.median === null)
  )
    return null;
  const nums = items.flatMap((i) =>
    i.median && Number.isFinite(Number(i.median)) ? [Number(i.median)] : [],
  );
  const [hasNeg, maxMag, excl] = [
    nums.some((v) => v < 0),
    Math.max(1, ...nums.map(Math.abs)),
    p.rows.length - eligible.length,
  ];
  const note = [
    !p.rvLoaded && "RV Book not loaded — grouped by run sector",
    excl > 0 && `${String(excl)} unverified or preview excluded`,
  ]
    .filter(Boolean)
    .join(" · ");
  const rowsEl = items.map(({ sector, count, median: mid, display }) => (
    <li key={sector} className={LI}>
      <span className="font-medium text-text-primary">{serviceText(sector)}</span>
      <span aria-hidden="true" className="relative h-2 rounded-full bg-surface-subtle">
        {barProps(mid, maxMag, hasNeg)}
      </span>
      <span className="flex items-center justify-end gap-1.5 text-right">
        {mid !== null ? (
          <>
            {serviceText(display)} <Badge size="sm">computed</Badge>
          </>
        ) : (
          <span className="text-text-secondary">–</span>
        )}
      </span>
      <span className="min-w-14 text-right text-caption text-text-secondary">{`n = ${String(count)}${count < 3 ? " (< 3)" : ""}`}</span>
    </li>
  ));

  return (
    <WorkbenchBentoCard
      title="Sector fundamentals"
      subtitle={`${label} · n ≥ 3 computed`}
      kind="chart"
      expanded={p.expanded}
      onToggleExpand={p.onToggleExpand}
    >
      <div className="grid gap-3">
        <div role="group" aria-label="Sector metric" className="flex flex-wrap gap-2">
          {(p.rvLoaded ? MODES : MODES.slice(0, 2)).map((m) => (
            <Chip key={m.id} pressed={active === m.id} onPress={setMode.bind(null, m.id)}>
              {m.label}
            </Chip>
          ))}
        </div>
        {note && <p className="text-caption text-text-secondary">{note}</p>}
        <div ref={plotRef} data-plot-width={plotWidth}>
          <ul className="divide-y divide-border-hairline text-small tabular-nums">{rowsEl}</ul>
        </div>
      </div>
    </WorkbenchBentoCard>
  );
}
