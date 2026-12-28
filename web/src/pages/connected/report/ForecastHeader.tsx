import { Button } from "@/components/base/buttons/button";
import { StatsStrip, type Stat } from "@/components/kit/StatsStrip";
import { ToggleChips } from "@/components/kit/ToggleChips";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { ArrowRight } from "@untitledui/icons";
import type { ReactNode } from "react";
import { moduleName } from "../api";
import { SandboxControls } from "../forecast/SandboxControls";
import type { SandboxControlsProps } from "../forecast/SandboxControls";
import {
  blocked,
  evidencePath,
  readerText,
  unitLabel,
  type OutputEntry,
  type PublishedRun,
} from "../publishedReport";
import type { ReportView } from "../reportView";
import type { forecastCaseOptions } from "../visuals/legacyForecastGrid";
import {
  absentText,
  cellsOf,
  cites,
  endOf,
  extremeOf,
  fundingGap,
  NOT_STATED_IN_ROW,
  periodList,
  type MeasureCell,
  type MeasureRead,
  drawnGapReason,
} from "./forecastData";
import { caseRationale } from "./caseRationale";
import { ModuleGap } from "./ForecastGaps";
import { blockedReason, moduleSource } from "./overview/figureData";
import { bottomLine } from "./overview/read";
import { Tile } from "./overview/Tile";
import { PublishedSource } from "./PublishedTrace";
import type { ForecastSource } from "./ForecastRecord";

/** A case the switch offers; `absent` is the lead's words for why a hatched case draws no path. */
export type CaseChoice = {
  key?: string;
  name: string;
  rawGroup: string;
  label?: string;
  hatched: boolean;
  absent?: string;
  mode?: "all" | "missing";
};
const CASE_NOTE_IN_EVIDENCE = "The model's note on this case is in Evidence.";
type CaseOption = ReturnType<typeof forecastCaseOptions>[number];

const TARGET = "min-h-8 max-[480px]:min-h-11";

export function ForecastCaseSwitch({
  cases,
  current,
  onSelect,
}: {
  cases: CaseChoice[];
  current: string | undefined;
  onSelect: (name: string) => void;
}) {
  if (cases.length < 2 || current === undefined) return null;
  return (
    <div className="flex min-w-0 flex-col items-start gap-1.5 lg:items-end">
      <ToggleChips
        label="Case"
        value={current}
        onChange={onSelect}
        // A chip is text only: it carries the case's unique name, and a hatched case also its
        // absence reason, so the marker is words, not a glyph.
        options={cases.map(({ key, name, hatched, absent, mode }) => ({
          value: key ?? name,
          label: hatched ? `${name}: ${absent ?? ""}` : name,
          // Only a case the model lacks is disabled; a held case with no leverage figure is not.
          disabled: mode === "missing",
        }))}
      />
    </div>
  );
}

/**
 * The selected case's latest cash proxy as the model publishes it, with its period and dates, its
 * description where no qualification already says it, its reason, and its trace.
 */
