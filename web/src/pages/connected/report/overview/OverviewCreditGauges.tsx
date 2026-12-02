import { Tooltip, TooltipTrigger } from "@/components/base/tooltip/tooltip";
import { MetricTile } from "@/components/kit/MetricTile";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace, type TraceNotes } from "@/pages/library/parts/TraceParts";
import { basisTag } from "@/utils/basisTag";
import { temperatureMark } from "@/utils/creditColour";
import { periodLabel } from "@/utils/periodLabel";
import { evidencePath, type OutputEntry } from "../../publishedReport";
import { PublishedSource } from "../PublishedTrace";
import { overviewCovenant, overviewGauges, type overviewCreditReading } from "./creditGaugeData";
import type { RowProps } from "./read";
import { Tile } from "./Tile";

type Reading = ReturnType<typeof overviewCreditReading>;

function remarks(reading: Reading): TraceNotes {
  const { gap, latest, prior, unit, comparisonNote } = reading;
  return {
    gaps: gap ? [gap] : [],
    limitations: comparisonNote ? [comparisonNote] : [],
    basis: latest?.basis ? [latest.basis] : [],
    recorded: latest
      ? [
          { label: "Period", value: latest.period },
          { label: "Written figure", value: latest.cell },
          { label: "Reporting unit", value: unit },
          ...(prior
            ? [
                { label: "Comparison period", value: prior.period },
                { label: "Comparison figure", value: prior.cell },
              ]
            : []),
        ]
      : [],
  };
}

function GaugeSource({
  folder,
  entry,
  line,
  label,
  notes,
}: {
  folder: string;
  entry?: OutputEntry;
  line?: number;
  label: string;
  notes: TraceNotes;
}) {
  if (!entry) return <LocalTrace trace={localTrace(label, notes)} />;
  return (
    <PublishedSource
      href={evidencePath(folder, entry, line)}
      name={label}
      context={{ heading: label, statement: "", details: [], notes }}
    >
      Source
    </PublishedSource>
  );
}

type Gauges = ReturnType<typeof overviewGauges>;
type Change = NonNullable<Gauges["changes"]["gross"]>;

const badge = (change: Change | undefined) => (change ? deltaBadgeProps(change) : null);

const WARM_BAND = /^(.+?)–(.+?) warm band$/u;

/** The dot's accessible name in the kit tile's form: "warm: 5% to 15% band", else "<level>: <band>". */
function markName({ level, band }: { level: "warm" | "hot"; band: string }) {
  const [, low, high] = (level === "warm" ? WARM_BAND.exec(band) : null) ?? [];
  return low !== undefined && high !== undefined
    ? `warm: ${low} to ${high} band`
    : `${level}: ${band}`;
}

