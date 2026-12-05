import { useId } from "react";
import { RemovableChip, Chip } from "@/components/kit/Chip";
import { SelectMenu } from "@/components/base/select/select-menu";
import { StripPopover } from "./StripPopover";
import {
  boundProblem,
  dataFields,
  F_COVER,
  F_NET,
  fieldNames,
  LIQUIDITY,
  rangeUnit,
  sectorLevels,
  REPORT_STATES,
  rvBookHasSpread,
  savedRangeUnit,
  TENOR_3Y,
  type Filters,
  type RatingBasis,
  type Reply,
  type Row,
} from "./model";

const BASES: readonly { value: RatingBasis; label: string }[] = [
  { value: "composite", label: "Composite" },
  { value: "moodys", label: "Moody's" },
  { value: "sp", label: "S&P" },
  { value: "fitch", label: "Fitch" },
];
const TENORS = ["under 3 years", TENOR_3Y, "over 5 years"] as const;
/** The RV book writes no spread (C-S4-T5b-L3), so the "3Y spread" range keeps no issuer and cannot be typed. */
const SPREAD_KEY = "spread";
const NO_SPREAD = "The RV book has no spread; use 3Y DM.";
/** Each range's key, the chip's kind and the editor's base name; the unit is added from the group's figures (R16-10). */
const RANGES = [
  ["dm", "3Y DM", "3Y DM"],
  [SPREAD_KEY, "3Y spread", "3Y spread"],
  ["yield", "3Y yield", "3Y yield"],
  [F_NET, "Net leverage", "Net leverage"],
  [F_COVER, "Interest cover", "Interest cover"],
  [LIQUIDITY, "Liquidity", "Liquidity: cash + undrawn, computed"],
] as const;
const WORDS = ["better", "worse", "no change"] as const;
const ANY = "__any";

type Props = {
  data: Reply;
  /** Every issuer of the chosen group: the ranges' units are the group's. */
  rows: readonly Row[];
  filters: Filters;
  onChange: (next: Filters) => void;
  /** The values each filter offers, from the issuers of the chosen group. */
  options: {
    ratings: readonly string[];
    pathways: readonly { id: string; title: string }[];
  };
};

type Kind = {
  kind: string;
  /** What the kind filters on now; empty when it does not filter. */
  summary: string;
  /** Resets this kind only. */
  reset: Partial<Filters> | ((filters: Filters) => Partial<Filters>);
  /** Drawn although it filters nothing. */
  offered: boolean;
  editor: React.ReactNode;
  /** Words drawn beside the chip while it filters. */
  note?: string;
};

const toggle = (list: readonly string[], value: string) =>
  list.includes(value) ? list.filter((item) => item !== value) : [...list, value];

/** Option values plus any chosen value the options no longer hold, so a filter in force is always visible. */
const withChosen = (offered: readonly string[], chosen: readonly string[]) => [
  ...offered,
  ...chosen.filter((value) => !offered.includes(value)),
];

function Toggles({
  values,
  chosen,
  onToggle,
}: {
  values: readonly { id: string; label: string }[];
  chosen: readonly string[];
  onToggle: (id: string) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {values.map(({ id, label }) => (
        <Chip
          key={id}
          pressed={chosen.includes(id)}
          onPress={() => {
            onToggle(id);
          }}
        >
          {label}
        </Chip>
      ))}
    </div>
  );
}

const plain = (values: readonly string[]) => values.map((value) => ({ id: value, label: value }));

const NO_SECTOR = "An issuer whose sector is not known is in no L1 or L2 filter.";

function SectorGroup({
  name,
  values,
  chosen,
  onToggle,
}: {
  name: string;
  values: readonly string[];
  chosen: readonly string[];
  onToggle: (value: string) => void;
}) {
  return (
    <div role="group" aria-label={name} className="flex flex-col gap-1">
      <span className="text-small font-medium">{name}</span>
      <Toggles values={plain(values)} chosen={chosen} onToggle={onToggle} />
    </div>
  );
}

