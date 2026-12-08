import { useEffect, useRef, useState, type ReactNode } from "react";
import { Dialog, DialogTrigger, Popover } from "react-aria-components";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { decimalText, readDecimal, tenTo } from "@/utils/decimalText";
import { displayNumber, type NumberContext } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { IssuerNameLink } from "../IssuerNameLink";
import { IssuerDetailsButton } from "./IssuerDetailsButton";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { written } from "./MonitorLens";
import { WorkbenchBentoCard, WorkbenchBentoRow } from "./WorkbenchBentoCard";
import type { LocalTrace, QueryRow, TraceOperand } from "./workbenchTypes";

export type Val = string | number | null | undefined;
export type OnIss = (k: string, e: { target: Element }) => void;
export type OnTrc = (id: string, e: { target: Element }, localTrace?: LocalTrace) => void;
type Props = { rows: readonly QueryRow[]; onIssuer: OnIss; onTrace?: OnTrc };
type CovTest = NonNullable<NonNullable<QueryRow["covenants"]>["tests"]>[number];
type Decimal = NonNullable<ReturnType<typeof readDecimal>>;
type Slot = { year: number; amounts: Decimal[]; gaps: string[]; operands: TraceOperand[] };
const noop = () => {};
const CCY: Record<string, string> = { US$: "USD", $: "USD", "€": "EUR", "£": "GBP", "¥": "JPY" };
const SC: Record<string, string> = { m: "millions", b: "billions", k: "thousands", t: "thousands" };
const U_RE = /^(US\$|[A-Z]{3}|[$€£¥])\s*(millions?|m|billions?|bn|b|thousands?|k)?$/i;
const MAT_HDR = "Issuer|Total liquidity|24M liquidity coverage|Schedule note|Trace";
const COV_HDR =
  "Issuer|Test|Direction|Threshold|Current|Headroom|Reported leverage|Waiver / Date|Trace";
const INL = "inline-flex flex-wrap items-center gap-1.5";
const WRAP = "whitespace-normal!";
const M_BAR = "block h-full rounded-ds-full bg-chart-1";
const M_LIM = "absolute -inset-y-0.5 border-l-2 border-border-strong";
const C_TRK = "flex h-24 w-10 items-end overflow-hidden rounded-ds-sm bg-surface-subtle";
const C_BAR = "block w-full rounded-ds-sm bg-chart-1";
const C_X =
  "w-full border-t border-border-hairline pt-1 text-center font-medium text-text-small-strong";

export const numOf = (v: Val) =>
  v == null || String(v).trim() === "" ? null : Number.isFinite(Number(v)) ? Number(v) : null;
function canonicalUnit(raw?: string | null) {
  const m = U_RE.exec((raw ?? "").trim().replace(/\s+/g, " "));
  if (!m?.[1]) return raw?.trim() || "Unspecified unit";
  const ccy = CCY[m[1].toUpperCase()] ?? m[1].toUpperCase();
  const sc = m[2] ? SC[m[2].charAt(0).toLowerCase()] : "";
  return sc ? `${ccy} ${sc}` : ccy;
}
export function safeUnit(raw?: string | null) {
  const s = (raw ?? "").trim();
  if (/^[x×]$/i.test(s)) return "x";
  if (/^(?:%|pp|percent(?:age)?)$/i.test(s)) return "%";
  if (/^(?:fraction|bps?|pts?)$/i.test(s)) return s.toLowerCase();
  return U_RE.test(s.replace(/\s+/g, " ")) ? canonicalUnit(s) : "";
}
export const fmtNum = (v: Val, u?: string | null, ctx: NumberContext = "table") =>
  v != null && String(v).trim() !== ""
    ? serviceText(displayNumber(String(v), safeUnit(u), ctx))
    : "–";
export const badge = (c: "gap" | "gray" | "warning", text: string) => (
  <Badge size="sm" color={c} className="max-w-full whitespace-normal text-left">
    {serviceText(text)}
  </Badge>
);
const BTN = { size: "sm" as const, color: "tertiary" as const, className: "min-h-8 min-w-8" };
export const traceBtn = (id: string | null | undefined, label: string, onTrace?: OnTrc) =>
  id && onTrace ? (
    <Button {...BTN} aria-label={label} onPress={onTrace.bind(null, id)}>
      Trace
    </Button>
  ) : null;
