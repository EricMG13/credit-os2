import { ArrowRight, ChevronDown } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { evidencePath, type OutputEntry } from "../../publishedReport";
import { PublishedSource } from "../PublishedTrace";
import { passageBlocks, type Passage, type PassageTable, type RowProps } from "./read";
import { OverviewPassage } from "./OverviewPassage";
import { drawnFigures, repeatsDrawn, type DrawnFigures } from "./drawnFigures";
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
    <Button href={href} color="link-gray" size="sm" iconTrailing={ArrowRight}>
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
 * The module's paragraph or table, or a link to it where it cites a source by name. A paragraph
 * with no lead sits behind its section heading only where it repeats a figure the page draws
 * (docs/rulings/2026-12-01-lead-less-prose.md).
 */
function Words({
  run,
  entry,
  passage,
  className,
  drawn,
}: Drawn & { className: string; drawn: DrawnFigures }) {
  if ("table" in passage)
    return (
      <details className="group min-w-0">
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
      className={className}
      control={repeatsDrawn(passage.text ?? "", drawn) ? passage.heading : undefined}
    />
  );
}

function Passages({
  run,
  entry,
  title,
  passages,
  span,
  drawn,
}: Pick<RowProps, "run"> & {
  drawn: DrawnFigures;
  entry: OutputEntry | undefined;
  title: string;
  passages: Written[];
  span: 6 | 12;
}) {
  return (
    <Tile span={span} head="small" label={title} title={title}>
      {entry && passages.length ? (
        <ul className="grid gap-2">
          {passages.map((passage, index) => (
            <li
              key={passage.line}
              className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-start gap-3 border-t border-border-hairline py-2"
            >
              <Words
                run={run}
                entry={entry}
                passage={passage}
                drawn={drawn}
                className="reading-copy text-body font-medium text-pretty text-text-primary"
              />
              <Source
                run={run}
                entry={entry}
                passage={passage}
                name={`${title} ${String(index + 1)}`}
              />
            </li>
          ))}
        </ul>
      ) : (
        <GapNote>{entry ? MISSING : "A verified credit view is unavailable for this run."}</GapNote>
      )}
    </Tile>
  );
}

// Older combined passages stay intact. Move a paragraph only if the handoff labels it as a trigger.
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
  const drawn = drawnFigures(view);
  const combined = blocks(CONTRARY);
  return (
    <>
      <Passages
        run={run}
        entry={entry}
        title="Key findings"
        passages={blocks("Key findings")}
        drawn={drawn}
        span={12}
      />
      <Passages
        run={run}
        entry={entry}
        title={AGAINST}
        passages={[...blocks(AGAINST), ...combined.filter((passage) => !isTrigger(passage))]}
        drawn={drawn}
        span={6}
      />
      <Passages
        run={run}
        entry={entry}
        title={CHANGE}
        passages={[...blocks(CHANGE), ...combined.filter(isTrigger)]}
        drawn={drawn}
        span={6}
      />
    </>
  );
}