/** The distinct L1 and non-null L2 of the group's issuers by `sectorOf`, sorted as the chip's other options. */
function sectorOptions(data: Reply, rows: readonly Row[]) {
  const levels = rows.map((row) => sectorLevels(data, row.issuer));
  const distinct = (values: readonly (string | null)[]) =>
    [...new Set(values.filter((value): value is string => value !== null))].sort();
  return {
    l1: distinct(levels.map((item) => item.l1)),
    l2: distinct(levels.map((item) => item.l2)),
  };
}

function rangeSummary(range: Filters["ranges"][string] | undefined, unit: string): string {
  const min = range?.min.trim() ?? "";
  const max = range?.max.trim() ?? "";
  if (!min && !max) return "";
  // A bound that is not a number is never written into the chip as a bound (E-CV-09).
  if (boundProblem(min) !== null || boundProblem(max) !== null) return "not a number";
  const bounds = min && max ? `${min} to ${max}` : min ? `from ${min}` : `up to ${max}`;
  if (!unit) return bounds;
  // A symbol unit sits against its figure ("5x", "5%"); a word unit is set apart ("5 bps").
  return /^[x%×]$/i.test(unit) ? `${bounds}${unit}` : `${bounds} ${unit}`;
}

function ratingSummary({ ratings, ratingBasis }: Filters): string {
  if (ratings.length === 0) return "";
  const basis = BASES.find((item) => item.value === ratingBasis);
  const list = ratings.join(", ");
  return ratingBasis === "composite" || !basis ? list : `${list} (${basis.label})`;
}

function RangeEditor({
  name,
  range,
  onBound,
  disabledNote,
}: {
  name: string;
  range: Filters["ranges"][string] | undefined;
  onBound: (side: "min" | "max", value: string) => void;
  /** When set, no bound can be typed and these words are drawn once instead. */
  disabledNote?: string;
}) {
  const noteId = useId();
  const problem = [range?.min, range?.max].some((bound) => boundProblem(bound ?? "") !== null);
  return (
    <>
      <div className="flex items-center gap-2">
        {(["min", "max"] as const).map((side) => (
          <input
            key={side}
            aria-label={`${name} ${side === "min" ? "minimum" : "maximum"}`}
            inputMode="decimal"
            placeholder={side}
            aria-invalid={boundProblem(range?.[side] ?? "") !== null}
            value={range?.[side] ?? ""}
            disabled={disabledNote !== undefined}
            aria-describedby={disabledNote ? noteId : undefined}
            className="min-h-8 w-28 rounded-ds-xs border border-border-hairline bg-surface-card px-2 text-small"
            onChange={(event) => {
              onBound(side, event.target.value);
            }}
          />
        ))}
      </div>
      {problem && (
        <span role="alert" className="text-text-small-strong">
          not a number
        </span>
      )}
      <p id={noteId} className="text-text-small-strong">
        {disabledNote ?? "An issuer with no figure is not in a range."}
      </p>
    </>
  );
}

const NOT_IN_DATA = "not in this data";

function rangeKinds({ data, rows, filters, onChange }: Props): Kind[] {
  const names = fieldNames(data);
  const fixed: readonly (readonly [string, string, string])[] = RANGES;
  // A saved screen can hold a range on any Coverage field: it filters, so it has a chip (no hidden filter).
  const extra = Object.keys(filters.ranges)
    .filter((key) => !RANGES.some(([id]) => id === key))
    .map((key) => {
      const name = names.get(key) ?? `Range ${NOT_IN_DATA}`;
      return [key, name, name] as const;
    });
  return [...fixed, ...extra].map(([key, kind, base]) => {
    const unit = filters.ranges[key]?.unit ?? rangeUnit(data, rows, key);
    const name = unit ? `${base} (${unit})` : base;
    const onBound = (side: "min" | "max", value: string) => {
      const now = filters.ranges[key] ?? { min: "", max: "" };
      // A money or percent range records the unit its bounds were typed in (R16-10).
      const saved =
        key === "dm" || key === SPREAD_KEY || key === "yield"
          ? undefined
          : savedRangeUnit(rangeUnit(data, rows, key));
      onChange({
        ...filters,
        ranges: {
          ...filters.ranges,
          [key]: { ...now, [side]: value, ...(saved === undefined ? {} : { unit: saved }) },
        },
      });
    };
    return {
      kind,
      summary: rangeSummary(filters.ranges[key], unit),
      reset: (current) => ({
        ranges: Object.fromEntries(Object.entries(current.ranges).filter(([id]) => id !== key)),
      }),
      offered: key !== SPREAD_KEY || rvBookHasSpread(data.market),
      editor: (
        <RangeEditor
          name={name}
          range={filters.ranges[key]}
          onBound={onBound}
          disabledNote={key === SPREAD_KEY ? NO_SPREAD : undefined}
        />
      ),
      note: key === SPREAD_KEY ? NO_SPREAD : undefined,
    };
  });
}