const B12 = { defaultSpan: 12 as const, expanded: false, onToggleExpand: noop };
const card12 = (title: string, subtitle: string, kind: "chart" | "table", body: ReactNode) => (
  <WorkbenchBentoCard {...B12} {...{ title, subtitle, kind }}>
    {body}
  </WorkbenchBentoCard>
);
const sumExact = (amounts: readonly Decimal[]) => {
  if (!amounts.length) return null;
  const pl = Math.max(...amounts.map((d) => d.places));
  const sum = amounts.reduce((s, d) => s + d.n * tenTo(pl - d.places), 0n);
  return decimalText(sum, pl);
};

function groupBars(rows: readonly QueryRow[]) {
  const g = new Map<string, Map<string, Slot>>();
  for (const r of rows)
    for (const b of r.maturities?.annual_bars ?? []) {
      const u = canonicalUnit(b.unit);
      const m = g.get(u) ?? new Map<string, Slot>();
      const e = m.get(b.period) ?? { year: b.year ?? 9999, amounts: [], gaps: [], operands: [] };
      const amount = numOf(b.amount) === null ? null : readDecimal(String(b.amount));
      if (amount !== null) {
        e.amounts.push(amount);
        e.operands.push({
          metric: "Scheduled maturity",
          issuerKey: r.issuerKey ?? r.key,
          issuerName: r.name,
          period: b.period,
          value: b.amount,
          unit: b.unit,
          note: b.seniority,
        });
      } else if (b.gap_reason) e.gaps.push(b.gap_reason);
      g.set(u, m.set(b.period, e));
    }
  return Array.from(g, ([unit, map]) => {
    const raw = [...map.entries()].sort(
      (a, b) => a[1].year - b[1].year || a[0].localeCompare(b[0]),
    );
    const items = raw.map(([period, { gaps, amounts, operands }]) => ({
      period,
      gaps,
      operands,
      total: sumExact(amounts),
    }));
    const max = Math.max(1, ...items.map((i) => Math.max(0, numOf(i.total) ?? 0)));
    return { unit, max, items };
  });
}

const HEADROOM_RE = /^([+\-−–]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?)\s*(.*)$/;
const CAVEAT_INLINE_LIMIT = 28;
const POPOVER_CLS =
  "z-40 w-80 max-w-[calc(100vw-2rem)] rounded-ds-md border border-border-hairline bg-surface-card p-3 text-text-primary shadow-2";

function parseHeadroomParts(raw: string) {
  const paren = /^\(([^()+\-−–]+)\)$/.exec(raw)?.[1]?.trim();
  const body = paren ?? raw;
  if (readDecimal(body)) return { num: paren ? `-${body}` : body, suffix: "" };
  const match = HEADROOM_RE.exec(body);
  if (!match?.[1] || !readDecimal(match[1])) return null;
  return { num: paren ? `-${match[1]}` : match[1], suffix: (match[2] ?? "").trim() };
}

function formatHeadroom(t: CovTest) {
  if (t.applies === false) return "–";
  const raw = String(t.headroom ?? "").trim();
  if (!raw) return "–";
  const parsed = parseHeadroomParts(raw);
  if (!parsed) return "–";
  const u = safeUnit(t.unit);
  const inlineUnit = parsed.suffix ? safeUnit(parsed.suffix) : "";
  if (parsed.suffix && (!inlineUnit || (u && u !== inlineUnit))) return "–";
  const effectiveUnit = u || inlineUnit;
  const f = displayNumber(parsed.num, effectiveUnit, "table");
  const out =
    effectiveUnit === "x"
      ? f.replace(/x(\)?)$/, "×$1")
      : effectiveUnit === "%" && (u === "%" || /^pp$/i.test(parsed.suffix))
        ? f.replace(/%(\)?)$/, "pp$1")
        : f;
  return serviceText(out);
}

