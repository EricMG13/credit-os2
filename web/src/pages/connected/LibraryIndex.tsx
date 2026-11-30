import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type SetStateAction,
} from "react";
import { ArrowUp, ChevronDown, FileSearch02, SearchLg } from "@untitledui/icons";
import { Skeleton } from "@/components/gap/Skeleton";
import { Callout } from "@/components/alert/Alert";
import { useRegisterQuickItems } from "../../clean-sheet/CleanShell";
import type { PaletteDestination } from "../../clean-sheet/CommandPalette";
import { CleanEmptyState, CleanErrorState, InlineLimitation } from "../../clean-sheet/Limitations";
import { useCanStart } from "./startAction";
import { getLibraryIndex, reportPath, runPathway, type LibraryIndex } from "./publishedReport";
import { isUnreachable } from "./useResource";
import {
  groupIssuers,
  libraryChoices,
  matchesQuery,
  RUN_STATES,
  sectorSlots,
  type IssuerGroup,
  type SectorSlot,
} from "./libraryRows/group";
import { figureChange } from "./libraryRows/FigureMark";
import { Legend, type LegendColour, type LegendEntry } from "./report/leads/kit/marks/Legend";
import {
  disambiguateTimes,
  FIGURE_KEYS,
  IssuerRow,
  ordinal,
  ROW_COLUMNS,
  shortPathway,
} from "./libraryRows/IssuerRow";
import { asOfDate, shortAsOfDate } from "./runFigures";

type LibraryFilters = { query: string; sector: string; pathway: string; state: string };

function filtersFromAddress(): LibraryFilters {
  const query = new URLSearchParams(window.location.search);
  return {
    query: query.get("q") ?? "",
    sector: query.get("sector") ?? "all",
    pathway: query.get("pathway") ?? "all",
    state: query.get("state") ?? "all",
  };
}

/** Whether a row draws a tint or an arrow-only cell, which the tint legend explains. */
function drawsChange({ newest }: IssuerGroup) {
  return FIGURE_KEYS.some((key) => {
    const change = figureChange(key, newest.metrics[key]);
    return (
      change !== undefined &&
      (change.kind === "better" ||
        change.kind === "worse" ||
        change.sign === 1 ||
        change.sign === -1)
    );
  });
}

function TintSwatch({ tone }: { tone: "better" | "worse" }) {
  return <span aria-hidden="true" data-tint-swatch={tone} className="cs-tint-swatch" />;
}

/** A sector slot as the legend names its colour. */
const CATEGORY = {
  3: "category-3",
  4: "category-4",
  5: "category-5",
  6: "category-6",
  8: "category-8",
} as const satisfies Record<SectorSlot, LegendColour>;

/** What a tinted cell, a grey arrow, and the source trace icon mean, in words beside each mark. */
function TintLegend() {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-caption text-text-secondary">
      <div role="group" aria-label="Tint colours">
        <ul className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <li className="inline-flex items-center gap-1.5">
            <TintSwatch tone="better" />
            <span>Green: better</span>
          </li>
          <li className="inline-flex items-center gap-1.5">
            <TintSwatch tone="worse" />
            <span>Orange: worse</span>
          </li>
          <li className="inline-flex items-center gap-1.5">
            <ArrowUp aria-hidden="true" className="size-3 flex-none text-text-secondary" />
            <span>Grey arrow: no better or worse is drawn</span>
          </li>
        </ul>
      </div>
      <span className="inline-flex items-center gap-1.5">
        <FileSearch02 aria-hidden="true" className="size-3.5 flex-none text-text-tertiary" />
        <span>Source trace</span>
      </span>
    </div>
  );
}