function TrendEditor({
  data,
  filters,
  set,
}: {
  data: Reply;
  filters: Filters;
  set: (change: Partial<Filters>) => void;
}) {
  const trend = filters.trend;
  const names = fieldNames(data);
  const numeric = dataFields(data).filter((item) => item.kind === "number");
  const chosenOutside =
    trend && !numeric.some((item) => item.id === trend.field)
      ? [{ value: trend.field, label: names.get(trend.field) ?? `Field ${NOT_IN_DATA}` }]
      : [];
  return (
    <>
      <SelectMenu
        label="Trend measure"
        value={trend?.field ?? ANY}
        options={[
          { value: ANY, label: "Any" },
          ...numeric.map((item) => ({ value: item.id, label: names.get(item.id) ?? item.label })),
          ...chosenOutside,
        ]}
        onChange={(field) => {
          set({
            trend:
              field === ANY
                ? null
                : { field, span: trend?.span ?? "YoY", word: trend?.word ?? "worse" },
          });
        }}
      />
      {trend && (
        <>
          <Toggles
            values={plain(["YoY", "QoQ"])}
            chosen={[trend.span]}
            onToggle={(span) => {
              set({ trend: { ...trend, span: span as "YoY" | "QoQ" } });
            }}
          />
          <Toggles
            values={plain(WORDS)}
            chosen={[trend.word]}
            onToggle={(word) => {
              set({ trend: { ...trend, word: word as (typeof WORDS)[number] } });
            }}
          />
        </>
      )}
    </>
  );
}

