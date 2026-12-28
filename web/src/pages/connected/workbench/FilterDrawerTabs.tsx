import { useId, useRef, type ComponentProps } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Input } from "@/components/base/input/input";
import { SelectMenu } from "@/components/base/select/select-menu";
import { Tab, TabList, TabPanel, Tabs } from "@/components/application/tabs/tabs";
import { Chip, RemovableChips } from "@/components/kit/Chip";
import { compareDecimal, decimalMagnitude, readDecimal, tenTo } from "@/utils/decimalText";
import { pathwayName, serviceText } from "../api";
import type { HeatmapCell, MetaPayload, QuerySpec } from "./workbenchTypes";

type Node = NonNullable<QuerySpec["filter"]>;
type Leaf = Extract<Node, { op: "eq" | "in" | "between" }>;
type Range = Extract<Leaf, { op: "between" }>;
type Choice = { value: string; label: string };
export type FilterSet = { leaves: Leaf[]; completeness: "and" | "or"; heatmap?: HeatmapCell } & {
  extra?: Node[];
};

const completeness = {
  "completeness.creditAssessment": "Has Credit Assessment",
  "completeness.forecast": "Has Forecast",
  "completeness.covenants": "Has Covenants",
  "completeness.market": "Has RV Book Match",
  "completeness.signal": "Has Signal 7d",
};
export const isCompletenessFlag = (node: Node) =>
  node.op === "eq" &&
  node.value === true &&
  !node.includeMissing &&
  Object.hasOwn(completeness, node.field);
const financials = {
  "cp1.ratio.net_lev": "Net leverage (×)",
  "cp1.ratio.gross_lev": "Gross leverage (×)",
  "cp1.ratio.int_cov": "Interest coverage (×)",
  "cp1.ratio.ebitda_margin": "EBITDA margin (%)",
  "cp1.ratio.fcf_conversion": "FCF conversion (%)",
  "cp1.ratio.revenue_growth": "Revenue growth (%)",
};
const market = {
  "rv.mid_3y_dm": "Mid 3Y DM (bps)",
  "rv.mid_ytm": "Mid YTM (%)",
  "rv.oas": "OAS (bps)",
  "rv.bid": "Bid price",
  "rv.maturity_year": "Maturity year",
};
const covenantHeadroom = {
  "covenant.headroom_x": "Covenant headroom (×)",
  "covenant.headroom_pct": "Covenant headroom (pp)",
};
const score = { "rec.credit_score": "Overall credit score" };
const labels: Record<string, string> = {
  "issuer.key": "Linked issuer",
  "run.state": "Run state",
  "run.pathway": "Pathway",
  "taxonomy.l1": "Sector level 1",
  "taxonomy.l2": "Sector level 2",
  "run.sector": "Run sector",
  "rating.rank": "Composite rating",
  "rating.bucket": "Rating bucket",
  "rating.outlook_watch": "Outlook / Watch",
  "rec.final": "Proposed recommendation",
  "rv.tenor_bucket": "Tenor bucket",
  currency: "Currency",
  ...score,
  ...completeness,
  ...financials,
  ...market,
  ...covenantHeadroom,
};
const ratingOptions =
  "AAA AA+ AA AA- A+ A A- BBB+ BBB BBB- BB+ BB BB- B+ B B- CCC+ CCC CCC- CC C SD/RD D NR"
    .split(" ")
    .map((label, index) => ({ label, value: index < 23 ? String(index + 1) : "NR" }));
const outlooks =
  "Positive|Stable|Negative|Developing|Watch positive|Watch negative|Watch developing|Watch".split(
    "|",
  );
const recommendations = "Strong OW|Modest OW|MW|Modest UW|Strong UW".split("|");
const maxDecimalLength = 40;

function choiceLabel(field: string, value: string) {
  if (field === "run.pathway") return serviceText(pathwayName(value));
  if (field === "rating.rank")
    return ratingOptions.find((item) => item.value === value)?.label ?? value;
  return serviceText(value);
}

const choices = (values: readonly string[], field = ""): Choice[] =>
  values.map((value) => ({ value, label: choiceLabel(field, value) }));

export function filterLabel(leaf: Leaf) {
  const label = labels[leaf.field] ?? leaf.field;
  if (leaf.op === "in")
    return `${label} · ${leaf.values.map((value) => choiceLabel(leaf.field, String(value))).join(", ")}`;
  if (leaf.op === "between") {
    const { min, max, includeMissing } = leaf;
    const bounds =
      min == null
        ? `≤ ${String(max ?? "")}`
        : max == null
          ? `≥ ${String(min)}`
          : `${String(min)}–${String(max)}`;
    return `${label} ${bounds}${includeMissing ? " + missing" : ""}`;
  }
  return label;
}

const comparisons = { gt: ">", gte: "≥", lt: "<", lte: "≤" };

