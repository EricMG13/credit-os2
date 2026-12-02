import { decimalText, readDecimal } from "@/utils/decimalText";
import { currencySymbol, moneyCode } from "@/utils/moneyNotation";
import type { ReportView } from "../../reportView";
import { items } from "../../visuals/visualData";
import { overviewGauges } from "./creditGaugeData";
import { figureSource, moduleSource, unitOf } from "./figureData";
import { figureText } from "./notes";
import { multiple, stackRows, wallSlots } from "./structureData";
import { stressFigure } from "./downsideLayout";
import { downsidePanels, forwardPath } from "./stressData";

/**
 * The figures the Overview's structured parts draw (gauges, maturity wall, debt stack, downside
 * bars, forward path), and whether a paragraph repeats one. A figure is a value with its unit: a
 * multiple (x), a percentage, basis points, or money in millions of one currency. It is repeated
 * only when value (sign included) and unit are both the same; rounding, another scale ("bn"), a
 * number with no unit or any form not read here is not a repeat, so the paragraph stays open
 * (docs/rulings/2026-12-01-lead-less-prose.md). Dates, counts and scores are not compared, and
 * notes and other prose under a figure are not figures.
 */
export type DrawnFigures = ReadonlySet<string>;

const FIGURE =
  /(?<![\w.,<])([+\-−–])?(?:([A-Z]{0,3}\$|[£€¥]|[A-Z]{3}(?=\s?[\-−–]?\d))\s?)?([\-−–])?(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s?(x|%|bps|millions?|m))?(?!\w|[.,]\d)/gu;

/** One spelling a value: "5.20" and "5.2" are the same. */
function exact(text: string) {
  const value = readDecimal(text);
  if (!value) return null;
  const written = decimalText(value.n, value.places);
  return value.places ? written.replace(/\.?0+$/, "") : written;
}

const symbolOf = (written: string) =>
  written === "US$" ? "$" : /^[A-Z]{3}$/.test(written) ? currencySymbol(written) : written;

/** The unit a written figure states; null when it states none this comparison reads. */
function statedUnit(currency: string | undefined, suffix: string | undefined) {
  const millions = suffix !== undefined && /^m(?:illions?)?$/.test(suffix);
  if (currency) return millions ? symbolOf(currency) : null;
  return millions ? null : (suffix ?? null);
}

/** Each figure with a unit written in `text`, as "value unit". */
function figuresIn(text: string) {
  return [...text.matchAll(FIGURE)].flatMap(
    ([, before = "", currency, after = "", digits = "", suffix]) => {
      const unit = statedUnit(currency, suffix);
      const value = exact(`${before || after}${digits}`);
      return unit && value !== null ? [`${value} ${unit}`] : [];
    },
  );
}

export const repeatsDrawn = (text: string, drawn: DrawnFigures) =>
  figuresIn(text).some((figure) => drawn.has(figure));

/** A table figure as drawn: a bare number takes the unit its figure states beside it. */
function inUnit(text: string, unit: string) {
  const value = exact(text);
  if (value === null) return figuresIn(text);
  const code = moneyCode(unit);
  const named = code ? symbolOf(code) : /^(?:x|%|bps)$/.exec(unit)?.[0];
  return named ? [`${value} ${named}`] : [];
}

function gaugeFigures(view: ReportView) {
  const { values, changes } = overviewGauges(view);
  const texts = [...Object.values(values), ...Object.values(changes).map((change) => change?.text)];
  return texts.flatMap((text) => figuresIn(text ?? ""));
}

function wallFigures(view: ReportView) {
  const source = figureSource(view, "CP-1", "Debt maturities", "Financial foundation");
  if (source.state !== "ready") return [];
  const unit = unitOf(source.descriptor);
  const slots = wallSlots(source.table, source.descriptor, unit);
  return [...(slots?.dated ?? []), ...(slots?.undated ?? [])].flatMap(({ cell }) =>
    cell?.value == null ? [] : inUnit(figureText(cell.text), unit),
  );
}

function stackFigures(view: ReportView) {
  const source = figureSource(view, "CP-1", "Debt stack", "Financial foundation");
  if (source.state !== "ready") return [];
  const unit = unitOf(source.descriptor);
  return (stackRows(source.table, source.descriptor, unit) ?? []).flatMap(
    ({ amount, leverage }) => {
      if (amount.value === null) return [];
      const cumulative =
        leverage?.value == null ? [] : figuresIn(multiple(figureText(leverage.text)));
      return [...inUnit(figureText(amount.text), unit), ...cumulative];
    },
  );
}

function downsideFigures(view: ReportView) {
  const { entry, reason } = moduleSource(view, "CP-2A", "Downside");
  const data = entry && !reason ? downsidePanels(entry) : null;
  return (data?.panels ?? []).flatMap(({ measure, cells }) => {
    const unit = /\(([^()]+)\)$/.exec(measure.trim())?.[1] ?? "";
    return cells.flatMap((cell) =>
      cell.value === null ? [] : inUnit(stressFigure(measure, cell.text), unit),
    );
  });
}

/** The base case alone: the path labels no other case's points. */
function pathFigures(view: ReportView) {
  const path = forwardPath(items(view.models)[0]);
  const unit = /\(([^()]+)\)$/.exec(path?.measure.trim() ?? "")?.[1] ?? "";
  return (path?.cases[0]?.points ?? []).flatMap((point) =>
    point.value === null ? [] : inUnit(point.display, unit),
  );
}

export const drawnFigures = (view: ReportView): DrawnFigures =>
  new Set(
    [gaugeFigures, wallFigures, stackFigures, downsideFigures, pathFigures].flatMap((read) =>
      read(view),
    ),
  );
