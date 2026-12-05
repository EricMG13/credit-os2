import { useEffect, useMemo, useRef, useState } from "react";
import { SearchLg } from "@untitledui/icons";
import { Skeleton } from "@/components/gap/Skeleton";
import { Callout } from "@/components/alert/Alert";
import { useRegisterQuickItems } from "../../clean-sheet/CleanShell";
import { CleanEmptyState, CleanErrorState } from "../../clean-sheet/Limitations";
import { useCanStart } from "./startAction";
import { getLibraryIndex } from "./publishedReport";
import { isUnreachable } from "./useResource";
import { groupIssuers, libraryChoices } from "./libraryRows/group";
import { filtersFromAddress, writeFiltersToAddress } from "./libraryTable/address";
import { libraryDesk, libraryTableRows, type LibraryReply } from "./libraryTable/adapter";
import { LibraryFilterBar } from "./libraryTable/LibraryFilterBar";
import { LibraryTable } from "./libraryTable/LibraryTable";
import {
  filterLibraryRows,
  libraryFilterChoices,
  NO_LIBRARY_FILTERS,
  type LibraryFilters,
} from "./libraryTable/model";
import { libraryQuickItems } from "./libraryTable/quickItems";
import { withSearchText } from "./libraryTable/searchText";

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
function useLibrary() {
  const [value, setValue] = useState<LibraryReply | null>();
  const [problem, setProblem] = useState<Problem>();
  const [attempts, setAttempts] = useState(0);
  const [retrying, setRetrying] = useState(false);
  const retryingRef = useRef(false);
  useEffect(() => {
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
          setProblem(isUnreachable(failure) ? "unreachable" : "failed");
          setRetrying(false);
        }
      },
    );
    return () => {
      controller.abort();
    };
  }, [attempts]);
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

function activeSummary(filters: LibraryFilters, total: number) {
  const parts = [
    filters.query.trim() ? `search "${filters.query.trim()}"` : "",
    filters.sectorL1 ? `sector ${filters.sectorL1}` : "",
    filters.sectorL2 ? `sector L2 ${filters.sectorL2}` : "",
    filters.pathway ? `pathway ${filters.pathway}` : "",
    filters.rating ? `rating ${filters.rating}` : "",
    filters.period ? `period ${filters.period}` : "",
  ].filter(Boolean);
  return parts.length
    ? `Active filters (${parts.join(", ")}) returned 0 of ${String(total)} ${total === 1 ? "issuer" : "issuers"}.`
    : "Clear filters to see the full library.";
}

function LibraryBody({ index }: { index: LibraryReply }) {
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
    }),
    [allRows, drawnRows, index],
  );
  const rows = useMemo(
    () => filterLibraryRows(drawnRows, { ...filters, pathway: null }),
    [drawnRows, filters],
  );
  useRegisterQuickItems(useMemo(() => libraryQuickItems(groups), [groups]));

  const hasFilters = JSON.stringify(filters) !== JSON.stringify(NO_LIBRARY_FILTERS);
  const clear = () => {
    setFilters(NO_LIBRARY_FILTERS);
    search.current?.focus();
  };
  return (
    <div className="grid min-w-0 gap-3">
      {NO_DESK.has(libraryDesk(index)) && <Callout title="RV book">{DESK_NOTICE}</Callout>}
      <LibraryFilterBar
        choices={choices}
        filters={filters}
        hasFilters={hasFilters}
        searchRef={search}
        onChange={(change) => {
          setFilters((previous) => ({ ...previous, ...change }));
        }}
        onClear={clear}
      />
      {rows.length === 0 ? (
        <CleanEmptyState
          title="No issuers match these filters."
          description={activeSummary(filters, drawnRows.length)}
          statusRole
          icon={SearchLg}
          action={{ label: "Show all issuers", onPress: clear }}
        />
      ) : (
        <LibraryTable rows={rows} groupOf={groupOf} />
      )}
    </div>
  );
}

export function ReportLibrary({ readOnly = false }: { readOnly?: boolean }) {
  const { value, problem, retrying, retry } = useLibrary();
  useEffect(() => {
    document.title = "Library — Credit OS";
  }, []);
  // No index and an index with no report are one state; with nothing to filter, no filter is shown.
  const canStart = useCanStart(readOnly, Boolean(value?.preview));
  const empty = value === null || value?.catalogue.real.length === 0;
  return (
    <>
      <header className="flex flex-wrap items-baseline justify-between gap-3 border-b border-[var(--cs-border)] pb-2">
        <h1 className="cs-heading font-display text-h1 text-text-primary">Library</h1>
      </header>
      <section className="mt-2 grid gap-2">
        {problem && (
          <CleanErrorState
            title={PROBLEMS[problem].title}
            description={PROBLEMS[problem].text}
            onRetry={retry}
            isRetrying={retrying}
          />
        )}
        {value === undefined && !problem && <LoadingRows />}
        {value?.preview && <Callout title="Test preview">{value.preview.reason}</Callout>}
        {empty && <EmptyLibrary readOnly={!canStart} />}
        {value && !empty && <LibraryBody index={value} />}
      </section>
    </>
  );
}
