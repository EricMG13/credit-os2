import { Chip } from "@/components/kit/Chip";
import { dataFields, F_COVER, F_NET, LIQUIDITY, TENOR_3Y, type Filters, type RatingBasis, type Reply } from "./model";

const BASES: readonly { id: RatingBasis; label: string }[] = [
  { id: "composite", label: "Composite" },
  { id: "moodys", label: "Moody's" },
  { id: "sp", label: "S&P" },
  { id: "fitch", label: "Fitch" },
];
const TENORS = ["under 3 years", TENOR_3Y, "over 5 years"] as const;
const RANGES = [
  ["dm", "3Y DM (bps)"],
  ["spread", "3Y spread (bps)"],
  ["yield", "3Y yield (%)"],
  [F_NET, "Net leverage (x)"],
  [F_COVER, "Interest cover (x)"],
  [LIQUIDITY, "Liquidity: cash + undrawn (computed)"],
] as const;
const WORDS = ["better", "worse", "no change"] as const;

type Props = {
  data: Reply;
  filters: Filters;
  onChange: (next: Filters) => void;
  /** The values each filter offers, from the issuers of the chosen group. */
  options: { ratings: readonly string[]; sectors: readonly string[]; pathways: readonly string[] };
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

export function FilterRail({ data, filters, onChange, options }: Props) {
  const set = (change: Partial<Filters>) => {
    onChange({ ...filters, ...change });
  };
  const numeric = dataFields(data).filter((item) => item.kind === "number");
  const range = (key: string, side: "min" | "max", value: string) => {
    const now = filters.ranges[key] ?? { min: "", max: "" };
    set({ ranges: { ...filters.ranges, [key]: { ...now, [side]: value } } });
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
        {RANGES.map(([key, name]) => (
          <div key={key} className="cs-cov-range">
            <span id={`range-${key}`}>{name}</span>
            <input
              aria-label={`${name} minimum`}
              inputMode="decimal"
              placeholder="min"
              value={filters.ranges[key]?.min ?? ""}
              onChange={(event) => {
                range(key, "min", event.target.value);
              }}
            />
            <input
              aria-label={`${name} maximum`}
              inputMode="decimal"
              placeholder="max"
              value={filters.ranges[key]?.max ?? ""}
              onChange={(event) => {
                range(key, "max", event.target.value);
              }}
            />
          </div>
        ))}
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
              {item.label}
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
            {options.pathways.map((value) => (
              <Chip
                key={value}
                pressed={filters.pathways.includes(value)}
                onPress={() => {
                  set({ pathways: toggle(filters.pathways, value) });
                }}
              >
                {value}
              </Chip>
            ))}
          </div>
        </Group>
      )}
      <Group title="Report state">
        <div className="flex flex-wrap gap-1.5">
          {["Complete", "Incomplete"].map((value) => (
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
            onChange={(event) => {
              set({ news7d: event.target.checked });
            }}
          />
          Stories in the last 7 days
        </label>
      </Group>
    </nav>
  );
}
