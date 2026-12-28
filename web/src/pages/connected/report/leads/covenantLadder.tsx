import { basisTag } from "@/utils/basisTag";
import { displayNumber } from "@/utils/displayNumber";
import { evidencePath } from "../../publishedReport";
import { ticks } from "../../visuals/visualData";
import { entryOf } from "../overview/read";
import type { LeadTest } from "./bullet";
import { foundationNetPoint } from "./foundation/Gauges";
import { readCell } from "./kit/numbers";
import { Trace } from "./parts";
import { drawsNothing, withStatedUnit } from "./read";
import type { LeadProps } from "./types";

export function reportedMark(lead: LeadProps) {
  const entry = entryOf(lead.view, "CP-1");
  if (!entry || drawsNothing(entry)) return null;
  const point = foundationNetPoint(entry);
  if (point?.unit.trim().toLowerCase() !== "x") return null;
  const basis = point.basis.split(";", 1)[0] ?? "";
  if (
    basisTag(basis) !== "Reported" &&
    /\b(?:adjusted|covenant|pro[ -]forma|pf|run[ -]rate|not (?:as )?reported)\b/i.test(basis)
  )
    return null;
  const reading = readCell(point.written.trim().replace(/\s*x$/i, ""));
  if (reading.kind !== "number") return null;
  return {
    ...reading,
    href: evidencePath(lead.run.folder, entry, point.line),
  };
}

function amount(cell: LeadTest["threshold"], unit: string) {
  if (cell.value === null) return "–";
  const reading = readCell(
    unit.trim().toLowerCase() === "x" ? cell.text.replace(/\s*x$/i, "") : cell.text,
  );
  return reading.kind === "number"
    ? displayNumber(reading.text, unit)
    : withStatedUnit(cell.text, unit);
}

const onLadder = (test: LeadTest) =>
  test.unit.trim().toLowerCase() === "x" && test.threshold.value !== null;

function TestRow({
  test,
  href,
  scale,
}: {
  test: LeadTest;
  href: string;
  scale?: (value: number) => string;
}) {
  const { label, direction, threshold, current, unit } = test;
  return (
    <li className="grid min-w-0 gap-2 border-b border-border-hairline py-3 last:border-b-0">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-small font-medium wrap-anywhere text-text-primary">{label}</p>
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-caption text-text-secondary">
            <span>
              Threshold <strong className="text-text-primary">{amount(threshold, unit)}</strong>
            </span>
            <span>
              Tested current <strong className="text-text-primary">{amount(current, unit)}</strong>
            </span>
            {test.headroom && <span>Headroom {test.headroom}</span>}
            {direction && <span>{direction}</span>}
          </p>
        </div>
        <Trace name={label} href={href} />
      </div>
      {scale && threshold.value !== null && (
        <div aria-hidden="true" className="mx-1 relative h-3 rounded-ds-xs bg-surface-subtle">
          <span
            data-threshold
            className="absolute -inset-y-0.5 w-0.5 -translate-x-1/2 bg-text-primary"
            style={{ left: scale(threshold.value) }}
          />
          {current.value !== null && (
            <span
              data-tested-current
              className="absolute top-1/2 size-2 -translate-1/2 rounded-full bg-text-tertiary ring-1 ring-surface-card"
              style={{ left: scale(current.value) }}
            />
          )}
        </div>
      )}
    </li>
  );
}

export function CovenantLadder({
  tests,
  mark,
  href,
}: {
  tests: readonly LeadTest[];
  mark: ReturnType<typeof reportedMark>;
  href: (at: number) => string;
}) {
  const indexed = tests.map((test, at) => ({ test, at }));
  const plotted = indexed.filter(({ test }) => onLadder(test));
  const unplotted = indexed.filter(({ test }) => !onLadder(test));
  const axis = ticks([
    ...plotted.flatMap(({ test }) => [test.threshold.value, test.current.value]),
    mark?.value ?? null,
  ]);
  const start = axis[0]?.value ?? 0;
  const end = axis.at(-1)?.value ?? 1;
  const scale = (value: number) => `${String(((value - start) / (end - start)) * 100)}%`;
  return (
    <div className="grid min-w-0 gap-3">
      {plotted.length > 0 && (
        <>
          {mark && (
            <div className="min-w-0">
              <div className="flex items-center gap-2 text-small text-text-link">
                <span>Reported net lev {displayNumber(mark.text, "x")} · not the tested ratio</span>
                <Trace name="reported net leverage" href={mark.href} />
              </div>
              <div aria-hidden="true" className="mx-1 relative my-1 h-px bg-border-hairline">
                <span
                  data-reported-net-leverage
                  className="absolute top-1/2 size-2 -translate-1/2 rotate-45 bg-chart-1"
                  style={{ left: scale(mark.value) }}
                />
              </div>
            </div>
          )}
          <div
            role="group"
            aria-label="Shared scale in multiples"
            className="mx-1 relative h-5 font-mono text-caption tabular-nums text-text-tertiary"
          >
            {axis
              .filter((_tick, at) => at % 2 === 0 || at === axis.length - 1)
              .map(({ value, label }, at, labels) => (
                <span
                  key={value}
                  className={`absolute ${at === 0 ? "" : at === labels.length - 1 ? "-translate-x-full" : "-translate-x-1/2"}`}
                  style={{ left: scale(value) }}
                >
                  {label}x
                </span>
              ))}
          </div>
          <ul aria-label="Covenant tests" className="min-w-0">
            {plotted.map(({ test, at }) => (
              <TestRow key={at} test={test} href={href(at)} scale={scale} />
            ))}
          </ul>
        </>
      )}
      {unplotted.length > 0 && (
        <ul aria-label="Tests outside the x ladder" className="min-w-0">
          {unplotted.map(({ test, at }) => (
            <TestRow key={at} test={test} href={href(at)} />
          ))}
        </ul>
      )}
    </div>
  );
}
