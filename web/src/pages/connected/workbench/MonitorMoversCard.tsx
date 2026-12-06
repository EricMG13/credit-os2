import { useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { serviceText } from "../api";
import { dec } from "../coverage/coverageMath";
import { Chips, fmtGrid, WorkbenchTable } from "./MonitorSectorChartCard";
import { WorkbenchBentoCard } from "./WorkbenchBentoCard";
import { isEligibleRun } from "./workbenchApi";
import type { QueryRow } from "./workbenchTypes";

type MoverMode = "price" | "spread" | "changes";
const META: Record<MoverMode, string> = {
  price:
    "Workbook Price Movers|Largest Price Gains / Declines · Δ1W / Δ1M / ΔYTD (pts)|Issuer,Δ1W (pts),Δ1M (pts),ΔYTD (pts)|No workbook price changes supplied",
  spread:
    "Stored Spread Movers|Stored Spread Movers · Δ DM / Δ OAS (bps)|Issuer,Δ DM 1W (bps),Δ DM 1M (bps),Δ OAS 1M (bps)|No stored RV history — enable Retain RV history to track Δ DM / Δ OAS (bps)",
  changes:
    "Published Run Changes|Published Run Changes|Issuer,Run changes,Since Run as_of Date|No published Run changes in scope",
};
const MODES = (Object.keys(META) as MoverMode[]).map(
  (k) => [k, META[k].split("|")[0] ?? k] as const,
);
const mag = (v: string | number | null | undefined) =>
  ((d) => (d === null ? null : Math.abs(Number(d))))(v == null ? null : dec(String(v).trim()));
const WRAP = "wrap-anywhere whitespace-normal";

function modeRows(mode: MoverMode, rows: readonly QueryRow[]) {
  const out: [QueryRow, number, number, boolean, string[]][] = [];
  for (const row of rows.filter(isEligibleRun)) {
    const [r, sd] = [row.rv, row.storedDeltas];
    if (mode === "changes") {
      const s = row.runChanges?.bottomLine?.trim() || row.runChanges?.keyFindings?.[0] || "";
      const [d, ao, m] = [sd?.dmSinceAsOf, row.runAsOf?.trim(), mag(sd?.dmSinceAsOf)];
      if (!s && m === null) continue;
      const v = m !== null ? fmtGrid(d, "bps") : sd?.gapReason ? serviceText(sd.gapReason) : "–";
      const c2 = ao ? `${v} (${serviceText(ao)})` : v;
      out.push([row, s ? 1 : 0, m ?? -1, m !== null, [serviceText(s || "–"), c2]]);
    } else {
      const show =
        mode === "price" ? [r?.["Δ1W"], r?.["Δ1M"], r?.["ΔYTD"]] : [sd?.dm1W, sd?.dm1M, sd?.oas1M];
      const mags = show.flatMap((v) => ((x) => (x === null ? [] : [x]))(mag(v)));
      const cols = show.map((v) => fmtGrid(v, mode === "price" ? "pts" : "bps"));
      if (mags.length) out.push([row, 0, Math.max(...mags), mode === "spread", cols]);
    }
  }
  return out
    .sort((a, b) => b[1] - a[1] || b[2] - a[2] || a[0].key.localeCompare(b[0].key))
    .slice(0, 8);
}

export function MonitorMoversCard(p: {
  rows: readonly QueryRow[];
  rvLoaded: boolean;
  fullWidth: boolean;
  onIssuer?: (k: string, e: { target: Element }) => void;
}) {
  const [mode, setMode] = useState<MoverMode>("price");
  const [label = "", sub = "", hdr = "", emptyDef = ""] = META[mode].split("|");
  const list = modeRows(mode, p.rows);
  const empty =
    mode === "price" && !p.rvLoaded ? "RV Book not loaded — no workbook price movers" : emptyDef;
  const trs = list.map(([r, , , , cs]) => (
    <tr key={r.key}>
      <th scope="row" className={WRAP}>
        <Button
          size="sm"
          color="link-gray"
          className="min-h-8 min-w-8 whitespace-normal! text-left"
          onPress={p.onIssuer?.bind(null, r.key)}
        >
          {serviceText(r.name || "–")}
        </Button>
      </th>
      {cs.map((v, i) => (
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
        <Chips label="Mover mode" items={MODES} v={mode} set={setMode} />
        {list.some((i) => i[3]) && (
          <Badge size="sm" className="w-fit">
            computed from stored RV history
          </Badge>
        )}
        {list.length > 0 ? (
          <WorkbenchTable label={label} headers={hdr.split(",")}>
            {trs}
          </WorkbenchTable>
        ) : (
          <p className="text-small text-text-small-strong">{empty}</p>
        )}
      </div>
    </WorkbenchBentoCard>
  );
}