/** Describe the saved operators only when the field has an analyst-facing name. */
export function savedPredicateLabel(node: Node): string | undefined {
  if ("children" in node) {
    const children = node.children.map(savedPredicateLabel);
    if (!children.length || !children.every(Boolean)) return undefined;
    return `(${children.join(` ${node.op.toUpperCase()} `)})`;
  }
  if (node.op === "not") {
    const child = savedPredicateLabel(node.child);
    return child ? `NOT (${child})` : undefined;
  }
  const label = Object.hasOwn(labels, node.field) ? labels[node.field] : undefined;
  if (!label || node.field === "issuer.key") return undefined;
  switch (node.op) {
    case "eq": {
      if (isCompletenessFlag(node)) return label;
      const match = `${label} is ${choiceLabel(node.field, String(node.value))}`;
      return node.includeMissing ? `(${match} OR ${label} is missing)` : match;
    }
    case "in":
    case "between":
      return filterLabel(node);
    case "contains_literal":
      return `${label} contains ${JSON.stringify(node.value)}`;
    case "is_missing":
      return `${label} is missing`;
    default:
      return `${label} ${comparisons[node.op]} ${String(node.value)}`;
  }
}

function decimal(raw: string) {
  if (raw.length > maxDecimalLength || !/^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(raw)) return null;
  const normalized = raw.replace(/^([+-]?)\./, "$10.");
  const value = readDecimal(normalized.replace(/\.$/, ""));
  if (!value || normalized.length > maxDecimalLength) return null;
  const scale = tenTo(value.places);
  return value.n % scale === 0n &&
    decimalMagnitude(value.n) / scale > BigInt(Number.MAX_SAFE_INTEGER)
    ? null
    : value;
}

export function rangeIssue(range: Range) {
  const min = String(range.min ?? "");
  const max = String(range.max ?? "");
  const low = decimal(min);
  const high = decimal(max);
  if (!min && !max) return "Enter a minimum or maximum.";
  if ((min && !low) || (max && !high)) return "Enter a valid decimal up to 40 characters.";
  if (
    range.field === "rv.maturity_year" &&
    [min, max].some((value) => value && !/^[1-9]\d{3}$/.test(value))
  )
    return "Enter a four-digit year.";
  if (low && high && compareDecimal(low, high) > 0) return "Minimum must be at most the maximum.";
}

type Control = { field: string; leaf?: Leaf; onChange: (field: string, leaf?: Leaf) => void };

function ChoiceField({ field, options, leaf, onChange }: Control & { options: Choice[] }) {
  const control = useRef<HTMLDivElement>(null);
  const selected = leaf?.op === "in" ? leaf.values : [];
  const remaining = options.filter(({ value }) => !selected.includes(value));
  const update = (values: typeof selected) => {
    onChange(field, values.length ? { op: "in", field, values } : undefined);
  };
  if (!options.length)
    return (
      <p className="text-small text-text-small-strong">{labels[field]} · No options available</p>
    );
  return (
    <div ref={control} className="relative grid gap-2">
      <SelectMenu
        label={labels[field] ?? field}
        value={null}
        options={remaining.length ? remaining : options}
        onChange={(value) => {
          if (!selected.includes(value)) update([...selected, value]);
        }}
      />
      <RemovableChips
        className={(hasVisibleChips) =>
          hasVisibleChips
            ? "relative gap-1.5"
            : "pointer-events-none absolute inset-x-0 top-full z-10 mt-2"
        }
        items={selected.map((value) => ({
          key: String(value),
          label: choiceLabel(field, String(value)),
          onRemove: () => {
            update(selected.filter((one) => one !== value));
          },
        }))}
        focusFallback={() => control.current?.querySelector("button") ?? null}
      />
    </div>
  );
}

function FilterCheckbox({ label, ...props }: ComponentProps<"input"> & { label: string }) {
  return (
    <label className="flex min-h-8 items-center gap-2 text-small text-text-small-strong">
      <input type="checkbox" className="accent-brand-solid" {...props} />
      {label}
    </label>
  );
}

