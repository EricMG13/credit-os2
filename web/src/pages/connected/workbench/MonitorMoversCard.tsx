import { useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Chip } from "@/components/kit/Chip";
import { displayNumber } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { dec } from "../coverage/coverageMath";
import { WorkbenchTable } from "./MonitorSectorChartCard";
import { WorkbenchBentoCard } from "./WorkbenchBentoCard";
import type { QueryRow } from "./workbenchTypes";

type MoverMode = "price" | "spread" | "changes";
const MODES = [
  ["price", "Workbook Price Movers", "Largest Price Gains / Declines · Δ1W / Δ1M / ΔYTD (pts)"],
  ["spread", "Stored Spread Movers", "Stored Spread Movers · Δ DM / Δ OAS (bps)"],
  ["changes", "Published Run Changes", "Published Run Changes"],
] as const;
const HDR: Record<MoverMode, string[]> = {
  price: "Issuer,Δ1W (pts),Δ1M (pts),ΔYTD (pts)".split(","),
  spread: "Issuer,Δ DM 1W (bps),Δ DM 1M (bps),Δ OAS 1M (bps)".split(","),
  changes: "Issuer,Run changes,Since Run as_of Date".split(","),
};
const mag = (v: string | number | null | undefined) => {
  const p = v == null ? null : dec(String(v).trim());
  return p === null ? null : Math.abs(Number(p));
};
const fmt = (v: string | number | null | undefined, u: string) =>
  serviceText(displayNumber(v == null ? null : String(v), u, "grid"));
const WRAP = "wrap-anywhere whitespace-normal";

function modeRows(mode: MoverMode, rows: readonly QueryRow[]) {
  if (mode === "changes")
    return rows
      .flatMap((row) => {
        const s = row.runChanges?.bottomLine || row.runChanges?.keyFindings?.[0] || "";
        const d = row.storedDeltas?.dmSinceAsOf;
        return s || d != null ? [{ row, cells: [serviceText(s || "–"), fmt(d, "bps")] }] : [];
      })
      .slice(0, 8);
  const u = mode === "price" ? "pts" : "bps";
  return rows
    .flatMap((row) => {
      const [r, s] = [row.rv, row.storedDeltas];
      const [by, show] =
        mode === "price"
          ? [
              [r?.["Δ1M"], r?.["Δ1W"], r?.["ΔYTD"]],
              [r?.["Δ1W"], r?.["Δ1M"], r?.["ΔYTD"]],
            ]
          : [
              [s?.dm1M, s?.oas1M, s?.dm1W, s?.dmYtd],
              [s?.dm1W, s?.dm1M, s?.oas1M],
            ];
      const m = by.reduce<number | null>((a, v) => a ?? mag(v), null);
      return m === null ? [] : [{ row, m, cells: show.map((v) => fmt(v, u)) }];
    })
    .sort((a, b) => b.m - a.m)
    .slice(0, 8);
}

export function MonitorMoversCard(p: {
  rows: readonly QueryRow[];
  rvLoaded: boolean;
  fullWidth: boolean;
  onIssuer?: (key: string, event: { target: Element }) => void;
}) {
  const [mode, setMode] = useState<MoverMode>("price");
  const [, label, sub] = MODES.find((m) => m[0] === mode) ?? MODES[0];
  const list = modeRows(mode, p.rows);
  const empty =
    mode === "price"
      ? p.rvLoaded
        ? "No workbook price changes supplied"
        : "RV Book not loaded — no workbook price movers"
      : mode === "spread"
        ? "No stored RV history — enable Retain RV history to track Δ DM / Δ OAS (bps)"
        : "No published Run changes in scope";
  const open = (key: string) => (e: { target: Element }) => {
    p.onIssuer?.(key, e);
  };
  const rowsEl = list.map(({ row, cells }) => (
    <tr key={row.key}>
      <th scope="row" className={WRAP}>
        <Button size="sm" color="link-color" className="min-h-8" onPress={open(row.key)}>
          {serviceText(row.name || "–")}
        </Button>
      </th>
      {cells.map((v, i) => (
        <td key={i} className={mode === "changes" && i === 0 ? WRAP : undefined}>
          {v}
        </td>
      ))}
    </tr>
  ));

  return (
    <WorkbenchBentoCard
      title="Biggest movers"
      subtitle={sub}
      kind="table"
      defaultSpan={p.fullWidth ? 12 : 6}
      expanded={false}
      onToggleExpand={() => {}}
    >
      <div className="grid gap-3">
        <div role="group" aria-label="Mover mode" className="flex flex-wrap gap-2">
          {MODES.map(([id, text]) => (
            <Chip key={id} pressed={mode === id} onPress={setMode.bind(null, id)}>
              {text}
            </Chip>
          ))}
        </div>
        {mode === "spread" && list.length > 0 && (
          <Badge size="sm" className="w-fit">
            computed from stored RV history
          </Badge>
        )}
        {list.length > 0 ? (
          <WorkbenchTable label={label} headers={HDR[mode]}>
            {rowsEl}
          </WorkbenchTable>
        ) : (
          <p className="text-small text-text-secondary">{empty}</p>
        )}
      </div>
    </WorkbenchBentoCard>
  );
}
