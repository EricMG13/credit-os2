import { useState, type ReactNode } from "react";
import { exactDifference, readDecimal } from "@/utils/decimalText";
import { serviceText } from "../api";
import { IssuerNameLink } from "../IssuerNameLink";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { IssuerDetailsButton } from "./IssuerDetailsButton";
import { badge, fmtNum, numOf, safeUnit, traceBtn } from "./MaturityCovenantsCards";
import type { OnIss, OnTrc, Val } from "./MaturityCovenantsCards";
import { written } from "./MonitorLens";
import { FOCUS } from "./ScreenerControls";
import { WorkbenchBentoCard, WorkbenchBentoRow } from "./WorkbenchBentoCard";
import type { QueryRow } from "./workbenchTypes";

const C6 = { kind: "chart" as const, defaultSpan: 6 as const, minPlotWidth: 460 };
type CardId = "downside" | "recovery";
type Props = { rows: readonly QueryRow[]; onIssuer: OnIss; onTrace?: OnTrc };
type RecS = NonNullable<NonNullable<QueryRow["recovery"]>["scenarios"]>[string];
type DsRow = { row: QueryRow; db: NonNullable<QueryRow["downside"]>["dumbbells"][number] };
const BASE = ["Base", "Downside", "Severe"] as const;
const DOT = "absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full";
const PILL = `min-h-8 min-w-8 rounded-ds-sm border px-2.5 text-small font-medium ${FOCUS}`;
const P_ON = "border-success-edge bg-surface-selected text-pastel-blue-ink";
const P_OFF =
  "border-border-hairline bg-surface-card text-text-small-strong hover:bg-surface-subtle";
const VAL_R =
  "inline-flex min-w-0 flex-wrap items-center justify-end gap-2 font-medium text-text-primary";
const DS_G = "grid min-w-0 grid-cols-[minmax(5rem,1fr)_minmax(0,auto)] items-center gap-3";
const R_LI = "grid grid-cols-[minmax(8rem,12rem)_1fr_auto] items-center gap-3";
const R_TRK = "h-2.5 min-w-0 rounded-ds-full bg-surface-subtle";

const DS_SUB = "Stress shift from base scenario to downside shock";
const REC_SUB = "Independent 0%–100% recovery bars by debt class";
const R_BG = "relative h-5 min-w-0 rounded-ds-full bg-surface-subtle px-2";
const R_LN = "absolute top-1/2 h-0.5 -translate-y-1/2 bg-border-control";
const posOf = (raw: Val, min: number, max: number) => {
  const n = numOf(raw);
  return n === null
    ? null
    : max <= min
      ? 50
      : Math.max(0, Math.min(100, ((n - min) / (max - min)) * 100));
};
const dot = (c: string, p: number | null) =>
  p !== null && <span className={`${DOT} ${c}`} style={{ left: `${String(p)}%` }} />;
const pills = (l: string, xs: readonly string[], on: string, set: (v: string) => void) => (
  <div role="group" aria-label={l} className="flex flex-wrap gap-1.5">
    {xs.map((x) => (
      <button
        key={x}
        type="button"
        aria-pressed={on === x}
        onClick={set.bind(null, x)}
        className={`${PILL} ${on === x ? P_ON : P_OFF}`}
      >
        {serviceText(x)}
      </button>
    ))}
  </div>
);