function FilterSelect({
  label,
  choices,
  value,
  onChange,
}: {
  label: string;
  choices: readonly string[];
  value: string;
  onChange: (value: string) => void;
}) {
  const id = useId();
  const missing = value !== "all" && !choices.includes(value);
  return (
    <div role="group" aria-label={label} className="flex min-w-0 max-w-full items-center gap-1.5">
      <label
        htmlFor={id}
        className="text-xs font-medium whitespace-nowrap text-[var(--cs-ink-muted)]"
      >
        {label}
      </label>
      <div className="relative flex min-w-0 items-center">
        <select
          id={id}
          aria-label={label}
          value={value}
          onChange={(event) => {
            onChange(event.currentTarget.value);
          }}
          className="cs-filter-select"
        >
          <option value="all">All</option>
          {missing && <option value={value}>{`${value} (unavailable)`}</option>}
          {label === "Sector" && (
            <option disabled>Exact match to the issuer’s reported sector</option>
          )}
          {choices.map((choice) => (
            <option key={choice} value={choice}>
              {choice}
            </option>
          ))}
        </select>
        <ChevronDown
          aria-hidden="true"
          className="pointer-events-none absolute right-2 size-4 text-[var(--cs-ink-muted)]"
        />
      </div>
    </div>
  );
}

function MatchRuns({
  snapshot,
  groups,
  rows,
  totalIssuers,
  hasFilters,
  filters,
  setFilters,
}: {
  snapshot: LibraryIndex;
  groups: IssuerGroup[];
  rows: IssuerGroup[];
  totalIssuers: number;
  hasFilters: boolean;
  filters: LibraryFilters;
  setFilters: Dispatch<SetStateAction<LibraryFilters>>;
}) {
  const search = useRef<HTMLInputElement>(null);
  const { sectors, pathways } = libraryChoices(snapshot);
  const states = RUN_STATES.filter((state) => groups.some((group) => group.state === state));
  const slots = sectorSlots(snapshot);
  const shownSectors = new Set(rows.map((group) => group.newest.sector).filter(Boolean));
  const fullLegend: LegendEntry[] = [...slots]
    .filter(([sector]) => shownSectors.has(sector))
    .map(([sector, slot]) => ({
      kind: "dot",
      tone: CATEGORY[slot],
      text: sector,
    }));
  const sectorLegend =
    fullLegend.length > 6
      ? [
          ...fullLegend.slice(0, 5),
          {
            kind: "dot" as const,
            tone: "category-8" as const,
            text: `+${String(fullLegend.length - 5)} more sectors`,
          },
        ]
      : fullLegend;
  const tinted = rows.some(drawsChange);
  const choose = (change: Partial<LibraryFilters>) => {
    setFilters((previous) => ({ ...previous, ...change }));
  };
  const clearFilters = () => {
    choose({ query: "", sector: "all", pathway: "all", state: "all" });
    search.current?.focus();
  };
  const activeParts = [
    filters.query.trim() ? `search "${filters.query.trim()}"` : "",
    filters.sector !== "all" ? `sector ${filters.sector}` : "",
    filters.pathway !== "all" ? `pathway ${filters.pathway}` : "",
    filters.state !== "all" ? `state ${filters.state}` : "",
  ].filter(Boolean);
  const activeFilterSummary = activeParts.length
    ? `Active filters (${activeParts.join(", ")}) returned 0 of ${String(totalIssuers)} ${totalIssuers === 1 ? "issuer" : "issuers"}.`
    : "Clear filters to see the full library.";
  return (
    <div className="grid min-w-0 gap-3">
      <div className="cs-filter-bar">
        <label className="relative min-w-[16rem] max-w-full flex-1">
          <span className="sr-only">Search issuers</span>
          <SearchLg
            aria-hidden
            className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-[var(--cs-ink-muted)]"
          />
          <input
            ref={search}
            type="search"
            aria-label="Search issuers"
            placeholder="Search issuers, sectors, dates"
            value={filters.query}
            onChange={(event) => {
              choose({ query: event.currentTarget.value });
            }}
            className="cs-filter-input"
          />
        </label>
        {(sectors.length > 0 || filters.sector !== "all") && (
          <FilterSelect
            label="Sector"
            choices={sectors}
            value={filters.sector}
            onChange={(sector) => {
              choose({ sector });
            }}
          />
        )}
        {(pathways.length > 0 || filters.pathway !== "all") && (
          <FilterSelect
            label="Pathway"
            choices={pathways}
            value={filters.pathway}
            onChange={(pathway) => {
              choose({ pathway });
            }}
          />
        )}
        {(states.length > 0 || filters.state !== "all") && (
          <FilterSelect
            label="State"
            choices={states}
            value={filters.state}
            onChange={(state) => {
              choose({ state });
            }}
          />
        )}
        {(sectorLegend.length > 0 || tinted) && (
          <details className="cs-library-key">
            <summary className="cursor-pointer text-xs text-[var(--cs-ink-secondary)]">
              Colour key
            </summary>
            <div className="cs-library-key-body">
              {sectorLegend.length > 0 && (
                <div role="group" aria-label="Sector colours">
                  <Legend items={sectorLegend} />
                </div>
              )}
              {tinted && <TintLegend />}
            </div>
          </details>
        )}
        {hasFilters && (
          <button type="button" onClick={clearFilters} className="cs-util-btn">
            Clear filters
          </button>
        )}
      </div>
      {rows.length === 0 ? (
        <CleanEmptyState
          title="No issuers match these filters."
          description={activeFilterSummary}
          statusRole
          icon={SearchLg}
          action={{ label: "Show all issuers", onPress: clearFilters }}
        />
      ) : (
        <div className="grid gap-1.5">
          <h2 className="sr-only">Issuers</h2>
          <ul aria-label="Issuers" className="cs-bento-list grid gap-1.5">
            {rows.map((group) => (
              <IssuerRow
                key={group.key}
                group={group}
                sectorSlot={slots.get(group.newest.sector)}
              />
            ))}
          </ul>
          <InlineLimitation label="Decision">
            The Library shows a committee decision only with a recorded clearance. A report’s
            Committee decision page shows what the module wrote.
          </InlineLimitation>
        </div>
      )}
    </div>
  );
}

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
  const [value, setValue] = useState<LibraryIndex | null>();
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

