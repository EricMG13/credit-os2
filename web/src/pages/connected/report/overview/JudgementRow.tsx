import { ArrowRight, ChevronDown } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { cx } from "@/utils/cx";
import { evidencePath, type OutputEntry } from "../../publishedReport";
import { PublishedSource } from "../PublishedTrace";
import { passageBlocks, type Passage, type PassageTable, type RowProps } from "./read";
import { OverviewPassage } from "./OverviewPassage";
import { GapNote, Tile } from "./Tile";

const CONTRARY = "Contrary evidence and what would change the view";
const AGAINST = "Against the view";
const CHANGE = "What would change it";
const MISSING = "The module wrote no separate passage.";

/** One block of a passage: a paragraph or a table the module wrote there, and under which heading. */
type Written = (Passage | PassageTable) & { heading: string };
type Drawn = Pick<RowProps, "run"> & { entry: OutputEntry; passage: Written };

function Source({ run, entry, passage, name }: Drawn & { name: string }) {
  return (
    <PublishedSource
      href={evidencePath(run.folder, entry, passage.line)}
      name={name}
      linkLabel={`Source for ${name}`}
    >
      View source
    </PublishedSource>
  );
}

function EvidenceLink({ href, children }: { href: string; children: string }) {
  return (
    <Button href={href} color="link-color" size="sm" iconTrailing={ArrowRight}>
      {children}
    </Button>
  );
}

/** A table the module wrote in a passage, its cells in the reader's words; a cited cell links. */
function PassageGrid({
  run,
  entry,
  passage,
}: Pick<RowProps, "run"> & { entry: OutputEntry; passage: PassageTable }) {
  const { headers, rows } = passage.table;
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <div className="min-w-0 overflow-x-auto">
        <table className="w-full text-left text-small text-text-primary">
          <thead>
            <tr>
              {headers.map((header, at) => (
                <th
                  key={at}
                  scope="col"
                  className="py-1 pr-4 text-caption font-medium text-text-small-strong"
                >
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.line} className="border-t border-border-hairline">
                {row.cells.map((cell, at) => (
                  <td key={at} className="py-1 pr-4 align-top">
                    {cell ?? (
                      <EvidenceLink href={evidencePath(run.folder, entry, row.line)}>
                        Read this cell in Evidence
                      </EvidenceLink>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <HeldColumns run={run} entry={entry} passage={passage} />
    </div>
  );
}

/** The columns of a passage table held in Evidence, named, with the link to read them there. */
function HeldColumns({
  run,
  entry,
  passage,
}: Pick<RowProps, "run"> & { entry: OutputEntry; passage: PassageTable }) {
  if (!passage.held.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-2 text-caption text-text-small-strong">
      <p>{`Held in Evidence: ${passage.held.join(", ")}.`}</p>
      <EvidenceLink href={evidencePath(run.folder, entry, passage.line)}>
        Read this table in Evidence
      </EvidenceLink>
    </div>
  );
}

/**
 * The module's paragraph (open claim-first shaped narrative) or table (collapsible with chevron),
 * or a direct Evidence link where it cites a source by name.
 */
function Words({ run, entry, passage }: Drawn) {
  if ("table" in passage)
    return (
      <details className="motion-none group min-w-0">
        <summary className="inline-flex min-h-8 items-center gap-1 cursor-pointer list-none [&::-webkit-details-marker]:hidden text-small font-medium text-text-primary">
          Read the module's text
          <ChevronDown
            aria-hidden="true"
            className="size-4 shrink-0 text-current motion-safe:transition-transform group-open:rotate-180"
          />
        </summary>
        <PassageGrid run={run} entry={entry} passage={passage} />
      </details>
    );
  return (
    <OverviewPassage
      passage={passage}
      href={evidencePath(run.folder, entry, passage.line)}
      pathway={run.pathway}
      clamp={3}
    />
  );
}

function Passages({
  run,
  entry,
  title,
  passages,
  span,
  tone = "plain",
  className,
  cardClassName,
  numbered = false,
}: Pick<RowProps, "run"> & {
  entry: OutputEntry | undefined;
  title: string;
  passages: Written[];
  span: 6 | 12;
  tone?: "plain" | "counter";
  className?: string;
  cardClassName?: string;
  numbered?: boolean;
}) {
  return (
    <Tile span={span} head="small" label={title} title={title} tone={tone} className={className}>
      {entry && passages.length ? (
        <ul className={cx("grid grid-cols-1 gap-3", span === 12 && "md:grid-cols-2")}>
          {passages.map((passage, index) => (
            <li
              key={passage.line}
              data-trace-item
              className={cx(
                "flex min-w-0 flex-col gap-2 rounded-ds-sm border p-3.5",
                cardClassName ?? "border-border-hairline bg-surface-card",
              )}
            >
              <div className="flex min-w-0 items-start justify-between gap-3">
                <div className="flex min-w-0 flex-1 items-start gap-2.5">
                  {numbered && (
                    <span className="cs-num mt-0.5 shrink-0 rounded-ds-xs bg-surface-subtle px-1.5 py-0.5 text-caption font-semibold text-text-small-strong tabular-nums">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                  )}
                  <div className="min-w-0 flex-1">
                    <Words run={run} entry={entry} passage={passage} />
                  </div>
                </div>
                <Source
                  run={run}
                  entry={entry}
                  passage={passage}
                  name={`${title} ${String(index + 1)}`}
                />
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <GapNote>{entry ? MISSING : "A verified credit view is unavailable for this run."}</GapNote>
      )}
    </Tile>
  );
}

// Older combined passages stay intact unless the handoff labels a paragraph as a trigger.
const TRIGGER =
  /^(?:upgrade triggers?|downgrade triggers?|what would change (?:the view|it))\s*[:.—-]/i;

function isTrigger(passage: Written) {
  return (
    "text" in passage && (TRIGGER.test(passage.lead ?? "") || TRIGGER.test(passage.text ?? ""))
  );
}

export function JudgementRow({ run, view }: RowProps) {
  const entry = view.lead;
  const blocks = (heading: string): Written[] =>
    entry ? passageBlocks(entry, heading).map((block) => ({ ...block, heading })) : [];
  const againstExplicit = blocks(AGAINST);
  const changeExplicit = blocks(CHANGE);
  const combined = blocks(CONTRARY);
  const against = [...againstExplicit, ...combined.filter((passage) => !isTrigger(passage))];
  const change = [...changeExplicit, ...combined.filter(isTrigger)];
  const combinedOnly =
    Boolean(entry) &&
    againstExplicit.length === 0 &&
    changeExplicit.length === 0 &&
    combined.length > 0 &&
    change.length === 0;

  return (
    <>
      <Passages
        run={run}
        entry={entry}
        title="Key findings"
        passages={blocks("Key findings")}
        span={12}
        numbered
      />
      {combinedOnly ? (
        <Passages
          run={run}
          entry={entry}
          title={CONTRARY}
          passages={against}
          span={12}
          tone="counter"
          cardClassName="border-info-edge/70 bg-surface-card"
        />
      ) : (
        <>
          <Passages
            run={run}
            entry={entry}
            title={AGAINST}
            passages={against}
            span={6}
            tone="counter"
            cardClassName="border-info-edge/70 bg-surface-card"
          />
          <Passages
            run={run}
            entry={entry}
            title={CHANGE}
            passages={change}
            span={6}
            className="border-warning-edge/50 bg-warning-fill/30"
            cardClassName="border-warning-edge/50 bg-surface-card"
          />
        </>
      )}
    </>
  );
}
