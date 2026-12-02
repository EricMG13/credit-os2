import { useMemo, type ReactElement, type RefObject } from "react";
import { SearchLg } from "@untitledui/icons";
import { SelectMenu } from "@/components/base/select/select-menu";
import type { libraryFilterChoices, LibraryFilters } from "./model";

type Choices = ReturnType<typeof libraryFilterChoices>;
type SelectField = Exclude<keyof LibraryFilters, "query">;

const ALL = "all";

const FIELDS: readonly { field: SelectField; label: string }[] = [
  { field: "sectorL1", label: "Sector L1" },
  { field: "sectorL2", label: "Sector L2" },
  { field: "pathway", label: "Pathway" },
  { field: "rating", label: "Rating" },
  { field: "period", label: "Period" },
];

/** "All", every choice, and a saved choice the library no longer holds, named as unavailable. */
function optionsFor(choices: readonly string[], value: string | null) {
  const unavailable =
    value !== null && !choices.includes(value) ? [{ value, label: `${value} (unavailable)` }] : [];
  return [
    { value: ALL, label: "All" },
    ...unavailable,
    ...choices.map((choice) => ({ value: choice, label: choice })),
  ];
}

function FilterSelect({
  label,
  choices,
  value,
  onChange,
}: {
  label: string;
  choices: readonly string[];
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

/** Search and the five filters above the table; the address holds their state (see `address.ts`). */
export function LibraryFilterBar({
  choices,
  filters,
  hasFilters,
  searchRef,
  onChange,
  onClear,
}: {
  choices: Choices;
  filters: LibraryFilters;
  hasFilters: boolean;
  searchRef: RefObject<HTMLInputElement | null>;
  onChange: (change: Partial<LibraryFilters>) => void;
  onClear: () => void;
}): ReactElement {
  return (
    <div className="cs-filter-bar">
      <label className="relative min-w-[16rem] max-w-full flex-1">
        <span className="sr-only">Search the library</span>
        <SearchLg
          aria-hidden
          className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-[var(--cs-ink-muted)]"
        />
        <input
          ref={searchRef}
          type="search"
          aria-label="Search the library"
          placeholder="Search issuers, sectors, dates"
          value={filters.query}
          onChange={(event) => {
            onChange({ query: event.currentTarget.value });
          }}
          className="cs-filter-input"
        />
      </label>
      {FIELDS.map(({ field, label }) =>
        choices[field].length > 0 || filters[field] !== null ? (
          <FilterSelect
            key={field}
            label={label}
            choices={choices[field]}
            value={filters[field]}
            onChange={(value) => {
              onChange({ [field]: value });
            }}
          />
        ) : null,
      )}
      {hasFilters && (
        <button type="button" onClick={onClear} className="cs-util-btn">
          Clear filters
        </button>
      )}
    </div>
  );
}
