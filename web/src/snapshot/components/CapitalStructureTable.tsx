// The capital structure at the run's LTM: every instrument, the totals, and the analyst's own
// EV multiple or equity value, which sets each line's share of enterprise value.
import { useState, type Dispatch, type ReactNode, type SetStateAction } from "react";
import { capInstrumentKey, resolveField } from "../engines/editableFields";
import {
  solveCapitalStructureValuation,
  type CapitalStructureValuation,
} from "../engines/recommendationEngine";
import type { AnalystState, SnapshotPayload, ViewMode } from "../types";
import { fmtNum, parseNum, ScrollRegion } from "./ChartPrimitives";
import { bindField, EditableMultiline, EditableText } from "./EditableField";
import { BUTTON, FIELD_BASE, orDash, Panel } from "./Panel";
import { TraceButton } from "./TraceButton";

type Instrument = SnapshotPayload["capitalStructure"]["instruments"][number];
type CapField = Parameters<typeof capInstrumentKey>[1];

const HEAD = [
  "Instrument",
  "Currency",
  "Coupon / margin",
  "Spread (bps)",
  "Maturity",
  "Outstanding",
  "Structuring multiple",
  "Multiple",
  "% EV",
  "FIGI",
  "Facility ratings",
  "Bid / Ask",
  "Proposed / Status",
  "",
] as const;

// Cell spacing by column: first flush left, last flush right, the rest padded both sides.
const edge = (i: number, count: number): string =>
  i === 0 ? "pr-2" : i === count - 1 ? "pl-2" : "px-2";

function Share({ amount, ev }: { amount: number | null; ev: number | null }) {
  if (amount === null || ev === null || ev <= 0) return <>–</>;
  const pct = (amount / ev) * 100;
  return (
    <span className="flex items-center justify-end gap-1">
      <span className="h-2 w-12 bg-surface-subtle">
        <span
          className="block h-2 bg-action"
          style={{ width: `${String(Math.min(100, Math.max(0, pct)))}%` }}
        />
      </span>
      {fmtNum(pct)}%
    </span>
  );
}

