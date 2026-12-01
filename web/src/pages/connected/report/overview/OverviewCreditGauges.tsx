import { CreditGaugeStrip } from "@/components/metric/CreditGaugeStrip";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace, type TraceNotes } from "@/pages/library/parts/TraceParts";
import { basisTag } from "@/utils/basisTag";
import { creditTemperature } from "@/utils/creditColour";
import { displayNumber } from "@/utils/displayNumber";
import { moneyCode } from "@/utils/moneyNotation";
import { periodLabel } from "@/utils/periodLabel";
import { evidencePath, type OutputEntry } from "../../publishedReport";
import { PublishedSource } from "../PublishedTrace";
import { overviewCovenant, overviewCreditReading, statedNetProForma } from "./creditGaugeData";
import type { RowProps } from "./read";
import { Tile } from "./Tile";

type Reading = ReturnType<typeof overviewCreditReading>;

function caption(reading: Reading) {
  if (!reading.latest) return null;
  return [periodLabel(reading.latest.period), basisTag(reading.latest.basis)]
    .filter(Boolean)
    .join(" · ");
}

function value(reading: Reading, allowed: boolean) {
  return !allowed || reading.latest?.figure == null
    ? null
    : displayNumber(reading.latest.figure, reading.unit);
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

const multiple = (reading: Reading) => /^x$/i.test(reading.unit ?? "");

function covenantGauge(run: RowProps["run"], view: RowProps["view"]) {
  const { entry, line, test, gap, numerator, denominator, qualifiers } = overviewCovenant(view);
  const label = "Covenant test";
  const current = test?.current.value ?? null;
  const limit = test?.threshold.value ?? null;
  const base = Math.min(0, limit ?? 0, current ?? 0);
  const extent = Math.max(limit ?? 0, current ?? 0, 1) - base;
  const at = (value: number) => 3 + ((value - base) / (extent * 1.15)) * 94;
  return {
    label,
    value: current === null ? null : displayNumber(test?.current.text.replace(/\s*x$/i, ""), "x"),
    temperature: creditTemperature("covenantHeadroom", numerator, undefined, denominator),
    detail:
      limit === null ? null : (
        <>
          <span>
            {test?.label} · level {displayNumber(test?.threshold.text.replace(/\s*x$/i, ""), "x")}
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
  const gross = overviewCreditReading(view, "gross");
  const net = overviewCreditReading(view, "net");
  const cover = overviewCreditReading(view, "cover");
  const cash = overviewCreditReading(view, "cash");
  const undrawn = overviewCreditReading(view, "undrawn");
  const source = (label: string, reading: Reading, notes = remarks(reading)) => (
    <GaugeSource
      folder={run.folder}
      entry={reading.entry}
      line={reading.line}
      label={label}
      notes={notes}
    />
  );
  const netValue = value(net, multiple(net));
  const pf = multiple(net) ? statedNetProForma(net.latest) : null;
  const undrawnValue = value(undrawn, Boolean(moneyCode(undrawn.unit ?? "")));
  const cashNote = remarks(cash);
  const undrawnFigure = undrawn.latest?.cell;
  return (
    <Tile span={12} head="small" title="Credit gauges" label="Credit gauges">
      <CreditGaugeStrip
        gauges={[
          {
            label: "Gross leverage",
            value: value(gross, multiple(gross)),
            detail: [
              caption(gross),
              netValue && `Net ${netValue}`,
              pf && `PF net ${displayNumber(pf, "x")}`,
            ]
              .filter(Boolean)
              .join(" · "),
            temperature: creditTemperature("grossLeverage", gross.latest?.figure),
            change: multiple(gross) ? gross.change : undefined,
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
            value: value(cover, multiple(cover)),
            detail: caption(cover),
            temperature: creditTemperature("interestCover", cover.latest?.figure),
            change: multiple(cover) ? cover.change : undefined,
            source: source("Interest cover", cover),
          },
          covenantGauge(run, view),
          {
            label: "Liquidity",
            value: value(cash, Boolean(moneyCode(cash.unit ?? ""))),
            detail: [caption(cash), `Undrawn ${undrawnValue ?? "–"}`].filter(Boolean).join(" · "),
            temperature: "none",
            change: moneyCode(cash.unit ?? "") ? cash.change : undefined,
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
