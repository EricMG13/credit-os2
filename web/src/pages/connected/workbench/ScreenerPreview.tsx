import { useMemo, useState } from "react";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { ScreenerControls } from "./ScreenerControls";
import * as P from "./screenerPacks";
import type { ScreenerColumn, ScreenerMode, ScreenerPackId, SortDirection } from "./screenerPacks";
import { useVirtualRows } from "./useVirtualRows";
import type { QueryRow } from "./workbenchTypes";

type Props = {
  rows: readonly QueryRow[];
  totalCount: number;
  periodKey: string | null;
  mode: ScreenerMode;
  onModeChange: (m: ScreenerMode) => void;
  selectedIssuer?: string | null;
  onIssuer: (k: string, e: { target: Element }) => void;
};

const LNK = "min-h-8 font-medium text-text-link hover:underline";

export function ScreenerPreview(p: Props) {
  const [packId, setPackId] = useState<ScreenerPackId>("credit_overview");
  const [customIds, setCustomIds] = useState<string[] | null>(null);
  const [sort, setSort] = useState<[string, SortDirection]>(["issuer.name", "asc"]);
  const catalog = P.availableColumnsForMode(p.mode);
  const cols = customIds
    ? P.sanitizeColumnsForMode(customIds, p.mode).flatMap(
        (id) => catalog.find((c) => c.id === id) ?? [],
      )
    : P.packColumns(packId, p.mode);
  const activeIds = cols.map((c) => c.id);
  const sortCol = cols.find((c) => c.id === sort[0]) ?? cols[0];
  const sorted = useMemo(() => {
    if (!sortCol) return [...p.rows];
    const fn =
      sortCol.id === "rv.Maturity"
        ? P.compareIsoMaturity
        : sortCol.align === "right"
          ? P.compareNumericBottomNull
          : P.compareTextBottomNull;
    const rd = (x: QueryRow) => P.readScreenerField(x, sortCol.field, p.periodKey);
    return [...p.rows].sort(
      (a, b) =>
        (sortCol.id === "rating.rank"
          ? P.compareRatingRank(a.ratingRank ?? a.composite, b.ratingRank ?? b.composite, sort[1])
          : fn(rd(a), rd(b), sort[1])) || a.key.localeCompare(b.key),
    );
  }, [p.rows, sortCol, sort, p.periodKey]);
  const win = useVirtualRows({ count: sorted.length });
  const switchMode = (m: ScreenerMode) => {
    if (m === p.mode) return;
    setCustomIds((prev) => (prev ? P.sanitizeColumnsForMode(prev, m) : null));
    p.onModeChange(m);
    win.scrollToIndex(0);
  };
  const sp = (h: number) =>
    h > 0 && (
      <tr aria-hidden="true" className="border-0 bg-transparent hover:bg-transparent">
        <td colSpan={cols.length} style={{ height: h, padding: 0, border: 0 }} />
      </tr>
    );
  const al = (c: ScreenerColumn) => (c.align === "right" ? "text-right" : undefined);
  const th = (c: ScreenerColumn) => {
    const on = sortCol?.id === c.id;
    const dir = on ? (sort[1] === "asc" ? "ascending" : "descending") : "none";
    const cls = `inline-flex min-h-8 w-full items-center gap-1 font-semibold ${c.align === "right" ? "justify-end" : "justify-start"}`;
    const clk = () => {
      setSort([c.id, on && sort[1] === "asc" ? "desc" : "asc"]);
      win.scrollToIndex(0);
    };
    return (
      <th key={c.id} scope="col" aria-sort={dir} className={al(c)}>
        <button type="button" onClick={clk} className={cls}>
          {c.label}
          {on && <span aria-hidden="true">{sort[1] === "asc" ? "▲" : "▼"}</span>}
        </button>
      </th>
    );
  };
  const onPack = (id: ScreenerPackId) => {
    setPackId(id);
    setCustomIds(null);
    win.scrollToIndex(0);
  };
  const toggleCol = (id: string) => {
    setCustomIds(P.toggleCustomColumn(activeIds, id, p.mode));
  };
  const cell = (r: QueryRow, c: ScreenerColumn) => {
    const t = P.screenerCellText(r, c, p.periodKey);
    const go = (e: { currentTarget: Element }) => {
      p.onIssuer(r.issuerKey ?? r.key, { target: e.currentTarget });
    };
    return (
      <td key={c.id} className={al(c)}>
        {c.id === "issuer.name" ? (
          <button type="button" className={LNK} onClick={go}>
            {t}
          </button>
        ) : (
          t
        )}
      </td>
    );
  };
  return (
    <section className="cs-cov-card grid min-w-0 gap-3" aria-label="Screener workspace">
      <ScreenerControls
        totalCount={p.totalCount}
        mode={p.mode}
        packId={packId}
        activeIds={activeIds}
        onMode={switchMode}
        onPack={onPack}
        onToggleCol={toggleCol}
      />
      <div
        ref={win.containerRef}
        className="cs-cov-table-wrap overflow-y-auto"
        {...scrollRegion(true, "Screener table")}
      >
        <table
          className="cs-cov-table tabular-nums"
          aria-label="Screener table"
          aria-rowcount={sorted.length + 1}
        >
          <thead>
            <tr aria-rowindex={1}>{cols.map(th)}</tr>
          </thead>
          <tbody>
            {sp(win.paddingTop)}
            {sorted.slice(win.visibleStart, win.visibleEnd).map((r, i) => (
              <tr
                key={r.key}
                aria-rowindex={win.visibleStart + i + 2}
                aria-current={r.key === p.selectedIssuer || undefined}
                className={r.key === p.selectedIssuer ? "h-9 bg-surface-selected" : "h-9"}
              >
                {cols.map((c) => cell(r, c))}
              </tr>
            ))}
            {sp(win.paddingBottom)}
          </tbody>
        </table>
      </div>
    </section>
  );
}