function usePick(items: readonly string[], init = "") {
  const [v, set] = useState(init);
  return [items.includes(v) ? v : (items[0] ?? init), set] as const;
}
function collectScenarios(rows: readonly QueryRow[]) {
  const m = new Map<string, string>(BASE.map((s) => [s.toLowerCase(), s]));
  for (const r of rows)
    for (const k of Object.keys(r.recovery?.scenarios ?? {}))
      if (!m.has(k.toLowerCase())) m.set(k.toLowerCase(), k);
  return [...m.values()];
}
function renderRecClass(c: RecS["classes"][number], idx: number) {
  const pct = numOf(c.recovery_pct);
  const w = pct !== null ? Math.max(0, Math.min(100, pct)) : null;
  const bCls = `block h-full rounded-ds-full ${c.is_fulcrum ? "bg-chart-4" : "bg-chart-1"}`;
  const bar = w !== null && w > 0 && (
    <span className={bCls} style={{ width: `${String(w)}%`, minWidth: "2px" }} />
  );
  return (
    <li key={`${c.class_name}:${String(idx)}`} className={R_LI}>
      <span className="flex min-w-0 items-center gap-1.5 font-medium text-text-primary">
        <span className="truncate">{serviceText(c.class_name)}</span>
        {c.is_fulcrum && badge("warning", "Fulcrum")}
      </span>
      <span aria-hidden="true" className={R_TRK}>
        {bar}
      </span>
      <span className={VAL_R}>
        {fmtNum(c.recovery_pct, "%", "inline")}
        {c.recovery_pct == null && c.gap_reason && badge("gap", c.gap_reason)}
      </span>
    </li>
  );
}
const rowHead = (r: QueryRow, onIssuer: OnIss, right: ReactNode, extra?: ReactNode) => (
  <div className="flex flex-wrap items-center justify-between gap-2">
    <div className="flex flex-wrap items-center gap-2">
      <IssuerNameLink name={written(r.name)} folder={r.runFolder} />
      <IssuerDetailsButton
        name={written(r.name)}
        onOpen={(e) => {
          onIssuer(r.issuerKey ?? r.key, { target: e.currentTarget });
        }}
      />
      {extra}
    </div>
    {right}
  </div>
);
function railEl(bPos: number | null, dPos: number | null) {
  const span =
    bPos !== null && dPos !== null
      ? { left: `${String(Math.min(bPos, dPos))}%`, width: `${String(Math.abs(dPos - bPos))}%` }
      : null;
  return (
    <span aria-hidden="true" className={R_BG}>
      <span className="absolute inset-x-2 top-1/2 h-0.5 -translate-y-1/2 bg-border-hairline" />
      {span && <span className={R_LN} style={span} />}
      {dot("border-2 border-chart-2 bg-surface-card", bPos)}
      {dot("bg-chart-4", dPos)}
    </span>
  );
}

const scenName = (names: ReadonlyMap<string, string>, id: string) => names.get(id) || id;
const scenarioNames = (row: QueryRow) =>
  new Map((row.downside?.scenarios ?? []).map((s) => [s.scenario_id, s.name]));
const scenarioLabel = (names: ReadonlyMap<string, string>, db: DsRow["db"]) =>
  `${scenName(names, db.base_scenario)} → ${scenName(names, db.downside_scenario)}`;
function dsRowEl({ row, db }: DsRow, b: [number, number, string], onI: OnIss, onT?: OnTrc) {
  const scen = scenarioLabel(scenarioNames(row), db);
  const rHdr = (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-caption text-text-small-strong">{serviceText(scen)}</span>
      {traceBtn(row.traceId, `Trace ${written(row.name)}`, onT)}
    </div>
  );
  return (
    <li key={row.key} className="grid min-w-0 gap-1.5 py-2">
      {rowHead(row, onI, rHdr)}
      <div className={DS_G}>
        {railEl(posOf(db.base_value, b[0], b[1]), posOf(db.downside_value, b[0], b[1]))}
        <span className={VAL_R}>
          {fmtNum(db.base_value, b[2], "inline")} → {fmtNum(db.downside_value, b[2], "inline")}
          {db.gap_reason && badge("gap", db.gap_reason)}
        </span>
      </div>
    </li>
  );
}

const legDot = (c: string, l: string) => (
  <span className="inline-flex items-center gap-1.5">
    <span aria-hidden="true" className={`inline-block size-2.5 rounded-full ${c}`} />
    {l}
  </span>
);

const findScenario = (row: QueryRow, active: string) =>
  Object.entries(row.recovery?.scenarios ?? {}).find(
    ([k]) => k.toLowerCase() === active.toLowerCase(),
  )?.[1];
