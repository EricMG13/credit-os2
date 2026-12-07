import { InlineLimitation } from "@/clean-sheet/Limitations";
import { citedSourceNames } from "@/pages/connected/sourceFiles";
import { NewsPackText } from "@/pages/connected/report/newsPackLinks";
import { GapNote } from "@/pages/connected/report/overview/Tile";
import { GapText } from "./GapText";
import { useTraceNewsPack } from "./TraceCitations";
import type { TreeNode, Trace } from "../slice";

export const CAPTION = "text-caption font-medium text-text-tertiary";

const MISSING_BASIS = "Basis was not recorded for this item";

/** One citation a handoff line carries: where it points and what could be read there. */
export type TraceCitation = {
  label: string;
  file: string | null;
  pages: string | null;
  quote: string | null;
  /** The citation's own note, for example that the page text could not be read. */
  reason: string | null;
  sha256: string | null;
};

/** Reader-only additions to the stored trace. Nothing here changes an Evidence address or value. */
type WrittenField = { label: string; value: string };
export type WrittenGap = WrittenField & { rowLabel?: string };
export type TraceNotes = {
  gaps?: readonly (string | WrittenGap)[];
  limitations?: readonly string[];
  basis?: readonly string[];
  recorded?: readonly WrittenField[];
  recordedRows?: readonly (readonly WrittenField[])[];
  references?: readonly string[];
  /** When supplied, the basis and references were read separately from the written row. */
  basisSeparated?: boolean;
};

/** A trace that also knows its citations: an array, empty when none were recorded; absent when unknown. */
export type SourcedTrace = Trace & {
  citations?: readonly TraceCitation[];
  notes?: TraceNotes;
};

export function localTrace(heading: string, notes: TraceNotes): SourcedTrace {
  return {
    title: `Sources for ${heading}`,
    heading,
    subtitle: "",
    statement: "",
    qualification: null,
    excerpt: null,
    evidenceItem: "",
    derivation: { label: "Evidence retained with this item", value: "", note: null, children: [] },
    notes,
  };
}

/** The derivation without the separate basis and the generated no-citation marker. */
export function withoutBasis(node: TreeNode): TreeNode {
  return {
    ...node,
    children: node.children.filter(
      ({ label, value, note, children }) =>
        label !== "Basis" &&
        label !== MISSING_BASIS &&
        !(
          label === "no page" &&
          value === "" &&
          note === "the row cites no page or register" &&
          !children.length
        ),
    ),
  };
}

/** The basis line of a trace: what the derivation recorded under "Basis", or that none was recorded. */
export function basisOf(trace: Partial<Pick<Trace, "derivation">>) {
  for (const { label, value } of trace.derivation?.children ?? []) {
    if (label === "Basis" && value) return { kind: "recorded", text: value } as const;
    if (label === MISSING_BASIS) return { kind: "missing" } as const;
  }
  return null;
}

const INLINE_BASIS = /^\s*Basis(?:\s+and\s+limitation)?(?:\s+—\s*|:\s*)(\S.*)$/i;

/** Whole references, not sentences that discuss a filing or qualify a number. */
export const isSourceReference = (text: string) =>
  /^(?:\[[A-Z]\d+(?:\.\d+)*\]|[\w./()-]+\.(?:pdf|jsonl?|xlsx?|html?)(?:[ ,]+(?:pp?\.|pages?)\s*[\d–-]+)?)\.?$/i.test(
    text.trim(),
  );

const distinct = (lines: readonly (string | null | undefined)[]) => [
  ...new Set(lines.filter((line): line is string => Boolean(line?.trim()))),
];

function paneNotes(trace: Partial<SourcedTrace>) {
  const { notes, statement, qualification } = trace;
  const basis = basisOf(trace);
  const lines = (statement ?? "").split("\n");
  const candidates = distinct([
    ...(basis?.kind === "recorded" && !notes?.basisSeparated ? basis.text.split("\n") : []),
    ...lines.map((line) => INLINE_BASIS.exec(line)?.[1]),
    ...(notes?.basis ?? []),
  ]);
  const labelled = (notes?.gaps ?? []).filter((gap): gap is WrittenGap => typeof gap !== "string");
  // A chart mark can repeat a written gap as "period: reason". Keep the written row once.
  const generic = (notes?.gaps ?? [])
    .filter((gap): gap is string => typeof gap === "string")
    .filter(
      (gap) =>
        !labelled.some(
          ({ rowLabel, value }) => gap === (rowLabel ? `${rowLabel}: ${value}` : value),
        ),
    );
  return {
    findings: lines.filter((line) => !INLINE_BASIS.test(line)).join("\n"),
    gaps: [...labelled, ...distinct(generic)],
    limitations: distinct([qualification, ...(notes?.limitations ?? [])]),
    basis: candidates.filter(
      (line) => !isSourceReference(line) && !notes?.limitations?.includes(line),
    ),
    references: distinct([...(notes?.references ?? []), ...candidates.filter(isSourceReference)]),
    missingBasis: basis?.kind === "missing" && !notes?.basisSeparated,
  };
}

