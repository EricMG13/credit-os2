import { forecastMeasure } from "../forecastData";
import { forwardPath, NET_LEVERAGE, unbased } from "../overview/stressData";

type Path = NonNullable<ReturnType<typeof forwardPath>>;

const hasFigure = (points: readonly { value: number | null }[]) =>
  points.some(({ value }) => value !== null);

/**
 * The path with every case the model publishes: `forwardPath` reads only the main grid (base and
 * one downside), and the model holds its other cases (the upside) in the `other` grid, which
 * `forecastMeasure` reads. A case the path already draws is kept as it is; the others follow it.
 */
function withOtherCases(path: Path, model: unknown): Path {
  const drawn = new Set(path.cases.map(({ group }) => group));
  const extra = (forecastMeasure(model, NET_LEVERAGE)?.cases ?? [])
    .filter(({ group }) => !drawn.has(group))
    .map(({ group, cells }) => ({
      group,
      points: [...cells.values()].map(({ period, display, value, reason }) => ({
        period,
        display,
        value,
        reason,
      })),
    }))
    .filter(({ points }) => points.length > 0);
  return extra.length ? { ...path, cases: [...path.cases, ...extra] } : path;
}

/**
 * The path a lead draws: the main grid's, with the model's other cases after it; when the main grid
 * states no figure but another case does (an upside beside a base and downside that are n.m.), the
 * cases the model publishes alone. Null when no published case states a figure.
 */
export function leadPath(model: unknown): Path | null {
  const base = forwardPath(model);
  if (base) return withOtherCases(base, model);
  const measure = forecastMeasure(model, NET_LEVERAGE);
  if (!measure) return null;
  const grouped = withOtherCases(
    { measure: measure.label, cases: [], based: false, unbased: null, limits: [] },
    model,
  );
  const cases = [...grouped.cases].sort(
    (a, b) => Number(hasFigure(b.points)) - Number(hasFigure(a.points)),
  );
  if (!cases.some(({ points }) => hasFigure(points))) return null;
  const groups = cases.map(({ group }) => group);
  const based = cases[0]?.group === "Base case";
  return { ...grouped, cases, based, unbased: based ? null : unbased(groups) };
}