function RangeField({ field, leaf, onChange }: Control) {
  const rangeId = useId();
  const label = labels[field] ?? field;
  const range: Range =
    leaf?.op === "between"
      ? leaf
      : { op: "between", field, min: null, max: null, includeMissing: false };
  const issue = leaf && rangeIssue(range);
  const update = (patch: Partial<Range>) => {
    const next = { ...range, ...patch };
    onChange(field, next.min || next.max || next.includeMissing ? next : undefined);
  };
  return (
    <fieldset className="grid gap-2 border-b border-border-hairline pb-4">
      <legend className="mb-2 text-small font-semibold text-text-primary">{label}</legend>
      <div className="grid grid-cols-2 gap-3">
        {(["min", "max"] as const).map((bound) => {
          const caption = bound === "min" ? "Minimum" : "Maximum";
          const id = `${rangeId}-${bound}`;
          return (
            <div key={bound} className="grid gap-1.5">
              <label htmlFor={id} className="text-small font-medium text-text-primary">
                {caption}
              </label>
              <Input
                id={id}
                aria-label={`${label} ${caption.toLowerCase()}`}
                inputMode="decimal"
                maxLength={maxDecimalLength}
                isInvalid={Boolean(issue)}
                value={String(range[bound] ?? "")}
                onChange={(value) => {
                  update({ [bound]: value.trim() || null });
                }}
              />
            </div>
          );
        })}
      </div>
      <FilterCheckbox
        label="Include missing"
        checked={range.includeMissing}
        onChange={(event) => {
          update({ includeMissing: event.target.checked });
        }}
      />
      {issue && <p className="text-small text-error-primary">{issue}</p>}
    </fieldset>
  );
}

type Props = { meta: MetaPayload; filters: FilterSet; onChange: (filters: FilterSet) => void };

export function FilterDrawerTabs({ meta, filters, onChange }: Props) {
  const leaves = new Map(filters.leaves.map((leaf) => [leaf.field, leaf]));
  const update = (field: string, leaf?: Leaf) => {
    onChange({
      ...filters,
      leaves: [...filters.leaves.filter((item) => item.field !== field), ...(leaf ? [leaf] : [])],
    });
  };
  const select = (field: string, options: Choice[]) => (
    <ChoiceField field={field} options={options} leaf={leaves.get(field)} onChange={update} />
  );
  const ranges = (fields: Record<string, string>) =>
    Object.keys(fields).map((field) => (
      <RangeField key={field} field={field} leaf={leaves.get(field)} onChange={update} />
    ));
  const panel =
    "grid min-h-0 flex-1 content-start gap-4 overflow-y-auto overscroll-contain px-6 py-4";
  const tabs = ["Quick & Scope", "Financials", "Scorecard", "Market & Risk"];
  return (
    <Tabs className="min-h-0 flex-1">
      <TabList
        aria-label="Filter categories"
        className="grid shrink-0 grid-cols-4 gap-0 border-b border-border-hairline px-4"
      >
        {tabs.map((tab) => (
          <Tab id={tab} key={tab} className="min-h-10 pb-0 text-caption">
            {tab}
          </Tab>
        ))}
      </TabList>
      <TabPanel id="Quick & Scope" className={panel}>
        {select("run.state", choices(meta.runStates))}
        {select("run.pathway", choices(meta.pathways, "run.pathway"))}
        {meta.rvLoaded ? (
          <>
            {select("taxonomy.l1", choices(meta.taxonomy.l1))}
            {select("taxonomy.l2", choices(meta.taxonomy.l2))}
          </>
        ) : (
          <div className="grid gap-2">
            <Badge size="sm" className="w-fit">
              Run sector — RV Book not loaded
            </Badge>
            {select("run.sector", choices(meta.runSectors))}
          </div>
        )}
        <fieldset className="grid gap-1 border-t border-border-hairline pt-2">
          <legend className="pr-2 text-small font-semibold text-text-primary">Completeness</legend>
          <div role="group" aria-label="Completeness match" className="mb-1 flex gap-2">
            {(["and", "or"] as const).map((op) => (
              <Chip
                key={op}
                pressed={filters.completeness === op}
                onPress={() => {
                  onChange({ ...filters, completeness: op });
                }}
              >
                {op.toUpperCase()}
              </Chip>
            ))}
          </div>
          {Object.entries(completeness).map(([field, label]) => (
            <FilterCheckbox
              key={field}
              label={label}
              checked={leaves.has(field)}
              onChange={(event) => {
                update(field, event.target.checked ? { op: "eq", field, value: true } : undefined);
              }}
            />
          ))}
        </fieldset>
      </TabPanel>
      <TabPanel id="Financials" className={panel}>
        {ranges(financials)}
      </TabPanel>
      <TabPanel id="Scorecard" className={panel}>
        {select("rating.rank", ratingOptions)}
        {select("rating.outlook_watch", choices(outlooks))}
        {ranges(score)}
        {select("rec.final", choices(recommendations))}
      </TabPanel>
      <TabPanel id="Market & Risk" className={panel}>
        {select("rv.tenor_bucket", choices(["under 3 years", "3 to 5 years", "over 5 years"]))}
        {select("currency", choices(meta.currencies))}
        {ranges(market)}
        <fieldset className="grid gap-4">
          <legend className="mb-2 text-small font-semibold text-text-primary">
            Covenant tests
          </legend>
          {ranges(covenantHeadroom)}
        </fieldset>
      </TabPanel>
    </Tabs>
  );
}
