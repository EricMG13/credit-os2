import {
  Suspense,
  useCallback,
  useDeferredValue,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import { SearchLg } from "@untitledui/icons";
import { Tab, TabList, TabPanel, Tabs } from "react-aria-components";
import { Alert, Callout } from "@/components/alert/Alert";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { useRegisterQuickItems } from "../../clean-sheet/CleanShell";
import { CleanEmptyState, CleanErrorState } from "../../clean-sheet/Limitations";
import { useCanStart } from "./startAction";
import { getLibraryIndex } from "./publishedReport";
import { isUnreachable } from "./useResource";
import { groupIssuers, libraryChoices } from "./libraryRows/group";
import { analystChoice, filtersFromAddress, writeFiltersToAddress } from "./libraryTable/address";
import { libraryDesk, libraryTableRows, type LibraryReply } from "./libraryTable/adapter";
import { IssuerPinButton, type LibraryCellRender } from "./libraryTable/columns";
import { EvidenceHubTab } from "./libraryTable/EvidenceHubTab";
import { LIBRARY_FIELDS, LibraryFilterBar } from "./libraryTable/LibraryFilterBar";
import { LibraryTable } from "./libraryTable/LibraryTable";
import {
  filterLibraryRows,
  libraryFilterChoices,
  NO_LIBRARY_FILTERS,
  type LibraryFilters,
  type LibraryTableRow,
} from "./libraryTable/model";
import { libraryQuickItems } from "./libraryTable/quickItems";
import { withSearchText } from "./libraryTable/searchText";
import { usePinnedIssuers } from "./usePinnedIssuers";
import { AnalystMark } from "./iq/AnalystMark";
import { getMarks, useIqInputs, type MarksReply } from "./iq/api";
import type { PublishedItem } from "./library/PublishedShelf";
import type { IssuerGroup } from "./libraryRows/group";
import { retryableLazy, TabLoadBoundary } from "./retryableLazy";

const shelfChunk = retryableLazy(() => import("./library/PublishedShelf"));

type LibraryWithPublications = LibraryReply & { publishedItems?: readonly PublishedItem[] };

type LibraryTab = "issuers" | "evidence";
const tabFromAddress = (): LibraryTab =>
  new URLSearchParams(window.location.search).get("tab") === "evidence" ? "evidence" : "issuers";
const writeTabToAddress = (tab: LibraryTab) => {
  const u = new URL(window.location.href);
  if (tab === "evidence") u.searchParams.set("tab", "evidence");
  else u.searchParams.delete("tab");
  if (u.href !== window.location.href) window.history.replaceState(window.history.state, "", u);
};
type LibraryPortfolio = NonNullable<LibraryReply["portfolios"]>[number];
const portfolioId = (p: LibraryPortfolio) => `${p.portfolioScope}:${p.runFolder ?? ""}:${p.key}`;
const scopeFilter = (p: LibraryPortfolio) =>
  `${p.portfolioScope === "standing" ? "Standing" : "Fund"} · ${p.name}${p.portfolioScope !== "standing" && p.asOf ? ` · ${p.asOf}` : ""}${p.error ? " (unavailable)" : ""}`;

/** How reading the library failed: the request never arrived, or the service could not give it. */
type Problem = "unreachable" | "failed";
const PROBLEMS = {
  unreachable: {
    title: "The service cannot be reached",
    text: "Check that the Credit OS service is running, then try again.",
  },
  failed: {
    title: "The library could not be loaded",
    text: "Try again. If the library still won’t open, ask the person running Credit OS to check it.",
  },
} as const;

/** The library index, asked for again by `retry`; a failure stays on screen until the next answer. */
function useLibrary(enabled: boolean) {
  const [value, setValue] = useState<LibraryWithPublications | null>();
  const [problem, setProblem] = useState<Problem>();
  const [attempts, setAttempts] = useState(0);
  const [retrying, setRetrying] = useState(false);
  const retryingRef = useRef(false);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    getLibraryIndex(controller.signal).then(
      (index) => {
        if (controller.signal.aborted) return;
        retryingRef.current = false;
        // The wire shape is the reply (`LibraryReply`): the index plus the RV book and per-run extras.
        setValue(index);
        setProblem(undefined);
        setRetrying(false);
      },
      (failure: unknown) => {
        if (!controller.signal.aborted) {
          retryingRef.current = false;
          setValue(undefined); // the failure stands alone: no earlier rows beside it
          setProblem(isUnreachable(failure) ? "unreachable" : "failed");
          setRetrying(false);
        }
      },
    );
    return () => {
      controller.abort();
    };
  }, [attempts, enabled]);
  const retry = () => {
    if (retryingRef.current) return;
    retryingRef.current = true;
    setRetrying(true);
    setAttempts((count) => count + 1);
  };
  return { value, problem, retrying, retry };
}

