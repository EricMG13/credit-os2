import { useMemo, type ReactElement, type RefObject } from "react";
import { SearchLg } from "@untitledui/icons";
import { SelectMenu } from "@/components/base/select/select-menu";
import type { LibraryFilters } from "./model";

export type FilterChoice = { value: string; label: string };
type SelectField = Exclude<keyof LibraryFilters, "query">;

const ALL = "all";

export const LIBRARY_FIELDS: readonly { field: SelectField; label: string }[] = [
  { field: "sectorL1", label: "Sector L1" },
  { field: "sectorL2", label: "Sector L2" },
  { field: "pathway", label: "Pathway" },
  { field: "rating", label: "Rating" },
  { field: "period", label: "Period" },
  { field: "portfolio", label: "Portfolio" },
  { field: "watchlist", label: "Watchlist" },
  { field: "analystView", label: "Analyst view" },
];

/** "All", every choice, and a saved choice the library no longer holds, named as unavailable. */
function optionsFor(choices: readonly (string | FilterChoice)[], value: string | null) {
  const options = choices.map((choice) =>
    typeof choice === "string" ? { value: choice, label: choice } : choice,
  );
  const unavailable =
    value !== null && !options.some((option) => option.value === value)
      ? [{ value, label: `${value} (unavailable)` }]
      : [];
  return [{ value: ALL, label: "All" }, ...unavailable, ...options];
}

function FilterSelect({
  label,
  choices,
  value,
  onChange,
}: {
  label: string;
  choices: readonly (string | FilterChoice)[];
  value: string | null;
  onChange: (value: string | null) => void;
}) {
  const options = useMemo(() => optionsFor(choices, value), [choices, value]);
  return (
    <SelectMenu
      label={label}
      options={options}
      value={value ?? ALL}
      onChange={(chosen) => {
        onChange(chosen === ALL ? null : chosen);
      }}
    />
  );
}

export function LibraryFilterBar<K extends string>({
  choices,
  fields,
  filters,
  searchRef,
  onChange,
  onClear,
  search = { label: "Search the library", placeholder: "Search issuers, sectors, dates" },
}: {
  choices: Partial<Record<K, readonly (string | FilterChoice)[]>>;
  fields: readonly { field: K; label: string }[];
  filters: Record<K, string | null> & { query: string };
  searchRef: RefObject<HTMLInputElement | null>;
  onChange: (change: { query: string } | Partial<Record<K, string | null>>) => void;
  onClear?: () => void;
  search?: { label: string; placeholder: string; maxLength?: number };
}): ReactElement {
  return (
    <div className="cs-filter-bar">
      <label className="relative block min-w-[16rem] max-w-full flex-1">
        <span className="sr-only">{search.label}</span>
        <SearchLg
          aria-hidden
          className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-[var(--cs-ink-muted)]"
        />
        <input
          ref={searchRef}
          type="search"
          maxLength={search.maxLength}
          aria-label={search.label}
          placeholder={search.placeholder}
          value={filters.query}
          onChange={(event) => {
            onChange({ query: event.currentTarget.value });
          }}
          className="cs-filter-input"
        />
      </label>
      {fields.map(({ field, label }) =>
        choices[field]?.length || filters[field] !== null ? (
          <FilterSelect
            key={field}
            label={label}
            choices={choices[field] ?? []}
            value={filters[field]}
            onChange={(value) => {
              onChange({ [field]: value } as Partial<Record<K, string | null>>);
            }}
          />
        ) : null,
      )}
      {onClear && (
        <button type="button" onClick={onClear} className="cs-util-btn h-9">
          Clear filters
        </button>
      )}
    </div>
  );
}