export function CaseFigure({
  option,
  display,
  notice,
  shownQualifications,
  source,
  handoff,
}: {
  option: CaseOption | undefined;
  /** The cell's display as the model publishes it; the page never rounds it. */
  display: string | undefined;
  notice: string | undefined;
  shownQualifications: string[];
  source?: ForecastSource;
  /** The forward-model handoff: its own words for a case the published model describes not. */
  handoff?: OutputEntry | undefined;
}) {
  if (!option) return null;
  const { name, rawGroup, period, periodStart, periodEnd, description, reason, units } = option;
  const recorded = description || caseRationale(handoff, rawGroup);
  // Dedupe on the recorded text; a description or reason that cites a source, marker or note
  // is not drawn as written: Evidence holds it.
  const showDescription = !recorded || !shownQualifications.includes(recorded);
  const described = recorded && cites(readerText(recorded)) ? CASE_NOTE_IN_EVIDENCE : recorded;
  const why = reason ? readerText(reason) : "";
  return (
    <div
      id="forecast-cases"
      tabIndex={-1}
      className="grid min-w-0 scroll-mt-4 gap-1 wrap-anywhere focus:outline-2 focus:outline-offset-2 focus:outline-focus"
    >
      <dl
        aria-label="Selected case cash proxy"
        aria-describedby="forecast-case-measure"
        className="flex flex-wrap items-baseline gap-x-3 gap-y-1"
      >
        <dt id="forecast-case-measure" className="text-caption text-text-small-strong">
          {[`Cash proxy, ${name}`, unitLabel(units)].filter(Boolean).join(" · ")}
        </dt>
        <dd className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          <span className="font-mono text-small font-medium text-text-primary tabular-nums">
            {display || "n.a."}
          </span>
          {period && (
            <span className="text-caption text-text-small-strong">
              {period}
              {periodStart && periodEnd ? ` · ${periodStart} to ${periodEnd}` : ""}
            </span>
          )}
          {source?.(name, {
            case: name,
            rawGroup,
            rawGroups: [rawGroup],
            period,
            row: "Cash proxy (not issuer free cash flow)",
            periodStart,
            periodEnd,
          })}
        </dd>
      </dl>
      {showDescription && (
        <p className="max-w-prose text-caption text-text-small-strong">
          {described || "Case description not recorded."}
        </p>
      )}
      {why && (
        <p className="max-w-prose text-caption text-text-small-strong">
          {cites(why) ? CASE_NOTE_IN_EVIDENCE : why}
        </p>
      )}
      {notice && (
        <p role="status" className="max-w-prose text-caption text-text-small-strong">
          {notice}
        </p>
      )}
    </div>
  );
}

const READING_COPY = "reading-copy max-w-[68ch] text-body [--cs-measure:68ch]";

function BottomLine({
  view,
  handoff,
  folder,
  withheld,
}: {
  view: ReportView;
  handoff: OutputEntry | undefined;
  folder: string;
  withheld: boolean;
}) {
  const name = moduleName("CP-2G");
  // The page's matched handoff, read the same way every tile reads a module: unreadable and
  // blocked handoffs say so.
  const source = moduleSource(view, "CP-2G", name);
  const { entry, reason } = handoff
    ? handoff.output.parseError
      ? { entry: handoff, reason: `${name}'s output could not be read; it is in Evidence.` }
      : { entry: handoff, reason: blocked(handoff) ? blockedReason(handoff) : undefined }
    : source;
  // A withheld model is the reason there is nothing here, and the page states it below: that
  // the forward module is not among the run's modules would read as the cause.
  if (!entry && withheld) return null;
  if (!entry || reason)
    return <ModuleGap entry={entry}>{reason ?? `${name} did not run in this run.`}</ModuleGap>;
  const [first, ...rest] = bottomLine(entry);
  if (!first) return <ModuleGap>{`${name} wrote no bottom line.`}</ModuleGap>;
  const cited = "The forward view cites its sources by name; read it in Evidence.";
  const headline = first.lead ?? first.text ?? cited;
  const body = first.lead ? (first.text === null ? cited : first.text) : "";
  return (
    // The sentence is the largest text in the tile and needs no label over it.
    <div className="grid min-w-0 gap-2">
      <div data-trace-item className="flex items-start justify-between gap-3">
        <div className="grid min-w-0 gap-2">
          <p className="max-w-[68ch] text-h3 font-medium text-pretty text-text-primary lg:text-h1">
            {headline}
          </p>
          {body && <p className={READING_COPY}>{body}</p>}
        </div>
        <PublishedSource
          href={evidencePath(folder, entry, first.line)}
          name="the forward view"
          linkLabel="Source for the forward view"
        >
          View source
        </PublishedSource>
      </div>
      {rest.map(({ line, lead, text }, index) => {
        const words = [lead, text ?? cited].filter(Boolean).join(" ");
        const subject = `paragraph ${String(index + 2)} of the forward view`;
        return (
          words && (
            <div key={line} data-trace-item className="flex items-start justify-between gap-3">
              <p className={READING_COPY}>{words}</p>
              <PublishedSource
                href={evidencePath(folder, entry, line)}
                name={subject}
                linkLabel={`Source for ${subject}`}
              >
                View source
              </PublishedSource>
            </div>
          )
        );
      })}
    </div>
  );
}