// The shown text follows the analyst's state; while the field has focus it keeps what is typed
// for as long as it still parses to the state.
function NumberField({
  label,
  value,
  onValue,
  edit,
  disabled = false,
  note,
}: {
  label: string;
  value: number | null;
  onValue: (n: number | null) => void;
  edit: boolean;
  disabled?: boolean;
  note?: string;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const text = draft !== null && parseNum(draft) === value ? draft : (value?.toString() ?? "");
  const cls = "flex items-center gap-2 text-sm text-text-secondary";
  const body = (
    <>
      {label}
      {edit ? (
        <input
          aria-label={label}
          inputMode="decimal"
          disabled={disabled || note !== undefined}
          className={`${FIELD_BASE} w-24`}
          value={text}
          onChange={(e) => {
            setDraft(e.target.value);
            onValue(parseNum(e.target.value));
          }}
          onBlur={() => {
            setDraft(null);
          }}
        />
      ) : (
        <span className="text-text-primary">{text === "" ? "–" : text}</span>
      )}
      {note !== undefined && <span>{note}</span>}
    </>
  );
  return edit ? <label className={cls}>{body}</label> : <span className={cls}>{body}</span>;
}

function solveValuation(inputs: Parameters<typeof solveCapitalStructureValuation>[0]): {
  valuation: CapitalStructureValuation;
  error: string | null;
} {
  try {
    return { valuation: solveCapitalStructureValuation(inputs), error: null };
  } catch (error) {
    if (error instanceof RangeError) {
      return {
        valuation: { ev: null, equity: null, multiple: null },
        error: "Value is out of range.",
      };
    }
    throw error;
  }
}

export function CapitalStructureTable({
  capital,
  mode,
  analyst,
  setAnalyst,
}: {
  capital: SnapshotPayload["capitalStructure"];
  mode: ViewMode;
  analyst: AnalystState;
  setAnalyst: Dispatch<SetStateAction<AnalystState>>;
}) {
  const edit = mode === "edit";
  const heads = edit ? HEAD : HEAD.slice(0, -1);
  const netDebt = parseNum(capital.netDebt);
  // CS-R8: Adj. EBITDA when positive, else Structuring EBITDA, said so; else no multiple input.
  const adj = parseNum(capital.ltmAdjEbitda);
  const structuring = parseNum(capital.ltmStructuringEbitda);
  const onStructuring = !(adj !== null && adj > 0) && structuring !== null && structuring > 0;
  const ltmEbitda = onStructuring ? structuring : adj;
  const {
    valuation: { ev, equity, multiple },
    error: valuationError,
  } = capital.evComparable
    ? solveValuation({
        ltmEbitda,
        netDebt,
        evMultipleInput: analyst.evMultiple,
        equityValueInput: analyst.equityValue,
      })
    : { valuation: { ev: null, equity: null, multiple: null }, error: null };
  const cell = (
    inst: Instrument,
    field: CapField,
    prefix: string,
    baseline: string | null,
    inputClassName = "w-24",
  ) => (
    <EditableText
      label={`${prefix} ${inst.name}`}
      mode={mode}
      inputClassName={inputClassName}
      {...bindField(analyst.inputs, setAnalyst, capInstrumentKey(inst.id, field), baseline)}
    />
  );
  const tdCell = (i: Instrument, f: CapField, p: string, b: string | null, w?: string) => (
    <td className="px-2">{cell(i, f, p, b, w)}</td>
  );
  const instrumentName = (inst: Instrument) => {
    const field = bindField(
      analyst.inputs,
      setAnalyst,
      capInstrumentKey(inst.id, "name"),
      inst.name,
    );
    return (
      <EditableMultiline
        label={`Instrument ${inst.name}`}
        mode={mode}
        rows={1}
        displayClassName=""
        {...field}
        onChange={(next) => {
          field.onChange(next.replace(/[\r\n]+/gu, " "));
        }}
      />
    );
  };
  const sharePct = (v: string | null) => <Share amount={parseNum(v)} ev={ev} />;
  const total = (label: string, value: ReactNode, share: ReactNode = "–") => (
    <tr key={label} className="border-t border-border-hairline font-medium">
      <th scope="row" className="py-1 pr-2 text-left font-medium">
        {label}
      </th>
      <td colSpan={4} />
      <td className="px-2 text-right tabular-nums">{value}</td>
      <td colSpan={2} />
      <td className="px-2 text-right">{share}</td>
      <td colSpan={edit ? 5 : 4} />
    </tr>
  );
  const money = (v: number | null) => (v === null ? "–" : fmtNum(v, 1));
  const amount = (v: string | null) => (parseNum(v) === null ? orDash(v) : money(parseNum(v)));
  const hasValuation = analyst.evMultiple !== null || analyst.equityValue !== null;
  const evLabel = onStructuring ? "EV multiple (x, on Structuring EBITDA)" : "EV multiple (x)";
  const ltmNote =
    capital.evComparable && (ltmEbitda === null || ltmEbitda <= 0)
      ? "LTM EBITDA unavailable"
      : undefined;
  const valBarCls = "mb-2 flex flex-wrap items-center gap-4 border-b border-border-hairline pb-2";
  const statusBase = (inst: Instrument) => (inst.status.trim() === "" ? null : inst.status);
  const statusText = (inst: Instrument) =>
    resolveField(analyst.inputs, capInstrumentKey(inst.id, "status"), statusBase(inst)).effective;
  return (
    <Panel
      title={`Capital structure${capital.unit === null ? "" : ` (${capital.unit})`}`}
      action={<TraceButton traceId={capital.traceId} label="Capital structure" />}
    >
      {(edit || hasValuation) && (
        <div className={valBarCls}>
          {(edit || analyst.evMultiple !== null) && (
            <NumberField
              label={evLabel}
              value={analyst.evMultiple}
              edit={edit}
              disabled={!capital.evComparable}
              note={ltmNote}
              onValue={(n) => {
                setAnalyst((s) => ({ ...s, evMultiple: n, equityValue: null }));
              }}
            />
          )}
          {(edit || analyst.equityValue !== null) && (
            <NumberField
              label="Equity value"
              value={analyst.equityValue}
              edit={edit}
              disabled={!capital.evComparable}
              onValue={(n) => {
                setAnalyst((s) => ({ ...s, equityValue: n, evMultiple: null }));
              }}
            />
          )}
          {!capital.evComparable && (
            <span className="text-sm text-text-secondary">
              EV unavailable: reporting units missing or differ
            </span>
          )}
          {edit && (
            <button
              type="button"
              className={`${BUTTON} snap-no-print text-action`}
              onClick={() => {
                setAnalyst((s) => ({ ...s, evMultiple: null, equityValue: null }));
              }}
            >
              Clear
            </button>
          )}
          <span className="text-sm text-text-secondary">
            Implied multiple{" "}
            <span data-testid="implied-multiple" className="text-text-primary">
              {multiple === null ? "–" : `${fmtNum(multiple, 2)}x`}
            </span>
          </span>
          {valuationError !== null && (
            <span role="alert" className="text-sm text-pastel-red-ink">
              {valuationError}
            </span>
          )}
        </div>
      )}
      <ScrollRegion label="Capital structure table">
        <table className="w-full text-sm text-text-primary">
          <thead>
            <tr>
              {heads.map((h, i) => (
                <th
                  key={i}
                  scope="col"
                  className={
                    `py-1 text-xs font-medium text-text-secondary ${edge(i, heads.length)} ` +
                    (i >= 5 && i <= 8 ? "text-right" : "text-left")
                  }
                >
                  {h === "" ? <span className="sr-only">Trace</span> : h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {capital.instruments.map((inst) => (
              <tr key={inst.id} className="border-t border-border-hairline">
                <th
                  scope="row"
                  className={`py-1 pr-2 text-left font-normal ${edit ? "min-w-36" : ""}`}
                >
                  {instrumentName(inst)}
                </th>
                {tdCell(inst, "currency", "Currency", inst.currency, "w-16")}
                {tdCell(
                  inst,
                  "couponMargin",
                  "Coupon / margin",
                  inst.couponMargin,
                  "min-w-24 shrink-0 [field-sizing:content]",
                )}
                {tdCell(inst, "spreadBps", "Spread (bps)", inst.spreadBps, "w-20")}
                {tdCell(inst, "maturity", "Maturity", inst.maturity)}
                <td className="px-2 text-right tabular-nums">{orDash(inst.outstanding)}</td>
                <td className="px-2 text-right tabular-nums">{orDash(inst.structuringMultiple)}</td>
                <td className="px-2 text-right tabular-nums">{orDash(inst.multiple)}</td>
                <td className="px-2 text-right">
                  {capital.evComparable && inst.evShareComparable
                    ? sharePct(inst.outstanding)
                    : "–"}
                </td>
                {tdCell(inst, "figi", "FIGI", inst.figi, "w-28")}
                {tdCell(inst, "rating", "Facility rating", inst.facilityRatings)}
                <td className="px-2">
                  <span className="inline-flex items-center gap-1 whitespace-nowrap">
                    {cell(inst, "bid", "Bid", inst.bid, "w-16 shrink-0")}
                    {" / "}
                    {cell(inst, "ask", "Ask", inst.ask, "w-16 shrink-0")}
                  </span>
                </td>
                <td className={edit ? "px-2" : "pl-2"}>
                  {edit ? (
                    <span className="inline-flex items-center gap-1.5">
                      {inst.proposedName !== null && inst.proposedName.trim() !== "" && (
                        <span className="shrink-0 whitespace-nowrap text-text-secondary">
                          {inst.proposedName}
                        </span>
                      )}
                      {cell(inst, "status", "Status", statusBase(inst))}
                    </span>
                  ) : (
                    [inst.proposedName, statusText(inst)].filter(Boolean).join(" · ") || "–"
                  )}
                </td>
                {edit && (
                  <td
                    className="pl-2"
                    onFocus={(event) => {
                      event.target.scrollIntoView({ block: "nearest", inline: "nearest" });
                    }}
                  >
                    <TraceButton traceId={inst.traceId} label={inst.name} />
                  </td>
                )}
              </tr>
            ))}
            {total(
              "Finance leases",
              amount(capital.financeLeases),
              capital.evComparable ? sharePct(capital.financeLeases) : "–",
            )}
            {total(
              "Total debt",
              amount(capital.totalDebt),
              capital.evComparable ? sharePct(capital.totalDebt) : "–",
            )}
            {total("Cash", amount(capital.cash))}
            {total("Net debt", amount(capital.netDebt))}
            {total(
              "Equity (implied)",
              money(equity),
              capital.evComparable ? <Share amount={equity} ev={ev} /> : "–",
            )}
            {total(
              "Enterprise value",
              money(ev),
              capital.evComparable && ev !== null && ev > 0 ? "100%" : "–",
            )}
          </tbody>
        </table>
      </ScrollRegion>
    </Panel>
  );
}