function reportedLeverage(row: QueryRow, t: CovTest) {
  const u = safeUnit(t.unit);
  const lbl = t.financial_marker_label || "not the tested ratio";
  const fm = t.financial_marker;
  if (fm != null && String(fm).trim() !== "") return { v: fmtNum(fm, u || "x"), lbl };
  if (!/leverage/i.test(t.name ?? "") || u !== "x") return null;
  const r = row.cp1?.ratio;
  const c = /gross|total/i.test(t.name ?? "")
    ? r?.total_debt_to_ebitda
    : (r?.net_debt_to_ebitda ?? r?.net_leverage);
  return safeUnit(c?.unit) === "x" && numOf(c?.value) !== null
    ? { v: fmtNum(c?.value, "x"), lbl }
    : null;
}
const COMP_TAG = <span className="cs-cov-computed">computed</span>;
const humanizeGap = (raw?: string | null) =>
  serviceText((raw || "Not supplied").replace(/\bas_of\b/gi, "as-of"));

function liqCell(m: QueryRow["maturities"]) {
  if (m?.coverage_24m_status === "computed" && m.coverage_24m_ratio != null)
    return (
      <span className={INL}>
        {fmtNum(m.coverage_24m_ratio, "x")}
        {COMP_TAG}
      </span>
    );
  if (m?.coverage_24m_status === "No maturities due within 24M") return m.coverage_24m_status;
  const gap = humanizeGap(m?.coverage_24m_gap);
  return (
    <span className={INL}>
      {badge("gap", "24M liquidity withheld")}
      <span className="max-w-60 text-caption leading-snug text-text-small-strong">{gap}</span>
    </span>
  );
}
function meterEl(t: CovTest) {
  const [cur, thr] = [numOf(t.current), numOf(t.threshold)];
  if (!t.bullet_eligible || cur === null || thr === null || thr <= 0) return null;
  const w = `${String(Math.max(0, Math.min(100, (cur / (thr * 1.5)) * 100)))}%`;
  return (
    <span aria-hidden="true" className="relative h-2 w-16 rounded-ds-full bg-surface-subtle">
      <span className={M_BAR} style={{ width: w, minWidth: "2px" }} />
      <span className={M_LIM} style={{ left: `${String(100 / 1.5)}%` }} />
    </span>
  );
}

