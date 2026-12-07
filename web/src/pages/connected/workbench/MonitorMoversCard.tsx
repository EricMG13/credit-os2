import { useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { displayMinus } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { dec } from "../coverage/coverageMath";
import { Chips, fmtGrid, historyAvailability, WorkbenchTable } from "./MonitorSectorChartCard";
import { IssuerNameLink } from "../IssuerNameLink";
import { IssuerDetailsButton } from "./IssuerDetailsButton";
import { WorkbenchBentoCard } from "./WorkbenchBentoCard";
import { isEligibleRun } from "./workbenchApi";
import { MonitorTrace } from "./IssuerInspector";
import type { QueryPayload, QueryRow, StoredMeasure, TraceAction } from "./workbenchTypes";

type MoverMode = "price" | "spread" | "changes";
const META: Record<MoverMode, string> = {
  price:
    "Workbook Price Movers|Largest Price Gains / Declines · Δ1W / Δ1M / ΔYTD (pts)|Issuer,Δ1W (pts),Δ1M (pts),ΔYTD (pts)|No workbook price changes supplied",
  spread:
    "Stored Spread Movers|Stored Spread Movers · Δ DM / Δ OAS (bps)|Issuer,Δ DM 1W (bps),Δ DM 1M (bps),Δ OAS 1M (bps)|No eligible stored spread changes in scope",
  changes:
    "Published Run Changes|Published Run Changes|Issuer,Run changes,Since Run as_of Date|No published Run changes in scope",
};
const MODES = (Object.keys(META) as MoverMode[]).map(
  (k) => [k, META[k].split("|")[0] ?? k] as const,
);
const mag = (v: string | number | null | undefined) =>
  ((d) => (d === null ? null : Math.abs(Number(d))))(v == null ? null : dec(String(v).trim()));
const SPREAD_FIELDS = ["dm1W", "dm1M", "oas1M"] as const;
function spreadText(value: string | number | null | undefined, ruled: boolean) {
  if (!ruled || value == null) return fmtGrid(value, "bps");
  const text = String(value);
  return text.startsWith("-") ? displayMinus(`${text.slice(1)}bps`, "grid") : `${text}bps`;
}
const WRAP = "wrap-anywhere whitespace-normal";

function modeRows(mode: MoverMode, rows: readonly QueryRow[]) {
  const out: [QueryRow, number, number, boolean, string[]][] = [];
  for (const row of rows.filter(isEligibleRun)) {
    const [r, sd] = [row.rv, row.storedDeltas];
    if (mode === "changes") {
      const s = row.runChanges?.bottomLine?.trim() || row.runChanges?.keyFindings?.[0] || "";
      const [d, ao, m] = [sd?.dmSinceAsOf, row.runAsOf?.trim(), mag(sd?.dmSinceAsOf)];
      if (!s && m === null) continue;
      const gap = sd?.details?.dmSinceAsOf?.gapReason ?? sd?.gapReason;
      const v = m !== null ? spreadText(d, Boolean(sd?.details)) : gap ? serviceText(gap) : "–";
      const c2 = ao ? `${v} (${serviceText(ao)})` : v;
      out.push([row, s ? 1 : 0, m ?? -1, m !== null, [serviceText(s || "–"), c2]]);
    } else {
      const show =
        mode === "price" ? [r?.["Δ1W"], r?.["Δ1M"], r?.["ΔYTD"]] : [sd?.dm1W, sd?.dm1M, sd?.oas1M];
      const mags = show.flatMap((v) => ((x) => (x === null ? [] : [x]))(mag(v)));
      const gaps = SPREAD_FIELDS.map((field, i) =>
        mode === "spread" && show[i] == null ? sd?.details?.[field]?.gapReason : undefined,
      );
      const cols = show.map((v, i) => {
        if (mode === "price") return fmtGrid(v, "pts");
        const gap = gaps[i];
        return gap ? serviceText(gap) : spreadText(v, Boolean(sd?.details));
      });
      const hasMove = mags.length > 0;
      if (hasMove || gaps.some(Boolean)) {
        const rank = hasMove
          ? Math.max(...mags)
          : gaps.includes("Quote date after cutoff")
            ? -1
            : -2;
        out.push([row, 0, rank, mode === "spread" && hasMove, cols]);
      }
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
  onTrace?: TraceAction;
  history?: NonNullable<QueryPayload["monitor"]>["ratingTransitions"];
}) {
  const [mode, setMode] = useState<MoverMode>("price");
  const [label = "", sub = "", hdr = "", emptyDef = ""] = META[mode].split("|");
  const count = p.history?.snapshotCount;
  const storedUnavailable = p.history?.historyRetained === false || (count != null && count < 2);
  const rows =
    storedUnavailable && mode !== "price"
      ? p.rows.map((row) => ({ ...row, storedDeltas: undefined }))
      : p.rows;
  const list = modeRows(mode, rows);
  const empty =
    mode === "price" && !p.rvLoaded
      ? "RV Book not loaded — no workbook price movers"
      : mode === "spread" && !(p.history?.historyRetained && (p.history.snapshotCount ?? 0) >= 2)
        ? historyAvailability(p.history)
        : emptyDef;
  const trs = list.map(([r, , , , cs]) => (
    <tr key={r.key}>
      <th scope="row" className={WRAP}>
        <IssuerNameLink name={serviceText(r.name || "–")} folder={r.runFolder} />
        <IssuerDetailsButton
          name={serviceText(r.name || "–")}
          onOpen={(e) => p.onIssuer?.(r.issuerKey ?? r.key, { target: e.currentTarget })}
        />
      </th>
      {cs.map((v, i) => {
        const field: StoredMeasure | undefined =
          mode === "spread"
            ? SPREAD_FIELDS[i]
            : mode === "changes" && i === 1
              ? "dmSinceAsOf"
              : undefined;
        const detail = field ? r.storedDeltas?.details?.[field] : undefined;
        return (
          <td key={i} className={mode === "changes" && i === 0 ? WRAP : undefined}>
            {v}
            {detail?.dateBadge && <Badge size="sm">{serviceText(detail.dateBadge)}</Badge>}
            {detail?.note && <span className="text-caption">{serviceText(detail.note)}</span>}
            {detail?.traceId && (
              <MonitorTrace
                id={detail.traceId}
                label={`${r.name ?? r.key} ${hdr.split(",")[i + 1] ?? ""}`}
                onTrace={p.onTrace}
              />
            )}
          </td>
        );
      })}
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
