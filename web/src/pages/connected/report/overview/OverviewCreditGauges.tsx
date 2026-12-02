import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { MetricTile } from "@/components/kit/MetricTile";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace, type TraceNotes } from "@/pages/library/parts/TraceParts";
import { basisTag } from "@/utils/basisTag";
import { creditTemperature, temperatureMark } from "@/utils/creditColour";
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

/** The covenant's warm or hot dot: the level comes from the exact headroom, the band text from the frozen bands. */
function covenantMark(level: "none" | "warm" | "hot") {
  return level === "none"
    ? null
    : temperatureMark("covenantHeadroom", level === "hot" ? "0" : "10");
}

/** The tightest covenant is its own element: its limit and the ratio on a scale, the current ratio `–` when none is supplied. */
function CovenantTest({
  run,
  view,
  values,
}: Pick<RowProps, "run" | "view"> & { values: Gauges["values"] }) {
  const { entry, line, test, gap, numerator, denominator, qualifiers } = overviewCovenant(view);
  const label = "Covenant test";
  const current = test?.current.value ?? null;
  const limit = test?.threshold.value ?? null;
  const base = Math.min(0, limit ?? 0, current ?? 0);
  const extent = Math.max(limit ?? 0, current ?? 0, 1) - base;
  const at = (value: number) => 3 + ((value - base) / (extent * 1.15)) * 94;
  const mark = covenantMark(
    creditTemperature("covenantHeadroom", numerator, undefined, denominator),
  );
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
          <span
            role="img"
            data-temperature={mark.level}
            data-band={mark.band}
            title={mark.band}
            aria-label={`${mark.level}: ${mark.band}`}
            className={`size-2 flex-none rounded-ds-full ${mark.level === "warm" ? "bg-pastel-amber-ink" : "bg-pastel-red-ink"}`}
          />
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
  const cashNote = remarks(cash);
  const undrawnFigure = undrawn.latest?.cell;
  const period = (reading: Reading) => periodLabel(reading.latest?.period ?? "");
  const basis = (reading: Reading) => basisTag(reading.latest?.basis) || null;
  const netText = [values.net && `Net ${values.net}`, values.pf && `PF net ${values.pf}`]
    .filter(Boolean)
    .join(" · ");
  return (
    <Tile span={12} head="small" title="Credit gauges" label="Credit gauges">
      <div className="grid grid-cols-4 gap-(--bento-gap)">
        <MetricTile
          label="Gross leverage"
          value={values.gross}
          proForma={netText || undefined}
          period={period(gross)}
          basis={basis(gross)}
          delta={badge(changes.gross)}
          temperature={temperatureMark("grossLeverage", gross.latest?.figure)}
          source={source("Gross and net leverage", gross, {
            ...remarks(gross),
            basis: [
              ...new Set(
                [gross.latest?.basis, net.latest?.basis].flatMap((written) =>
                  written ? [written] : [],
                ),
              ),
            ],
            recorded: [
              ...(remarks(gross).recorded ?? []),
              ...(net.latest ? [{ label: "Written net leverage", value: net.latest.cell }] : []),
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
        <div className="flex flex-col gap-2">
          <MetricTile
            label="Liquidity"
            value={values.cash}
            period={period(cash)}
            basis={basis(cash)}
            delta={badge(changes.cash)}
            source={source("Liquidity", cash, {
              ...cashNote,
              gaps: [...(cashNote.gaps ?? []), ...(undrawn.gap ? [undrawn.gap] : [])],
              recorded: [
                ...(cashNote.recorded ?? []),
                ...(undrawnFigure
                  ? [{ label: "Written undrawn facilities", value: undrawnFigure }]
                  : []),
              ],
            })}
          />
          <div className="flex items-center gap-2 px-1 text-small text-text-secondary">
            <span>Undrawn {values.undrawn ?? "–"}</span>
            {changes.undrawn && <DeltaBadge {...deltaBadgeProps(changes.undrawn)} />}
          </div>
        </div>
      </div>
    </Tile>
  );
}
