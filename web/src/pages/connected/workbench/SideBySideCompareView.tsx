import {
  createElement as h,
  useCallback,
  useMemo,
  useRef,
  useState,
  type ComponentProps,
} from "react";
import { RemovableChips } from "@/components/kit/Chip";
import { Expanding } from "@/components/kit/Expanding";
import { TraceButton } from "@/pages/library/parts/TraceControl";
import { displayNumber } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { useResource } from "../useResource";
import type { OverlaidTrendsView } from "./OverlaidTrendsView";
import * as grid from "./screenerPacks";
import { pill, pillButton } from "./ScreenerControls";
import { comparePeriods } from "./trendsHelpers";
import { fetchCompare } from "./workbenchApi";
import type { ComparePayload } from "./workbenchTypes";
type Props = ComponentProps<typeof OverlaidTrendsView> & {
  onTrace: (id: string) => void;
  periodKey: string | null;
  revisionPending: boolean;
};
type Column = ComparePayload["columns"][number] & { deltaPeriod?: string | null };
const columns = grid.availableColumnsForMode("issuers").filter((f) => f.id !== "issuer.name");
const theme = (group: string) => {
  if (group === "Issuer" || group === "Rating") return "Credit Profile & Ratings";
  return group === "Financials" ? "Financials & Ratios" : group;
};
const groups = [...new Set(columns.map((field) => theme(field.group)))];
const option = (key: string, label: string) => h("option", { key, value: key }, label);
const exact = (value: string | number | null | undefined, unit?: string) =>
  [value, unit].filter((v) => v != null).join(" ");
function effectiveRatioPeriod(row: Column, fieldId: string, pk: string | null): string | null {
  if (pk || !fieldId.startsWith("cp1.ratio.")) return pk;
  if (grid.readScreenerField(row, fieldId, null) != null) return null;
  if (row.deltaPeriod && grid.readScreenerField(row, fieldId, row.deltaPeriod) != null) {
    return row.deltaPeriod;
  }
  const periods = Object.keys(row.ratios ?? row.cp1?.ratios ?? {})
    .sort(comparePeriods)
    .reverse();
  return periods.find((p) => grid.readScreenerField(row, fieldId, p) != null) ?? null;
}