/** The page's tiles by their region name, in page order, with the short word the index shows. */
const PARTS = [
  ["Forecast grid", "Grid"],
  ["Net leverage path", "Path"],
  ["What breaks, and when", "What breaks"],
  ["Scope and limits", "Scope"],
  ["Assumptions by case", "Assumptions"],
] as const;

const PART_LINK =
  "min-h-8 cursor-pointer rounded-ds-sm px-2 text-small font-medium text-text-small-strong outline-focus-ring transition-colors duration-100 ease-linear hover:bg-surface-subtle hover:text-text-primary focus-visible:outline-2 focus-visible:outline-offset-2";

/** Brings a tile to the top and puts the keyboard inside it: its first control takes focus. */
function showPart(region: string) {
  const part = [...document.querySelectorAll<HTMLElement>("section[aria-label]")].find(
    (section) => section.getAttribute("aria-label") === region,
  );
  if (!part) return;
  part.scrollIntoView({ block: "start" });
  part
    .querySelector<HTMLElement>("button, a[href], summary, [tabindex='0']")
    ?.focus({ preventScroll: true });
}

/**
 * The page is several screens long: its parts are named once, under the title, so the grid is
 * one press from the top by mouse or keyboard. Buttons, not links: the address names the report
 * section and stays as it is.
 */
function PageIndex() {
  return (
    <ul aria-label="Parts of this page" className="-ml-2 flex flex-wrap gap-x-1 gap-y-0.5">
      {PARTS.map(([region, word]) => (
        <li key={region}>
          <button
            type="button"
            className={PART_LINK}
            onClick={() => {
              showPart(region);
            }}
          >
            {word}
          </button>
        </li>
      ))}
    </ul>
  );
}

/** The header tile: the forward view in one sentence, the case switch and the basis once. */
export function ForecastHeader({
  run,
  view,
  preview,
  handoff,
  cases,
  current,
  onSelect,
  basis,
  hasModel,
  sandboxControls,
  caseFigure,
  children,
}: {
  run: PublishedRun;
  view: ReportView;
  preview: boolean;
  handoff: OutputEntry | undefined;
  cases: CaseChoice[];
  current: string | undefined;
  onSelect: (name: string) => void;
  basis: { label: string; value: string }[];
  hasModel: boolean;
  sandboxControls?: SandboxControlsProps;
  /** The selected case's cash proxy figure, drawn under the switch. */
  caseFigure?: ReactNode;
  children?: ReactNode;
}) {
  const state = view.modules.find(({ id }) => id === "CP-2G")?.state;
  const module = moduleName("CP-2G");
  return (
    <Tile span={12} label="Forecast" className="gap-4">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between lg:gap-8">
        <div className="flex min-w-0 flex-col gap-1">
          {/* One step above the tile titles under it, so the page title reads as the page's. */}
          <h2 className="text-h3 font-medium text-balance text-text-primary">Forecast</h2>
          <p className="max-w-prose text-small text-text-small-strong">
            {run.issuerHeading || run.issuer}
            {preview && " · Test preview"}
            {hasModel
              ? ` · ${module}, the cases it publishes`
              : run.forecastWithheld
                ? " · Forward model withheld"
                : preview
                  ? " · No published forward model"
                  : " · No forward model in this run"}
          </p>
        </div>
        <div className="flex min-w-0 flex-col items-start gap-3 lg:max-w-[60%] lg:items-end">
          {(cases.length >= 2 || state !== undefined) && (
            <div
              role="toolbar"
              aria-label="Forecast controls"
              className="flex min-w-0 flex-wrap items-start gap-3 lg:justify-end"
            >
              {/* New case names are keyed afresh. */}
              <ForecastCaseSwitch
                key={cases.map(({ name }) => name).join("\n")}
                cases={cases}
                current={current}
                onSelect={onSelect}
              />
              {state !== undefined && (
                <Button
                  href="#modules/CP-2G"
                  color="secondary"
                  size="sm"
                  iconTrailing={ArrowRight}
                  className={TARGET}
                >
                  Open module
                </Button>
              )}
            </div>
          )}
          {caseFigure}
        </div>
      </div>
      {sandboxControls && <SandboxControls {...sandboxControls} />}
      <BottomLine
        view={view}
        handoff={handoff}
        folder={run.folder}
        withheld={!hasModel && Boolean(run.forecastWithheld)}
      />
      {children}
      {hasModel && <PageIndex />}
      {/* The basis, stated once: each fact on the line with its label, so the row is one line
          where the facts fit and the lead chart sits higher on the first screen. */}
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        <dl className="flex min-w-0 flex-[999_1_40rem] flex-wrap gap-x-6 gap-y-1">
          {[
            ...basis,
            ...(state ? [{ label: "Module", value: `${module}, ${state.toLowerCase()}` }] : []),
          ].map((item) => (
            <div key={item.label} className="flex min-w-0 flex-wrap items-baseline gap-x-2">
              <dt className="text-caption text-text-small-strong">{item.label}</dt>
              <dd className="text-small wrap-anywhere text-text-primary">{item.value}</dd>
            </div>
          ))}
        </dl>
      </div>
    </Tile>
  );
}

