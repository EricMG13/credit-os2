import { motion, MotionConfigContext, MotionGlobalConfig } from "motion/react";
import { useContext, useId, useRef, type ReactNode } from "react";
import { Button } from "@/components/base/buttons/button";
import { SelectMenu } from "@/components/base/select/select-menu";
import { RemovableChips } from "@/components/kit/Chip";
import { SPRING } from "@/motion/tokens";
import { serviceText } from "../api";
import { appliedChipItems, FilterDrawer, NO_FILTERS, withoutField } from "./FilterDrawer";
import { isCompletenessFlag, type FilterSet } from "./FilterDrawerTabs";
import { compactPeriodLabel } from "./trendsHelpers";
import { ALL_COVERAGE, NO_REC_REFERENCE } from "./workbenchApi";
import type { MetaPayload, PeriodSelector, RecRefSelector, ScopeSelector } from "./workbenchTypes";
import type { FilterNode, SavedViewV2 } from "./workbenchTypes";
const LENS_BTN =
  "relative min-h-8 min-w-8 rounded-ds-xs border border-transparent forced-colors:border-[Canvas] px-3 text-small font-medium outline-focus focus-visible:outline-2 focus-visible:outline-offset-2";
const LENS_OFF = "text-text-small-strong hover:text-text-primary";
type Choice<T> = { label: string; selector: T };
export type Selection = {
  scope: Choice<ScopeSelector>;
  reference: Choice<RecRefSelector>;
  period: Choice<PeriodSelector>;
  filters: FilterSet;
};
export const DEFAULT_SELECTION: Selection = {
  scope: { label: "All Coverage", selector: ALL_COVERAGE },
  reference: { label: "None", selector: NO_REC_REFERENCE },
  period: { label: "Latest", selector: { kind: "latest" } },
  filters: NO_FILTERS,
};
function scopeChoices(meta: MetaPayload): Choice<ScopeSelector>[] {
  const { l1, l2, deskGroup } = meta.taxonomy;
  const sectors = Array.from(new Set([...l1, ...l2, ...deskGroup, ...meta.runSectors])).sort();
  return [
    DEFAULT_SELECTION.scope,
    ...sectors.map((sector): Choice<ScopeSelector> => ({
      label: `Sector · ${sector}`,
      selector: { kind: "sector", values: [sector] },
    })),
    ...meta.portfolios.map(({ name, label, as_of, ...identity }): Choice<ScopeSelector> => ({
      label: portfolioLabel(identity.portfolioScope, name ?? label, as_of),
      selector: { kind: "portfolio", ...portfolioIdentity(identity) },
    })),
    ...watchlistChoices(meta.watchlists),
  ];
}

const watchlistLabel = (name: string) => `Watchlist · ${name}`;
function watchlistChoices(items: MetaPayload["watchlists"]) {
  return items.map(({ id, name }) => ({
    label: watchlistLabel(name),
    selector: { kind: "watchlist" as const, watchlistId: id },
  }));
}

