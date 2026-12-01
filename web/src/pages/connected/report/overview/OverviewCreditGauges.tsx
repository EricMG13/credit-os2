import { CreditGaugeStrip } from "@/components/metric/CreditGaugeStrip";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace, type TraceNotes } from "@/pages/library/parts/TraceParts";
import { basisTag } from "@/utils/basisTag";
import { creditTemperature } from "@/utils/creditColour";
import { periodLabel } from "@/utils/periodLabel";
import { evidencePath, type OutputEntry } from "../../publishedReport";
import { PublishedSource } from "../PublishedTrace";
import { overviewCovenant, overviewGauges, type overviewCreditReading } from "./creditGaugeData";
import type { RowProps } from "./read";
import { Tile } from "./Tile";

type Reading = ReturnType<typeof overviewCreditReading>;

function caption(reading: Reading) {
  if (!reading.latest) return null;
  return [periodLabel(reading.latest.period), basisTag(reading.latest.basis)]
    .filter(Boolean)
    .join(" · ");
}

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

function covenantGauge(run: RowProps["run"], view: RowProps["view"], values: Gauges["values"]) {
  const { entry, line, test, gap, numerator, denominator, qualifiers } = overviewCovenant(view);
  const label = "Covenant test";
  const current = test?.current.value ?? null;
  const limit = test?.threshold.value ?? null;
  const base = Math.min(0, limit ?? 0, current ?? 0);
  const extent = Math.max(limit ?? 0, current ?? 0, 1) - base;
  const at = (value: number) => 3 + ((value - base) / (extent * 1.15)) * 94;
  return {
    label,
    value: values.covenant,
    temperature: creditTemperature("covenantHeadroom", numerator, undefined, denominator),
    detail:
      limit === null ? null : (
        <>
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
        </>
      ),
    source: (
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
    ),
  };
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
  return (
    <Tile span={12} head="small" title="Credit gauges" label="Credit gauges">
      <CreditGaugeStrip
        gauges={[
          {
            label: "Gross leverage",
            value: values.gross,
            detail: [
              caption(gross),
              values.net && `Net ${values.net}`,
              values.pf && `PF net ${values.pf}`,
            ]
              .filter(Boolean)
              .join(" · "),
            temperature: creditTemperature("grossLeverage", gross.latest?.figure),
            change: changes.gross,
            source: source("Gross and net leverage", gross, {
              ...remarks(gross),
              basis: [
                ...new Set(
                  [gross.latest?.basis, net.latest?.basis].flatMap((basis) =>
                    basis ? [basis] : [],
                  ),
                ),
              ],
              recorded: [
                ...(remarks(gross).recorded ?? []),
                ...(net.latest ? [{ label: "Written net leverage", value: net.latest.cell }] : []),
                ...(pf ? [{ label: "Written pro forma net leverage", value: pf }] : []),
              ],
            }),
          },
          {
            label: "Interest cover",
            value: values.cover,
            detail: caption(cover),
            temperature: creditTemperature("interestCover", cover.latest?.figure),
            change: changes.cover,
            source: source("Interest cover", cover),
          },
          covenantGauge(run, view, values),
          {
            label: "Liquidity",
            value: values.cash,
            detail: [caption(cash), `Undrawn ${values.undrawn ?? "–"}`].filter(Boolean).join(" · "),
            temperature: "none",
            change: changes.cash,
            source: source("Liquidity", cash, {
              ...cashNote,
              gaps: [...(cashNote.gaps ?? []), ...(undrawn.gap ? [undrawn.gap] : [])],
              recorded: [
                ...(cashNote.recorded ?? []),
                ...(undrawnFigure
                  ? [{ label: "Written undrawn facilities", value: undrawnFigure }]
                  : []),
              ],
            }),
          },
        ]}
      />
    </Tile>
  );
}
