// The feed's controls: kind tabs, story toolbar and optional filters.
// All state lives in FeedPage; these draw it and report changes.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { SearchLg } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { ButtonGroup, ButtonGroupItem } from "@/components/base/button-group/button-group";
import { Input } from "@/components/base/input/input";
import { Tab, TabList, TabPanel, Tabs } from "@/components/application/tabs/tabs";
import { Segmented } from "@/components/kit/Segmented";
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
/** A market post is one a day and has no tab of its own: it is under All. */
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

/** The kind tabs without All, in tab order: the one source of the kinds' words. */
export const KIND_TABS = KINDS.flatMap(([id, label]) =>
  id === "all" ? [] : [[id, label] as const],
);

/** A key the kit's controls report must be one of ours; anything else is a wiring fault. */
function pick<T extends string>(options: [T, string][], key: unknown): T {
  const found = options.find(([id]) => id === key);
  if (found === undefined)
    throw new Error(`the control reported an unknown choice "${String(key)}"`);
  return found[0];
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
  collapseEmptyFilters = false,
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
  collapseEmptyFilters?: boolean;
  filtersDisabled?: boolean;
  leading?: ReactNode;
  trailing?: ReactNode;
  /** Drawn between the controls and the panel (the new-stories pill, the alert and the status line). */
  above: ReactNode;
  /** The list for the chosen kind: it sits in the panel the selected tab names. */
  children: ReactNode;
}) {
  const [showEmptyFilters, setShowEmptyFilters] = useState(false);
  const showFilterGroups = !collapseEmptyFilters || showEmptyFilters;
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
  return (
    <Tabs
      selectedKey={kind}
      onSelectionChange={(key) => {
        onKind(pick(KINDS, key));
      }}
    >
      <TabList aria-label="Kind of story" size="sm" className="mt-4 w-full flex-wrap gap-y-2">
        {KINDS.map(([id, label]) => (
          <Tab
            key={id}
            id={id}
            className={({ isSelected }) =>
              cx("min-h-8 min-w-8", !isSelected && "text-text-small-strong")
            }
          >
            {label}
          </Tab>
        ))}
      </TabList>
      <div className="mt-3 flex flex-wrap items-center gap-2">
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
        {trailing}
        {collapseEmptyFilters && (onWindowFilter || onMarketFilter) ? (
          <>
            {windowFilter && onWindowFilter ? (
              <button
                type="button"
                aria-pressed
                onClick={() => {
                  onWindowFilter(null);
                }}
                className={cx(
                  TARGET,
                  FOCUS,
                  "min-h-9 cursor-pointer rounded-ds-sm border px-2.5 text-caption font-medium",
                  ACTIVE_FILTER_PILL,
                )}
              >
                {windowFilter} ×
              </button>
            ) : null}
            {marketFilter && onMarketFilter ? (
              <button
                type="button"
                aria-pressed
                onClick={() => {
                  onMarketFilter(null);
                }}
                className={cx(
                  TARGET,
                  FOCUS,
                  "min-h-9 cursor-pointer rounded-ds-sm border px-2.5 text-caption font-medium",
                  ACTIVE_FILTER_PILL,
                )}
              >
                {marketFilter} ×
              </button>
            ) : null}
            <button
              type="button"
              aria-expanded={showEmptyFilters}
              onClick={() => {
                setShowEmptyFilters((was) => !was);
              }}
              className={cx(
                TARGET,
                FOCUS,
                "min-h-9 cursor-pointer rounded-ds-sm border border-border-control bg-surface-card px-2.5 text-caption font-medium text-text-small-strong hover:bg-surface-subtle",
              )}
            >
              {showEmptyFilters ? "Hide empty filters" : "Show empty filters"}
            </button>
          </>
        ) : null}
      </div>
      {(showFilterGroups || filterMeta || filterLoading) && (onWindowFilter || onMarketFilter) ? (
        <div className="mt-3 flex flex-col gap-2">
          {showFilterGroups && onWindowFilter ? (
            filtersDisabled ? (
              <div
                role="group"
                aria-label="Time window"
                className="flex w-fit max-w-full flex-wrap gap-0.5 rounded-ds-md border border-border-hairline bg-surface-subtle p-1"
              >
                {(["all", ...SIGNAL_WINDOWS] as const).map((key) => {
                  const label = key === "all" ? "All" : key;
                  const active = (windowFilter ?? "all") === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      disabled
                      aria-pressed={active}
                      className={cx(
                        "flex min-h-8 items-center rounded-ds-sm border px-3 text-small font-medium whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-50 max-[480px]:min-h-11",
                        active
                          ? "border-border-hairline bg-surface-card text-text-primary"
                          : "border-transparent text-text-secondary",
                      )}
                    >
                      {label}
                    </button>
                  );
                })}
              </div>
            ) : (
              <Segmented
                label="Time window"
                className="border-border-control [&>button[aria-pressed=false]]:text-text-small-strong not-forced-colors:[&_[data-motion]]:border-pastel-blue-ink"
                current={windowFilter ?? "all"}
                onSelect={(selected) => {
                  onWindowFilter(selected === "all" ? null : (selected as SignalWindow));
                }}
                segments={[
                  { key: "all", label: "All" },
                  ...SIGNAL_WINDOWS.map((item) => ({ key: item, label: item })),
                ]}
              />
            )
          ) : null}
          {showFilterGroups && onMarketFilter ? (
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
          {filterMeta || filterLoading ? (
            <div
              role="status"
              className={cx(
                "flex flex-wrap items-center gap-2 text-caption text-text-small-strong",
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
        </div>
      ) : null}
      {above}
      <TabPanel key={kind} id={kind}>
        {children}
      </TabPanel>
    </Tabs>
  );
}