export function reconcileWatchlists(
  selection: Selection,
  items: MetaPayload["watchlists"],
): Selection {
  const reconcile = <T extends ScopeSelector | RecRefSelector>(
    choice: Choice<T>,
    fallback: Choice<T>,
  ) => {
    const selector = choice.selector;
    if (selector.kind !== "watchlist") return choice;
    const match = items.find((item) => item.id === selector.watchlistId);
    if (!match) return fallback;
    const label = watchlistLabel(match.name);
    return choice.label === label ? choice : { ...choice, label };
  };
  const scope = reconcile(selection.scope, DEFAULT_SELECTION.scope);
  const reference = reconcile(selection.reference, DEFAULT_SELECTION.reference);
  if (scope === selection.scope && reference === selection.reference) return selection;
  return { ...selection, scope, reference };
}
function portfolioIdentity(item: MetaPayload["portfolios"][number]) {
  const { portfolioScope, key } = item;
  return portfolioScope === "standing"
    ? { portfolioScope, key }
    : { portfolioScope, key, runFolder: item.runFolder };
}
function portfolioLabel(kind: "run" | "standing", name?: string, asOf?: string | null) {
  return [kind === "standing" ? "Standing" : "Fund", name || "–", asOf].filter(Boolean).join(" · ");
}
function referenceChoices(meta: MetaPayload): Choice<RecRefSelector>[] {
  const options: Choice<RecRefSelector>[] = [DEFAULT_SELECTION.reference];
  for (const ref of meta.recReferences) {
    if (ref.kind === "watchlist") continue;
    const { kind, key, name, label, as_of } = ref;
    const selector = kind === "standing" ? { kind, key } : { kind, key, runFolder: ref.runFolder };
    options.push({ label: portfolioLabel(kind, name ?? label, as_of), selector });
  }
  return options.concat(watchlistChoices(meta.watchlists));
}
function periodChoice(key: string, periods: readonly string[]): Choice<PeriodSelector> {
  return { label: compactPeriodLabel(key, periods), selector: { kind: "group", key } };
}
const isLeaf = (n: FilterNode) => n.op === "eq" || n.op === "in" || n.op === "between";
function filtersFromNode(node: FilterNode): FilterSet {
  const children = node.op === "and" ? node.children : [node];
  const score = (axis: "credit" | "valuation") => {
    const fields = [`rec.${axis}_score`, `cp2.scores.${axis}`];
    const matches = children.filter((n) => "field" in n && fields.includes(n.field));
    const [match] = matches.length === 1 ? matches : [];
    return match?.op === "eq" && typeof match.value === "number" && !match.includeMissing
      ? { node: match, value: match.value }
      : undefined;
  };
  const credit = score("credit");
  const valuation = score("valuation");
  const heatmap = credit && valuation && { credit: credit.value, valuation: valuation.value };
  const groups = children
    .filter((n) => "children" in n)
    .filter((n) => n.children.length > 0 && n.children.every(isCompletenessFlag));
  const leaves = children.filter(isLeaf);
  const noFlags = leaves.every((n) => !n.field.startsWith("completeness."));
  const [group] = noFlags && groups.length === 1 ? groups : [];
  const scores: FilterNode[] = heatmap ? [credit.node, valuation.node] : [];
  const flags = group?.children.filter(isLeaf);
  return {
    heatmap,
    completeness: group?.op === "or" ? "or" : "and",
    leaves: leaves.filter((leaf) => !scores.includes(leaf)).concat(flags ?? []),
    extra: children.filter((child) => child !== group && !isLeaf(child)),
  };
}
export const selectorKey = (selector: ScopeSelector | RecRefSelector) =>
  JSON.stringify(Object.entries(selector).sort(([a], [b]) => a.localeCompare(b)));
function savedPeriodChoice(
  period: SavedViewV2["period"],
  periods: readonly string[],
): Choice<PeriodSelector> {
  if (period.mode === "group") return periodChoice(period.groupId, periods);
  if (period.mode === "latest") return DEFAULT_SELECTION.period;
  const { start, end } = period;
  return { label: `${start} – ${end}`, selector: { kind: "range", start, end } };
}
export function selectionFromSavedView(view: SavedViewV2, meta: MetaPayload): Selection {
  const { scope, period, recommendationReference } = view;
  const selector: ScopeSelector =
    scope.kind === "sector" ? { kind: "sector", values: [scope.sector] } : scope;
  const pick = <T extends ScopeSelector | RecRefSelector>(
    choices: Choice<T>[],
    selector: T,
    missingWatchlist: Choice<T>,
  ) =>
    choices.find((c) => selectorKey(c.selector) === selectorKey(selector)) ??
    (selector.kind === "watchlist" ? missingWatchlist : { label: "Saved selection", selector });
  return {
    scope: pick(scopeChoices(meta), selector, DEFAULT_SELECTION.scope),
    reference: pick(referenceChoices(meta), recommendationReference, DEFAULT_SELECTION.reference),
    period: savedPeriodChoice(period, meta.periods),
    filters: filtersFromNode(view.filter),
  };
}