function deltaCell(r: Column, b: Column | undefined, f: grid.ScreenerColumn, pk: string | null) {
  if (!b || r.isBenchmark) return null;
  const delta = grid.compareDelta(r.deltaVsBenchmark, f.id);
  const rPk = effectiveRatioPeriod(r, f.id, pk);
  const bPk = effectiveRatioPeriod(b, f.id, pk);
  const unit = grid.screenerUnit(r, f, rPk);
  const operand = (col: Column, colPk: string | null) => {
    const raw = f.id === "rating.rank" ? col.ratingRank : grid.readScreenerField(col, f.id, colPk);
    return exact(raw, grid.screenerUnit(col, f, colPk));
  };
  const value = delta == null ? "–" : displayNumber(delta, unit, "grid");
  const equation = `${operand(r, rPk)} − ${operand(b, bPk)} = ${exact(delta, unit)}`;
  const details = (
    <Expanding summary="Delta Trace">
      <p>{equation}</p>
    </Expanding>
  );
  const note = delta != null && h("div", null, details);
  return h(
    "div",
    { className: "text-caption text-text-small-strong" },
    `Δ vs Benchmark ${value}`,
    note,
  );
}
export function SideBySideCompareView(props: Props) {
  const { rows, periodKey: pk, onTrace, snapshotRevision: rev, reloadRevision: refresh } = props;
  const [mode, setMode] = useState<grid.ScreenerMode>("issuers");
  const [chosen, choose] = useState<string[]>();
  const [benchmarkId, pin] = useState<string | null>(null);
  const [closed, close] = useState<string[]>([]);
  const addEntity = useRef<HTMLSelectElement>(null);
  const {
    context: { scope, recommendationReference: ref },
    selectedKeys: checked,
  } = props;
  const { options, request } = useMemo(() => {
    const options = rows.flatMap((row) => {
      const name = grid.comparisonName(row);
      if (mode === "issuers") return [{ id: row.key, name }];
      return (row.tranches ?? []).map(({ key: id, rv }, i) => {
        const parts = [
          name,
          String(rv?.["Loan Name"] ?? "").trim() || rv?.["Loan Type"],
          rv?.Maturity,
          `Tranche ${String(i + 1)}`,
        ];
        return { id, name: serviceText(parts.filter(Boolean).join(" · ")) };
      });
    });
    const ids = (chosen ?? [...checked])
      .filter((id) => options.some((o) => o.id === id))
      .slice(0, 6);
    const pinned = benchmarkId && ids.includes(benchmarkId) ? benchmarkId : null;
    const context = { scope, recommendationReference: ref, snapshotRevision: rev, periodKey: pk };
    return { options, request: { ...context, mode, ids, benchmarkId: pinned } };
  }, [rows, mode, chosen, checked, benchmarkId, scope, ref, rev, pk]);
  const { ids } = request;
  const pending = props.revisionPending || ids.length < 2;
  const load = useCallback(
    async (signal: AbortSignal) => (pending ? undefined : fetchCompare(request, refresh, signal)),
    [pending, request, refresh],
  );
  const { value, error, retry } = useResource(load);
  const data = value && value.snapshotRevision === rev ? value.data : undefined;
  const result = data?.columns ?? [];
  const benchmark = result.find((r) => r.isBenchmark);
  const label = (id: string) => options.find((o) => o.id === id)?.name ?? "Unnamed issuer";
  const fieldRow = (field: grid.ScreenerColumn) => {
    if (field.id === "rec.final" && ref?.kind === "none") return null;
    const cells = result.map((row) => {
      const shown = grid.screenerCell(row, field, effectiveRatioPeriod(row, field.id, pk));
      const currency = mode === "instruments" && field.id === "currency";
      const text = currency ? serviceText(String(grid.instrumentCurrency(row) ?? "–")) : shown.text;
      const delta = deltaCell(row, benchmark, field, pk);
      return h("td", { key: row.key }, text, " ", delta);
    });
    return h("tr", { key: field.id }, h("th", { scope: "row" }, field.label), cells);
  };
  const bodies = groups.map((name) => {
    const expanded = !closed.includes(name);
    const next = expanded ? closed.concat(name) : closed.filter((v) => v !== name);
    const attrs = { scope: "rowgroup", colSpan: result.length + 1, className: "bg-surface-subtle" };
    const button = pillButton(name, { "aria-expanded": expanded, onClick: close.bind(null, next) });
    const head = h("tr", null, h("th", attrs, button));
    const fields = expanded ? columns.filter((f) => theme(f.group) === name) : [];
    return h("tbody", { key: name }, head, fields.map(fieldRow));
  });
  const headers = result.map(({ key, isBenchmark, traceId }, index) => {
    const name = label(key);
    const onClick = pin.bind(null, isBenchmark ? null : key);
    const attrs = { "aria-label": `Benchmark ${name}`, "aria-pressed": isBenchmark, onClick };
    const action = pillButton(isBenchmark ? "Benchmark" : "Pin benchmark", attrs);
    // Tranches can share the same underlying issuer Trace. Name all columns it serves.
    const trace =
      traceId &&
      result.findIndex((row) => row.traceId === traceId) === index && (
        <TraceButton
          label={`Trace for ${result
            .filter((row) => row.traceId === traceId)
            .map((row) => label(row.key))
            .join(", ")}`}
          open={() => {
            onTrace(traceId);
          }}
        />
      );
    return (
      <th key={key} scope="col">
        <div className="flex items-center gap-1.5">
          <span>{name}</span>
          {action}
          {trace}
        </div>
      </th>
    );
  });
  const chips = ids.map((key) => ({
    key,
    label: label(key),
    onRemove: () => {
      if (benchmarkId === key) pin(null);
      choose(ids.filter((id) => id !== key));
    },
  }));
  const onMode = (e: React.ChangeEvent<HTMLSelectElement>) => {
    setMode(e.target.value === "instruments" ? "instruments" : "issuers");
    choose(undefined);
    pin(null);
  };
  const onAdd = (e: React.ChangeEvent<HTMLSelectElement>) => {
    choose(ids.concat(e.target.value));
  };
  const field = { className: pill(false) };
  const entity = { ...field, "aria-label": "Entity type", value: mode, onChange: onMode };
  const add = { ...field, "aria-label": "Add entity", value: "", onChange: onAdd };
  const choices = options.map(({ id, name }) => (ids.includes(id) ? null : option(id, name)));
  const head = h("thead", null, h("tr", null, h("th", { scope: "col" }, "Measure"), headers));
  const caption = { className: "cs-cov-table", "aria-label": "Side-by-side comparison" };
  const table = h("table", caption, head, bodies);
  const region = scrollRegion(true, "Side-by-side comparison table");
  return (
    <section className="cs-cov-card grid min-w-0 gap-3 tabular-nums">
      <div className="flex flex-wrap items-center gap-2">
        {h("select", entity, option("issuers", "Issuers"), option("instruments", "Instruments"))}
        {h(
          "select",
          { ...add, ref: addEntity, disabled: ids.length >= 6 },
          option("", "Add entity"),
          choices,
        )}
        <span className="text-small text-text-small-strong">{ids.length} of 6 selected</span>
      </div>
      <RemovableChips
        className="relative gap-1"
        items={chips}
        entityClassName={pill(false)}
        focusFallback={() => addEntity.current}
      />
      {ids.length < 2 && <p>Pick 2 to 6 entities to compare.</p>}
      {ids.length >= 2 && !data && !error && <p role="status">Loading comparison…</p>}
      {error && pillButton("Retry comparison", { onClick: retry })}
      {data && result.length < 2 && <p>Selection unavailable in this snapshot.</p>}
      {result.length >= 2 && h("div", { className: "cs-cov-table-wrap", ...region }, table)}
    </section>
  );
}