/** The tightest covenant is its own element: its limit and the ratio on a scale, the current ratio `–` when none is supplied. */
function CovenantTest({
  run,
  view,
  values,
}: Pick<RowProps, "run" | "view"> & { values: Gauges["values"] }) {
  const { entry, line, test, gap, headroom, qualifiers } = overviewCovenant(view);
  // §1.9.6: with no covenant table written there is nothing to draw; its gap is on the module's source icon.
  if (line === undefined) return null;
  const label = "Covenant test";
  const current = test?.current.value ?? null;
  const limit = test?.threshold.value ?? null;
  const base = Math.min(0, limit ?? 0, current ?? 0);
  const extent = Math.max(limit ?? 0, current ?? 0, 1) - base;
  const at = (value: number) => 3 + ((value - base) / (extent * 1.15)) * 94;
  const mark = temperatureMark("covenantHeadroom", headroom);
  return (
    <div
      data-covenant
      className="relative flex flex-col gap-2 rounded-ds-lg border border-border-hairline bg-surface-card p-4 shadow-card"
    >
      <div className="flex items-start justify-between gap-2">
        <span className="text-small font-medium text-text-small-strong">{label}</span>
        <span className="flex size-8 flex-none items-center justify-center">
          <GaugeSource
            folder={run.folder}
            entry={entry}
            line={line}
            label={label}
            notes={{
              gaps: gap ? [gap] : [],
              limitations: qualifiers,
              recorded: test
                ? [
                    { label: "Test", value: test.label },
                    { label: "Limit", value: test.threshold.text },
                    { label: "Current tested ratio", value: test.current.text },
                    { label: "Headroom", value: test.headroom ?? "" },
                    { label: "Unit", value: test.unit },
                    { label: "Direction", value: test.direction },
                  ]
                : [],
            }}
          />
        </span>
      </div>
      <div className="flex items-center gap-2">
        <span className="text-h1 tabular-nums">{values.covenant ?? "–"}</span>
        {mark && (
          <Tooltip title={mark.band}>
            <TooltipTrigger
              data-temperature={mark.level}
              data-band={mark.band}
              aria-label={markName(mark)}
              className={`size-2 flex-none rounded-ds-full outline-hidden focus-visible:ring-2 focus-visible:ring-offset-2 ${mark.level === "warm" ? "bg-pastel-amber-ink" : "bg-pastel-red-ink"}`}
            />
          </Tooltip>
        )}
      </div>
      {limit !== null && (
        <div className="flex flex-col gap-1 text-small text-text-secondary">
          <span>
            {test?.label} · level {values.limit}
          </span>
          <svg
            viewBox="0 0 100 10"
            width="100%"
            height="10"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            <line
              x1="3"
              x2="97"
              y1="5"
              y2="5"
              className="stroke-text-tertiary"
              vectorEffect="non-scaling-stroke"
            />
            <line
              x1={at(limit)}
              x2={at(limit)}
              y1="0"
              y2="10"
              className="stroke-text-primary"
              vectorEffect="non-scaling-stroke"
            />
            {current !== null && (
              <circle cx={at(current)} cy="5" r="2.5" className="fill-text-primary" />
            )}
          </svg>
        </div>
      )}
    </div>
  );
}

export function OverviewCreditGauges({ run, view }: RowProps) {
  const { readings, values, changes, pf } = overviewGauges(view);
  const { gross, net, cover, cash, undrawn } = readings;
  const source = (label: string, reading: Reading, notes = remarks(reading)) => (
    <GaugeSource
      folder={run.folder}
      entry={reading.entry}
      line={reading.line}
      label={label}
      notes={notes}
    />
  );
  const period = (reading: Reading) => periodLabel(reading.latest?.period ?? "");
  const basis = (reading: Reading) => basisTag(reading.latest?.basis) || null;
  return (
    <Tile span={12} head="small" title="Credit gauges" label="Credit gauges">
      <div className="grid grid-cols-[repeat(auto-fit,minmax(14rem,1fr))] gap-(--bento-gap)">
        <MetricTile
          label="Gross leverage"
          value={values.gross}
          period={period(gross)}
          basis={basis(gross)}
          delta={badge(changes.gross)}
          temperature={temperatureMark("grossLeverage", gross.latest?.figure)}
          source={source("Gross leverage", gross)}
        />
        <MetricTile
          label="Net leverage"
          value={values.net}
          proForma={values.pf ? `PF ${values.pf}` : undefined}
          period={period(net)}
          basis={basis(net)}
          delta={badge(changes.net)}
          source={source("Net leverage", net, {
            ...remarks(net),
            recorded: [
              ...(remarks(net).recorded ?? []),
              ...(pf ? [{ label: "Written pro forma net leverage", value: pf }] : []),
            ],
          })}
        />
        <MetricTile
          label="Interest cover"
          value={values.cover}
          period={period(cover)}
          basis={basis(cover)}
          delta={badge(changes.cover)}
          temperature={temperatureMark("interestCover", cover.latest?.figure)}
          source={source("Interest cover", cover)}
        />
        <CovenantTest run={run} view={view} values={values} />
        <MetricTile
          label="Liquidity"
          value={values.cash}
          period={period(cash)}
          basis={basis(cash)}
          delta={badge(changes.cash)}
          source={source("Liquidity", cash)}
        />
        <MetricTile
          label="Undrawn facilities"
          value={values.undrawn}
          period={period(undrawn)}
          basis={basis(undrawn)}
          delta={badge(changes.undrawn)}
          source={source("Undrawn facilities", undrawn)}
        />
      </div>
    </Tile>
  );
}
