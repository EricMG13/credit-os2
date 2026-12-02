import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { StatsStrip, type Stat } from "@/components/kit/StatsStrip";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import {
  blocked,
  containsReference,
  readerText,
  withUnit,
  type CatalogueRun,
  type OutputEntry,
} from "../publishedReport";
import { headlineSources, stated, type HeadlineSource } from "../reportView";
import { changeSign, changeText, tone } from "../signal";
import { GapNote } from "./overview/Tile";
import { PublishedSource } from "./PublishedTrace";

/** The headline figures the Overview and Library draw, in their order and names. */
const HEADLINE = [
  ["net_leverage", "Net leverage"],
  ["leverage", "Gross leverage"],
  ["coverage", "Interest coverage"],
  ["revenue", "Revenue"],
  ["adjusted_ebitda", "Adjusted EBITDA"],
  ["cash", "Cash"],
] as const;

type Figure = CatalogueRun["metrics"][string];

/** The coverage figure's name where its basis is reported EBITDA over cash interest on debt. */
function nameOf(key: string, name: string, figure: Figure | undefined) {
  const debtCashInterest =
    key === "coverage" &&
    /^LTM reported EBITDA over LTM cash interest for debt(?: [\d.,]+)?(?:;|$)/iu.test(
      figure?.basis ?? "",
    );
  return debtCashInterest ? "Reported EBITDA / cash interest on debt" : name;
}

/** The period and basis the figure is stated on, as the catalogue states them. */
function basisLine(figure: Figure) {
  const basis = figure.basis?.trim();
  const shown = basis && !containsReference(basis) ? readerText(basis) : "";
  return [figure.period, shown].filter(Boolean).join(" · ");
}

/** The figure's one trace to its handoff row; none where no row is known (no dead stop). */
function trace(name: string, source: HeadlineSource | undefined) {
  return source ? (
    <PublishedSource href={source.href} name={name}>
      Source
    </PublishedSource>
  ) : undefined;
}

/** A figure the strip does not draw: the module's own words only where its row says so. */
function gapWords(source: HeadlineSource | undefined) {
  if (source?.reason === undefined) return "Not shown here";
  return containsReference(source.reason) ? "Not supplied" : readerText(source.reason);
}

function stat(
  key: string,
  label: string,
  figure: Figure | undefined,
  source?: HeadlineSource,
): Stat {
  const name = nameOf(key, label, figure);
  // A figure is drawn only where the handoff's own row states it: the strip never disagrees with
  // the handoff on the page (headlineSources gives a row only when its cell equals the figure).
  if (!stated(figure) || !source || source.reason !== undefined)
    return { label: name, value: null, gap: gapWords(source), trace: trace(name, source) };
  const prior = figure.prior?.value.trim() ? figure.prior : undefined;
  // The change is one badge (G-7): `changeText` and the owner's tone table on the figures as written.
  const compared = prior && figure.change != null ? { prior, change: figure.change } : null;
  const delta = compared ? changeText(compared.change, figure.unit) : null;
  const sign = compared ? changeSign(compared.change) : null;
  const basis = basisLine(figure);
  return {
    label: name,
    value: withUnit(figure.value, figure.unit),
    ...(prior && {
      prior: `${withUnit(prior.value, figure.unit)} in ${prior.period}`,
    }),
    mark: (
      <span className="flex flex-wrap items-center justify-between gap-2">
        {basis && <span className="text-caption text-text-tertiary">{basis}</span>}
        {compared && delta !== null && sign !== null && (
          <DeltaBadge
            {...deltaBadgeProps({
              text: delta,
              sign,
              tone: tone(key, compared.change, figure.value, compared.prior.value),
            })}
          />
        )}
        {/* A change whose sign cannot be read is drawn as written, with no arrow, tone or direction. */}
        {delta !== null && sign === null && (
          <span className="text-caption text-text-secondary tabular-nums">{delta}</span>
        )}
      </span>
    ),
    trace: trace(name, source),
  };
}

/** The CP-1 headline figures from the run's catalogue, each with its period and basis. */
function headlineStats(
  entry: OutputEntry,
  catalogue: CatalogueRun | undefined,
  folder: string,
): Stat[] {
  if (!catalogue || entry.output.module !== "CP-1" || blocked(entry)) return [];
  if (!HEADLINE.some(([key]) => stated(catalogue.metrics[key]))) return [];
  const sources = headlineSources(entry, catalogue, folder);
  return HEADLINE.map(([key, label]) => stat(key, label, catalogue.metrics[key], sources[key]));
}

/** The module's headline figures as one strip, or nothing where the run states none. */
export function ModuleStats({
  entry,
  catalogue,
  folder,
}: {
  entry: OutputEntry;
  catalogue: CatalogueRun | undefined;
  folder: string;
}) {
  const stats = headlineStats(entry, catalogue, folder);
  if (!stats.length) return null;
  // The catalogue's figures are the selected output's: another saved output does not show them.
  if (!entry.selected)
    return (
      <div className="min-w-0 lg:col-span-12">
        <GapNote>Headline figures are shown for the selected output.</GapNote>
      </div>
    );
  return (
    <div className="min-w-0 lg:col-span-12">
      <StatsStrip label="Headline figures" stats={stats} />
    </div>
  );
}
