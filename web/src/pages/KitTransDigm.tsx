import { useId, type ReactNode } from "react";
import { AssumptionHeatGrid } from "@/components/chart/AssumptionHeatGrid";
import { ChartYearTabs } from "@/components/chart/ChartYearTabs";
import { DivergingRows } from "@/components/chart/DivergingRows";
import { LeverageLadder } from "@/components/chart/LeverageLadder";
import { PartDonut } from "@/components/chart/PartDonut";
import { RevealFigure } from "@/components/chart/RevealFigure";
import { StressBars } from "@/components/chart/StressBars";
import { CreditGaugeStrip } from "@/components/metric/CreditGaugeStrip";
import { CapitalTimeline } from "@/components/timeline/CapitalTimeline";
import { CreditFlow } from "@/components/path/CreditFlow";
import { Waterfall, type WaterfallRow } from "@/pages/connected/report/leads/kit/marks/Waterfall";
import { useFigureWidth } from "@/pages/connected/report/leads/kit/useWidth";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace, type TraceNotes } from "@/pages/library/parts/TraceParts";
import { creditTemperature } from "@/utils/creditColour";
import { cx } from "@/utils/cx";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import {
  assumptions,
  capitalEvents,
  cashBridge,
  downside,
  filing,
  flowEvidence,
  leverage,
  pressures,
  segments,
  supports,
} from "./kitTransDigmData";
import styles from "./KitTransDigm.module.css";

const money = (written: string) => displayNumber(written, "US$m");
const ratio = (written: string | null) => displayNumber(written, "x");
const page = (number: string) => `${filing}, page ${number}`;

function Figure({
  title,
  period = "FY24",
  notes,
  className,
  children,
}: {
  title: string;
  period?: string;
  notes: TraceNotes;
  className?: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section className={cx(styles.figure, className)} aria-labelledby={id}>
      <header className={styles.heading}>
        <div>
          <h3 id={id}>{title}</h3>
          <p>{period}</p>
        </div>
        <LocalTrace trace={localTrace(title, notes)} />
      </header>
      <RevealFigure>{children}</RevealFigure>
    </section>
  );
}

const gauges = [
  {
    label: "Gross leverage",
    value: "6.53",
    unit: "x",
    temperature: creditTemperature("grossLeverage", "6.53"),
    detail: "Net 4.88x · PF 6.02x",
    change: "+0.26x YoY",
    direction: "worse",
  },
  {
    label: "Interest cover",
    value: "3.29",
    unit: "x",
    temperature: creditTemperature("interestCover", "3.29"),
    detail: null,
    change: "+0.58x YoY",
    direction: "better",
  },
  {
    label: "Covenant test ratio",
    value: null,
    unit: "x",
    temperature: "none",
    detail: "7.50x ceiling",
    change: null,
    direction: null,
  },
  {
    label: "Cash liquidity",
    value: "7267",
    unit: "US$m",
    temperature: "none",
    detail: "PF $2,919m",
    change: null,
    direction: null,
  },
] as const;

const cashFlows = [
  { name: "Operating cash flow", value: 2045 },
  { name: "Capital expenditures", value: -165 },
  { name: "Acquisitions", value: -2347 },
  { name: "Financing cash flow", value: 3171 },
] as const;

function CashWaterfall({ rows }: { rows: readonly WaterfallRow[] }) {
  const [ref, width] = useFigureWidth(460);
  const figures = rows.map((row) =>
    row.kind === "gap" ? row : { ...row, text: money(row.text), asWritten: true },
  );
  return (
    <div ref={ref}>
      <Waterfall rows={figures} unit="USD millions" width={width} />
    </div>
  );
}