/** A year with no figure, named with the model's reason as the reader rule draws it. */
function notCalculated({ period, reason }: MeasureCell) {
  const why = drawnGapReason(reason);
  return `${period} not calculated${why ? `: ${why}` : ""}`;
}

/** Each year of a case with no figure, named with the model's reason. */
function noFigure(cells: MeasureCell[]) {
  return cells.filter((cell) => cell.value === null).map((cell) => notCalculated(cell));
}

/** Clauses joined by "; ", or by a space after one that already ends in a stop: never ".;". */
const joined = (clauses: string[]) =>
  clauses.reduce(
    (all, clause) => (all ? `${all}${/[.!?]$/u.test(all) ? " " : "; "}${clause}` : clause),
    "",
  );

/** Why a stat has no figure, in the words the lead uses; a case's years counted and named. */
function absence(read: MeasureRead, cells: MeasureCell[], caseName: string) {
  if (!read.measure || !cells.length) return absentText(read, caseName);
  const valued = cells.filter((cell) => cell.value !== null);
  if (valued.length === 1)
    return joined([`Only ${valued[0]?.period ?? ""} has a figure`, ...noFigure(cells)]);
  return joined(noFigure(cells)) || `No ${read.what} figure for ${caseName}.`;
}

function statMultiple(cell: MeasureCell): string {
  const shown = cell.display || "n.a.";
  return /\.\d{3,}/u.test(shown) && cell.exact ? displayNumber(cell.exact, "x", "inline") : shown;
}

function selection(
  label: string,
  read: MeasureRead,
  cells: MeasureCell[],
  kind: "highest" | "lowest",
  caseName: string,
  trace: (cell: MeasureCell | null) => ReactNode,
): Stat {
  const picked = extremeOf(cells, kind);
  const [first] = picked?.cells ?? [];
  if (!picked || !first)
    return { label, value: null, gap: absence(read, cells, caseName), trace: trace(null) };
  const missing = [
    ...noFigure(cells),
    ...(picked.notPublished.length ? [`${periodList(picked.notPublished)} not published`] : []),
  ];
  return {
    label,
    value: statMultiple(first),
    trace: trace(first),
    mark: (
      <span className="grid gap-0.5 text-caption text-text-small-strong">
        <span>{periodList(picked.cells.map(({ period }) => period))}</span>
        {missing.map((words) => (
          <span key={words}>{words}</span>
        ))}
      </span>
    ),
  };
}