export type TraceState = "gap" | "limitation" | "note" | "source";

/** The highest state represented in the pane, and the number of entries at that state. */
export function traceState(trace: Partial<SourcedTrace>): { state: TraceState; count: number } {
  const { gaps, limitations, basis, missingBasis, references } = paneNotes(trace);
  if (gaps.length) return { state: "gap", count: gaps.length };
  if (limitations.length) return { state: "limitation", count: limitations.length };
  if (basis.length || missingBasis)
    return { state: "note", count: basis.length + Number(missingBasis) };
  return {
    state: "source",
    count:
      trace.citations?.length ||
      trace.sourceLinks?.length ||
      references.length ||
      Number(Boolean(trace.excerpt)),
  };
}

/** The written values precede the findings; both are separate from basis and limitations. */
export function TraceClaim({ trace }: { trace: SourcedTrace }) {
  const newsPack = useTraceNewsPack();
  const { findings } = paneNotes(trace);
  const { recorded = [], recordedRows = [] } = trace.notes ?? {};
  if (!findings.trim() && !recorded.length && !recordedRows.length) return null;
  return (
    <section aria-label="Findings" className="flex min-w-0 flex-col gap-1.5">
      {recorded.length > 0 && <TraceFields fields={recorded} />}
      {recordedRows.length > 0 && (
        <details className="rounded-ds-sm border border-border-hairline px-3">
          <summary className="min-h-8 cursor-pointer py-1.5 text-small font-medium text-text-primary">
            Written figures · {recordedRows.length} rows
          </summary>
          <ul className="divide-y divide-border-hairline">
            {recordedRows.map((fields, index) => (
              <li key={index} className="py-2">
                <TraceFields fields={fields} />
              </li>
            ))}
          </ul>
        </details>
      )}
      {findings.trim() && (
        <>
          <span className={CAPTION}>The claim</span>
          <p className="reading-copy text-body wrap-anywhere whitespace-pre-line text-text-primary">
            <NewsPackText text={findings} newsPack={newsPack} />
          </p>
        </>
      )}
    </section>
  );
}