export function KitTransDigm() {
  return (
    <section className={styles.kit} aria-labelledby="transdigm-visuals">
      <div className={styles.title}>
        <h2 id="transdigm-visuals">TransDigm credit visuals</h2>
        <p>30 Sep 2024 · Retained issuer analysis</p>
      </div>
      <Figure
        title="Operating model to credit"
        notes={{
          recorded: flowEvidence.map((value, index) => ({
            label:
              [...supports, ...pressures][Math.floor(index / 2)]?.links[index % 2] ?? "Connection",
            value,
          })),
          references: [page("4"), `${filing}, pages 10–13`, `${filing}, pages 54–55`],
        }}
      >
        <CreditFlow supports={supports} pressures={pressures} />
      </Figure>
      <Figure
        title="Credit gauges"
        notes={{
          recorded: [
            { label: "Reported leverage", value: "6.53x" },
            { label: "Net leverage", value: "4.88x" },
            { label: "Dividend-only pro forma net leverage", value: "6.02x" },
            { label: "Interest cover", value: "3.29x" },
            { label: "Cash liquidity", value: "USD 7,267 million" },
            { label: "Pro forma cash liquidity", value: "USD 2,919 million" },
            { label: "Ordinary springing maintenance ceiling", value: "7.50x" },
          ],
          gaps: ["Not supplied: certified maintenance ratio"],
          basis: [
            "FY2024 carrying-value debt over reported EBITDA",
            "Interest cover uses interest paid net",
          ],
          references: [page("73"), page("123"), "d887611dex101.htm.jsonl, page 188"],
        }}
      >
        <CreditGaugeStrip
          gauges={gauges.map(({ label, value, unit, temperature, detail, change, direction }) => ({
            label,
            value: value === null ? null : displayNumber(value, unit),
            temperature,
            detail,
            change: change ? { text: change, direction } : undefined,
          }))}
        />
      </Figure>
      <div className={styles.grid}>
        <Figure
          title="Revenue by segment"
          notes={{
            recorded: segments.map(({ name, written }) => ({
              label: name,
              value: `${written} USD millions`,
            })),
            references: [page("164")],
          }}
        >
          <PartDonut
            parts={segments.map(({ name, value, written, color }) => ({
              name,
              amount: value,
              display: money(written),
              color,
            }))}
            display={money("7940")}
            total={7940}
            centerLabel="Total revenue"
          />
        </Figure>
        <Figure
          title="Leverage by EBITDA basis"
          notes={{
            recorded: leverage.map(({ name, earnings, ratio: written }) => ({
              label: name,
              value: `${earnings} USD millions · ${written}x`,
            })),
            basis: ["FY2024 inherited carrying debt 24880 / annual EBITDA"],
          }}
        >
          <LeverageLadder
            debt={money("24880")}
            maximum={8}
            rows={leverage.map(({ name, value, earnings, ratio: text, delta }) => ({
              name,
              position: value,
              earnings: money(earnings),
              leverage: ratio(text),
              change: delta,
            }))}
          />
        </Figure>
        <Figure
          title="Capital allocation timeline"
          period="Sep-22 → Sep-24"
          className={styles.wide}
          notes={{
            recorded: capitalEvents.map(({ name, date, value }) => ({
              label: name,
              value: `${date} · ${value} USD millions`,
            })),
            references: [
              page("5"),
              page("39"),
              page("54"),
              page("131"),
              page("133"),
              page("135"),
              page("137"),
            ],
          }}
        >
          <CapitalTimeline
            start={{ date: "2022-09-30", label: "Sep-22" }}
            end={{ date: "2024-09-30", label: "Sep-24" }}
            earlier="1993 · Company inception"
            events={capitalEvents.map(({ date, name, value, kind }) => ({
              date,
              name,
              kind,
              dateLabel: periodLabel(date),
              amount: Number(value),
              display: money(value),
            }))}
          />
        </Figure>
        <Figure
          title="Forecast assumptions"
          period="FY25E–FY27E"
          notes={{
            recorded: assumptions.map(({ name, values }) => ({
              label: name,
              value: values.join(" · "),
            })),
            basis: ["Base drivers and forecast years from the retained forward credit model"],
          }}
        >
          <AssumptionHeatGrid
            basis="Base case"
            periods={["FY25E", "FY26E", "FY27E"]}
            rows={assumptions.map(({ name, values }) => ({
              name,
              cells: values.map((value) => ({
                value: Number(value),
                display: displayNumber(value, "fraction", "grid"),
              })),
            }))}
          />
        </Figure>
        <Figure
          title="Gross leverage under stress"
          notes={{
            recorded: downside.map(({ name, ratio: written }) => ({
              label: name,
              value: `${written}x`,
            })),
            basis: ["Gross leverage reaches analyst 8x watch"],
          }}
        >
          <StressBars
            maximum={14}
            thresholds={[
              { label: "Hot band 7.00x", position: 7, tone: "warm" },
              { label: "Analyst watch 8.00x", position: 8, tone: "hot" },
            ]}
            rows={downside.map(({ name, ratio: text, value, distance, severity, tone }) => ({
              name,
              position: value,
              display: `${ratio(text)} · ${distance}`,
              description: severity,
              tone,
            }))}
          />
        </Figure>
        <Figure
          title="Selected cash flows"
          notes={{
            recorded: cashFlows.map(({ name, value }) => ({
              label: name,
              value: `${String(value)} USD millions`,
            })),
            references: [page("123")],
          }}
        >
          <DivergingRows
            maximum={3171}
            rows={cashFlows.map(({ name, value }) => ({
              name,
              position: value,
              display: displayNumber(value > 0 ? `+${String(value)}` : String(value), "US$m"),
            }))}
          />
        </Figure>
        <Figure
          title="Operating cash to free cash flow"
          period="FY23–FY24"
          notes={{
            recordedRows: Object.entries(cashBridge).map(([period, rows]) => [
              { label: "Period", value: period === "FY24" ? "FY2024" : "FY2023" },
              ...rows.flatMap((row) =>
                row.kind === "gap" ? [] : [{ label: row.label, value: `${row.text} USD millions` }],
              ),
            ]),
            references: [page("123")],
          }}
        >
          <ChartYearTabs
            label="Cash waterfall year"
            years={[
              { id: "FY24", label: "FY24", chart: <CashWaterfall rows={cashBridge.FY24} /> },
              { id: "FY23", label: "FY23", chart: <CashWaterfall rows={cashBridge.FY23} /> },
            ]}
          />
        </Figure>
      </div>
    </section>
  );
}
