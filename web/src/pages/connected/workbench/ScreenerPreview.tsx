import { useState } from "react";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { FOCUS, ScreenerControls } from "./ScreenerControls";
import * as P from "./screenerPacks";
import type { ScreenerColumn, ScreenerMode, ScreenerPackId, SortDirection } from "./screenerPacks";
import { useVirtualRows } from "./useVirtualRows";
import type { QueryRow } from "./workbenchTypes";

const LNK = `inline-flex min-h-8 min-w-8 items-center rounded-ds-xs font-medium text-text-link hover:underline ${FOCUS}`;
const TH = `inline-flex min-h-8 min-w-8 w-full items-center gap-1 rounded-ds-xs font-semibold ${FOCUS}`;

export function ScreenerPreview(p: {
  rows: readonly QueryRow[];
  totalCount: number;
  loading?: boolean;
  periodKey: string | null;
  mode: ScreenerMode;
  onModeChange: (m: ScreenerMode) => void;
  selectedIssuer?: string | null;
  onIssuer: (k: string, e: { target: Element }) => void;
}) {
  const [packId, setPackId] = useState<ScreenerPackId>("credit_overview");
  const [customIds, setCustomIds] = useState<string[] | null>(null);
  const [sort, setSort] = useState<[string, SortDirection]>(["issuer.name", "asc"]);
  const cols = P.resolveColumns(customIds, packId, p.mode);
  const activeIds = cols.map((c) => c.id);
  const [sId, sDir] = cols.some((c) => c.id === sort[0]) ? sort : (["issuer.name", "asc"] as const);
  const sortCol = cols.find((c) => c.id === sId) ?? cols[0];
  const sorted = P.sortScreenerRows(p.rows, sortCol, sDir, p.periodKey);
  const { containerRef, visibleStart, visibleEnd, paddingTop, paddingBottom, scrollToIndex } =
    useVirtualRows({ count: sorted.length, rowHeight: 46 });
  const sync = (custom: string[] | null, ids: readonly string[], pack = packId) => {
    setPackId(pack);
    setCustomIds(custom);
    if (!ids.includes(sort[0])) setSort(["issuer.name", "asc"]);
    scrollToIndex(0);
  };
  const switchMode = (m: ScreenerMode) => {
    if (m === p.mode) return;
    const ids = P.resolveColumns(customIds, packId, m).map((c) => c.id);
    sync(customIds ? ids : null, ids);
    p.onModeChange(m);
  };
  const onPack = (id: ScreenerPackId) => {
    sync(
      null,
      P.packColumns(id, p.mode).map((c) => c.id),
      id,
    );
  };
  const toggleCol = (id: string) => {
    const ids = P.toggleCustomColumn(activeIds, id, p.mode);
    setCustomIds(ids);
    if (!ids.includes(sort[0])) setSort(["issuer.name", "asc"]);
  };
  const sp = (h: number) =>
    h > 0 && (
      <tr
        aria-hidden="true"
        style={{ height: h }}
        className="border-0 bg-transparent hover:bg-transparent"
      >
        <td colSpan={cols.length} style={{ height: h, padding: 0, border: 0 }} />
      </tr>
    );
  const al = (c: ScreenerColumn) => (c.align === "right" ? "text-right" : undefined);
  const cell = (r: QueryRow, c: ScreenerColumn) => {
    const { text, computed } = P.screenerCell(r, c, p.periodKey);
    const go = (e: { currentTarget: Element }) => {
      p.onIssuer(r.issuerKey ?? r.key, { target: e.currentTarget });
    };
    return (
      <td key={c.id} className={al(c)}>
        {c.id === "issuer.name" ? (
          <button type="button" className={LNK} onClick={go}>
            {text}
          </button>
        ) : (
          <>
            {text}
            {computed && <span className="cs-cov-computed ml-1.5">computed</span>}
          </>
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
      {!p.loading && sorted.length === 0 ? (
        <p role="status" className="py-6 text-center text-small text-text-secondary">
          No {p.mode} match current filters
        </p>
      ) : (
        <div
          ref={containerRef}
          className="cs-cov-table-wrap overflow-y-auto"
          {...scrollRegion(true, "Screener table")}
        >
          <table
            className="cs-cov-table tabular-nums"
            aria-label="Screener table"
            aria-rowcount={sorted.length + 1}
          >
            <thead>
              <tr aria-rowindex={1}>
                {cols.map((c) => {
                  const on = sortCol?.id === c.id;
                  const dir = on ? (sDir === "asc" ? "ascending" : "descending") : "none";
                  const cls = `${TH} ${c.align === "right" ? "justify-end" : "justify-start"}`;
                  const flip = () => {
                    setSort([c.id, on && sDir === "asc" ? "desc" : "asc"]);
                    scrollToIndex(0);
                  };
                  return (
                    <th key={c.id} scope="col" aria-sort={dir} className={al(c)}>
                      <button type="button" onClick={flip} className={cls}>
                        {c.label}
                        {on && <span aria-hidden="true">{sDir === "asc" ? "▲" : "▼"}</span>}
                      </button>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {sp(paddingTop)}
              {sorted.slice(visibleStart, visibleEnd).map((r, i) => {
                const sel = (r.issuerKey ?? r.key) === p.selectedIssuer;
                return (
                  <tr
                    key={r.key}
                    aria-rowindex={visibleStart + i + 2}
                    aria-current={sel || undefined}
                    className={sel ? "bg-surface-selected" : undefined}
                  >
                    {cols.map((c) => cell(r, c))}
                  </tr>
                );
              })}
              {sp(paddingBottom)}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