const CCY =
  /\b(?:USD|EUR|GBP|JPY|CHF|CAD|AUD|NZD|SEK|NOK|DKK|HKD|SGD|CNY|RMB|INR|BRL|MXN|ZAR|PLN|KRW|TWD)\b|US\$|[$€£¥]/u;
const sc = (re: RegExp, s: string) => re.exec(s)?.[1]?.[0]?.toLowerCase().replace("t", "k") ?? "";

function fundingUnitInfo(header: string, text: string, unit: string | null, shown: string | null) {
  const m = /^(?:Amount|Value)(?:\s*\(([^()]*)\))?$/iu.exec(header.trim());
  const [b, u] = [m?.[1]?.trim() ?? "", unit?.trim() ?? ""];
  const su = sc(/\b(k|thousands?|m[mn]?|millions?|bn?|billions?)\b/iu, u);
  const st = sc(/\d\s*(k|thousands?|m[mn]?|millions?|bn?|billions?)\b/iu, text);
  const facets: [boolean, boolean][] = [
    [CCY.test(u), CCY.test(text)],
    [Boolean(su), Boolean(st)],
    [/%|percent/iu.test(u), /%|percent/iu.test(text)],
    [/\b(?:x|times|bps?)\b/iu.test(u), /\d\s*(?:(?:x|times)\b(?!\s*\d)|bps?\b)/iu.test(text)],
  ];
  const isUnit = Boolean(u && facets.some(([nu]) => nu));
  const colQualifier = !m ? header.trim() : isUnit && b.toLowerCase() === u.toLowerCase() ? "" : b;
  const noUnit = shown !== null && !facets.some(([, ht]) => ht) ? "Unit not stated" : null;
  if (!unit) return { colQualifier, unitMark: noUnit };
  if (shown !== text || colQualifier.toLowerCase().includes(u.toLowerCase()))
    return { colQualifier, unitMark: null };
  const ok = isUnit && facets.every(([nu, ht]) => !nu || ht);
  const ccy = CCY.test(u) && !CCY.test(text) && st && su && st !== su ? CCY.exec(u)?.[0] : null;
  return { colQualifier, unitMark: ok ? null : (ccy ?? unitLabel(unit)) };
}

function fundingStat(view: ReportView, folder: string): Stat {
  const { gaps } = fundingGap(view);
  const label = "Funding gap";
  // The strip says only that no figure was read; What breaks, under it, gives each module's
  // reason whole.
  if (!gaps.length)
    return {
      label,
      value: null,
      gap: "No figure read: the reasons are in What breaks, and when",
    };
  const figures = gaps.flatMap((gap) => gap.figures.map((figure) => ({ gap, figure })));
  const [only] = figures;
  if (figures.length !== 1 || !only)
    return {
      label,
      value: null,
      gap: `${String(figures.length)} figures, stated by ${periodList(gaps.map(({ name }) => name))}: see What breaks, and when`,
    };
  const { gap, figure } = only;
  const missingMarker =
    figure.text === NOT_STATED_IN_ROW ||
    (figure.value === null &&
      /^(?:[-–—]|n\/?\.?[am]\.?|not\s+(?:stated|reported|supplied|available|calculated|calculable|applicable)(?::.*)?)?$/iu.test(
        figure.text.trim(),
      ));
  // A sentence the module wrote in the value cell is read as written, in body type under the
  // label, never set as the figure itself.
  const written =
    figure.value === null &&
    figure.text.split(/\s+/u).filter((word) => /^[A-Za-z]{3,}[.,;]?$/u.test(word)).length >= 4;
  const shown = missingMarker || written ? null : displayNumber(figure.text, gap.unit);
  const horizon = gap.horizon || "Horizon not stated";
  const [, span, count] = /^(year|month|quarter)s?:\s*(\d+(?:\.\d+)?)$/iu.exec(horizon) ?? [];
  const horizonLabel =
    span && count
      ? `${count}-${span.toLowerCase()} horizon`
      : periodLabel(horizon, { kind: "event" });
  const rawQual = gap.label.trim().replace(/^CP-[A-Z0-9-]+\s+/iu, "");
  const pre = `${gap.name.toLowerCase()} `;
  const cleaned = rawQual.toLowerCase().startsWith(pre)
    ? rawQual.slice(pre.length).trim()
    : rawQual;
  const rowQualifier = !/^Funding gap$/iu.test(cleaned) && cleaned;
  const { colQualifier, unitMark } = fundingUnitInfo(figure.header, figure.text, gap.unit, shown);
  return {
    label,
    // A figure as written, plain or not; only a row that states none is the gap state.
    value: shown,
    ...(written ? { prose: figure.text } : { gap: figure.text }),
    trace: (
      <PublishedSource
        href={evidencePath(folder, gap.entry, gap.line)}
        name="the funding gap figure"
        linkLabel="Source for the funding gap figure"
      >
        View source
      </PublishedSource>
    ),
    mark: (
      <span className="text-caption text-text-small-strong">
        {[gap.name, rowQualifier, colQualifier, horizonLabel, unitMark].filter(Boolean).join(" · ")}
      </span>
    ),
  };
}