export { resetCardFindings } from "./libraryRows/CreditView";

export function ReportLibrary({ readOnly = false }: { readOnly?: boolean }) {
  const { value, problem, retrying, retry } = useLibrary();
  const [filters, setFilters] = useState<LibraryFilters>(filtersFromAddress);
  useEffect(() => {
    document.title = "Library — Credit OS";
  }, []);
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
    const address = new URL(window.location.href);
    const values = {
      q: filters.query,
      sector: filters.sector,
      pathway: filters.pathway,
      state: filters.state,
    };
    address.searchParams.delete("layout");
    for (const [key, value] of Object.entries(values)) {
      if (!value || value === "all") address.searchParams.delete(key);
      else address.searchParams.set(key, value);
    }
    if (address.href !== window.location.href)
      window.history.replaceState(window.history.state, "", address);
  }, [filters]);
  // No index and an index with no report are one state; with nothing to filter, no filter is shown.
  const canStart = useCanStart(readOnly, Boolean(value?.preview));
  const empty = value === null || value?.catalogue.real.length === 0;
  const allGroups = useMemo(() => (value && !empty ? groupIssuers(value) : []), [value, empty]);
  const quickItems = useMemo<PaletteDestination[]>(
    () =>
      allGroups.flatMap((group) => {
        const primary: PaletteDestination = {
          id: `issuer-${group.key}`,
          label: group.newest.name,
          href: group.published
            ? reportPath(group.newest.id)
            : `/?q=${encodeURIComponent(group.newest.name)}`,
          group: "Issuers",
          detail: group.published
            ? `${shortPathway(group.pathway || group.newest.title || "") || "Credit report"} · ${asOfDate(group.newest.date)}`
            : "No report published · Filter in Library",
          keywords: [
            group.newest.ticker ?? "",
            group.newest.sector,
            group.newest.period,
            group.pathway,
            group.newest.date,
            asOfDate(group.newest.date),
            shortAsOfDate(group.newest.date),
          ]
            .filter(Boolean)
            .join(" "),
        };
        const related: PaletteDestination[] = disambiguateTimes(
          group.related,
          (a, b) =>
            a.catalogue.date === b.catalogue.date &&
            (runPathway(a.run, a.catalogue) || a.catalogue.title || "Credit report") ===
              (runPathway(b.run, b.catalogue) || b.catalogue.title || "Credit report"),
          (item) => item.run.publishedAt,
          (item, _same, time) =>
            `${item.catalogue.date}|${runPathway(item.run, item.catalogue) || item.catalogue.title || "Credit report"}|${time}`,
        ).map(({ item: { catalogue, run, timing }, collides, time, dup, pos }) => {
          const pw = runPathway(run, catalogue) || catalogue.title || "Credit report";
          const qual = collides ? [time, dup ? ordinal(pos) : ""].filter(Boolean).join(", ") : "";
          return {
            id: `issuer-${group.key}-rel-${catalogue.id}`,
            label: `${group.newest.name} · ${shortPathway(pw) || "Credit report"}`,
            href: reportPath(run.folder),
            group: "Issuers",
            detail: `${timing === "Newer report" ? "Newer" : timing} · ${asOfDate(catalogue.date)}${qual ? ` (${qual})` : ""}`,
            keywords: [
              group.newest.ticker ?? "",
              group.newest.sector,
              catalogue.period,
              pw,
              catalogue.date,
              asOfDate(catalogue.date),
              shortAsOfDate(catalogue.date),
            ]
              .filter(Boolean)
              .join(" "),
          };
        });
        return [primary, ...related];
      }),
    [allGroups],
  );
  useRegisterQuickItems(quickItems);

  // A pathway filter changes which run stands for each issuer, so the groups follow it.
  const groups = value && !empty ? groupIssuers(value, filters.pathway) : [];
  const rows = groups.filter(
    (group) =>
      matchesQuery(group, filters.query) &&
      (filters.sector === "all" || group.newest.sector === filters.sector) &&
      (filters.state === "all" || group.state === filters.state),
  );
  const hasFilters =
    filters.query.trim() !== "" ||
    filters.sector !== "all" ||
    filters.pathway !== "all" ||
    filters.state !== "all";
  const publishedCount = allGroups.filter((group) => Boolean(group.published)).length;
  const summaryPill =
    allGroups.length > 0
      ? hasFilters
        ? `${String(rows.length)} of ${String(allGroups.length)} ${allGroups.length === 1 ? "issuer" : "issuers"} match`
        : `${String(allGroups.length)} ${allGroups.length === 1 ? "issuer" : "issuers"} · ${String(publishedCount)} published`
      : null;
  return (
    <>
      <header className="flex flex-wrap items-baseline justify-between gap-3 border-b border-[var(--cs-border)] pb-2">
        <h1 className="cs-heading font-display text-h1 text-text-primary">Library</h1>
        {summaryPill && (
          <span className="cs-num inline-flex items-center rounded-full border border-[var(--cs-border)] bg-[var(--cs-surface)] px-2.5 py-0.5 text-xs font-medium text-[var(--cs-ink-secondary)]">
            {summaryPill}
          </span>
        )}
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
        {value === undefined && !problem && (
          <div role="status" aria-label="Loading reports" className="grid gap-1.5">
            {[0, 1, 2].map((key) => (
              <div key={key} className="cs-bento-row">
                <div className="cs-bento-head">
                  <Skeleton lines={1} />
                </div>
                <div
                  className={`cs-bento-grid grid grid-cols-1 gap-2 sm:grid-cols-2 ${ROW_COLUMNS}`}
                >
                  {[0, 1, 2, 3].map((cell) => (
                    <div
                      key={cell}
                      className="h-16 rounded-[var(--cs-radius-control)] bg-[var(--cs-surface-muted)]"
                    />
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
        {value?.preview && <Callout title="Test preview">{value.preview.reason}</Callout>}
        {empty && <EmptyLibrary readOnly={!canStart} />}
        {value && !empty && (
          <MatchRuns
            snapshot={value}
            groups={groups}
            rows={rows}
            totalIssuers={allGroups.length}
            hasFilters={hasFilters}
            filters={filters}
            setFilters={setFilters}
          />
        )}
      </section>
    </>
  );
}