function downsideDelta(base: Val, down: Val, unit?: string) {
  if (base == null || down == null) return "–";
  const diff = exactDifference(String(down), String(base));
  if (diff == null) return "–";
  const dec = readDecimal(diff);
  return fmtNum(dec && dec.n > 0n ? `+${diff}` : diff, unit, "table");
}
function shockText(row: QueryRow, scenarioId: string) {
  const scenarios = row.downside?.scenarios ?? [];
  const key = (value: string) =>
    value
      .trim()
      .toLowerCase()
      .replace(/\s+[—–-]\s+/u, " — ");
  const id = key(scenarioId);
  if (!id) return "–";
  const exact = scenarios.find((s) => s.scenario_id === scenarioId);
  const ids = exact ? [exact] : scenarios.filter((s) => key(s.scenario_id) === id);
  const matches = ids.length
    ? ids
    : scenarios.filter((s) => key(s.name) === id || key(`${s.scenario_id} — ${s.name}`) === id);
  const sc = matches.length === 1 ? matches[0] : undefined;
  if (!sc) return "–";
  const parts = [
    sc.ebitda_decline && `EBITDA ${sc.ebitda_decline}`,
    sc.interest_increase && `Interest ${sc.interest_increase}`,
  ].filter(Boolean);
  return parts.length ? serviceText(parts.join(" · ")) : "–";
}

