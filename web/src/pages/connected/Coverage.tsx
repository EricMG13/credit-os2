import { Fragment, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { AlertTriangle, BarChartSquare02, SearchLg } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { Callout } from "@/components/alert/Alert";
import { Skeleton } from "@/components/gap/Skeleton";
import { StaleMark } from "@/components/gap/StaleMark";
import { Chip } from "@/components/kit/Chip";
import { BentoCard, BentoGrid } from "@/components/kit/Bento";
import { SelectMenu } from "@/components/base/select/select-menu";
import { CleanEmptyState, CleanErrorState } from "../../clean-sheet/Limitations";
import { PageHeader } from "../../shell/PageHeader";
import { serviceText } from "./api";
import { getCoverage } from "./coverageData";
import { useCanStart } from "./startAction";
import { CoverageWorkbench } from "./workbench/CoverageWorkbench";
import { useResource } from "./useResource";
import { FilterChips } from "./coverage/FilterChips";
import { GridView, type Sort } from "./coverage/GridView";
import { noEndDateIssuers } from "./coverage/noEndDate";
import { PanelCard } from "./coverage/PanelCard";
import { scatterHasFigures, trendHasFigures } from "./coverage/panelReaders";
import { StripPopover } from "./coverage/StripPopover";
import { useRowUnits } from "./coverage/useRowUnits";
import { IndexStatisticsPanel, SectorAveragesPanel } from "./coverageBento/RvBookPanelViews";
import {
  blockTables,
  INDEX_STATISTICS_SCHEMA,
  SECTOR_AVERAGES_SCHEMA,
} from "./coverageBento/rvBookPanels";
import { initialLayout, layoutOrder, layoutReducer } from "./coverageBento/layoutModel";
import {
  deskState,
  indexStatisticsBlocks,
  readTimeText,
  sectorAverageBlockOf,
  sectorAverageBlocks,
  type DeskState,
} from "./coverage/rvReply";
import { ScatterView } from "./coverage/ScatterView";
import { SidePanel } from "./coverage/SidePanel";
import { TrendView } from "./coverage/TrendView";
import {
  allColumns,
  columnLabel,
  DEFAULT_COLUMNS,
  filterRows,
  pathwaysOf,
  groupOf,
  NO_FILTERS,
  ratingOf,
  ratingFilterValue,
  agencyOrder,
  BUCKETS,
  rowsOf,
  sortRows,
  type Filters,
  type Reply,
} from "./coverage/model";
import {
  filtersOf,
  listScreens,
  recordOf,
  saveScreen,
  type ScreenRecord,
} from "./coverage/screens";

/**
 * The reply as a reader is shown it: a module code inside a field's group or label, or a figure's
 * stated heading, is drawn as the module's name. Keys, links and figures are as the service sent them.
 */
function readerData(data: Reply): Reply {
  return {
    ...data,
    fields: data.fields.map((item) => ({
      ...item,
      group: serviceText(item.group),
      label: serviceText(item.label),
    })),
    facts: data.facts.map((fact) =>
      fact.heading ? { ...fact, heading: serviceText(fact.heading) } : fact,
    ),
  };
}

/**
 * The strip's read line (phase-c-plan 3.4): "RV book · read <time>", with the one stale mark when the
 * file's last read failed. It is drawn only where the desk was read; the not-known notice speaks otherwise.
 */
function ReadLine({ state, stale }: { state: DeskState; stale: boolean }) {
  if (state.kind !== "read") return null;
  return (
    <p className="cs-cov-asof">
      <span>{`RV book · read ${readTimeText(state.readAt, new Date())}`}</span>
      {stale && <StaleMark />}
    </p>
  );
}

const SAVE_BLOCKED = "Saved screens must load before a screen can be saved.";

/** R18-2: `/coverage?issuer=<key>` opens with that issuer selected, in a period group that holds it. */
function arrival(data: Reply): {
  issuer: string | null;
  group: string | null;
  unknown: boolean;
} {
  const issuer = new URLSearchParams(window.location.search).get("issuer");
  const groups = data.periodGroups?.groups ?? [];
  if (!issuer || !data.issuers.some((item) => item.key === issuer))
    return { issuer: null, group: null, unknown: Boolean(issuer) };
  const holds = (id: string | undefined) =>
    groups.find((item) => item.id === id)?.members.some((member) => member.issuer === issuer) ??
    false;
  const opens = data.periodGroups?.opens ?? undefined;
  const found = holds(opens) ? opens : groups.find((item) => holds(item.id))?.id;
  return { issuer, group: found ?? null, unknown: false };
}

/** The screen-defining part of the page's state (the search box is not stored with a screen). */
const shownState = (
  group: string | null,
  columns: readonly string[],
  sort: Sort,
  filters: Filters,
) => JSON.stringify([group, columns, sort, { ...filters, query: "" }]);

function Dashboard({ data: served }: { data: Reply }) {
  const data = useMemo(() => readerData(served), [served]);
  const [start] = useState(() => arrival(served));
  const catalogue = useMemo(() => allColumns(data), [data]);
  const [layout, dispatch] = useReducer(layoutReducer, undefined, initialLayout);
  const { rows: cardRows, reserve, measure } = useRowUnits(layout.expanded);
  const [pick, setPick] = useState<string | null>(start.group);
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [columnIds, setColumnIds] = useState<readonly string[]>(DEFAULT_COLUMNS);
  const [sort, setSort] = useState<Sort>(null);
  const [selected, setSelected] = useState<string | null>(start.issuer);
  // The Sector averages block the reader chose: page state, never saved in a screen (K4-15).
  const [blockPick, setBlockPick] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [saveError, setSaveError] = useState("");
  const [saving, setSaving] = useState(false);
  const savingNow = useRef(false);
  const [notice, setNotice] = useState("");
  const [linkUnknown, setLinkUnknown] = useState(start.unknown);
  const [added, setAdded] = useState<ScreenRecord[]>([]);
  // The screen last applied and the page state it produced: its chip stays pressed while the page shows it.
  const [applied, setApplied] = useState<{ id: string; seen: string } | null>(null);
  const screens = useResource(listScreens);

  const group = groupOf(data.periodGroups, pick);
  const inGroup = useMemo(() => (group ? rowsOf(data, group) : []), [data, group]);
  const shown = useMemo(() => filterRows(data, inGroup, filters), [data, inGroup, filters]);
  const columns = useMemo(
    () => columnIds.flatMap((id) => catalogue.filter((column) => column.id === id)),
    [columnIds, catalogue],
  );
  const sortColumn = catalogue.find((column) => column.id === (sort?.field ?? "issuer"));
  const ordered = useMemo(
    () => (sortColumn ? sortRows(data, shown, sortColumn, sort?.dir ?? "asc") : shown),
    [data, shown, sortColumn, sort],
  );
  const options = useMemo(
    () => ({
      ratings:
        filters.ratingBasis === "composite"
          ? BUCKETS
          : [
              ...new Set(
                inGroup.map((row) =>
                  ratingFilterValue(ratingOf(data, row.issuer.key), filters.ratingBasis),
                ),
              ),
            ].sort(agencyOrder(filters.ratingBasis)),
      pathways: pathwaysOf(inGroup),
    }),
    [data, inGroup, filters.ratingBasis],
  );
  const open = inGroup.find((row) => row.issuer.key === selected);

  const apply = (screen: ScreenRecord) => {
    const gone =
      screen.periodGroup !== null &&
      !(data.periodGroups?.groups ?? []).some((item) => item.id === screen.periodGroup);
    setNotice(
      gone
        ? `The period group of "${screen.name}" is no longer in the data; showing ${groupOf(data.periodGroups, null)?.label ?? "no group"}.`
        : "",
    );
    const known = new Set(catalogue.map((column) => column.id));
    const ids = screen.columns.filter((id) => known.has(id));
    const next =
      ids.length === 0 ? DEFAULT_COLUMNS : ids.includes("issuer") ? ids : ["issuer", ...ids];
    const nextFilters = filtersOf(screen, filters.query);
    setPick(screen.periodGroup);
    setColumnIds(next);
    setSort(screen.sort);
    setFilters(nextFilters);
    setApplied({
      id: screen.id,
      seen: shownState(screen.periodGroup, next, screen.sort, nextFilters),
    });
  };
  const save = () => {
    const title = name.trim();
    if (!title || savingNow.current) return;
    savingNow.current = true;
    setSaving(true);
    setSaveError("");
    saveScreen(
      recordOf(title, {
        view: "grid",
        periodGroup: group?.id ?? null,
        columns: columnIds,
        sort,
        filters,
      }),
    ).then(
      (saved) => {
        setAdded((list) => [...list, saved]);
        setName((current) => (current.trim() === title ? "" : current));
        savingNow.current = false;
        setSaving(false);
      },
      (error: unknown) => {
        setSaveError(error instanceof Error ? error.message : "The screen could not be saved.");
        savingNow.current = false;
        setSaving(false);
      },
    );
  };
  const listed = [...(screens.value ?? []), ...added];
  const toggleColumn = (id: string) => {
    setColumnIds((now) => (now.includes(id) ? now.filter((item) => item !== id) : [...now, id]));
  };
  const onSort = (id: string) => {
    setSort((now) =>
      now?.field === id && now.dir === "asc"
        ? { field: id, dir: "desc" }
        : { field: id, dir: "asc" },
    );
  };

  const noEnd = noEndDateIssuers(data.periodGroups);
  const sentence = !group
    ? "No period group yet: issuers join one when their run states a period kind and an end date."
    : ordered.length === 0
      ? "No issuer in this group matches these filters."
      : "";
  // The empty rule: a side card is drawn only where its body has something to draw (plan 3.4).
  const desk = deskState(data);
  const deskRead = desk.kind === "read";
  // The file's last read failed: every value is the last good read (3.4 rule 1).
  const fileStale = desk.kind === "read" && desk.stale;
  // C3-Q6: the Issuers card's one mark is drawn only when a chosen column reads the RV book.
  const drawsRv = columnIds.some((id) => id.startsWith("rv:") || id.startsWith("mkt:"));
  const averageBlocks = sectorAverageBlocks(data);
  const indexBlocks = indexStatisticsBlocks(data);
  const drawn = {
    sectorAverages:
      deskRead &&
      !sentence &&
      blockTables(averageBlocks, SECTOR_AVERAGES_SCHEMA, "compact").length > 0,
    indexStatistics:
      deskRead &&
      !sentence &&
      blockTables(indexBlocks, INDEX_STATISTICS_SCHEMA, "compact").length > 0,
    scatter: group !== null && scatterHasFigures(data, shown),
    issuer: open !== undefined && group !== null,
    trend: group !== null && trendHasFigures(data, ordered),
  };
  // A card that stops being drawn while expanded gives the layout back.
  const gone = layout.expanded !== null && !(drawn as Record<string, boolean>)[layout.expanded];
  useEffect(() => {
    if (gone) dispatch({ type: "collapse" });
  }, [gone]);

  const strip = (
    <BentoCard key="strip" size="table" span={12} title="Screens and filters" rows={cardRows.strip}>
      <div ref={measure("strip")} className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          {/* D-WCV-013 hides the strip & save form when no screen service exists (404) or while loading (!screens.value && !screens.error); E-CV-04 keeps the error message, Try again button, and blocked Save state when screens.error is set. */}
          {(screens.value || screens.error) && (
            <div className="cs-cov-screens" role="group" aria-label="Saved screens">
              {listed.length > 0 ? (
                listed.map((screen) => (
                  <Chip
                    key={screen.id}
                    pressed={
                      applied?.id === screen.id &&
                      applied.seen === shownState(pick, columnIds, sort, filters)
                    }
                    onPress={() => {
                      apply(screen);
                    }}
                  >
                    {screen.name}
                  </Chip>
                ))
              ) : (
                <span
                  className={`text-small ${screens.error ? "text-error-text" : "text-text-small-strong"}`}
                >
                  {screens.error ? "Saved screens could not be loaded." : "No saved screens"}
                </span>
              )}
              {screens.error && (
                <Button color="link-gray" onPress={screens.retry}>
                  Try again
                </Button>
              )}
              <form
                className="cs-cov-save"
                onSubmit={(event) => {
                  event.preventDefault();
                  save();
                }}
              >
                <input
                  aria-label="Name for this screen"
                  placeholder="Name this screen"
                  value={name}
                  onChange={(event) => {
                    setName(event.target.value);
                  }}
                />
                <button
                  type="submit"
                  disabled={saving || !name.trim() || Boolean(screens.error)}
                  aria-describedby={screens.error ? "cs-cov-save-blocked" : undefined}
                >
                  Save screen
                </button>
                {screens.error && (
                  <span id="cs-cov-save-blocked" className="text-small text-text-small-strong">
                    {SAVE_BLOCKED}
                  </span>
                )}
              </form>
              {saveError && (
                <span role="alert" className="text-small text-error-text">
                  {saveError}
                </span>
              )}
            </div>
          )}
          <ReadLine state={desk} stale={fileStale} />
          {data.newsError && (
            // R16-33: styled as the stale pill; the reply's own words stay on the News cells and the filter.
            <p role="status" className="cs-cov-asof">
              <span className="cs-cov-stale" title={data.newsError}>
                <AlertTriangle className="size-4" aria-hidden="true" />
                News unavailable: News column and 7-day filter off
              </span>
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
          <SelectMenu
            label="Period group"
            options={(data.periodGroups?.groups ?? []).map((item) => ({
              value: item.id,
              label: item.label,
            }))}
            value={group?.id ?? null}
            onChange={setPick}
          />
          {group?.note && <span className="text-small text-text-small-strong">{group.note}</span>}
          {noEnd.length > 0 && (
            <StripPopover
              label={`${String(noEnd.length)} with no end date`}
              name="Issuers with no end date"
            >
              <ul className="flex max-h-72 flex-col gap-1 overflow-y-auto text-small">
                {noEnd.map((issuer) => (
                  <li key={issuer.key}>{issuer.name}</li>
                ))}
              </ul>
            </StripPopover>
          )}
          <label className="cs-cov-search">
            <SearchLg className="size-4" aria-hidden="true" />
            <input
              type="search"
              aria-label="Search issuers"
              placeholder="Search issuers"
              value={filters.query}
              onChange={(event) => {
                setFilters({ ...filters, query: event.target.value });
              }}
            />
          </label>
          <FilterChips
            data={data}
            rows={inGroup}
            filters={filters}
            onChange={setFilters}
            options={options}
          />
        </div>
        {desk.kind === "not known" && (
          <p role="status" className="text-small text-text-small-strong">
            {`Sector, DM and YTM are not known: ${desk.why}.`}
          </p>
        )}
        {linkUnknown && (
          <p role="status" className="text-small text-text-small-strong">
            The issuer in this link is not in Coverage.{" "}
            <Button
              color="link-gray"
              className="ml-2"
              onPress={() => {
                setLinkUnknown(false);
              }}
            >
              Dismiss
            </Button>
          </p>
        )}
        {notice && (
          <p role="status" className="text-small text-text-small-strong">
            {notice}
          </p>
        )}
        {sentence && (
          <p role="status" className="text-small text-text-small-strong">
            {sentence}
          </p>
        )}
      </div>
    </BentoCard>
  );

  const issuers = !sentence && (
    <BentoCard key="grid" size="table" span={8} title="Issuers" rows={cardRows.grid}>
      <div ref={measure("grid")} className="flex min-h-0 flex-col gap-3">
        <div className="flex flex-wrap items-center gap-4">
          <h2 className="flex items-center gap-2 font-display text-h3">
            Issuers
            {fileStale && drawsRv && <StaleMark />}
          </h2>
          <details className="cs-cov-chooser">
            <summary>Columns</summary>
            <ul>
              {catalogue
                .filter((column) => column.id !== "issuer")
                .map((column) => (
                  <li key={column.id}>
                    <label>
                      <input
                        type="checkbox"
                        checked={columnIds.includes(column.id)}
                        onChange={() => {
                          toggleColumn(column.id);
                        }}
                      />
                      {columnLabel(column)}
                    </label>
                  </li>
                ))}
            </ul>
          </details>
          <span className="ml-auto flex items-center gap-2 text-small text-text-small-strong">
            {ordered.length} of {inGroup.length} issuers
          </span>
        </div>
        <GridView
          data={data}
          rows={ordered}
          columns={columns}
          sort={sort ?? { field: "issuer", dir: "asc" }}
          onSort={onSort}
          selected={selected}
          onSelect={setSelected}
        />
      </div>
    </BentoCard>
  );

  const panel = (id: "scatter" | "sectorAverages" | "indexStatistics" | "issuer" | "trend") => {
    const body = (() => {
      if (!group) return null;
      if (id === "scatter" && drawn.scatter) {
        return (
          <ScatterView data={data} rows={shown} depth={layout.depth.scatter} selected={selected} />
        );
      }
      if (id === "sectorAverages" && drawn.sectorAverages) {
        return (
          <SectorAveragesPanel
            blocks={averageBlocks}
            chosen={blockPick ?? (open ? sectorAverageBlockOf(data, open.issuer) : null)}
            onChoose={setBlockPick}
            depth={layout.depth.sectorAverages}
            readAt={desk.kind === "read" ? desk.readAt : null}
          />
        );
      }
      if (id === "indexStatistics" && drawn.indexStatistics) {
        return (
          <IndexStatisticsPanel
            blocks={indexBlocks}
            depth={layout.depth.indexStatistics}
            readAt={desk.kind === "read" ? desk.readAt : null}
          />
        );
      }
      if (id === "trend" && drawn.trend) {
        return <TrendView data={data} rows={ordered} depth={layout.depth.trend} />;
      }
      if (id === "issuer" && open) {
        return (
          <SidePanel
            key={open.issuer.key}
            data={data}
            group={group}
            rows={ordered}
            row={open}
            depth={layout.depth.issuer}
            onClose={() => {
              setSelected(null);
            }}
          />
        );
      }
      return null;
    })();
    return (
      <PanelCard key={id} panel={id} layout={layout} dispatch={dispatch} rows={cardRows[id]}>
        {body && <div ref={measure(id)}>{body}</div>}
      </PanelCard>
    );
  };

  return (
    // E-CV-15: the Issuers card is drawn at its natural height inside its row span, so the rounding up to
    // whole rows is empty grid, not empty card (BentoCard takes no class, so the grid's wrapper reaches it).
    <div className="[&>section>section[aria-label='Issuers']]:self-start">
      <BentoGrid density="terminal" label="Coverage">
        {layoutOrder(layout).map((id) => {
          if (id === "strip") return strip;
          if (id === "grid") {
            // E-CV-15: the card keeps its own rows; the rows the side stack needs beyond them are an empty
            // spacer, so the 4-span cards stay in their column and no card draws empty space.
            return (
              <Fragment key="grid">
                {issuers}
                {issuers && reserve > 0 && (
                  <div
                    aria-hidden="true"
                    className="col-span-8"
                    style={{ gridRow: `span ${String(reserve)}` }}
                  />
                )}
              </Fragment>
            );
          }
          return panel(id);
        })}
      </BentoGrid>
    </div>
  );
}

/** The service's sentence can be the title again; the card then shows it once. */
function sameAsTitle(sentence: string, title: string) {
  const bare = (text: string) =>
    text
      .trim()
      .replace(/[.!?]$/, "")
      .toLowerCase();
  return bare(sentence) === bare(title);
}

export function Coverage({ readOnly = false }: { readOnly?: boolean }) {
  const params = new URLSearchParams(window.location.search);
  return params.get("workbench") === "1" ? (
    <CoverageWorkbench readOnly={readOnly} initialIssuerKey={params.get("issuer")} />
  ) : (
    <LegacyCoverage readOnly={readOnly} />
  );
}

function LegacyCoverage({ readOnly }: { readOnly: boolean }) {
  const { value, error, retry } = useResource(getCoverage);
  const empty = value === null || value?.issuers.length === 0;
  // As on the Library: a run can be started from here unless the page is read-only or a preview.
  const canStart = useCanStart(readOnly, Boolean(value?.preview));
  return (
    <>
      <PageHeader title="Coverage" />
      <section className="mt-6 grid grid-cols-[minmax(0,1fr)] gap-4">
        {error && (
          <CleanErrorState
            title="Coverage could not be loaded"
            description={sameAsTitle(error, "Coverage could not be loaded") ? undefined : error}
            onRetry={retry}
          />
        )}
        {value === undefined && !error && (
          <div role="status" aria-label="Loading coverage" className="cs-cov-card">
            <Skeleton lines={6} />
          </div>
        )}
        {empty && (
          <CleanEmptyState
            title="No published runs yet"
            description="Coverage fills in as runs are published to the Library."
            action={
              canStart
                ? { label: "Start a run", href: "/start" }
                : { label: "Open the Library", href: "/" }
            }
            icon={BarChartSquare02}
          />
        )}
        {value?.preview && <Callout title="Test preview">{value.preview.reason}</Callout>}
        {value && !empty && <Dashboard data={value} />}
      </section>
    </>
  );
}
