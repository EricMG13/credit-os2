import { useMemo, useState } from "react";
import { AlertTriangle, BarChartSquare02, SearchLg } from "@untitledui/icons";
import { Callout } from "@/components/alert/Alert";
import { Skeleton } from "@/components/gap/Skeleton";
import { Chip } from "@/components/kit/Chip";
import { Segmented } from "@/components/kit/Segmented";
import { displayNumber } from "@/utils/displayNumber";
import { CleanEmptyState, CleanErrorState } from "../../clean-sheet/Limitations";
import { PageHeader } from "../../shell/PageHeader";
import { serviceText } from "./api";
import { getCoverage } from "./coverageData";
import { useCanStart } from "./startAction";
import { useResource } from "./useResource";
import { FilterRail } from "./coverage/FilterRail";
import { GridView, type Sort } from "./coverage/GridView";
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
  type Market,
  type Reply,
} from "./coverage/model";
import {
  filtersOf,
  listScreens,
  recordOf,
  saveScreen,
  type ScreenRecord,
} from "./coverage/screens";

type View = ScreenRecord["view"];
const VIEWS = [
  { key: "grid", label: "Grid" },
  { key: "scatter", label: "Scatter" },
  { key: "trend", label: "Trend" },
] as const;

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

const WHEN = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The read time with its month from a fixed three-letter list ("Sep", not en-GB's "Sept"). */
function whenText(iso: string): string {
  const at = new Date(iso);
  return WHEN.formatToParts(at)
    .map((part) => (part.type === "month" ? (MONTHS[at.getUTCMonth()] ?? part.value) : part.value))
    .join("");
}

/** "As of": the market read time, with a mark when a read was missed. */
function AsOf({
  market,
  error,
}: {
  market: Market | null | undefined;
  error: string | null | undefined;
}) {
  if (error) return <p className="cs-cov-asof">{error}</p>;
  if (!market) return <p className="cs-cov-asof">Market data: not available here</p>;
  if (market.readAt === null) return <p className="cs-cov-asof">Market data: not read yet</p>;
  if (Number.isNaN(Date.parse(market.readAt)))
    return <p className="cs-cov-asof">Market data as of {market.readAt}</p>;
  return (
    <p className="cs-cov-asof">
      <span>
        Market data as of <time dateTime={market.readAt}>{`${whenText(market.readAt)} UTC`}</time>
      </span>
      {market.stale && (
        <span
          className="cs-cov-stale"
          title="A read was missed; these values are the last good read."
        >
          <AlertTriangle className="size-4" aria-hidden="true" />
          stale
        </span>
      )}
    </p>
  );
}

/**
 * What the tint and marks mean, from the bands this page applies (the admin's, else the defaults): a key
 * strip, one item per mark (R16-20), each line at most 72 characters.
 */
function Legend({ market }: { market: Market | null | undefined }) {
  const band = (key: string, fallback: readonly [number, number]) => {
    const found = market && Object.hasOwn(market.bands, key) ? market.bands[key] : undefined;
    return found?.[0] === undefined || found[1] === undefined
      ? fallback
      : ([found[0], found[1]] as const);
  };
  const [lw, lh] = band("leverage", [5.5, 7]);
  const [cw, ch] = band("cover", [2.5, 2]);
  const [fw, fh] = band("fcf_debt", [5, 0]);
  const x = (value: number) => displayNumber(String(value), "x");
  const pc = (value: number) => displayNumber(String(value), "%");
  return (
    <ul className="cs-cov-legend" aria-label="Key">
      <li>
        <span className="cs-cov-warm">warm</span> leverage from {x(lw)} · cover under {x(cw)} · FCF
        / debt under {pc(fw)}
      </li>
      <li>
        <span className="cs-cov-hot">hot</span> leverage from {x(lh)} · cover under {x(ch)} · FCF /
        debt under {pc(fh)}
      </li>
      <li>△ above · ▽ below · ○ at the group median (computed; three or more)</li>
      <li>3Y DM marks count instruments (seniority, tenor, bucket, currency)</li>
      <li>Δ = the change from a year earlier; green better, orange worse.</li>
      <li>▲ ▼ ● mark a Δ only (● no change); money shows growth, else difference</li>
      <li>c = computed: composite rating, Δ; liquidity = cash + undrawn facilities</li>
    </ul>
  );
}

/** R18-2: `/coverage?issuer=<key>` opens with that issuer selected, in a period group that holds it. */
function arrival(data: Reply): { issuer: string | null; group: string | null } {
  const issuer = new URLSearchParams(window.location.search).get("issuer");
  const groups = data.periodGroups?.groups ?? [];
  if (!issuer || !data.issuers.some((item) => item.key === issuer))
    return { issuer: null, group: null };
  const holds = (id: string | undefined) =>
    groups.find((item) => item.id === id)?.members.some((member) => member.issuer === issuer) ??
    false;
  const opens = data.periodGroups?.opens ?? undefined;
  const found = holds(opens) ? opens : groups.find((item) => holds(item.id))?.id;
  return { issuer, group: found ?? null };
}

/** The screen-defining part of the page's state (the search box is not stored with a screen). */
const shownState = (
  view: View,
  group: string | null,
  columns: readonly string[],
  sort: Sort,
  filters: Filters,
) => JSON.stringify([view, group, columns, sort, { ...filters, query: "" }]);

function Dashboard({ data: served }: { data: Reply }) {
  const data = useMemo(() => readerData(served), [served]);
  const [start] = useState(() => arrival(served));
  const catalogue = useMemo(() => allColumns(data), [data]);
  const [view, setView] = useState<View>("grid");
  const [pick, setPick] = useState<string | null>(start.group);
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [columnIds, setColumnIds] = useState<readonly string[]>(DEFAULT_COLUMNS);
  const [sort, setSort] = useState<Sort>(null);
  const [selected, setSelected] = useState<string | null>(start.issuer);
  const [name, setName] = useState("");
  const [saveError, setSaveError] = useState("");
  const [notice, setNotice] = useState("");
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
      sectors: [...new Set(inGroup.flatMap((row) => row.issuer.sector ?? []))].sort(),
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
    setView(screen.view);
    setPick(screen.periodGroup);
    setColumnIds(next);
    setSort(screen.sort);
    setFilters(nextFilters);
    setApplied({
      id: screen.id,
      seen: shownState(screen.view, screen.periodGroup, next, screen.sort, nextFilters),
    });
  };
  const save = () => {
    const title = name.trim();
    if (!title) return;
    setSaveError("");
    saveScreen(
      recordOf(title, { view, periodGroup: group?.id ?? null, columns: columnIds, sort, filters }),
    ).then(
      (saved) => {
        setAdded((list) => [...list, saved]);
        setName("");
      },
      (error: unknown) => {
        setSaveError(error instanceof Error ? error.message : "The screen could not be saved.");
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

  return (
    <div className="cs-cov-page">
      <div className="cs-cov-top">
        <div className="cs-cov-screens" role="group" aria-label="Saved screens">
          {listed.length > 0 ? (
            listed.map((screen) => (
              <Chip
                key={screen.id}
                pressed={
                  applied?.id === screen.id &&
                  applied.seen === shownState(view, pick, columnIds, sort, filters)
                }
                onPress={() => {
                  apply(screen);
                }}
              >
                {screen.name}
              </Chip>
            ))
          ) : (
            <span className="text-small text-text-secondary">
              {screens.error ? "Saved screens could not be loaded." : "No saved screens"}
            </span>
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
            <button type="submit" disabled={!name.trim()}>
              Save screen
            </button>
          </form>
          {saveError && (
            <span role="alert" className="text-small text-gap-text">
              {saveError}
            </span>
          )}
        </div>
        <AsOf market={data.market} error={data.marketError} />
        {data.newsError && (
          // R16-33: styled as the stale pill; the reply's own words stay on the News cells, the panel and the rail.
          <p role="status" className="cs-cov-asof">
            <span className="cs-cov-stale" title={data.newsError}>
              <AlertTriangle className="size-4" aria-hidden="true" />
              News unavailable: News column and 7-day filter off
            </span>
          </p>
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
      </div>

      {notice && (
        <p role="status" className="text-small text-text-secondary">
          {notice}
        </p>
      )}

      <div className="cs-cov-controls">
        <label className="cs-cov-field">
          <span>Period group</span>
          <select
            value={group?.id ?? ""}
            onChange={(event) => {
              setPick(event.target.value);
            }}
          >
            {(data.periodGroups?.groups ?? []).map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
        {group?.note && <span className="text-small text-text-secondary">{group.note}</span>}
        <Segmented
          label="View"
          segments={VIEWS}
          current={view}
          onSelect={(key) => {
            setView(key as View);
          }}
        />
        {view === "grid" && (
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
        )}
        <span className="ml-auto text-small text-text-secondary">
          {ordered.length} of {inGroup.length} issuers
        </span>
      </div>

      <div className="cs-cov-body" data-panel={open ? "open" : "closed"}>
        <FilterRail
          data={data}
          rows={inGroup}
          filters={filters}
          onChange={setFilters}
          options={options}
        />
        <div className="min-w-0">
          {!group ? (
            <p className="cs-cov-card text-text-secondary">
              No period group yet: issuers join one when their run states a period kind and an end
              date.
            </p>
          ) : ordered.length === 0 ? (
            <p className="cs-cov-card text-text-secondary">
              No issuer in this group matches these filters.
            </p>
          ) : view === "grid" ? (
            <>
              <GridView
                data={data}
                rows={ordered}
                columns={columns}
                sort={sort ?? { field: "issuer", dir: "asc" }}
                onSort={onSort}
                selected={selected}
                onSelect={setSelected}
              />
              <Legend market={data.market} />
            </>
          ) : view === "scatter" ? (
            <ScatterView data={data} rows={shown} />
          ) : (
            <TrendView data={data} rows={ordered} />
          )}
        </div>
        {open && group && (
          <SidePanel
            key={open.issuer.key}
            data={data}
            group={group}
            rows={ordered}
            row={open}
            onClose={() => {
              setSelected(null);
            }}
          />
        )}
      </div>
    </div>
  );
}

export function Coverage({ readOnly = false }: { readOnly?: boolean }) {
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
            description={error}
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