/**
 * The selected case's figures as selections the page makes and labels as such: its highest and
 * lowest published forecast years (ties on the figures as shown, and missing years named), its last
 * year, and the funding gap as the liquidity and refinancing modules state it. A case's own years,
 * compared with other cases or not.
 */
export function ForecastStats({
  view,
  folder,
  leverage,
  cover,
  group,
  caseName,
  source,
  basis,
}: {
  view: ReportView;
  folder: string;
  leverage: MeasureRead;
  cover: MeasureRead;
  group: string | undefined;
  caseName: string;
  source?: ForecastSource;
  basis: string;
}) {
  const path = leverage.measure ? cellsOf(leverage.measure, group) : [];
  const covers = cover.measure ? cellsOf(cover.measure, group) : [];
  const end = endOf(path);
  const start = path[0];
  const trace = (name: string, row: string | undefined) => (cell: MeasureCell | null) =>
    row
      ? source?.(name, {
          case: caseName,
          rawGroup: group,
          row,
          ...(cell ? { period: cell.period } : {}),
        })
      : undefined;
  const leverageRow = leverage.measure?.label;
  const stats: Stat[] = [
    selection(
      `Net leverage: highest published forecast year, ${caseName}`,
      leverage,
      path,
      "highest",
      caseName,
      trace("Highest published net leverage", leverageRow),
    ),
    end && end.value !== null
      ? {
          label: `Net leverage, ${end.period}`,
          value: statMultiple(end),
          trace: trace("Net leverage", leverageRow)(end),
          ...(start && start !== end && start.value !== null
            ? { prior: `${statMultiple(start)} in ${start.period}` }
            : {}),
        }
      : {
          label: end ? `Net leverage, ${end.period}` : "Net leverage, last forecast year",
          value: null,
          gap: end ? notCalculated(end) : absentText(leverage, caseName),
          trace: trace("Net leverage", leverageRow)(end),
        },
    selection(
      `Interest cover: lowest published forecast year, ${caseName}`,
      cover,
      covers,
      "lowest",
      caseName,
      trace("Lowest published interest cover", cover.measure?.label),
    ),
    fundingStat(view, folder),
  ];
  return (
    // The basis line sits inside the strip's tile: the strip's own frame is the tile's.
    <div className="flex min-w-0 flex-col overflow-hidden rounded-ds-lg border border-border-subtle bg-surface-card lg:col-span-12 [&>dl]:rounded-none [&>dl]:border-0">
      <StatsStrip label="Forecast figures" stats={stats} />
      <p className="border-t border-border-hairline px-4 py-2 text-caption text-text-small-strong sm:px-5">
        {basis}
      </p>
    </div>
  );
}