const wrapTd = (a: ReactNode, b?: ReactNode, c?: ReactNode) => (
  <td className={WRAP}>
    <span className={INL}>
      {a}
      {b}
      {c}
    </span>
  </td>
);
const linkTh = (r: QueryRow, onIssuer: OnIss) => (
  <th scope="row" className="wrap-anywhere whitespace-normal">
    <span className="inline-flex flex-wrap items-center gap-1">
      <IssuerNameLink name={written(r.name)} folder={r.runFolder} />
      <IssuerDetailsButton
        name={written(r.name)}
        onOpen={(e) => {
          onIssuer(r.issuerKey ?? r.key, { target: e.currentTarget });
        }}
      />
    </span>
  </th>
);
function RiskTable({ label, hdr, children }: { label: string; hdr: string; children: ReactNode }) {
  const wrapper = useRef<HTMLDivElement>(null);
  const [scrollable, setScrollable] = useState(false);

  useEffect(() => {
    const node = wrapper.current;
    if (!node) return;
    const update = () => {
      setScrollable(node.scrollWidth > node.clientWidth);
    };
    const frame = requestAnimationFrame(update);
    const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(update) : null;
    observer?.observe(node);
    if (node.firstElementChild) observer?.observe(node.firstElementChild);
    window.addEventListener("resize", update);
    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
      window.removeEventListener("resize", update);
    };
  }, [label]);

  return (
    <div className="grid min-w-0 gap-1.5">
      {scrollable && (
        <p className="text-caption text-text-small-strong">
          Scroll horizontally to see every column.
        </p>
      )}
      <div
        ref={wrapper}
        className="cs-cov-table-wrap w-full max-w-full overflow-x-auto"
        {...scrollRegion(true, label)}
      >
        <table className="cs-cov-table tabular-nums" aria-label={label}>
          <thead>
            <tr>
              {hdr.split("|").map((x) => (
                <th key={x} scope="col">
                  {x}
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

type WallItem = { period: string; gaps: string[]; total: string | null; operands: TraceOperand[] };
const gapOf = (i: WallItem) =>
  i.total === null ? i.gaps[0] : i.gaps.length ? `Partial · ${String(i.gaps.length)} missing` : "";
function wallCol(i: WallItem, max: number, unit: string, onTrace?: OnTrc) {
  const n = numOf(i.total);
  const h = n !== null && n > 0 ? `${String(Math.max(0, (n / max) * 100))}%` : "";
  const bar = h && <span className={C_BAR} style={{ height: h, minHeight: "2px" }} />;
  const gap = gapOf(i);
  const computed = i.operands.length > 1;
  const heading = `${serviceText(i.period)} · ${serviceText(unit)}`;
  const trace = (id: string, event: { target: Element }) =>
    onTrace?.(id, event, {
      formula: `${computed ? "Sum of scheduled maturities · computed" : "Scheduled maturity"} · ${heading}`,
      operands: i.operands,
    });
  return (
    <li key={i.period} className="flex min-w-20 flex-col items-center gap-1.5">
      <span className="font-medium text-text-primary">{fmtNum(i.total, unit, "inline")}</span>
      {computed && COMP_TAG}
      {gap && badge("gap", gap)}
      {i.operands.length > 0 &&
        traceBtn(
          JSON.stringify([unit, i.period]),
          `Trace maturities for ${heading}`,
          onTrace && trace,
        )}
      <span aria-hidden="true" className={C_TRK}>
        {bar}
      </span>
      <span className={C_X}>{serviceText(i.period)}</span>
    </li>
  );
}

const W_MUT = `${WRAP} max-w-52 text-text-small-strong`;
const C_GRP = "flex flex-wrap items-center gap-2 text-caption font-semibold text-text-small-strong";
const C_UL = "flex min-w-max items-end gap-3 px-1 py-1 text-caption tabular-nums";
const W_SCR = scrollRegion(true, "Maturity wall chart");

const COV_GAP_LABELS: Record<string, string> = {
  direction: "direction not stated",
  threshold: "threshold not stated",
  current: "current level not stated",
  unit: "unit not stated",
  test_date: "test date not stated",
  waiver_status: "waiver status not stated",
  applies: "applicability not stated",
  does_not_apply: "does not apply",
};

function formatCovGap(raw: string): string {
  return raw
    .split(";")
    .map((part) => {
      const token = part.trim();
      return COV_GAP_LABELS[token] ?? token.replace(/\bas_of\b/gi, "as-of");
    })
    .filter(Boolean)
    .join("; ");
}

function CaveatPopover({
  issuerName,
  testName,
  message,
}: {
  issuerName: string;
  testName: string;
  message: string;
}) {
  const parts = message
    .split(";")
    .map((part) => part.trim())
    .filter(Boolean);
  const label = parts.length > 1 ? `Caveat (${String(parts.length)})` : "Caveat";
  return (
    <DialogTrigger>
      <Button
        size="sm"
        color="secondary"
        className="min-h-8 min-w-8 px-2 py-1 text-caption"
        aria-label={`View caveat for ${issuerName} ${testName}`}
      >
        {label}
      </Button>
      <Popover placement="bottom end" className={POPOVER_CLS}>
        <Dialog aria-label={`${testName} caveat`} className="grid gap-1.5 outline-none">
          <p className="text-caption font-semibold text-text-primary">Covenant caveat</p>
          <p className="text-small leading-relaxed whitespace-normal text-text-small-strong">
            {message}
          </p>
        </Dialog>
      </Popover>
    </DialogTrigger>
  );
}

function covRowEl(row: QueryRow, t: CovTest, i: number, onIssuer: OnIss, onTrace?: OnTrc) {
  const mk = reportedLeverage(row, t);
  const gap = t.applies !== true || (t.bullet_eligible === false && Boolean(t.gap_reason));
  const msg = t.gap_reason
    ? formatCovGap(t.gap_reason)
    : t.applies === false
      ? "Does not apply"
      : "Not assessed";
  const testName = serviceText(t.name || "–");
  const gapEl =
    gap &&
    (msg.length > CAVEAT_INLINE_LIMIT ? (
      <CaveatPopover
        issuerName={written(row.name)}
        testName={serviceText(t.name || "Covenant")}
        message={msg}
      />
    ) : (
      badge("gray", msg)
    ));
  const wv = serviceText([t.waiver_status, t.test_date].filter(Boolean).join(" · ") || "–");
  const tLbl = `Trace ${written(row.name)} ${serviceText(t.name || "covenant")}`;
  return (
    <tr key={`${row.key}-${String(i)}`}>
      {linkTh(row, onIssuer)}
      <td className={`${WRAP} max-w-52`}>{testName}</td>
      <td>{t.test_direction ?? "–"}</td>
      <td>{fmtNum(t.threshold, t.unit)}</td>
      <td>{fmtNum(t.current, t.unit)}</td>
      {wrapTd(formatHeadroom(t), meterEl(t), gapEl)}
      {mk ? wrapTd(mk.v, badge("gap", mk.lbl)) : <td>–</td>}
      <td className={W_MUT}>{wv}</td>
      <td>{traceBtn(row.traceId, tLbl, onTrace) ?? "–"}</td>
    </tr>
  );
}

const noteOf = (r: QueryRow) =>
  serviceText(r.maturities?.seniority_note || "Seniority split supplied");
export function MaturityCovenantsCards({ rows, onIssuer, onTrace }: Props) {
  const matRows = rows.filter(
    (r) => r.maturities?.annual_bars.length || r.maturities?.total_liquidity != null,
  );
  const covList = rows.flatMap((r) =>
    (r.covenants?.tests ?? []).map((t, i) => covRowEl(r, t, i, onIssuer, onTrace)),
  );
  if (!matRows.length && !covList.length) return null;
  const matSub = `Unstacked annual bars · ${matRows.some((r) => !r.maturities?.stacked_by_seniority) ? "Seniority split not supplied" : "24M liquidity coverage"}`;
  const covSub = "Active headroom (× / pp) · Financial foundation leverage marked separately";
  const matBody = matRows.map((r) => (
    <tr key={r.key}>
      {linkTh(r, onIssuer)}
      {wrapTd(
        fmtNum(r.maturities?.total_liquidity, r.maturities?.liquidity_unit),
        r.maturities?.total_liquidity != null && COMP_TAG,
      )}
      <td className={WRAP}>{liqCell(r.maturities)}</td>
      <td className={W_MUT}>{noteOf(r)}</td>
      <td>{traceBtn(r.traceId, `Trace ${written(r.name)} maturities`, onTrace) ?? "–"}</td>
    </tr>
  ));
  const wallBody = (
    <div className="grid min-w-0 gap-4">
      <div
        className="cs-cov-table-wrap grid min-w-0 w-full max-w-full gap-4 overflow-x-auto"
        {...W_SCR}
      >
        {groupBars(matRows).map((g) => (
          <div key={g.unit} className="grid min-w-0 gap-2">
            <div className={C_GRP}>
              <span>{serviceText(g.unit)} · Unstacked annual bars</span>
            </div>
            <ul className={C_UL}>{g.items.map((i) => wallCol(i, g.max, g.unit, onTrace))}</ul>
          </div>
        ))}
      </div>
      <RiskTable label="Maturity and liquidity table" hdr={MAT_HDR}>
        {matBody}
      </RiskTable>
    </div>
  );
  const covTbl = (
    <RiskTable label="Covenants and headroom table" hdr={COV_HDR}>
      {covList}
    </RiskTable>
  );
  return (
    <WorkbenchBentoRow>
      {matRows.length > 0 && card12("Maturity & liquidity wall", matSub, "chart", wallBody)}
      {covList.length > 0 && card12("Covenants & headroom", covSub, "table", covTbl)}
    </WorkbenchBentoRow>
  );
}
