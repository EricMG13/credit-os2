import { Chip } from "@/components/kit/Chip";
import {
  boundProblem,
  dataFields,
  F_COVER,
  F_NET,
  fieldNames,
  LIQUIDITY,
  rangeUnit,
  REPORT_STATES,
  savedRangeUnit,
  TENOR_3Y,
  type Filters,
  type RatingBasis,
  type Reply,
  type Row,
} from "./model";

const BASES: readonly { id: RatingBasis; label: string }[] = [
  { id: "composite", label: "Composite" },
  { id: "moodys", label: "Moody's" },
  { id: "sp", label: "S&P" },
  { id: "fitch", label: "Fitch" },
];
const TENORS = ["under 3 years", TENOR_3Y, "over 5 years"] as const;
/** Each range's key and name; the unit is added from the group's own figures (R16-10). */
const RANGES = [
  ["dm", "3Y DM"],
  ["spread", "3Y spread"],
  ["yield", "3Y yield"],
  [F_NET, "Net leverage"],
  [F_COVER, "Interest cover"],
  [LIQUIDITY, "Liquidity: cash + undrawn, computed"],
] as const;
const WORDS = ["better", "worse", "no change"] as const;

type Props = {
  data: Reply;
  /** Every issuer of the chosen group: the ranges' units are the group's. */
  rows: readonly Row[];
  filters: Filters;
  onChange: (next: Filters) => void;
  /** The values each filter offers, from the issuers of the chosen group. */
  options: { ratings: readonly string[]; sectors: readonly string[]; pathways: readonly { id: string; title: string }[] };
};

const toggle = (list: readonly string[], value: string) =>
  list.includes(value) ? list.filter((item) => item !== value) : [...list, value];

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <fieldset className="cs-cov-rail-group">
      <legend>{title}</legend>
      {children}
    </fieldset>
  );
}