/** Without the RV book the sector and rating columns hold nothing: one notice says why (O-19, proposed words). */
const DESK_NOTICE = "Sector and rating are not known: the RV book has not been read.";
const NO_DESK = new Set(["not configured", "unreadable", "absent"]);

function LoadingRows() {
  return (
    <div role="status" aria-label="Loading reports" className="grid gap-1.5">
      {[0, 1, 2].map((key) => (
        <div key={key} className="h-9 rounded-ds-sm bg-surface-subtle">
          <Skeleton lines={1} />
        </div>
      ))}
    </div>
  );
}

function EmptyLibrary({ readOnly }: { readOnly: boolean }) {
  return (
    <CleanEmptyState
      title="No reports yet"
      description={`Reports appear here after they’re published.${
        readOnly ? "" : " Start a run to publish the first."
      }`}
      action={readOnly ? undefined : { label: "Start run", href: "/start" }}
    />
  );
}

const scopeChoice = (value: string, label: string, keys: string[]) => ({ value, label, keys });
const SCOPE_FIELDS = ["portfolio", "watchlist"] as const;
type Scopes = Record<(typeof SCOPE_FIELDS)[number], ReturnType<typeof scopeChoice>[]>;

/** The analyst marks, read once while analyst inputs are on; a failure is logged. */
function useMarks(enabled: boolean) {
  const [marks, setMarks] = useState<MarksReply>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    getMarks(controller.signal).then(
      (reply) => {
        if (controller.signal.aborted) return;
        setMarks(reply);
        setFailed(false);
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        console.error("Could not load the analyst marks", failure);
        setFailed(true);
      },
    );
    return () => {
      controller.abort();
    };
  }, [enabled, attempt]);
  const retryMarks = useCallback(() => {
    setFailed(false);
    setAttempt((count) => count + 1);
  }, []);
  return {
    marks: enabled ? marks : undefined,
    marksFailed: enabled && failed,
    retryMarks,
  };
}

const ANALYST_CHOICES = [
  { value: "has", label: "Has analyst view" },
  { value: "needs", label: "Needs analyst view" },
];

/** A row's issuer projection: the mark of the latest run of the run the row draws (PD-6). */
function issuerMarkOf(marks: MarksReply, drawn: string | undefined) {
  const latest = drawn === undefined ? undefined : marks.runs[drawn]?.latestRun;
  return latest === undefined ? undefined : marks.issuers[latest];
}

function byAnalystView(
  rows: readonly LibraryTableRow[],
  view: NonNullable<LibraryFilters["analystView"]>,
  marks: MarksReply,
  groupOf: ReadonlyMap<string, IssuerGroup>,
) {
  return rows.filter((row) => issuerMarkOf(marks, groupOf.get(row.id)?.newest.id)?.[view]);
}

