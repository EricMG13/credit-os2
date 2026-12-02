// S6-Q31: the sources of a Coverage figure, for the kit's trace drawer. One citation per plotted fact
// (its own output, text and hash), a gap citing its stated reason, a market point citing the RV book and its read.
// Nothing is computed or invented: what a fact does not state stays null.
import {
  localTrace,
  type SourcedTrace,
  type TraceCitation,
} from "@/pages/library/parts/TraceParts";
import type { Coverage, Fact } from "../coverageData";
import type { Measure } from "./model";

type Instrument = NonNullable<Coverage["market"]>["instruments"][number];

/** How a reader names an issuer key and a field id; where none is given the written key and id are the label. */
type FigureNames = {
  issuer?: (key: string) => string;
  field?: (id: string) => string;
};

const RV_BOOK = "RV book";

function factCitation(fact: Fact, names: FigureNames | undefined): TraceCitation {
  const label = [
    names?.issuer?.(fact.issuer) ?? fact.issuer,
    names?.field?.(fact.field) ?? fact.field,
    fact.period,
  ]
    .filter((part): part is string => part !== null && part !== "")
    .join(" · ");
  return {
    label,
    file: fact.output,
    pages: null,
    quote: fact.gap ? null : fact.text,
    reason: fact.gap ? (fact.reason ?? null) : null,
    sha256: fact.sha256,
  };
}

/**
 * The trace of a figure: `facts` are the Coverage facts it plots (gaps included), `instruments` the
 * market instruments whose `measure` value it plots. `readAt` is the RV book's read time in the words of `readTimeText`; none given, the reason names the read without a time.
 */
export function figureTrace(
  title: string,
  facts: readonly Fact[],
  instruments: readonly Instrument[],
  options: { measure?: Measure; readAt?: string | null; names?: FigureNames } = {},
): SourcedTrace {
  const { measure = "dm", readAt = null, names } = options;
  const market = instruments.flatMap((item): TraceCitation[] => {
    const value = item[measure];
    if (value.missing || value.text === undefined) return [];
    return [
      {
        label: `${names?.issuer?.(item.issuer) ?? item.issuer} · ${item.instrument}`,
        file: RV_BOOK,
        pages: null,
        quote: value.text,
        reason: readAt === null ? `${RV_BOOK} read` : `${RV_BOOK} read ${readAt}`,
        sha256: null,
      },
    ];
  });
  return {
    ...localTrace(title, {}),
    citations: [...facts.map((fact) => factCitation(fact, names)), ...market],
  };
}