export function ScopeBar({
  meta,
  selection,
  lens = "monitor",
  onLensChange,
  onChange,
  toolbarExtra,
}: {
  meta: MetaPayload;
  selection: Selection;
  lens?: SavedViewV2["lens"];
  onLensChange?: (lens: SavedViewV2["lens"]) => void;
  onChange: (selection: Selection) => void;
  toolbarExtra?: ReactNode;
}) {
  const markerId = useId();
  const filtersTrigger = useRef<HTMLButtonElement>(null);
  const { reducedMotion } = useContext(MotionConfigContext);
  const instant = MotionGlobalConfig.skipAnimations || reducedMotion === "always";
  const choose = <K extends "scope" | "reference" | "period">(
    key: K,
    label: string,
    choices: Selection[K][],
  ) => {
    const options = new Map(choices.map((choice) => [JSON.stringify(choice.selector), choice]));
    const selected = JSON.stringify(selection[key].selector);
    if (!options.has(selected)) options.set(selected, selection[key]);
    return (
      <SelectMenu
        label={label}
        value={selected}
        options={Array.from(options, ([value, choice]) => ({
          value,
          label: serviceText(choice.label),
        }))}
        onChange={(value) => {
          const choice = options.get(value);
          if (choice) onChange({ ...selection, [key]: choice });
        }}
      />
    );
  };
  const changeFilters = (filters: FilterSet) => {
    onChange({ ...selection, filters });
  };
  const chipPrefix = { scope: "Scope · ", reference: "Recommendation reference · ", period: "" };
  const active = (["scope", "reference", "period"] as const)
    .filter((key) => selection[key].selector.kind !== DEFAULT_SELECTION[key].selector.kind)
    .map((key) => ({
      key,
      label: serviceText(chipPrefix[key] + selection[key].label),
      onRemove: () => {
        onChange({ ...selection, [key]: DEFAULT_SELECTION[key] });
      },
    }));
  const chips = [
    ...active,
    ...appliedChipItems(selection.filters, (field) => {
      changeFilters(withoutField(selection.filters, field));
    }),
  ];
  return (
    <div className="cs-cov-card grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-hairline pb-3">
        <nav
          aria-label="Coverage lenses"
          className="isolate inline-flex items-center gap-1 rounded-ds-sm bg-surface-subtle p-0.5"
        >
          {(
            [
              ["monitor", "Monitor"],
              ["screener", "Screener"],
              ["charts_compare", "Charts & compare"],
              ["credit_risk", "Credit risk"],
              ["qualitative", "Qualitative"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              aria-current={lens === id ? "page" : undefined}
              onClick={() => onLensChange?.(id)}
              className={`${LENS_BTN} ${lens === id ? "text-text-primary" : LENS_OFF}`}
            >
              {lens === id && (
                <motion.span
                  aria-hidden="true"
                  data-motion
                  layoutId={instant ? undefined : markerId}
                  layoutDependency={lens}
                  initial={false}
                  style={{ opacity: 1 }}
                  transition={SPRING}
                  className="pointer-events-none absolute -inset-px -z-10 rounded-ds-xs border border-border-hairline bg-surface-card print:border-text-primary print:[print-color-adjust:exact] forced-colors:z-0 forced-colors:border-[Highlight] forced-colors:bg-transparent forced-colors:[forced-color-adjust:none]"
                />
              )}
              {label}
            </button>
          ))}
        </nav>
        <div className="flex flex-wrap items-center gap-3">
          <span role="status" className="text-caption text-text-small-strong">
            {meta.rvLoaded ? "RV book loaded" : "RV book not loaded"}
          </span>
          {toolbarExtra}
          <FilterDrawer
            meta={meta}
            filters={selection.filters}
            onApply={changeFilters}
            triggerRef={filtersTrigger}
          />
        </div>
      </div>
      <div className="relative">
        <div className="grid grid-cols-3 items-end gap-3">
          {choose("scope", "Scope", scopeChoices(meta))}
          {choose("reference", "Recommendation reference", referenceChoices(meta))}
          {choose("period", "Period", [
            DEFAULT_SELECTION.period,
            ...meta.periods.map((key) => periodChoice(key, meta.periods)),
          ])}
        </div>
        <RemovableChips
          label="Active filters"
          items={chips}
          className={(hasVisibleChips) =>
            `mt-4 items-center gap-2 ${hasVisibleChips ? "relative" : "pointer-events-none absolute inset-x-0 top-full z-10"}`
          }
          focusFallback={() => filtersTrigger.current}
          action={
            <Button
              size="sm"
              color="tertiary"
              onPress={() => {
                filtersTrigger.current?.focus({ preventScroll: true });
                onChange(DEFAULT_SELECTION);
              }}
            >
              Clear all
            </Button>
          }
        />
      </div>
    </div>
  );
}