export function FilterRail({ data, rows, filters, onChange, options }: Props) {
  const set = (change: Partial<Filters>) => {
    onChange({ ...filters, ...change });
  };
  const numeric = dataFields(data).filter((item) => item.kind === "number");
  const names = fieldNames(data);
  const range = (key: string, side: "min" | "max", value: string) => {
    const now = filters.ranges[key] ?? { min: "", max: "" };
    // A money or percent range records the unit its bounds were typed in (R16-10).
    const unit = key === "dm" || key === "spread" || key === "yield" ? undefined : savedRangeUnit(rangeUnit(data, rows, key));
    set({ ranges: { ...filters.ranges, [key]: { ...now, [side]: value, ...(unit === undefined ? {} : { unit }) } } });
  };
  const trend = filters.trend;
  return (
    <nav aria-label="Filters" className="cs-cov-rail">
      <Group title="Rating">
        <select
          aria-label="Rating basis"
          className="cs-cov-select"
          value={filters.ratingBasis}
          onChange={(event) => {
            set({ ratingBasis: event.target.value as RatingBasis, ratings: [] });
          }}
        >
          {BASES.map((item) => (
            <option key={item.id} value={item.id}>
              {item.label}
            </option>
          ))}
        </select>
        <div className="flex flex-wrap gap-1.5">
          {options.ratings.map((value) => (
            <Chip
              key={value}
              pressed={filters.ratings.includes(value)}
              onPress={() => {
                set({ ratings: toggle(filters.ratings, value) });
              }}
            >
              {value}
            </Chip>
          ))}
        </div>
      </Group>
      {options.sectors.length > 0 && (
        <Group title="Sector">
          <div className="flex flex-wrap gap-1.5">
            {options.sectors.map((value) => (
              <Chip
                key={value}
                pressed={filters.sectors.includes(value)}
                onPress={() => {
                  set({ sectors: toggle(filters.sectors, value) });
                }}
              >
                {value}
              </Chip>
            ))}
          </div>
        </Group>
      )}
      <Group title="Tenor bucket">
        <div className="flex flex-wrap gap-1.5">
          {TENORS.map((value) => (
            <Chip
              key={value}
              pressed={filters.tenors.includes(value)}
              onPress={() => {
                set({ tenors: toggle(filters.tenors, value) });
              }}
            >
              {value}
            </Chip>
          ))}
        </div>
      </Group>
      <Group title="Ranges">
        {RANGES.map(([key, base]) => {
          const unit = filters.ranges[key]?.unit ?? rangeUnit(data, rows, key);
          const name = unit ? `${base} (${unit})` : base;
          const problem = [filters.ranges[key]?.min, filters.ranges[key]?.max].some(
            (bound) => boundProblem(bound ?? "") !== null,
          );
          return (
            <div key={key} className="cs-cov-range">
              <span id={`range-${key}`}>{name}</span>
              <input
                aria-label={`${name} minimum`}
                inputMode="decimal"
                placeholder="min"
                aria-invalid={boundProblem(filters.ranges[key]?.min ?? "") !== null}
                value={filters.ranges[key]?.min ?? ""}
                onChange={(event) => {
                  range(key, "min", event.target.value);
                }}
              />
              <input
                aria-label={`${name} maximum`}
                inputMode="decimal"
                placeholder="max"
                aria-invalid={boundProblem(filters.ranges[key]?.max ?? "") !== null}
                value={filters.ranges[key]?.max ?? ""}
                onChange={(event) => {
                  range(key, "max", event.target.value);
                }}
              />
              {problem && (
                <span role="alert" className="cs-cov-bound-problem">
                  not a number
                </span>
              )}
            </div>
          );
        })}
        <p className="text-caption text-text-secondary">An issuer with no figure is not in a range.</p>
      </Group>
      <Group title="Trend">
        <select
          aria-label="Trend measure"
          className="cs-cov-select"
          value={trend?.field ?? ""}
          onChange={(event) => {
            set({
              trend: event.target.value
                ? { field: event.target.value, span: trend?.span ?? "YoY", word: trend?.word ?? "worse" }
                : null,
            });
          }}
        >
          <option value="">Any</option>
          {numeric.map((item) => (
            <option key={item.id} value={item.id}>
              {names.get(item.id) ?? item.label}
            </option>
          ))}
        </select>
        {trend && (
          <>
            <div className="flex flex-wrap gap-1.5">
              {(["YoY", "QoQ"] as const).map((span) => (
                <Chip
                  key={span}
                  pressed={trend.span === span}
                  onPress={() => {
                    set({ trend: { ...trend, span } });
                  }}
                >
                  {span}
                </Chip>
              ))}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {WORDS.map((word) => (
                <Chip
                  key={word}
                  pressed={trend.word === word}
                  onPress={() => {
                    set({ trend: { ...trend, word } });
                  }}
                >
                  {word}
                </Chip>
              ))}
            </div>
          </>
        )}
      </Group>
      {options.pathways.length > 0 && (
        <Group title="Pathway">
          <div className="flex flex-wrap gap-1.5">
            {options.pathways.map(({ id, title }) => (
              <Chip
                key={id}
                pressed={filters.pathways.includes(id)}
                onPress={() => {
                  set({ pathways: toggle(filters.pathways, id) });
                }}
              >
                {title}
              </Chip>
            ))}
          </div>
        </Group>
      )}
      <Group title="Report state">
        <div className="flex flex-wrap gap-1.5">
          {REPORT_STATES.map((value) => (
            <Chip
              key={value}
              pressed={filters.states.includes(value)}
              onPress={() => {
                set({ states: toggle(filters.states, value) });
              }}
            >
              {value}
            </Chip>
          ))}
        </div>
      </Group>
      <Group title="News">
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
        {data.newsError && <p className="text-caption text-text-secondary">{data.newsError}</p>}
      </Group>
    </nav>
  );
}