function kindsOf(props: Props): Kind[] {
  const { data, rows, filters, options, onChange } = props;
  const levels = sectorOptions(data, rows);
  const set = (change: Partial<Filters>) => {
    onChange({ ...filters, ...change });
  };
  const ranges = rangeKinds(props);
  const trend = filters.trend;
  const titles = new Map(options.pathways.map(({ id, title }) => [id, title]));
  const pathways = withChosen(
    options.pathways.map(({ id }) => id),
    filters.pathways,
  );
  return [
    {
      kind: "Rating",
      summary: ratingSummary(filters),
      reset: { ratings: [] },
      offered: true,
      editor: (
        <>
          <SelectMenu
            label="Rating basis"
            value={filters.ratingBasis}
            options={BASES}
            onChange={(ratingBasis) => {
              set({ ratingBasis, ratings: [] });
            }}
          />
          <Toggles
            values={plain(options.ratings)}
            chosen={filters.ratings}
            onToggle={(value) => {
              set({ ratings: toggle(filters.ratings, value) });
            }}
          />
        </>
      ),
    },
    {
      kind: "Sector",
      summary: [...filters.sectorL1, ...filters.sectorL2, ...filters.sectors].join(", "),
      reset: { sectors: [], sectorL1: [], sectorL2: [] },
      offered: levels.l1.length > 0,
      editor: (
        <>
          <SectorGroup
            name="L1"
            values={withChosen(levels.l1, filters.sectorL1)}
            chosen={filters.sectorL1}
            onToggle={(value) => {
              set({ sectorL1: toggle(filters.sectorL1, value) });
            }}
          />
          <SectorGroup
            name="L2"
            values={withChosen(levels.l2, filters.sectorL2)}
            chosen={filters.sectorL2}
            onToggle={(value) => {
              set({ sectorL2: toggle(filters.sectorL2, value) });
            }}
          />
          {filters.sectors.length > 0 && (
            <SectorGroup
              name="Run sector"
              values={filters.sectors}
              chosen={filters.sectors}
              onToggle={(value) => {
                set({ sectors: toggle(filters.sectors, value) });
              }}
            />
          )}
          <p className="text-text-small-strong">{NO_SECTOR}</p>
        </>
      ),
    },
    {
      kind: "Tenor bucket",
      summary: filters.tenors.join(", "),
      reset: { tenors: [] },
      offered: true,
      editor: (
        <Toggles
          values={plain(TENORS)}
          chosen={filters.tenors}
          onToggle={(value) => {
            set({ tenors: toggle(filters.tenors, value) });
          }}
        />
      ),
    },
    ...ranges,
    {
      kind: "Trend",
      summary: trend
        ? `${fieldNames(data).get(trend.field) ?? `field ${NOT_IN_DATA}`} ${trend.span} ${trend.word}`
        : "",
      reset: { trend: null },
      offered: true,
      editor: <TrendEditor data={data} filters={filters} set={set} />,
    },
    {
      kind: "Pathway",
      summary: filters.pathways.map((id) => titles.get(id) ?? NOT_IN_DATA).join(", "),
      reset: { pathways: [] },
      offered: options.pathways.length > 0,
      editor: (
        <Toggles
          values={pathways.map((id) => ({ id, label: titles.get(id) ?? NOT_IN_DATA }))}
          chosen={filters.pathways}
          onToggle={(id) => {
            set({ pathways: toggle(filters.pathways, id) });
          }}
        />
      ),
    },
    {
      kind: "Report state",
      summary: filters.states.join(", "),
      reset: { states: [] },
      offered: true,
      editor: (
        <Toggles
          values={plain(REPORT_STATES)}
          chosen={filters.states}
          onToggle={(value) => {
            set({ states: toggle(filters.states, value) });
          }}
        />
      ),
    },
    {
      kind: "News",
      summary: filters.news7d ? "last 7 days" : "",
      reset: { news7d: false },
      offered: true,
      editor: (
        <>
          <label className="flex min-h-8 items-center gap-2 text-small">
            <input
              type="checkbox"
              checked={filters.news7d}
              disabled={Boolean(data.newsError)}
              onChange={(event) => {
                set({ news7d: event.target.checked });
              }}
            />
            Stories in the last 7 days
          </label>
          {data.newsError && <p className="text-text-small-strong">{data.newsError}</p>}
        </>
      ),
    },
  ];
}

/**
 * The filters as chips, each opening its editor in a popover (replaces the filter rail). A chip is
 * drawn when its kind has options or filters; every filter in force has a chip and a removal.
 */
export function FilterChips(props: Props) {
  const { filters, onChange } = props;
  return (
    <div role="group" aria-label="Filters" className="flex flex-wrap items-center gap-2">
      {kindsOf(props)
        .filter((item) => item.offered || item.summary !== "")
        .map((item, at) => (
          <span key={item.kind + String(at)} className="inline-flex items-center gap-1">
            <StripPopover
              label={item.summary ? `${item.kind}: ${item.summary}` : item.kind}
              name={item.kind}
              active={item.summary !== ""}
            >
              {item.editor}
            </StripPopover>
            {item.summary !== "" && (
              <RemovableChip
                onRemove={() => {
                  onChange({
                    ...filters,
                    ...(typeof item.reset === "function" ? item.reset(filters) : item.reset),
                  });
                }}
              >
                {item.kind}
              </RemovableChip>
            )}
            {item.summary !== "" && item.note && (
              <span className="text-small text-text-small-strong">{item.note}</span>
            )}
          </span>
        ))}
    </div>
  );
}