function activeSummary(filters: LibraryFilters, total: number, scope: Scopes) {
  const labels = SCOPE_FIELDS.filter((key) => filters[key]).map(
    (key) =>
      scope[key].find((option) => option.value === filters[key])?.label ?? `Unavailable ${key}`,
  );
  const parts = [
    filters.query.trim() ? `search "${filters.query.trim()}"` : "",
    filters.sectorL1 ? `sector ${filters.sectorL1}` : "",
    filters.sectorL2 ? `sector L2 ${filters.sectorL2}` : "",
    filters.pathway ? `pathway ${filters.pathway}` : "",
    filters.rating ? `rating ${filters.rating}` : "",
    filters.period ? `period ${filters.period}` : "",
    ANALYST_CHOICES.find((choice) => choice.value === filters.analystView)?.label ?? "",
    ...labels,
  ].filter(Boolean);
  return parts.length
    ? `Active filters (${parts.join(", ")}) returned 0 of ${String(total)} ${total === 1 ? "issuer" : "issuers"}.`
    : "Clear filters to see the full library.";
}

const TAB_LABELS = { issuers: "Issuers", evidence: "Evidence Hub" };
const TAB_LIST =
  "flex w-fit flex-wrap gap-0.5 rounded-ds-md border border-border-hairline bg-surface-subtle p-1";
const TAB_CLASS =
  "flex min-h-8 min-w-8 cursor-pointer items-center rounded-ds-sm border border-transparent px-3 text-small font-medium whitespace-nowrap text-text-secondary outline-focus hover:bg-surface-card hover:text-text-primary focus-visible:outline-2 focus-visible:outline-offset-2 selected:border-border-hairline selected:bg-surface-card selected:text-text-primary";