function BreakdownTable({
  label,
  headers,
  children,
}: {
  label: string;
  headers: readonly string[];
  children: ReactNode;
}) {
  return (
    <div className="border-t border-border-hairline pt-3">
      <div
        className="cs-cov-table-wrap w-full max-w-full overflow-x-auto"
        {...scrollRegion(true, label)}
      >
        <table className="cs-cov-table tabular-nums" aria-label={label}>
          <thead>
            <tr>
              {headers.map((col) => (
                <th key={col} scope="col">
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>{children}</tbody>
        </table>
      </div>
    </div>
  );
}
function recRowEl(row: QueryRow, active: string, onIssuer: OnIss, onTrace?: OnTrc) {
  const match = findScenario(row, active);
  const ful = match?.fulcrum_class || match?.classes.find((c) => c.is_fulcrum)?.class_name;
  const tr = traceBtn(row.traceId, `Trace ${written(row.name)} recovery`, onTrace);
  return (
    <div key={row.key} className="grid gap-2 py-2.5 first:pt-0 last:pb-0">
      {rowHead(row, onIssuer, tr, ful && badge("warning", `Fulcrum: ${ful}`))}
      {!match?.classes.length ? (
        <p className="text-small text-text-small-strong">Not supplied for {serviceText(active)}</p>
      ) : (
        <ul className="grid gap-2 text-small tabular-nums">{match.classes.map(renderRecClass)}</ul>
      )}
    </div>
  );
}

export function DownsideRecoveryRow({ rows, onIssuer, onTrace }: Props) {
  const [expanded, setExpanded] = useState<CardId | null>(null);
  const dsRows = rows.filter((r) =>
    r.downside?.dumbbells.some((d) => d.base_value != null || d.downside_value != null),
  );
  const metrics = [
    ...new Set(dsRows.flatMap((r) => (r.downside?.dumbbells ?? []).map((d) => d.metric))),
  ];
  const [activeMetric, setMetricChoice] = usePick(metrics);
  const recRows = rows.filter((r) =>
    Object.values(r.recovery?.scenarios ?? {}).some((s) => s.classes.length),
  );
  const scenarios = collectScenarios(recRows);
  const [activeScenario, setScenarioChoice] = usePick(scenarios, "Base");
  if (!dsRows.length && !recRows.length) return null;

  const dsItems = dsRows.flatMap((row) => {
    const db = row.downside?.dumbbells.find((d) => d.metric === activeMetric);
    return db ? [{ row, db }] : [];
  });
  const nums = dsItems
    .flatMap(({ db }) => [numOf(db.base_value), numOf(db.downside_value)])
    .filter((n): n is number => n !== null);
  const [lo, hi] = [nums.length ? Math.min(...nums) : 0, nums.length ? Math.max(...nums) : 1];
  const unit = safeUnit(/\(([^)]+)\)\s*$/.exec(activeMetric)?.[1]);
  const bnd: [number, number, string] = lo === hi ? [lo - 1, hi + 1, unit] : [lo, hi, unit];
  const tog = (id: CardId) => () => {
    setExpanded((c) => (c === id ? null : id));
  };
  const c6 = (id: CardId, title: string, subtitle: string, act: ReactNode, b: ReactNode) => (
    <WorkbenchBentoCard
      {...C6}
      {...{ title, subtitle, headerActions: act }}
      expandRevealsDetail
      expanded={expanded === id}
      onToggleExpand={tog(id)}
    >
      {b}
    </WorkbenchBentoCard>
  );
  const dsBody = (
    <div className="grid min-w-0 gap-3">
      <div className="flex flex-wrap items-center gap-4 text-caption text-text-small-strong">
        {legDot("border-2 border-chart-2 bg-surface-card", "Base")}
        {legDot("bg-chart-4", "Downside")}
      </div>
      <ul className="divide-y divide-border-hairline text-small tabular-nums">
        {dsItems.map((it) => dsRowEl(it, bnd, onIssuer, onTrace))}
      </ul>
      {expanded === "downside" && (
        <BreakdownTable
          label="Downside scenario breakdown"
          headers={["Issuer", "Metric", "Scenario", "Shocks", "Base", "Downside", "Δ"]}
        >
          {dsRows.flatMap((row) => {
            const nm = scenarioNames(row);
            return (row.downside?.dumbbells ?? []).map((db, idx) => {
              const mUnit = /\(([^)]+)\)\s*$/.exec(db.metric)?.[1];
              const scen = scenarioLabel(nm, db);
              return (
                <tr key={`${row.key}-${db.metric}-${String(idx)}`}>
                  <th scope="row">{written(row.name)}</th>
                  <td>{serviceText(db.metric)}</td>
                  <td>{serviceText(scen)}</td>
                  <td>{shockText(row, db.downside_scenario)}</td>
                  <td>{fmtNum(db.base_value, mUnit, "table")}</td>
                  <td>{fmtNum(db.downside_value, mUnit, "table")}</td>
                  <td>
                    {db.gap_reason
                      ? badge("gap", db.gap_reason)
                      : downsideDelta(db.base_value, db.downside_value, mUnit)}
                  </td>
                </tr>
              );
            });
          })}
        </BreakdownTable>
      )}
    </div>
  );
  const hasRecAmounts = recRows.some((r) =>
    Object.values(r.recovery?.scenarios ?? {}).some((s) =>
      s.classes.some((c) => c.claim != null || c.recovery_amount != null),
    ),
  );
  const recHeaders = hasRecAmounts
    ? ["Issuer", "Scenario", "Debt class", "Fulcrum", "Claim", "Recovery", "Recovery %"]
    : ["Issuer", "Scenario", "Debt class", "Fulcrum", "Recovery %"];
  const recBody = (
    <div className="grid min-w-0 gap-3">
      <div className="divide-y divide-border-hairline">
        {recRows.map((r) => recRowEl(r, activeScenario, onIssuer, onTrace))}
      </div>
      {expanded === "recovery" && (
        <BreakdownTable label="Recovery scenario breakdown" headers={recHeaders}>
          {recRows.flatMap((row) =>
            scenarios.flatMap((scen) => {
              const match = findScenario(row, scen);
              if (!match?.classes.length) return [];
              return match.classes.map((c, idx) => {
                const fulcrum =
                  c.is_fulcrum || match.fulcrum_class?.toLowerCase() === c.class_name.toLowerCase();
                return (
                  <tr key={`${row.key}-${scen}-${c.class_name}-${String(idx)}`}>
                    <th scope="row">{written(row.name)}</th>
                    <td>{serviceText(scen)}</td>
                    <td>{serviceText(c.class_name)}</td>
                    <td>{fulcrum ? badge("warning", "Fulcrum") : "–"}</td>
                    {hasRecAmounts && <td>{fmtNum(c.claim, c.unit, "table")}</td>}
                    {hasRecAmounts && <td>{fmtNum(c.recovery_amount, c.unit, "table")}</td>}
                    <td>
                      {c.recovery_pct == null && c.gap_reason
                        ? badge("gap", c.gap_reason)
                        : fmtNum(c.recovery_pct, "%", "table")}
                    </td>
                  </tr>
                );
              });
            }),
          )}
        </BreakdownTable>
      )}
    </div>
  );
  const dsAct =
    metrics.length > 1
      ? pills("Downside metric", metrics, activeMetric, setMetricChoice)
      : undefined;
  const dsSubtitle = metrics.length === 1 && activeMetric ? activeMetric : DS_SUB;
  const recAct = pills("Recovery scenario", scenarios, activeScenario, setScenarioChoice);
  return (
    <WorkbenchBentoRow>
      {dsRows.length > 0 && c6("downside", "Base → Downside", dsSubtitle, dsAct, dsBody)}
      {recRows.length > 0 && c6("recovery", "Recovery by scenario", REC_SUB, recAct, recBody)}
    </WorkbenchBentoRow>
  );
}
