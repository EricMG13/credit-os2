// The feed's controls: Top or Latest (beside the view title), the kind tabs and the search field.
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
        <ButtonGroupItem key={id} id={id}>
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
      <div className="mt-5 flex flex-wrap items-center gap-3">
        {/* The six tabs wrap where the page is narrower than their row. */}
        <TabList
          aria-label="Kind of story"
          size="sm"
          className="w-auto max-w-full flex-wrap gap-y-2"
        >
          {KINDS.map(([id, label]) => (
            <Tab key={id} id={id} className="min-h-8 min-w-8">
              {label}
            </Tab>
          ))}
        </TabList>
        {/* Beside the tabs it takes up to 280px and gives way before it drops to its own row. */}
        <div className="w-full md:ml-auto md:w-auto md:max-w-70 md:min-w-48 md:flex-1">
          <Input
            ref={field}
            icon={SearchLg}
            placeholder="Search stories"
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
      </div>
      {onWindowFilter || onMarketFilter ? (
        <div className="mt-3 flex flex-col gap-2">
          {collapseEmptyFilters ? (
            <div className="flex flex-wrap items-center gap-2">
              {windowFilter && onWindowFilter ? (
                <button
                  type="button"
                  aria-pressed
                  onClick={() => {
                    onWindowFilter(null);
                  }}
                  className={cx(
                    "min-h-8 cursor-pointer rounded-ds-sm border border-action bg-surface-selected px-2.5 text-caption font-medium text-text-link",
                    TARGET,
                    FOCUS,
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
                    "min-h-8 cursor-pointer rounded-ds-sm border border-action bg-surface-selected px-2.5 text-caption font-medium text-text-link",
                    TARGET,
                    FOCUS,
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
                  "min-h-8 cursor-pointer rounded-ds-sm border border-border-hairline bg-surface-card px-2.5 text-caption font-medium text-text-secondary hover:bg-surface-subtle hover:text-text-primary",
                  TARGET,
                  FOCUS,
                )}
              >
                {showEmptyFilters ? "Hide empty filters" : "Show empty filters"}
              </button>
            </div>
          ) : null}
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
                        ? "border-action bg-surface-selected text-text-link"
                        : "border-border-hairline bg-surface-card text-text-secondary hover:bg-surface-subtle hover:text-text-primary",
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
                "flex flex-wrap items-center gap-2 text-caption text-text-tertiary",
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