function TraceFields({ fields }: { fields: readonly WrittenField[] }) {
  const newsPack = useTraceNewsPack();
  return (
    <dl className="grid gap-1 text-small">
      {fields.map(({ label, value }, index) => (
        <div key={`${String(index)}-${label}`} className="flex flex-wrap gap-x-2">
          <dt className="text-text-secondary">{label}</dt>
          <dd className="font-medium wrap-anywhere text-text-primary tabular-nums">
            <NewsPackText text={value} newsPack={newsPack} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function TraceLimitations({ trace }: { trace: SourcedTrace }) {
  const { gaps, limitations } = paneNotes(trace);
  const items = [...gaps, ...limitations];
  if (!items.length) return null;
  return (
    <section aria-label="Limitations" className="flex min-w-0 flex-col gap-1.5">
      <span className={CAPTION}>Limitations</span>
      <ul className="grid gap-1.5 text-small wrap-anywhere whitespace-pre-line text-text-secondary">
        {items.map((line, index) =>
          typeof line === "string" ? (
            <li key={index}>{line}</li>
          ) : (
            <li key={index}>
              <span className="block font-medium text-text-primary">{line.label}</span>
              <span>{line.value}</span>
            </li>
          ),
        )}
      </ul>
    </section>
  );
}

export function TraceReferences({
  trace,
  cleanSheet,
}: {
  trace: SourcedTrace;
  cleanSheet?: boolean;
}) {
  const newsPack = useTraceNewsPack();
  const { references } = paneNotes(trace);
  if (
    references.length === 0 &&
    trace.citations === undefined &&
    trace.excerpt === null &&
    !trace.sourceLinks?.length
  )
    return null;
  return (
    <section aria-label="Source references" className="flex min-w-0 flex-col gap-3">
      {references.length > 0 && (
        <ul className="grid gap-1 text-small wrap-anywhere whitespace-pre-line text-text-secondary">
          {references.map((line) => (
            <li key={line}>
              <NewsPackText text={line} newsPack={newsPack} />
            </li>
          ))}
        </ul>
      )}
      <TraceSourcePassage trace={trace} cleanSheet={cleanSheet} />
      <CitedSources links={trace.sourceLinks ?? []} />
    </section>
  );
}

function Citation({
  citation,
  cleanSheet = false,
}: {
  citation: TraceCitation;
  cleanSheet?: boolean;
}) {
  const newsPack = useTraceNewsPack();
  return (
    <li className="flex min-w-0 flex-col gap-1.5 border-t border-border-hairline pt-3 first:border-t-0 first:pt-0">
      <span className="text-small font-medium wrap-anywhere text-text-primary">
        <NewsPackText text={citation.label} newsPack={newsPack} />
      </span>
      {citation.file !== null && (
        <span className="font-mono text-mono wrap-anywhere text-text-tertiary">
          <NewsPackText text={citation.file} newsPack={newsPack} />
        </span>
      )}
      {citation.pages !== null && (
        <span className="text-small text-text-secondary">{citation.pages}</span>
      )}
      {citation.quote === null ? (
        cleanSheet ? (
          <InlineLimitation>No passage text was recorded for this citation.</InlineLimitation>
        ) : (
          <GapText>No passage text was recorded for this citation.</GapText>
        )
      ) : (
        <blockquote
          role="region"
          aria-label={`Passage from ${citation.label}`}
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
          className="reading-copy max-h-60 overflow-y-auto rounded-ds-sm bg-surface-subtle px-4 py-3 text-small wrap-anywhere text-text-primary"
        >
          {citation.quote}
        </blockquote>
      )}
      {citation.reason !== null && (
        <span className="text-small wrap-anywhere text-text-secondary">
          <NewsPackText text={citation.reason} newsPack={newsPack} />
        </span>
      )}
      {citation.sha256 !== null && (
        <code className="font-mono text-mono wrap-anywhere text-text-tertiary">
          {citation.sha256}
        </code>
      )}
    </li>
  );
}

/**
 * The passage the claim rests on and where it was read. A trace that lists its citations says what
 * each holds, and says none were recorded when the list is empty; a trace that does not know its
 * citations draws the excerpt it carries, capped, and otherwise nothing.
 */
export function TraceSourcePassage({
  trace,
  cleanSheet = false,
}: {
  trace: SourcedTrace;
  cleanSheet?: boolean;
}) {
  const newsPack = useTraceNewsPack();
  if (trace.citations !== undefined) {
    if (trace.citations.length === 0)
      return (
        <div className="flex min-w-0 flex-col gap-1.5">
          <span className={CAPTION}>Source</span>
          {cleanSheet ? (
            <InlineLimitation>No source passage was recorded for this item.</InlineLimitation>
          ) : (
            <GapNote>No source passage was recorded for this item.</GapNote>
          )}
        </div>
      );
    return (
      <div className="flex min-w-0 flex-col gap-1.5">
        <span className={CAPTION}>Source excerpt</span>
        <ul className="flex flex-col gap-3">
          {trace.citations.map((citation, index) => (
            <Citation
              key={`${String(index)}-${citation.label}`}
              citation={citation}
              cleanSheet={cleanSheet}
            />
          ))}
        </ul>
      </div>
    );
  }
  if (trace.excerpt === null) return null;
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <span className={CAPTION}>Source excerpt</span>
      <blockquote
        role="region"
        aria-label="Source excerpt"
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
        className="reading-copy max-h-60 overflow-y-auto rounded-ds-sm bg-surface-subtle px-4 py-3 text-small wrap-anywhere text-text-primary"
      >
        {trace.excerpt.quote}
      </blockquote>
      <span className="font-mono text-mono wrap-anywhere text-text-tertiary">
        <NewsPackText text={trace.excerpt.source} newsPack={newsPack} />
      </span>
    </div>
  );
}

/** The basis line in words; a missing one in the gap treatment; nothing where the trace carries no basis node. */
export function TraceBasis({
  trace,
  cleanSheet = false,
}: {
  trace: SourcedTrace;
  cleanSheet?: boolean;
}) {
  const newsPack = useTraceNewsPack();
  const { basis, missingBasis } = paneNotes(trace);
  if (!basis.length && !missingBasis) return null;
  return (
    <section aria-label="Basis" className="flex min-w-0 flex-col gap-1.5">
      <span className={CAPTION}>Basis</span>
      {basis.map((line) => (
        <p
          key={line}
          className="reading-copy text-small wrap-anywhere whitespace-pre-line text-text-secondary"
        >
          <NewsPackText text={line} newsPack={newsPack} />
        </p>
      ))}
      {missingBasis &&
        (cleanSheet ? (
          <InlineLimitation>{MISSING_BASIS}</InlineLimitation>
        ) : (
          <GapText>{MISSING_BASIS}</GapText>
        ))}
    </section>
  );
}

/** The supplied files a trace cites, named with their cited pages as plain text: never a link (decision 9). */
function CitedSources({ links }: { links: readonly { href: string }[] }) {
  const names = citedSourceNames(links);
  if (names.length === 0) return null;
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <span className={CAPTION}>Cited sources</span>
      <ul className="grid gap-1 text-small text-text-secondary">
        {names.map(({ path, text }) => (
          <li key={path} className="wrap-anywhere">
            {text}
          </li>
        ))}
      </ul>
      {links.some(({ href }) => href.includes("?page=")) && (
        <p className="text-caption text-text-tertiary">
          Pages follow the source supplied to this run and may differ from the filing’s printed
          pages.
        </p>
      )}
    </div>
  );
}
