// The feed toolbar draws filters controlled by FeedPage and owns the market disclosure.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ChevronDown, SearchLg } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { ButtonGroup, ButtonGroupItem } from "@/components/base/button-group/button-group";
import { Input } from "@/components/base/input/input";
import { cx } from "@/utils/cx";
import { FOCUS, TARGET } from "./parts/classes";

export const SIGNAL_WINDOWS = ["1W", "1M", "3M", "6M", "YTD", "1Y"] as const;
export type SignalWindow = (typeof SIGNAL_WINDOWS)[number];

export const SIGNAL_MARKETS = [
  "Leveraged Loans",
  "High Yield Bonds",
  "Investment Grade",
  "CLOs",
  "Private Credit",
  "Rates & Macro",
  "Primary Issuance",
  "Distressed & LME",
] as const;
export type SignalMarketName = (typeof SIGNAL_MARKETS)[number];

export type FeedFilterMeta = {
  totalMatching: number | null;
  truncated: boolean;
  lanesStatus: Record<string, string>;
};

const LANE_LABELS: Record<string, string> = {
  archive: "Archive",
  vendor_email: "Vendor email",
  web_search: "Web search",
};

function laneLabel(lane: string): string {
  return LANE_LABELS[lane] ?? lane.replace(/_/g, " ");
}

export type FeedOrder = "top" | "latest";
/** A market post is one a day and has no kind filter of its own: it is under All. */
export type FeedKind = "all" | "regulator" | "news" | "ratings" | "research" | "filing";

const ORDERS: [FeedOrder, string][] = [
  ["top", "Top"],
  ["latest", "Latest"],
];
const ACTIVE_FILTER_PILL =
  "border-pastel-blue-ink bg-surface-selected text-text-primary inset-ring-1 inset-ring-pastel-blue-ink forced-colors:border-dashed";

const KINDS: [FeedKind, string][] = [
  ["all", "All"],
  ["regulator", "Regulatory cases"],
  ["news", "News"],
  ["ratings", "Rating actions"],
  ["research", "Research"],
  ["filing", "Filings"],
];

/** The kinds without All, in display order: the one source of the kinds' words. */
export const KIND_TABS = KINDS.flatMap(([id, label]) =>
  id === "all" ? [] : [[id, label] as const],
);

/** A key the kit's controls report must be one of ours; anything else is a wiring fault. */
function pick<T extends string>(options: readonly (readonly [T, string])[], key: unknown): T {
  const found = options.find(([id]) => id === key);
  if (found === undefined)
    throw new Error(`the control reported an unknown choice "${String(key)}"`);
  return found[0];
}

const WINDOWS = [
  ["all", "All"],
  ...SIGNAL_WINDOWS.map((value) => [value, value] as const),
] as const;

function FeedChoice<T extends string>({
  label,
  value,
  options,
  onChange,
  disabled = false,
  controls,
}: {
  label: string;
  value: T;
  options: readonly (readonly [T, string])[];
  onChange: (value: T) => void;
  disabled?: boolean;
  controls?: string;
}) {
  const id = useId();
  return (
    <div className="flex items-center gap-2">
      <label htmlFor={id} className="text-caption font-medium text-text-secondary">
        {label}
      </label>
      <select
        id={id}
        value={value}
        aria-controls={controls}
        disabled={disabled}
        onChange={(event) => {
          onChange(pick(options, event.currentTarget.value));
        }}
        className={cx(
          TARGET,
          FOCUS,
          "min-h-9 min-w-8 cursor-pointer rounded-ds-sm border border-border-control bg-surface-card px-2 text-small font-medium text-text-primary disabled:cursor-not-allowed disabled:opacity-50",
        )}
      >
        {options.map(([key, name]) => (
          <option key={key} value={key}>
            {name}
          </option>
        ))}
      </select>
    </div>
  );
}

export function OrderToggle({
  order,
  onOrder,
}: {
  order: FeedOrder;
  onOrder: (order: FeedOrder) => void;
}) {
  return (
    <ButtonGroup
      size="sm"
      aria-label="Order of stories"
      selectedKeys={[order]}
      disallowEmptySelection
      onSelectionChange={(keys) => {
        const [key] = keys;
        onOrder(pick(ORDERS, key));
      }}
    >
      {ORDERS.map(([id, label]) => (
        <ButtonGroupItem
          key={id}
          id={id}
          className="text-text-small-strong hover:text-text-primary selected:z-1 selected:bg-surface-selected selected:text-text-primary selected:before:border-2 not-forced-colors:selected:before:border-pastel-blue-ink forced-colors:selected:before:border-[Highlight] forced-colors:selected:before:[forced-color-adjust:none]"
        >
          {label}
        </ButtonGroupItem>
      ))}
    </ButtonGroup>
  );
}