function LibraryBody({ index, readOnly }: { index: LibraryReply; readOnly: boolean }) {
  const [filters, setFilters] = useState<LibraryFilters>(filtersFromAddress);
  const search = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const onPopState = () => {
      setFilters(filtersFromAddress());
    };
    window.addEventListener("popstate", onPopState);
    return () => {
      window.removeEventListener("popstate", onPopState);
    };
  }, []);
  useEffect(() => {
    writeFiltersToAddress(filters);
  }, [filters]);

  const preview = Boolean(index.preview);
  const hideScopes = readOnly || preview;
  const { watchlists, canPin, isPinned, toggle, pending, error, clearError } = usePinnedIssuers({
    watchlists: index.watchlists,
    readOnly,
    preview,
    saveAuthority: index.saveAuthority,
  });
  const renderPin = useCallback<NonNullable<LibraryCellRender["pin"]>>(
    ({ coverageKey, issuer }) =>
      coverageKey ? (
        <IssuerPinButton
          name={issuer}
          pinned={isPinned(coverageKey)}
          pending={pending}
          onToggle={() => {
            void toggle(coverageKey);
          }}
        />
      ) : null,
    [isPinned, pending, toggle],
  );
  const { marks, marksFailed, retryMarks } = useMarks(useIqInputs() === true);
  const groups = useMemo(() => groupIssuers(index), [index]);
  // A chosen pathway changes which run draws for each issuer, so the groups and rows follow it;
  // the other filters' choices, and the pathway options, come from every run; the period choices
  // follow the pathway, so "(unavailable)" marks only a period no row under it carries.
  const pathway = filters.pathway ?? "all";
  const drawnGroups = useMemo(
    () => (pathway === "all" ? groups : groupIssuers(index, pathway)),
    [index, groups, pathway],
  );
  const groupOf = useMemo(
    () => new Map(drawnGroups.map((group) => [group.key, group])),
    [drawnGroups],
  );
  const allRows = useMemo(() => libraryTableRows(index), [index]);
  const drawnRows = useMemo(
    () => withSearchText(pathway === "all" ? allRows : libraryTableRows(index, pathway), groupOf),
    [index, allRows, pathway, groupOf],
  );
  const choices = useMemo(
    () => ({
      ...libraryFilterChoices(allRows),
      pathway: libraryChoices(index).pathways,
      period: libraryFilterChoices(drawnRows).period,
      portfolio: (hideScopes ? [] : (index.portfolios ?? [])).map((p) =>
        scopeChoice(portfolioId(p), scopeFilter(p), p.issuerKeys),
      ),
      watchlist: (hideScopes ? [] : (watchlists ?? [])).map((w) =>
        scopeChoice(w.id, w.name, w.issuerKeys ?? (w.kind === "issuers" ? w.items : [])),
      ),
      analystView: marks ? ANALYST_CHOICES : [],
    }),
    [allRows, drawnRows, index, hideScopes, watchlists, marks],
  );
  const { query, sectorL1, sectorL2, rating, period, portfolio, watchlist, analystView } = filters;
  const deferredQuery = useDeferredValue(query);
  const effectiveFilters = {
    ...filters,
    ...(hideScopes ? { portfolio: null, watchlist: null } : {}),
    analystView: marks ? analystView : null,
  };
  const rows = useMemo(() => {
    const base = filterLibraryRows(drawnRows, {
      query: deferredQuery,
      sectorL1,
      sectorL2,
      pathway: null,
      rating,
      period,
      portfolio,
      watchlist,
      analystView,
    });
    const viewed = marks && analystView ? byAnalystView(base, analystView, marks, groupOf) : base;
    if (hideScopes) return viewed;
    const scopeValues = { portfolio, watchlist };
    const selected = SCOPE_FIELDS.flatMap((field) => {
      const value = scopeValues[field];
      return value ? [new Set(choices[field].find((option) => option.value === value)?.keys)] : [];
    });
    return selected.length
      ? viewed.filter(
          ({ coverageKey }) => coverageKey && selected.every((keys) => keys.has(coverageKey)),
        )
      : viewed;
  }, [
    drawnRows,
    deferredQuery,
    sectorL1,
    sectorL2,
    rating,
    period,
    portfolio,
    watchlist,
    analystView,
    hideScopes,
    choices,
    marks,
    groupOf,
  ]);
  const renderMark = useMemo<LibraryCellRender["mark"]>(
    () =>
      marks
        ? (folder, place) => {
            const mark = place === "line" ? marks.runs[folder] : issuerMarkOf(marks, folder);
            return mark ? <AnalystMark mark={mark} /> : null;
          }
        : undefined,
    [marks],
  );
  useRegisterQuickItems(useMemo(() => libraryQuickItems(groups), [groups]));

  const hasFilters = JSON.stringify(effectiveFilters) !== JSON.stringify(NO_LIBRARY_FILTERS);
  const clear = () => {
    setFilters(NO_LIBRARY_FILTERS);
    search.current?.focus();
  };
  return (
    <div className="grid min-w-0 gap-3">
      {NO_DESK.has(libraryDesk(index)) && (
        <div
          role="note"
          className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 rounded-ds-sm border border-border-subtle bg-surface-subtle px-3 py-2 text-small text-text-small-strong"
        >
          <strong className="font-semibold text-text-primary">RV book</strong>
          <span>{DESK_NOTICE}</span>
        </div>
      )}
      {error && !hideScopes && (
        <Alert
          tone="error"
          title={error}
          action={
            <Button size="sm" color="secondary" onPress={clearError}>
              Dismiss
            </Button>
          }
        />
      )}
      {marksFailed && (
        <Alert
          tone="warning"
          title="Analyst marks could not be loaded."
          action={
            <Button size="sm" color="secondary" onPress={retryMarks}>
              Retry
            </Button>
          }
        >
          {filters.analystView
            ? "The analyst-view filter cannot be applied until marks load."
            : "Analyst marks and the analyst-view filter are unavailable until marks load."}
        </Alert>
      )}
      <LibraryFilterBar
        choices={choices}
        fields={LIBRARY_FIELDS}
        filters={effectiveFilters}
        searchRef={search}
        onChange={(change) => {
          setFilters((previous) => {
            const next = { ...previous, ...change };
            return { ...next, analystView: analystChoice(next.analystView) };
          });
        }}
        onClear={hasFilters ? clear : undefined}
      />
      {rows.length === 0 ? (
        <CleanEmptyState
          title="No issuers match these filters."
          description={activeSummary(
            { ...effectiveFilters, query: deferredQuery },
            drawnRows.length,
            choices,
          )}
          statusRole
          icon={SearchLg}
          action={{ label: "Show all issuers", onPress: clear }}
        />
      ) : (
        <LibraryTable
          rows={rows}
          groupOf={groupOf}
          completeness={index.completeness}
          signalState={index.signalState}
          pin={canPin ? renderPin : undefined}
          mark={renderMark}
        />
      )}
    </div>
  );
}

