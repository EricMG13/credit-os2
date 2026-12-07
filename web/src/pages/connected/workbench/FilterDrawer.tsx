import { useState } from "react";
import { FilterLines } from "@untitledui/icons";
import { SlideoutMenu } from "@/components/application/slideout-menus/slideout-menu";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { RemovableChip } from "@/components/kit/Chip";
import { filterLabel, FilterDrawerTabs, rangeIssue, type FilterSet } from "./FilterDrawerTabs";
import type { MetaPayload, QuerySpec } from "./workbenchTypes";

export const NO_FILTERS: FilterSet = { leaves: [], completeness: "and" };

export function filterAst(filters: FilterSet): QuerySpec["filter"] {
  const { leaves, completeness, heatmap, extra } = filters;
  const flags = leaves.filter(({ field }) => field.startsWith("completeness."));
  const clauses = leaves.filter((leaf) => !flags.includes(leaf));
  const children: NonNullable<QuerySpec["filter"]>[] = flags.length
    ? [...clauses, { op: completeness, children: flags }]
    : clauses;
  if (extra) children.push(...extra);
  if (heatmap) {
    children.push(
      { op: "eq", field: "rec.credit_score", value: heatmap.credit },
      { op: "eq", field: "rec.valuation_score", value: heatmap.valuation },
    );
  }
  if (!children.length) return null;
  return children.length === 1 ? children[0] : { op: "and", children };
}

export function withoutField(filters: FilterSet, field: string): FilterSet {
  if (field === "heatmap") return { ...filters, heatmap: undefined };
  return { ...filters, leaves: filters.leaves.filter((leaf) => leaf.field !== field) };
}

type AppliedChipsProps = { filters: FilterSet; onRemove: (field: string) => void };

export function AppliedChips({ filters, onRemove }: AppliedChipsProps) {
  const { heatmap } = filters;
  return (
    <>
      {filters.leaves.map((leaf) => (
        <RemovableChip key={leaf.field} onRemove={onRemove.bind(undefined, leaf.field)}>
          {filterLabel(leaf)}
        </RemovableChip>
      ))}
      {Boolean(filters.extra?.length) && <span>Saved predicates</span>}
      {heatmap && (
        <RemovableChip onRemove={onRemove.bind(undefined, "heatmap")}>
          {`Credit score ${String(heatmap.credit)} · Valuation ${String(heatmap.valuation)}`}
        </RemovableChip>
      )}
    </>
  );
}

type Props = { meta: MetaPayload; filters: FilterSet; onApply: (filters: FilterSet) => void };

export function FilterDrawer({ meta, filters, onApply }: Props) {
  const [draft, setDraft] = useState(filters);
  const [open, setOpen] = useState(false);
  const invalidRange = draft.leaves.some((leaf) => leaf.op === "between" && rangeIssue(leaf));
  const count = filters.leaves.length + Number(!!filters.heatmap) + Number(!!filters.extra?.length);
  const close = setOpen.bind(null, false);
  const apply = () => {
    onApply(draft);
    close();
  };
  const remove = (field: string) => {
    setDraft((current) => withoutField(current, field));
    onApply(withoutField(filters, field));
  };
  return (
    <SlideoutMenu.Trigger
      isOpen={open}
      onOpenChange={(next) => {
        if (next) setDraft(filters);
        setOpen(next);
      }}
    >
      <Button
        size="sm"
        color="secondary"
        iconLeading={FilterLines}
        aria-label={count ? `Filters ${String(count)}` : "Filters"}
      >
        <span className="inline-flex items-center gap-1.5 tabular-nums">
          Filters
          {count > 0 && (
            <Badge size="sm" color="brand">
              {count}
            </Badge>
          )}
        </span>
      </Button>
      <SlideoutMenu
        aria-label="Filters"
        isDismissable
        className="max-w-[420px] motion-reduce:animate-none"
        overlayClassName="max-w-none"
        dialogClassName="gap-0 overflow-hidden tabular-nums"
      >
        <SlideoutMenu.Header
          className="shrink-0 border-b border-border-hairline pb-3"
          onClose={close}
        >
          <h2 className="text-h4 font-semibold text-text-primary">Filters</h2>
          <div className="mt-2 flex items-center justify-between">
            <h3 className="text-small font-semibold text-text-small-strong">Applied filters</h3>
            <Button
              size="sm"
              color="tertiary"
              isDisabled={!count && !draft.leaves.length && !draft.heatmap}
              onPress={() => {
                setDraft(NO_FILTERS);
                if (count) onApply(NO_FILTERS);
              }}
            >
              Clear all
            </Button>
          </div>
          {count > 0 && (
            <div
              role="group"
              aria-label="Applied filters"
              className="flex max-h-28 flex-wrap gap-1.5 overflow-y-auto overscroll-contain"
            >
              <AppliedChips filters={filters} onRemove={remove} />
            </div>
          )}
        </SlideoutMenu.Header>
        <FilterDrawerTabs meta={meta} filters={draft} onChange={setDraft} />
        <SlideoutMenu.Footer className="flex shrink-0 items-center justify-between gap-3">
          <span aria-live="polite" className="text-small text-text-small-strong">
            {invalidRange && "Check the highlighted range."}
          </span>
          <Button size="sm" isDisabled={invalidRange} onPress={apply}>
            Apply
          </Button>
        </SlideoutMenu.Footer>
      </SlideoutMenu>
    </SlideoutMenu.Trigger>
  );
}