/** True when a key press should move focus to the search field. */
function wantsSearch(event: KeyboardEvent): boolean {
  if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return false;
  const target = event.target;
  const typing =
    target instanceof HTMLElement &&
    (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
  return !typing && document.querySelector("dialog[open], [role='dialog']") === null;
}

export function FeedControls({
  kind,
  onKind,
  query,
  onQuery,
  windowFilter = null,
  onWindowFilter,
  marketFilter = null,
  onMarketFilter,
  filterMeta = null,
  filterLoading = false,
  filtersDisabled = false,
  leading,
  trailing,
  above,
  children,
}: {
  kind: FeedKind;
  onKind: (kind: FeedKind) => void;
  query: string;
  onQuery: (query: string) => void;
  windowFilter?: SignalWindow | null;
  onWindowFilter?: (window: SignalWindow | null) => void;
  marketFilter?: SignalMarketName | null;
  onMarketFilter?: (market: SignalMarketName | null) => void;
  filterMeta?: FeedFilterMeta | null;
  filterLoading?: boolean;
  filtersDisabled?: boolean;
  leading?: ReactNode;
  trailing?: ReactNode;
  /** Drawn between the controls and the panel (the new-stories pill, the alert and the status line). */
  above: ReactNode;
  /** The feed results for the current filters. */
  children: ReactNode;
}) {
  const [filtersOpen, setFiltersOpen] = useState(false);
  const filtersId = useId();
  const resultsId = useId();
  const toggle = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const listen = (event: KeyboardEvent) => {
      if (!wantsSearch(event)) return;
      event.preventDefault();
      field.current?.focus();
    };
    document.addEventListener("keydown", listen);
    return () => {
      document.removeEventListener("keydown", listen);
    };
  }, []);
  const windowChoice = onWindowFilter ? (
    <FeedChoice
      label="Time window"
      value={windowFilter ?? "all"}
      options={WINDOWS}
      onChange={(value) => {
        onWindowFilter(value === "all" ? null : value);
      }}
      disabled={filtersDisabled}
      controls={resultsId}
    />
  ) : null;
  const canShowFilters = onMarketFilter !== undefined || (filtersDisabled && windowChoice !== null);
  return (
    <>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        {leading}
        <div className="min-w-44 flex-1 sm:max-w-70">
          <Input
            ref={field}
            icon={SearchLg}
            placeholder="Search stories"
            className="[&_input]:py-1.5 [&_input]:placeholder:text-text-small-strong"
            value={query}
            onChange={onQuery}
            onKeyDown={(event) => {
              if (event.key === "Escape" && query !== "") {
                event.preventDefault();
                onQuery("");
              }
            }}
          />
        </div>
        <FeedChoice
          label="Kind of story"
          value={kind}
          options={KINDS}
          onChange={onKind}
          controls={resultsId}
        />
        {filtersDisabled ? null : windowChoice}
        {canShowFilters ? (
          <>
            <button
              ref={toggle}
              type="button"
              aria-expanded={filtersOpen}
              aria-controls={filtersOpen ? filtersId : undefined}
              onClick={() => {
                setFiltersOpen((was) => !was);
              }}
              className={cx(
                TARGET,
                FOCUS,
                "inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-ds-sm border border-border-control bg-surface-card px-2.5 text-caption font-medium text-text-small-strong hover:bg-surface-subtle",
              )}
            >
              Filters
              <ChevronDown
                aria-hidden="true"
                className={cx("size-4", filtersOpen && "rotate-180")}
              />
            </button>
            {!filtersOpen && marketFilter && onMarketFilter ? (
              <button
                type="button"
                aria-label={`Clear market filter: ${marketFilter}`}
                onClick={() => {
                  onMarketFilter(null);
                  toggle.current?.focus();
                }}
                className={cx(
                  TARGET,
                  FOCUS,
                  "min-h-9 cursor-pointer rounded-ds-sm border px-2.5 text-caption font-medium",
                  ACTIVE_FILTER_PILL,
                )}
              >
                {marketFilter} <span aria-hidden="true">×</span>
              </button>
            ) : null}
          </>
        ) : null}
        {trailing}
      </div>
      {canShowFilters && filtersOpen ? (
        <div id={filtersId} className="mt-3 flex flex-col gap-2">
          {filtersDisabled ? windowChoice : null}
          {onMarketFilter ? (
            <div
              role="group"
              aria-label="Market filter"
              className="flex flex-wrap items-center gap-1.5"
            >
              {(["All markets", ...SIGNAL_MARKETS] as const).map((label) => {
                const value = label === "All markets" ? null : label;
                const active = marketFilter === value;
                return (
                  <button
                    key={label}
                    type="button"
                    disabled={filtersDisabled}
                    aria-pressed={active}
                    onClick={() => {
                      onMarketFilter(value);
                    }}
                    className={cx(
                      "rounded-ds-sm border px-2.5 text-caption font-medium transition duration-100 disabled:cursor-not-allowed disabled:opacity-50",
                      !filtersDisabled && "cursor-pointer",
                      TARGET,
                      FOCUS,
                      active
                        ? ACTIVE_FILTER_PILL
                        : "border-border-control bg-surface-card text-text-small-strong hover:bg-surface-subtle",
                    )}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          ) : null}
        </div>
      ) : null}
      {filterMeta || filterLoading ? (
        <div
          role="status"
          className={cx(
            "mt-3 flex flex-wrap items-center gap-2 text-caption text-text-small-strong",
            // An empty row reserves the small badge's line height plus vertical padding.
            filterLoading && "min-h-5.5",
          )}
        >
          {filterMeta && (
            <>
              {filterMeta.totalMatching === null ? (
                filterMeta.truncated && <span>More results available to search</span>
              ) : (
                <span className="font-mono tabular-nums">
                  {String(filterMeta.totalMatching)} matching
                  {filterMeta.truncated ? " (more results available)" : ""}
                </span>
              )}
              {Object.entries(filterMeta.lanesStatus).map(([lane, status]) => (
                <Badge
                  key={lane}
                  size="sm"
                  color={status === "active" || status === "searched" ? "brand" : "gray"}
                >
                  {laneLabel(lane)}: {status}
                </Badge>
              ))}
            </>
          )}
        </div>
      ) : null}
      {above}
      <section key={kind} id={resultsId} aria-label="Feed results">
        {children}
      </section>
    </>
  );
}
