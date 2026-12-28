import { useId, useRef, useState, type Ref } from "react";
import { FilterLines } from "@untitledui/icons";
import { SlideoutMenu } from "@/components/application/slideout-menus/slideout-menu";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { RemovableChips, type RemovableChipItem } from "@/components/kit/Chip";
import {
  filterLabel,
  FilterDrawerTabs,
  rangeIssue,
  savedPredicateLabel,
  type FilterSet,
} from "./FilterDrawerTabs";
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

export function appliedChipItems(filters: FilterSet, onRemove: (field: string) => void) {
  const { leaves, extra, heatmap } = filters;
  const occurrences = new Map<string, number>();
  const items: RemovableChipItem[] = leaves.map((leaf) => {
    const index = occurrences.get(leaf.field) ?? 0;
    occurrences.set(leaf.field, index + 1);
    return {
      key: `filter:${leaf.field}:${String(index)}`,
      label: filterLabel(leaf),
      removalGroup: leaf.field,
      onRemove: () => {
        onRemove(leaf.field);
      },
    };
  });
  if (extra?.length) {
    const conditions = extra.map(savedPredicateLabel);
    items.push({
      key: "saved-predicates",
      label: conditions.every(Boolean) ? conditions.join(" AND ") : "Saved predicates",
    });
  }
  if (heatmap) {
    items.push({
      key: "heatmap",
      label: `Credit score ${String(heatmap.credit)} · Valuation ${String(heatmap.valuation)}`,
      onRemove: () => {
        onRemove("heatmap");
      },
    });
  }
  return items;
}

type Props = {
  meta: MetaPayload;
  filters: FilterSet;
  onApply: (filters: FilterSet) => void;
  triggerRef?: Ref<HTMLButtonElement>;
};

export function FilterDrawer({ meta, filters, onApply, triggerRef }: Props) {
  const clearHint = useId();
  const [draft, setDraft] = useState(filters);
  const [open, setOpen] = useState(false);
  const header = useRef<HTMLElement>(null);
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
        ref={triggerRef}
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
          ref={header}
          className="shrink-0 border-b border-border-hairline pb-3"
          onClose={close}
        >
          <h2 className="text-h4 font-semibold text-text-primary">Filters</h2>
          <div className="mt-2 flex items-center justify-between">
            <h3 className="text-small font-semibold text-text-small-strong">Applied filters</h3>
            <Button
              size="sm"
              color="tertiary"
              aria-describedby={count ? clearHint : undefined}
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
            <p id={clearHint} className="mb-2 text-caption text-text-small-strong">
              Clears applied filters and draft edits immediately.
            </p>
          )}
          <RemovableChips
            label="Applied filters"
            items={appliedChipItems(filters, remove)}
            className={(hasVisibleChips) =>
              hasVisibleChips
                ? "relative max-h-28 gap-1.5 overflow-y-auto overscroll-contain"
                : "pointer-events-none absolute inset-x-4 bottom-3 z-10 md:inset-x-6"
            }
            focusFallback={() =>
              header.current?.querySelector<HTMLButtonElement>('button[aria-label="Close"]') ?? null
            }
          />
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
