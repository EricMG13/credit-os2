import { Button } from "@/components/base/buttons/button";
import { SelectMenu } from "@/components/base/select/select-menu";
import { RemovableChip } from "@/components/kit/Chip";
import { moduleName } from "../api";
import type {
  MetaPayload,
  PeriodSelector,
  QuerySpec,
  RecRefSelector,
  ScopeSelector,
} from "./workbenchTypes";
type Choice<T> = { label: string; selector: T };
type Selection = {
  scope: Choice<ScopeSelector>;
  reference: Choice<RecRefSelector>;
  period: Choice<PeriodSelector>;
  filter: QuerySpec["filter"];
};
export const DEFAULT_SELECTION: Selection = {
  scope: { label: "All Coverage", selector: { kind: "all" } },
  reference: { label: "None", selector: { kind: "none" } },
  period: { label: "Latest", selector: { kind: "latest" } },
  filter: null,
};
export function readerLabel(text: string) {
  return text.replace(/\bCP-[A-Z0-9]+\b/g, (code) => moduleName(code));
}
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
    ...watchlistChoices(meta),
  ];
}
function portfolioIdentity(item: MetaPayload["portfolios"][number]) {
  const { portfolioScope, key } = item;
  return portfolioScope === "standing"
    ? { portfolioScope, key }
    : { portfolioScope, key, runFolder: item.runFolder };
}
function watchlistChoices(
  meta: MetaPayload,
): Choice<Extract<ScopeSelector, { kind: "watchlist" }>>[] {
  return meta.watchlists.map(({ id, name }) => ({
    label: `Watchlist · ${name}`,
    selector: { kind: "watchlist", watchlistId: id },
  }));
}
function portfolioLabel(kind: "run" | "standing", name?: string, asOf?: string | null) {
  return [kind === "standing" ? "Standing" : "Fund", name || "–", asOf].filter(Boolean).join(" · ");
}
function referenceChoices(meta: MetaPayload): Choice<RecRefSelector>[] {
  const options: Choice<RecRefSelector>[] = [
    DEFAULT_SELECTION.reference,
    ...watchlistChoices(meta),
  ];
  for (const ref of meta.recReferences) {
    if (ref.kind === "watchlist") continue;
    const { kind, key, name, label, as_of } = ref;
    const selector = kind === "standing" ? { kind, key } : { kind, key, runFolder: ref.runFolder };
    options.push({ label: portfolioLabel(kind, name ?? label, as_of), selector });
  }
  return options;
}
function periodChoice(key: string): Choice<PeriodSelector> {
  const label = key.replace(/^(FY|FQ|LTM):(\d{4})-Q([1-4])$/, "Q$3 $2 · $1");
  return { label, selector: { kind: "group", key } };
}
export function ScopeBar({
  meta,
  selection,
  onChange,
}: {
  meta: MetaPayload;
  selection: Selection;
  onChange: (selection: Selection) => void;
}) {
  const choose = <K extends "scope" | "reference" | "period">(
    key: K,
    label: string,
    choices: Selection[K][],
  ) => {
    const options = new Map(choices.map((choice) => [JSON.stringify(choice.selector), choice]));
    const selected = JSON.stringify(selection[key].selector);
    return (
      <SelectMenu
        label={label}
        value={options.has(selected) ? selected : null}
        options={Array.from(options, ([value, choice]) => ({
          value,
          label: readerLabel(choice.label),
        }))}
        onChange={(value) => {
          const choice = options.get(value);
          if (choice) onChange({ ...selection, [key]: choice });
        }}
      />
    );
  };
  const clear = (key: keyof Selection) => () => {
    onChange({ ...selection, [key]: DEFAULT_SELECTION[key] });
  };
  const active = (["scope", "reference", "period"] as const).filter(
    (key) => selection[key].selector.kind !== DEFAULT_SELECTION[key].selector.kind,
  );
  return (
    <div className="cs-cov-card grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-hairline pb-3">
        <h2 className="text-base font-semibold text-text-link">Monitor</h2>
        <span role="status" className="text-small text-text-secondary">
          {meta.rvLoaded ? "RV Book loaded" : "RV Book not loaded"}
        </span>
      </div>
      <div className="grid grid-cols-3 gap-3">
        {choose("scope", "Scope", scopeChoices(meta))}
        {choose("reference", "Recommendation reference", referenceChoices(meta))}
        {choose("period", "Period", [DEFAULT_SELECTION.period, ...meta.periods.map(periodChoice)])}
      </div>
      {(active.length > 0 || selection.filter) && (
        <div role="group" aria-label="Active filters" className="flex flex-wrap items-center gap-2">
          {active.map((key) => (
            <RemovableChip key={key} onRemove={clear(key)}>
              {readerLabel(selection[key].label)}
            </RemovableChip>
          ))}
          {selection.filter && (
            <RemovableChip onRemove={clear("filter")}>Linked issuer</RemovableChip>
          )}
          <Button
            size="sm"
            color="tertiary"
            onPress={() => {
              onChange(DEFAULT_SELECTION);
            }}
          >
            Clear all
          </Button>
        </div>
      )}
    </div>
  );
}
