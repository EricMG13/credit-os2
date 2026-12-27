import { periodLabel } from "@/utils/periodLabel";
import { MissingValue } from "@/components/gap/MissingValue";
import { moneyCode } from "@/utils/moneyNotation";
import { orderPeriods } from "@/utils/periodOrder";
import { Button } from "@/components/base/buttons/button";
import { InlineLimitation } from "@/clean-sheet/Limitations";
import { ArrowRight } from "@untitledui/icons";
import {
  cloneElement,
  isValidElement,
  useId,
  useMemo,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import type { PeriodKind } from "@/components/kit/PeriodChips";
import { DRIVER_BOUNDS } from "@/snapshot/engines/modelEngine";
import { periodKinds } from "@/utils/periodKinds";
import { moduleName } from "../api";
import { deliverablesApi } from "../api/deliverablesApi";
import { DatedLiquidityCard, ScenarioCheckpointPanel } from "../forecast/DatedLiquidityCard";
import {
  COMBINED_TAX_WC_LABEL,
  useForecastSandbox,
  type SandboxDriver,
} from "../forecast/useForecastSandbox";
import { asOfDate } from "../runFigures";
import { field, label } from "../layout";
import {
  evidencePath,
  type OutputEntry,
  type PublishedRun,
  readerText,
  unitLabel,
  withUnit,
} from "../publishedReport";
import { namedRow, namedTable, type buildReportView } from "../reportView";
import { amount, items, record, stringsIn, word } from "../visuals/visualData";
import {
  baseQualifications,
  cashProxyCases,
  forecastCaseOptions,
  forecastCaseNames,
  forecastCaseLabel,
  gridOf,
} from "../visuals/legacyForecastGrid";
import { canCompareLeverage, LeveragePath, type PathNote } from "../visuals/ForecastPath";
import { ForecastStatement } from "../visuals/ForecastStatement";
import { withChartNotes } from "./leverageNotes";
import { PublishedSource } from "./PublishedTrace";
import {
  caseDriverGroup,
  forecastHandoff,
  forecastInput,
  forecastTraceContext,
  type ForecastSource,
} from "./ForecastRecord";
import {
  caseYears,
  modelOfKind,
  modelPeriods,
  cellsOf,
  cites,
  COVER_ON_EBITDA,
  earningsBasis,
  forecastMeasure,
  maturitySchedule,
  modelCases,
  modelLimitations,
  ON_EBITDA,
  readMeasure,
  absentText,
  type MeasureRead,
} from "./forecastData";
import {
  CaseFigure,
  ForecastCaseSwitch,
  ForecastHeader,
  ForecastStats,
  type CaseChoice,
} from "./ForecastHeader";
import { PeriodControl } from "./PeriodControl";
import { ModuleGap } from "./ForecastGaps";
import { WhatBreaks } from "./ForecastBreaks";
import { AssumptionsByCase } from "./ForecastAssumptions";
import { ForecastPlanningGrid } from "./ForecastPlanningGrid";
import {
  inputPeriods,
  planningCaseFor,
  planningGrid,
  type DownsideInputs,
  type PlanningCase,
} from "./forecastDrivers";
import { SourcesAndUses } from "./ForecastCash";
import { PublishedModelTile, ScopeTile } from "./ForecastScopeTile";
import { Bento, GapNote, Tile } from "./overview/Tile";
import { readerReason } from "./overview/reason";

type Model = ReturnType<typeof buildReportView>["models"][number];
type Replay = NonNullable<ReturnType<typeof buildReportView>["previewForecast"]>;
type ForecastResult = { cashflow: unknown; runFolder: string | null };
type ForecastInput = ReturnType<typeof forecastInput>;
/** A model's recorded money unit: the currency code and "millions"
 * (docs/rulings/2026-11-16-reporting-currency-from-sources.md). */
const MILLIONS = /^[A-Z]{3} millions$/;

function recordedBridge(
  handoff: OutputEntry | undefined,
  units: unknown,
  fiscal: string | undefined,
  value: number | null | undefined,
  recordedValue: string,
) {
  const unit = word(units);
  if (!handoff || !MILLIONS.test(unit) || !fiscal || typeof value !== "number") return null;
  const ledger = namedTable(handoff, "Calculations", [
    "ID",
    "Calculation",
    "Inputs",
    "Result",
    "Source",
  ]);
  const fcf = namedRow(ledger, ({ cells }) => cells[1] === `Base FCF ${fiscal}`);
  const inflow = namedRow(
    ledger,
    ({ cells }) => cells[1] === `Base taxes and working-capital inflow ${fiscal}`,
  );
  if (!fcf || !inflow) return null;
  const original = amount(fcf.cells[3] ?? "");
  const difference = amount(inflow.cells[3] ?? "");
  if (
    original === null ||
    difference === null ||
    !(Math.abs(original - value - difference) < 0.005)
  )
    return null;
  // Parsed numbers only check the arithmetic; the page draws the recorded strings as written.
  return {
    value: recordedValue,
    original: fcf.cells[3] ?? "",
    difference: inflow.cells[3] ?? "",
    unit,
    fcfLine: fcf.line,
    inflowLine: inflow.line,
  };
}

const LIMIT_IN_EVIDENCE = "This limit carries a reference; read it in Evidence.";

function BasisNote({
  model,
  handoff,
  href,
}: {
  model: Model;
  handoff?: OutputEntry;
  href: (line: number) => string;
}) {
  const raw = record(model.cashflow);
  const limitation = stringsIn(raw.limits).find((line) =>
    /machine input is set to zero/i.test(line),
  );
  if (!limitation) return null;
  const grid = gridOf(raw);
  const cases = grid && cashProxyCases(grid, null, forecastCaseNames(raw));
  const [baseObservation] = orderPeriods(
    (cases?.observations ?? []).filter(({ group }) => group === "Base case"),
    ({ period }) => period,
  ).ordered;
  const period = baseObservation?.period;
  const recordedValue =
    baseObservation?.cell?.status === "value" ? word(baseObservation.cell.exact) : "";
  const value = recordedValue ? amount(recordedValue) : null;
  const fiscal = period?.slice(0, -1);
  const bridge = recordedBridge(handoff, raw.units, fiscal, value, recordedValue);
  const words = readerText(limitation);
  return (
    <section className="grid min-w-0 gap-2 border-t border-border-hairline pt-3">
      <h4 className="text-small font-medium text-text-primary">
        {fiscal ? `${fiscal} base case basis` : "Model basis"}
      </h4>
      {bridge && (
        <p data-trace-item className="reading-copy grid gap-2 text-body">
          <span>
            The calculation gives <strong>{withUnit(bridge.value, bridge.unit)}</strong> cash proxy.
            The {moduleName("CP-2G")} gives{" "}
            <strong>{withUnit(bridge.original, bridge.unit)}</strong> free cash flow. The displayed
            difference is <strong>{withUnit(bridge.difference, bridge.unit)}</strong>.
          </span>
          <span className="flex flex-wrap gap-3">
            <PublishedSource href={href(bridge.fcfLine)} name="Forward credit model free cash flow">
              Free cash flow basis
            </PublishedSource>
            <PublishedSource href={href(bridge.inflowLine)} name="Recorded difference">
              Difference basis
            </PublishedSource>
          </span>
        </p>
      )}
      <p className="reading-copy text-body">{cites(words) ? LIMIT_IN_EVIDENCE : words}</p>
    </section>
  );
}

function PublishedModelSelect({
  models,
  selected,
  setSelected,
  asOf,
}: {
  models: Model[];
  selected: number;
  setSelected: (index: number) => void;
  asOf: PublishedRun["asOf"];
}) {
  if (models.length < 2) return null;
  // As written when it is not a real YYYY-MM-DD date (`asOfDate`).
  const date = asOf ? asOfDate(asOf) : "";
  return (
    <label className={`${label} max-w-xs`}>
      Published model
      <select
        className={`${field} min-h-8 max-[480px]:min-h-11`}
        value={selected}
        onChange={(event) => {
          setSelected(Number(event.target.value));
        }}
      >
        {models.map((item, index) => (
          <option value={index} key={item.id}>
            Model {index + 1}
            {` · ${
              forecastCaseOptions(item)
                .map(({ name }) => name)
                .join(", ") || "Cases not recorded"
            }`}
            {date && ` · ${date}`}
          </option>
        ))}
      </select>
    </label>
  );
}

function forecastSources(
  model: ForecastResult | undefined,
  input: ForecastInput,
  href: (line: number) => string,
  selectedCase: string | undefined,
  units: string,
): ForecastSource {
  const inputLimits = new Set(items(input?.value.scope_limits));
  return (name, selection = {}) => {
    const qualification = selection.recordedQualification;
    if (qualification !== undefined && !inputLimits.has(qualification)) {
      return (
        <PublishedSource
          name={name}
          href="#evidence/record/notes"
          linkLabel={`Read ${name} in Evidence Record`}
        >
          Read in Evidence Record
        </PublishedSource>
      );
    }
    if (!input && (!model || (!selection.writtenRowId && !selection.rows))) return undefined;
    const context = forecastTraceContext(model ?? { cashflow: null }, input?.value ?? {}, name, {
      case: selectedCase,
      ...selection,
    });
    if (
      input &&
      units &&
      !word(record(model?.cashflow).units) &&
      !selection.inputPath &&
      !selection.inputPaths &&
      !selection.writtenRowId
    ) {
      const unitSource = word(input.value.currency)
        ? "the matched inputs"
        : "the same run's Financial foundation";
      context.details.push({
        label: "Model reporting unit",
        value: `${units} from ${unitSource}`,
      });
    }
    return (
      <PublishedSource
        name={name}
        href={input ? href(input.line) : "#evidence/summary"}
        context={context}
      >
        Forecast inputs
      </PublishedSource>
    );
  };
}

/**
 * The net leverage chart's trace control carrying its notes (G-8): true caveats as limitations,
 * missing-value sentences as gaps, and none twice (see `withChartNotes`).
 */
function leverageNoteTrace(base: ReactNode, notes: PathNote[], evidenceHref: string | undefined) {
  const own = isValidElement<ComponentProps<typeof PublishedSource>>(base) ? base : undefined;
  const context = own?.props.context ?? {
    heading: "Net leverage path",
    statement: "",
    details: [],
  };
  const merged = withChartNotes(context, notes);
  return own ? (
    cloneElement(own, { context: merged })
  ) : (
    <PublishedSource
      name="Net leverage path"
      href={evidenceHref ?? "#evidence/summary"}
      context={merged}
    >
      Forecast inputs
    </PublishedSource>
  );
}

type View = ReturnType<typeof buildReportView>;
type Ready = { state: "ready"; entry: OutputEntry; descriptor: Record<string, unknown> };

/** A trace to one module's chart table, for a figure drawn from another module. */
function tableTrace(folder: string, source: Ready | { state: "gap" }, name: string) {
  if (source.state !== "ready") return undefined;
  const line = typeof source.descriptor.table === "number" ? source.descriptor.table : undefined;
  return (
    <PublishedSource
      href={evidencePath(folder, source.entry, line)}
      name={name}
      linkLabel={`Source for ${name}`}
    >
      View source
    </PublishedSource>
  );
}

const NET_LEVERAGE = /^Net leverage\b/u;
const LIQUIDITY = /^Accessible liquidity\b/u;
const CASH_PROXY_ROW = /^Cash proxy \(not issuer free cash flow\)$/u;
const COVER = /^Interest coverage\b/u;

/** The page's one reading of net leverage: the row on net debt over EBITDA. */
const readLeverage = (model: unknown) =>
  readMeasure(model, "net leverage", NET_LEVERAGE, {
    pattern: ON_EBITDA,
    basis: "net debt over EBITDA",
  });

/**
 * The cases the switch offers. A case is hatched only where the page reads a net leverage row and
 * the case has no figure on it, in the words the lead uses; where the page reads no row at all,
 * the lead says why and no case is hatched.
 */
function caseChoices(
  model: ForecastResult,
  options: ReturnType<typeof forecastCaseOptions>,
  read: MeasureRead,
): CaseChoice[] {
  const { measure } = read;
  const drawn = (group: string) =>
    measure?.cases.some(
      (item) => item.group === group && [...item.own.values()].some(({ value }) => value !== null),
    ) ?? false;
  const choice = (name: string, rawGroup: string): CaseChoice => {
    const hatched = measure !== null && !drawn(rawGroup);
    return hatched
      ? { name, rawGroup, hatched, absent: absentText(read, "this case") }
      : { name, rawGroup, hatched };
  };
  if (options.length) return options.map(({ name, rawGroup }) => choice(name, rawGroup));
  // Without a cash proxy row, the cases are the model's forecast column groups.
  return modelCases(model).map(({ name, group }) => choice(name, group));
}

const FORECAST_CASES = [
  { key: "base", label: "Base" },
  { key: "upside", label: "Upside" },
  { key: "downside", label: "Downside" },
] as const;

function coordinatedChoices(choices: CaseChoice[]): CaseChoice[] {
  if (!choices.length) return choices;
  const published = choices.map((choice) => ({ ...choice, key: `published:${choice.rawGroup}` }));
  return [
    ...FORECAST_CASES.flatMap(({ key, label }): CaseChoice[] => {
      const own = published.filter(({ rawGroup }) => planningCaseFor(rawGroup) === key);
      const only = own.length === 1 ? own[0] : undefined;
      if (only && [label, `${label} case`, "Downside shock"].includes(only.name))
        return [{ ...only, label }];
      if (own.length > 0) return own;
      return [
        {
          key,
          name: label,
          rawGroup: "",
          mode: "missing",
          hatched: true,
          absent: "not in this run",
        },
      ];
    }),
    ...published.filter(({ rawGroup }) => planningCaseFor(rawGroup) === null),
    { key: "all", name: "All", rawGroup: "", mode: "all", hatched: false },
  ];
}

type CaseMode = NonNullable<CaseChoice["mode"]> | "one";

function CaseTile({
  title,
  span,
  missing,
  evidenceHref,
  prompt = true,
}: {
  title: string;
  span: 4 | 8 | 12;
  missing: boolean;
  evidenceHref?: string;
  /** False where the page says "choose a case" once, so no tile repeats it. */
  prompt?: boolean;
}) {
  return (
    <Tile label={title} title={title} span={span}>
      {missing ? (
        <MissingValue subject={title} reason="not in this run" evidenceHref={evidenceHref} />
      ) : prompt ? (
        <p className="max-w-prose text-small text-text-small-strong">
          Choose a case to see these figures.
        </p>
      ) : null}
    </Tile>
  );
}

/** Why the page has no model. A model the run withheld is said to be, with the reason the run
 * recorded; a reason of many lines (a validation report) or one the reader rule keeps off a
 * working page is said not to be shown. */
function NoModel({ withheld }: { withheld: string | undefined }) {
  if (!withheld)
    return <InlineLimitation>No forecast model was published for this run.</InlineLimitation>;
  const reason = withheld.includes("\n") ? null : readerReason(withheld);
  return (
    <InlineLimitation tone="warning">
      {reason === null
        ? "The forward model was withheld from this run. Its recorded reason cannot be shown here."
        : `The forward model was withheld from this run: ${reason.replace(/\.$/u, "")}.`}
    </InlineLimitation>
  );
}

function modelUnits(model: ForecastResult, input: ForecastInput, view: View) {
  const published = word(record(model.cashflow).units);
  if (published || !input) return published;
  // The model publisher normalizes accepted monetary operands to millions. Older inputs
  // without a currency use the same run's Financial foundation reporting currency.
  const { currency, scale } = input.value;
  if (scale != null && scale !== 1 && scale !== 1000) return "";
  if (typeof currency === "string" && /^[A-Z]{3}$/u.test(currency)) return `${currency} millions`;
  if (currency != null) return "";
  const card = view.catalogue;
  const unit = card && card.id === model.runFolder ? card.metrics.cash?.unit : undefined;
  return moneyCode(unit) ? (unit ?? "") : "";
}

function downsideInputs(model: ForecastResult, group: string): DownsideInputs {
  const note = stringsIn(record(model.cashflow).notes).find((text) =>
    text.startsWith("Downside case is"),
  );
  const name = forecastCaseLabel(group, note);
  if (name === "Downside drivers") return "drivers";
  const drivers = caseDriverGroup(name, note ?? "");
  if (drivers === "downside_drivers") return "shock-own";
  if (drivers === "base_drivers" || name === "Downside shock") return "shock";
  return "unresolved";
}

function basisItems(model: Model, group: string | undefined, units: string, caseMode: CaseMode) {
  // The selected case's own forecast columns, whatever rows the model publishes.
  const { first, last } = caseYears(model, group);
  return [
    { label: "Earnings basis", value: earningsBasis(model) ?? "Not recorded" },
    { label: "Units", value: unitLabel(units) || "Units not recorded" },
    ...(caseMode === "one"
      ? [
          {
            label: "Forecast years",
            value:
              first && last
                ? first === last || periodLabel(first.label) === periodLabel(last.label)
                  ? periodLabel(first.label)
                  : `${periodLabel(first.label)} to ${periodLabel(last.label)}`
                : "Not recorded",
          },
        ]
      : []),
  ];
}

type CaseReading = {
  caseMode: CaseMode;
  group: string | undefined;
  caseName: string;
  selectedCase: string | undefined;
  planningCase: PlanningCase | null;
};

function ModelAssumptions({
  model,
  reading,
  input,
  evidenceHref,
  source,
}: {
  model: ForecastResult | undefined;
  reading: CaseReading;
  input: NonNullable<ForecastInput>;
  evidenceHref?: string;
  source: ForecastSource;
}) {
  const { group, planningCase, caseName, caseMode } = reading;
  const downside =
    model && group && planningCase === "downside" ? downsideInputs(model, group) : undefined;
  return (
    <ForecastPlanningGrid
      document={input.value}
      source={source}
      evidenceHref={evidenceHref}
      selectedCase={planningCase}
      downside={downside}
      caseName={caseName}
      missingReason={
        caseMode === "one" && (planningCase === null || downside === "unresolved")
          ? "No recorded assumption group matches this case."
          : undefined
      }
    />
  );
}

function ModelTiles({
  model,
  view,
  run,
  reading,
  input,
  handoff,
  href,
  source,
  reportPage,
  units,
  periodKind,
}: {
  model: ForecastResult;
  view: View;
  run: PublishedRun;
  reading: CaseReading;
  input: ForecastInput;
  handoff: OutputEntry | undefined;
  href: (line: number) => string;
  source: ForecastSource;
  reportPage?: { model: Model; select: ReactNode };
  units: string;
  /** Selected period kind when several are offered. Sources and uses remains FY-only. */
  periodKind?: PeriodKind;
}) {
  const { group, caseName, selectedCase, caseMode } = reading;
  const leverage = readLeverage(model);
  const cover = readMeasure(model, "interest cover", COVER, {
    pattern: COVER_ON_EBITDA,
    basis: "EBITDA over interest",
  });
  const liquidity = readMeasure(model, "accessible liquidity", LIQUIDITY);
  const schedule = maturitySchedule(view);
  const scheduleTrace = tableTrace(run.folder, schedule.source, "the maturity schedule");
  const scheduleGap =
    schedule.reason && !schedule.years.length ? (
      <ModuleGap entry={schedule.source.entry}>{schedule.reason}</ModuleGap>
    ) : undefined;
  const missing = caseMode === "missing";
  const one = caseMode === "one";
  const evidenceHref = input
    ? href(input.line)
    : handoff && !reportPage
      ? evidencePath(run.folder, handoff)
      : undefined;
  const assumptions = input && (
    <ModelAssumptions
      key={handoff?.output.sha256}
      model={model}
      reading={reading}
      input={input}
      evidenceHref={evidenceHref}
      source={source}
    />
  );
  const whatBreaks = one ? (
    <WhatBreaks
      view={view}
      folder={run.folder}
      liquidity={liquidity}
      group={group}
      caseName={caseName}
      units={units}
      source={source}
      schedule={{ ...schedule, entry: schedule.source.entry, trace: scheduleTrace }}
      showForecastLimitationsLink={Boolean(reportPage)}
    />
  ) : (
    <CaseTile
      title="What breaks, and when"
      span={4}
      missing={missing}
      evidenceHref={evidenceHref}
      prompt={!reportPage}
    />
  );
  const sourcesAndUses =
    periodKind !== undefined && periodKind !== "FY" ? null : one ? (
      <SourcesAndUses
        model={model}
        group={group}
        caseName={caseName}
        units={units}
        source={source}
      />
    ) : (
      <CaseTile
        title="Sources and uses"
        span={4}
        missing={missing}
        evidenceHref={evidenceHref}
        prompt={!reportPage}
      />
    );
  const statement = (
    <Tile
      span={12}
      label="Forecast grid"
      title="Forecast grid"
      kicker={missing ? `${caseName} · not in this run` : undefined}
      className="cs-mod-card lg:self-start"
      trace={
        reportPage && (
          <Button
            href="#evidence/record/notes"
            color="secondary"
            size="sm"
            iconTrailing={ArrowRight}
            className="min-h-8 flex-none max-[480px]:min-h-11"
          >
            Model notes and limitations
          </Button>
        )
      }
    >
      <div
        id={reportPage ? "forecast-model" : undefined}
        tabIndex={reportPage ? -1 : undefined}
        className={
          "grid min-w-0 scroll-mt-4 gap-4 " +
          "focus:outline-2 focus:outline-offset-2 focus:outline-focus"
        }
      >
        {missing ? (
          <MissingValue
            subject={`${caseName} forecast`}
            reason="not in this run"
            evidenceHref={evidenceHref}
          />
        ) : (
          <ForecastStatement
            model={model}
            caseMode={caseMode}
            selectedCase={selectedCase}
            selectedRawGroup={group}
            reportingUnits={units}
            source={source}
            chartedRows={[leverage.measure, cover.measure, liquidity.measure].flatMap((measure) =>
              measure ? [measure.label] : [],
            )}
          />
        )}
      </div>
    </Tile>
  );
  const leverageSpan: 8 | 12 = reportPage ? 8 : 12;
  const leverageCard =
    one || (caseMode === "all" && leverage.measure && canCompareLeverage(leverage.measure)) ? (
      <LeveragePath
        span={leverageSpan}
        measure={leverage.measure}
        rows={leverage.rows}
        group={group}
        caseName={caseName}
        schedule={{ ...schedule, gap: scheduleGap, trace: scheduleTrace }}
        trace={
          leverage.measure
            ? source("Net leverage path", { row: leverage.measure.label, case: "" })
            : undefined
        }
        noteTrace={(notes) =>
          leverageNoteTrace(
            source("Net leverage path", { row: leverage.measure?.label ?? "", case: "" }),
            notes,
            evidenceHref,
          )
        }
      />
    ) : (
      <CaseTile
        title="Net leverage path"
        span={leverageSpan}
        missing={missing}
        evidenceHref={evidenceHref}
        prompt={!reportPage}
      />
    );
  if (!reportPage)
    return (
      <>
        {leverageCard}
        {assumptions}
        {!input && (
          <CaseTile title="Assumptions by case" span={12} missing evidenceHref={evidenceHref} />
        )}
        {statement}
        <div className="flex min-w-0 flex-col gap-4 lg:col-span-12">
          {sourcesAndUses}
          {whatBreaks}
        </div>
      </>
    );
  return (
    <>
      {caseMode === "all" && (
        // The one instruction for every tile that shows a single case.
        <p className="max-w-prose text-small text-text-small-strong lg:col-span-12">
          Choose a case to see these figures.
        </p>
      )}
      {one ? (
        <ForecastStats
          view={view}
          folder={run.folder}
          leverage={leverage}
          cover={cover}
          group={group}
          caseName={caseName}
          source={source}
          basis={`${caseName} · ${earningsBasis(model) ?? "earnings basis not recorded"}`}
        />
      ) : (
        <CaseTile
          title="Forecast figures"
          span={12}
          missing={missing}
          evidenceHref={evidenceHref}
          prompt={false}
        />
      )}
      {statement}
      <div
        className={
          "grid min-w-0 grid-cols-1 gap-4 lg:col-span-12 lg:grid-cols-12 " +
          "lg:grid-rows-[auto_auto_auto_1fr]"
        }
      >
        {leverageCard}
        <div className="flex min-w-0 flex-col gap-4 lg:col-span-4 lg:row-span-4">
          {whatBreaks}
          {sourcesAndUses}
        </div>
        <ScopeTile
          model={reportPage.model}
          source={source}
          note={<BasisNote model={reportPage.model} handoff={handoff} href={href} />}
          register={Boolean(reportPage.model.register)}
          registerWarning={reportPage.model.register?.warning}
          registerFault={reportPage.model.registerFault}
          limitations={modelLimitations(handoff)}
          limitationHref={href}
        />
        <PublishedModelTile
          model={reportPage.model}
          folder={run.folder}
          select={reportPage.select}
        />
        {!input && <AssumptionsByCase document={null} />}
      </div>
      {assumptions}
    </>
  );
}

/** The selected case's cash proxy cell for its period, as the model displays it. */
function caseDisplay(model: Model, group: string | undefined, period: string | undefined) {
  const measure = forecastMeasure(model, CASH_PROXY_ROW);
  return period && measure
    ? cellsOf(measure, group).find((cell) => cell.period === period)?.display
    : undefined;
}

const BASE_GROUP = "Base case";

function ForecastReplayTile({ folder, replay }: { folder: string; replay: Replay }) {
  const input = forecastInput(replay.handoff);
  const source: ForecastSource = (name) =>
    input && (
      <PublishedSource
        href={evidencePath(folder, replay.handoff, input.line)}
        name={`Retained inputs for ${name}`}
      >
        Retained forecast inputs
      </PublishedSource>
    );
  return (
    <Tile
      span={12}
      label="Forecast calculation replay"
      title="Forecast calculation replay"
      kicker="Test preview from the retained financial and forecast handoffs"
      className="cs-mod-card"
      trace={
        <PublishedSource
          href={evidencePath(folder, replay.handoff, replay.calculationLine)}
          name="Forecast handoff calculation"
        >
          Forecast handoff calculation
        </PublishedSource>
      }
    >
      <GapNote>{replay.reconciliation}</GapNote>
      <ForecastStatement model={{ cashflow: replay.cashflow }} source={source} />
    </Tile>
  );
}

/** The keys of the planning cases the whole model lacks altogether. */
function absentKeys(whole: ForecastResult) {
  const options = forecastCaseOptions(whole);
  const choices = caseChoices(whole, options, readLeverage(whole));
  return new Set(
    coordinatedChoices(choices)
      .filter(({ mode }) => mode === "missing")
      .map(({ key }) => key),
  );
}

function useForecastCases(
  model: ForecastResult | undefined,
  ownInputs?: ForecastInput,
  whole?: ForecastResult,
) {
  const [chosenCase, setChosenCase] = useState("");
  const caseOptions = model ? forecastCaseOptions(model) : [];
  const inModel = model ? caseChoices(model, caseOptions, readLeverage(model)) : [];
  const publishedCases =
    inModel.length || !ownInputs
      ? inModel
      : FORECAST_CASES.flatMap(({ key, label }) =>
          planningGrid(ownInputs.value, key).available
            ? [{ name: label, rawGroup: `${label} case`, hatched: false }]
            : [],
        );
  const offered = coordinatedChoices(publishedCases);
  // G-28: under a period kind a case the run holds but that has no column of that kind is not
  // offered (it is not "not in this run"); a case the run lacks altogether stays as it was.
  const lacking = whole && whole !== model ? absentKeys(whole) : null;
  const cases = lacking
    ? offered.filter(({ mode, key }) => mode !== "missing" || lacking.has(key))
    : offered;
  const published = cases.filter(({ mode }) => mode === undefined);
  const current =
    cases.find(({ key }) => key === chosenCase) ??
    published.find(({ rawGroup }) => rawGroup === BASE_GROUP) ??
    published.find(({ rawGroup }) => rawGroup === publishedCases[0]?.rawGroup);
  const caseMode = current?.mode ?? "one";
  const group = caseMode === "one" ? current?.rawGroup : undefined;
  const selectedCase = caseMode === "one" ? current?.name : undefined;
  // Upside variants may have separate inputs, so a display name does not bind them.
  const planningCase =
    caseMode === "all"
      ? "all"
      : group && !(/^upside\b/iu.test(group) && !/^upside(?: case)?$/iu.test(group))
        ? planningCaseFor(group)
        : null;
  const reading: CaseReading = {
    group,
    caseMode,
    selectedCase,
    caseName: current?.name ?? "the published model",
    planningCase,
  };
  return { cases, current, caseOptions, reading, setChosenCase };
}

/** The module workspace accepts the exact saved output chosen in the module navigator. */
export function ForwardForecast({
  entry,
  view,
  run,
}: {
  entry: OutputEntry;
  view: View;
  run: PublishedRun;
}) {
  const ownModels = view.models.filter(
    (model) => forecastHandoff(model, view.entries, run.folder) === entry,
  );
  const [index, setIndex] = useState(0);
  const [chosenKind, setChosenKind] = useState<PeriodKind | null>(null);
  const published = ownModels[index] ?? ownModels[0];
  const retained = view.previewForecast;
  const replay =
    !published && retained?.handoff === entry && retained.forecastDigest === entry.output.sha256
      ? retained
      : undefined;
  const whole = useMemo(
    () => published ?? (replay && { cashflow: replay.cashflow, runFolder: run.folder }),
    [published, replay, run.folder],
  );
  const input = forecastInput(entry);
  // G-28: the kinds the model's main grid holds; the chosen one restricts the main, other and
  // written grids every tile below reads (nothing is computed: the other kinds' columns are left
  // out; a column of a kind no chip offers stays).
  const periods = whole ? modelPeriods(whole) : input ? inputPeriods(input.value) : [];
  const kinds = periodKinds(periods);
  const kind = chosenKind !== null && kinds.includes(chosenKind) ? chosenKind : (kinds[0] ?? null);
  const several = kinds.length > 1;
  const model = useMemo(
    () => (whole && kind !== null && several ? modelOfKind(whole, kind) : whole),
    [whole, kind, several],
  );
  const { cases, current, reading, setChosenCase } = useForecastCases(model, input, whole);
  const evidenceHref = evidencePath(run.folder, entry, input?.line);
  const href = (line: number) => evidencePath(run.folder, entry, line);
  const units = model ? modelUnits(model, input, view) : "";
  const source = forecastSources(model, input, href, reading.selectedCase, units);
  return (
    <Bento>
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-3 lg:col-span-12">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <PeriodControl periods={periods} value={kind} onChange={setChosenKind} />
          {replay && (
            <div data-trace-item className="flex items-center gap-2">
              <span className="text-small text-text-small-strong">Test preview calculation</span>
              <PublishedSource
                name="Forecast handoff calculation"
                href={href(replay.calculationLine)}
                context={{
                  heading: "Forecast handoff calculation",
                  statement: replay.reconciliation,
                  details: [],
                }}
              >
                Forecast handoff calculation
              </PublishedSource>
            </div>
          )}
          {ownModels.length > 1 && (
            <PublishedModelSelect
              models={ownModels}
              selected={index}
              setSelected={setIndex}
              asOf={run.asOf}
            />
          )}
          <ForecastCaseSwitch cases={cases} current={current?.key} onSelect={setChosenCase} />
        </div>
        <Button
          href="#forecast"
          color="link-gray"
          size="sm"
          iconTrailing={ArrowRight}
          className="shrink-0 whitespace-nowrap"
        >
          Open full Forecast tab
        </Button>
      </div>
      {model ? (
        <ModelTiles
          model={model}
          view={view}
          run={run}
          reading={reading}
          input={input}
          handoff={entry}
          href={href}
          source={source}
          units={units}
          periodKind={several && kind !== null ? kind : undefined}
        />
      ) : (
        <>
          {input ? (
            <ModelAssumptions
              model={undefined}
              reading={reading}
              input={input}
              evidenceHref={evidenceHref}
              source={source}
            />
          ) : (
            <CaseTile title="Assumptions by case" span={12} missing evidenceHref={evidenceHref} />
          )}
          {["Forecast grid", "Sources and uses", "What breaks, and when"].map((title) => (
            <CaseTile key={title} title={title} span={12} missing evidenceHref={evidenceHref} />
          ))}
        </>
      )}
    </Bento>
  );
}

const SANDBOX_DRIVERS = {
  revenueGrowthPp: "Revenue growth (pp)",
  ebitdaMarginPp: "EBITDA margin (pp)",
  capexPctRevenuePp: "Capex (% of sales, pp)",
  taxWcPp: "Tax & working capital (pp)",
  cashTaxPct: "Cash tax (pp)",
  workingCapitalPct: "Working capital (pp)",
} satisfies Record<SandboxDriver, string>;
const SANDBOX_TABLE =
  "w-full table-fixed text-small wrap-anywhere text-text-small-strong tabular-nums";

function SandboxDriverInput({
  driver,
  value,
  disabled,
  setDelta,
  finishDriverEdit,
}: {
  driver: SandboxDriver;
  value: number;
  disabled: boolean;
  setDelta: (driver: SandboxDriver, value: number, unit: string) => void;
  finishDriverEdit: () => void;
}) {
  const id = useId();
  const { min, max, step } = DRIVER_BOUNDS[driver];
  const [draft, setDraft] = useState<{
    value: string;
    invalid: boolean;
    committedValue: number;
  } | null>(null);
  const currentDraft = draft?.committedValue === value ? draft : null;
  return (
    <div className="grid min-w-0 content-start gap-1">
      <label htmlFor={id} className="text-small font-medium text-text-small-strong">
        {SANDBOX_DRIVERS[driver]}
      </label>
      <input
        id={id}
        name={driver}
        type="number"
        min={min}
        max={max}
        step={step}
        value={currentDraft?.value ?? value}
        disabled={disabled}
        aria-invalid={currentDraft?.invalid || undefined}
        aria-describedby={currentDraft?.invalid ? `${id}-error` : undefined}
        className={
          `${field} min-h-8 py-1 text-small text-text-small-strong tabular-nums ` +
          "disabled:text-text-disabled max-[480px]:min-h-11"
        }
        onChange={(event) => {
          const target = event.currentTarget;
          const valid = target.validity.valid;
          const amount = target.value === "" ? 0 : target.valueAsNumber;
          setDraft({
            value: target.value,
            invalid: !valid,
            committedValue: valid ? amount : value,
          });
          if (valid) setDelta(driver, amount, "pp");
        }}
        onBlur={() => {
          setDraft(null);
          finishDriverEdit();
        }}
      />
      {currentDraft?.invalid && (
        <p id={`${id}-error`} className="text-small text-error-primary">
          Use {min} to {max} in steps of {step}.
        </p>
      )}
    </div>
  );
}

function SandboxPanel({
  sandbox,
  units,
  canOpenSnapshot,
  source,
}: {
  sandbox: ReturnType<typeof useForecastSandbox>;
  units: string;
  canOpenSnapshot: boolean;
  source: ForecastSource;
}) {
  const { available, comparison, deltas, setDelta } = sandbox;
  const split = comparison?.some(
    ({ label }) => label === "Cash tax" || label === "Working capital",
  );
  const drivers = (Object.keys(SANDBOX_DRIVERS) as SandboxDriver[]).filter((driver) =>
    split ? driver !== "taxWcPp" : driver !== "cashTaxPct" && driver !== "workingCapitalPct",
  );
  return (
    <Tile span={12} label="Sandbox drivers" title="Sandbox drivers">
      {available && comparison ? (
        <>
          <fieldset className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <legend className="mb-2 text-small text-text-small-strong">
              Apply percentage-point changes to each year of the published base case
            </legend>
            {drivers.map((driver) => (
              <SandboxDriverInput
                key={driver}
                driver={driver}
                value={deltas[driver]}
                disabled={!available[driver]}
                setDelta={setDelta}
                finishDriverEdit={sandbox.finishDriverEdit}
              />
            ))}
          </fieldset>
          {drivers.some((driver) => !available[driver]) && (
            <p className="text-small text-text-small-strong">
              Some drivers require figures that the published model did not record.
            </p>
          )}
          {canOpenSnapshot && sandbox.dirty && (
            <p className="text-small text-text-small-strong">
              Sandbox edits stay in this tab when Credit Snapshot opens.
            </p>
          )}
          {comparison.some(
            ({ label, exact }) => label === COMBINED_TAX_WC_LABEL && exact !== null,
          ) && (
            <p className="text-small text-text-small-strong">
              Combined cash taxes and working capital (legacy run)
            </p>
          )}
          <div className="min-w-0">
            <table className={SANDBOX_TABLE}>
              <caption className="sr-only">Base case forecast comparison</caption>
              <thead className="border-b border-border-hairline">
                <tr>
                  <th scope="col" className="px-2 py-2 text-left font-medium">
                    Measure ({units})
                  </th>
                  <th scope="col" className="px-2 py-2 text-left font-medium">
                    Fiscal year
                  </th>
                  <th scope="col" className="px-2 py-2 text-right font-medium">
                    Published baseline
                  </th>
                  <th scope="col" className="px-2 py-2 text-right font-medium">
                    Analyst sandbox
                  </th>
                  <th scope="col" className="px-2 py-2 text-right font-medium">
                    Change
                  </th>
                  <th scope="col" className="w-12 px-1">
                    <span className="sr-only">Trace</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {comparison.map(
                  ({ period, label, sourceLabel, baseline, sandbox: adjusted, difference }) => {
                    const trace = sourceLabel
                      ? source(label, {
                          row: sourceLabel,
                          period,
                          case: BASE_GROUP,
                          rawGroup: BASE_GROUP,
                        })
                      : undefined;
                    return (
                      <tr
                        key={`${period}:${label}`}
                        data-trace-item={trace ? true : undefined}
                        className="border-b border-border-hairline"
                      >
                        <th scope="row" className="px-2 py-1 text-left font-medium">
                          {label}
                        </th>
                        <td className="px-2 py-1">{periodLabel(period)}</td>
                        <td className="px-2 py-1 text-right">{baseline}</td>
                        <td className="px-2 py-1 text-right">{adjusted}</td>
                        <td className="px-2 py-1 text-right">{difference ?? "–"}</td>
                        <td className="w-12 px-1 py-1">{trace}</td>
                      </tr>
                    );
                  },
                )}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <p className="text-small text-text-small-strong">
          Sandbox adjustments require a published base case with annual periods and reporting units.
        </p>
      )}
    </Tile>
  );
}

type ForecastProps = {
  view: View;
  run: PublishedRun;
  /** The deep-linked part of the page; the report shell focuses it. */
  section?: string;
  preview?: boolean;
};

export function Forecast(props: ForecastProps) {
  return <ForecastForRun key={props.run.folder} {...props} />;
}

function ForecastForRun({ view, run, preview = false }: ForecastProps) {
  const [selected, setSelected] = useState(0);
  const { models, entries } = view;
  const model = models[selected] ?? models[0];
  const replay = preview && !model ? view.previewForecast : undefined;
  const { cases, current, caseOptions, reading, setChosenCase } = useForecastCases(model);
  const { caseMode, group, selectedCase } = reading;
  const option = caseOptions.find(({ rawGroup }) => rawGroup === group);
  const handoff = model && forecastHandoff(model, entries, run.folder);
  const href = (line: number) =>
    handoff ? evidencePath(run.folder, handoff, line) : "#evidence/summary";
  const input = useMemo(() => forecastInput(handoff), [handoff]);
  const units = model ? modelUnits(model, input, view) : "";
  const source = forecastSources(model, input, href, selectedCase, units);
  const sandbox = useForecastSandbox(
    preview ? null : model?.cashflow,
    input?.value,
    units,
    preview ? undefined : run.folder,
    run.issuer,
    preview ? undefined : run.deliveryDigest,
  );
  const snapshotHref =
    !preview && run.publicationVerified && view.folder === run.folder
      ? deliverablesApi.snapshotHref(run.folder)
      : undefined;
  const sandboxControls =
    !preview && (model || sandbox.context)
      ? {
          mode: sandbox.mode,
          showSnapshotWhenClean: Boolean(snapshotHref),
          dirty: sandbox.dirty,
          isSavedToCheckpoint: sandbox.isSavedToCheckpoint,
          onModeChange: sandbox.setMode,
          onReset: sandbox.reset,
          ...(snapshotHref
            ? {
                onOpenSnapshot: () => {
                  window.open(snapshotHref, "_blank", "noopener,noreferrer");
                },
              }
            : {}),
        }
      : undefined;
  return (
    <div className="cs-mod-frame cs-forecast-studio min-w-0">
      <Bento>
        <ForecastHeader
          run={run}
          view={view}
          preview={preview}
          handoff={handoff}
          cases={cases}
          current={current?.key}
          onSelect={setChosenCase}
          basis={model ? basisItems(model, group, units, caseMode) : []}
          hasModel={Boolean(model)}
          {...(sandboxControls ? { sandboxControls } : {})}
          caseFigure={
            model && caseMode === "one" && caseOptions.length > 1 ? (
              <CaseFigure
                option={option}
                display={caseDisplay(model, group, option?.period)}
                notice={caseOptions[0]?.comparisonNotice}
                shownQualifications={baseQualifications(model)}
                source={source}
                handoff={handoff}
              />
            ) : undefined
          }
        >
          {!model && !replay && <NoModel withheld={run.forecastWithheld} />}
          {sandbox.scenarioContextError !== null && (
            <InlineLimitation tone="warning" role="status" ariaLabel="Dated liquidity context">
              Dated liquidity context is unavailable. The dated shortfall could not be assessed.
            </InlineLimitation>
          )}
          {model && !input && (
            <InlineLimitation tone="warning">
              The model could not be matched to a single readable record of its inputs. Check
              Evidence for the model and its sources.
            </InlineLimitation>
          )}
        </ForecastHeader>
        {!preview && <DatedLiquidityCard sandbox={sandbox} />}
        {!preview && (sandbox.mode === "sandbox" || sandbox.transfer.status !== "idle") && (
          <ScenarioCheckpointPanel sandbox={sandbox} />
        )}
        {!preview && model && sandbox.mode === "sandbox" && (
          <SandboxPanel
            sandbox={sandbox}
            units={units}
            canOpenSnapshot={Boolean(snapshotHref)}
            source={source}
          />
        )}
        {replay && <ForecastReplayTile folder={run.folder} replay={replay} />}
        {model && (
          <ModelTiles
            model={model}
            view={view}
            run={run}
            reading={reading}
            input={input}
            units={units}
            handoff={handoff}
            href={href}
            source={source}
            reportPage={{
              model,
              select: (
                <PublishedModelSelect
                  models={models}
                  selected={selected}
                  setSelected={(index) => {
                    setSelected(index);
                    sandbox.reset();
                    sandbox.setMode("baseline");
                  }}
                  asOf={run.asOf}
                />
              ),
            }}
          />
        )}
      </Bento>
    </div>
  );
}