export function ReportLibrary({ readOnly = false }: { readOnly?: boolean }) {
  const [tab, setTab] = useState<LibraryTab>(tabFromAddress);
  const [shelfOpen, setShelfOpen] = useState(false);
  const shelfId = useId();
  useEffect(() => {
    document.title = "Library — Credit OS";
    const onPopState = () => {
      setTab(tabFromAddress());
    };
    window.addEventListener("popstate", onPopState);
    return () => {
      window.removeEventListener("popstate", onPopState);
    };
  }, []);
  const select = (selected: string | number) => {
    if (selected !== "issuers" && selected !== "evidence") return;
    setTab(selected);
    writeTabToAddress(selected);
  };
  const { value, problem, retrying, retry } = useLibrary(tab === "issuers");
  // No index and an index with no report are one state; with nothing to filter, no filter is shown.
  const canStart = useCanStart(readOnly, Boolean(value?.preview));
  const empty = value === null || value?.catalogue.real.length === 0;
  return (
    <Tabs selectedKey={tab} onSelectionChange={select} className="min-w-0">
      <header className="flex flex-wrap items-baseline justify-between gap-3 border-b border-[var(--cs-border)] pb-2">
        <h1 className="cs-heading font-display text-h1 text-text-primary">Library</h1>
        <TabList aria-label="Library sections" className={TAB_LIST}>
          {Object.entries(TAB_LABELS).map(([id, name]) => (
            <Tab key={id} id={id} className={TAB_CLASS}>
              {name}
            </Tab>
          ))}
        </TabList>
      </header>
      <TabPanel id="evidence" className="mt-2 grid min-w-0 gap-2">
        {tab === "evidence" && <EvidenceHubTab />}
      </TabPanel>
      <TabPanel id="issuers" className="min-w-0">
        <section className="mt-2 grid min-w-0 gap-2">
          {problem && (
            <CleanErrorState
              title={PROBLEMS[problem].title}
              description={PROBLEMS[problem].text}
              onRetry={retry}
              isRetrying={retrying}
            />
          )}
          {tab === "issuers" && value === undefined && !problem && <LoadingRows />}
          {value?.preview && <Callout title="Test preview">{value.preview.reason}</Callout>}
          {empty && <EmptyLibrary readOnly={!canStart} />}
          {value && !empty && <LibraryBody index={value} readOnly={readOnly} />}
          {value?.publishedItems !== undefined && (
            <div className="grid min-w-0 gap-2 border-t border-border-hairline pt-2">
              <Button
                size="sm"
                color="secondary"
                className="min-h-8 min-w-8 justify-self-start"
                aria-expanded={shelfOpen}
                aria-controls={shelfId}
                onPress={() => {
                  setShelfOpen((open) => !open);
                }}
              >
                Published deliverables
              </Button>
              <div id={shelfId} hidden={!shelfOpen}>
                {shelfOpen && (
                  <TabLoadBoundary
                    onRetry={() => {
                      shelfChunk.reset();
                    }}
                  >
                    <Suspense
                      fallback={
                        <p role="status" className="text-small text-text-small-strong">
                          Loading published deliverables…
                        </p>
                      }
                    >
                      <shelfChunk.Loaded items={value.publishedItems} />
                    </Suspense>
                  </TabLoadBoundary>
                )}
              </div>
            </div>
          )}
        </section>
      </TabPanel>
    </Tabs>
  );
}
