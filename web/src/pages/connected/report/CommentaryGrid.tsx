import { useContext, useId, useState, type ReactNode } from "react";
import { ProseTimeline } from "@/components/kit/ProseTimeline";
import { RunContext } from "@/pages/library/parts/RunContext";
import { TRACE_HOST, TraceControl } from "@/pages/library/parts/TraceControl";
import { evidencePath, type OutputEntry } from "../publishedReport";
import { readFinding } from "../ReportContent";
import { traceKey } from "../reportView";
import { PublishedSource } from "./PublishedTrace";
import { ShapedNarrative } from "./ShapedNarrative";
import type { TextBlock } from "./moduleFrameModel";
import type { CommentarySection } from "./narrativeModel";

export interface CommentaryGridProps {
  sections: readonly CommentarySection[];
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
  renderTrace?: (block: TextBlock, sectionTitle: string) => ReactNode;
  heading?: string;
}

function ParagraphTrace({
  block,
  entry,
  folder,
  title,
  renderTrace,
}: {
  block: TextBlock;
  entry: OutputEntry;
  folder: string;
  title: string;
  renderTrace?: (block: TextBlock, sectionTitle: string) => ReactNode;
}) {
  const run = useContext(RunContext);
  if (renderTrace) return <>{renderTrace(block, title)}</>;
  const trace = traceKey(entry, block.line);
  if (run !== null) {
    const held = Object.hasOwn(run.traces, trace);
    return <TraceControl trace={held ? trace : null} label={`Show sources for ${title}`} />;
  }
  return (
    <PublishedSource
      href={evidencePath(folder, entry, block.line)}
      name={title}
      linkLabel={`Source for ${title}`}
    >
      View source
    </PublishedSource>
  );
}

function CommentaryParagraph({
  block,
  entry,
  folder,
  pathway,
  title,
  clamp,
  renderTrace,
}: {
  block: TextBlock;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
  title: string;
  clamp: boolean | 2 | 3;
  renderTrace?: (block: TextBlock, sectionTitle: string) => ReactNode;
}) {
  const finding = readFinding(block.text);
  const lead = "lead" in finding ? finding.lead : null;
  return (
    <div data-trace-item className={`${TRACE_HOST} flex min-w-0 items-start justify-between gap-3`}>
      <ShapedNarrative
        body={finding.body}
        lead={lead}
        pathway={pathway}
        evidenceHref={evidencePath(folder, entry, block.line)}
        clamp={clamp}
        className="min-w-0 flex-1"
      />
      <ParagraphTrace
        block={block}
        entry={entry}
        folder={folder}
        title={title}
        renderTrace={renderTrace}
      />
    </div>
  );
}

function CommentaryCard({
  item,
  entry,
  folder,
  pathway,
  renderTrace,
}: {
  item: CommentarySection;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
  renderTrace?: (block: TextBlock, sectionTitle: string) => ReactNode;
}) {
  const [expanded, setExpanded] = useState(false);
  const timelineId = useId();
  const opening = item.paragraphs[0];
  if (!opening) return null;

  const count = item.paragraphs.length;
  const countLabel = count === 1 ? "1 paragraph" : `${String(count)} paragraphs`;

  return (
    <section
      aria-label={item.title}
      className="cs-mod-card flex min-w-0 flex-col gap-3 self-start rounded-ds-lg border border-border-subtle bg-surface-card p-5 shadow-card"
    >
      <div className="flex min-w-0 items-start justify-between gap-3">
        <h4
          id={`module-section-${String(item.section.line)}`}
          tabIndex={-1}
          className="min-w-0 scroll-mt-4 text-body font-semibold text-balance wrap-anywhere text-text-primary first-letter:uppercase"
        >
          {item.title}
        </h4>
        <span className="shrink-0 rounded-ds-xs border border-border-subtle bg-surface-subtle px-2 py-0.5 text-caption font-medium whitespace-nowrap text-text-small-strong tabular-nums">
          {countLabel}
        </span>
      </div>

      {!expanded && (
        <CommentaryParagraph
          block={opening}
          entry={entry}
          folder={folder}
          pathway={pathway}
          title={item.title}
          clamp={2}
          renderTrace={renderTrace}
        />
      )}

      {count > 1 && (
        <>
          <div id={timelineId} hidden={!expanded}>
            {expanded && (
              <ProseTimeline
                label={`${item.title}, full text`}
                items={item.paragraphs.map((block) => ({
                  key: String(block.line),
                  content: (
                    <CommentaryParagraph
                      block={block}
                      entry={entry}
                      folder={folder}
                      pathway={pathway}
                      title={item.title}
                      clamp={false}
                      renderTrace={renderTrace}
                    />
                  ),
                }))}
              />
            )}
          </div>
          <button
            type="button"
            aria-expanded={expanded}
            aria-controls={timelineId}
            onClick={() => {
              setExpanded((was) => !was);
            }}
            className="inline-flex min-h-8 min-w-8 w-fit cursor-pointer items-center rounded-ds-xs text-small font-medium text-text-link hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          >
            {expanded ? "Show summary" : `Read all ${String(count)} paragraphs`}
          </button>
        </>
      )}
    </section>
  );
}

/**
 * Tier 2 `Analytical commentary`: 2-column Bento preview cards expanding in place via
 * `ProseTimeline` with per-paragraph trace controls. Returns `null` when empty (G-5).
 */
export function CommentaryGrid({
  sections,
  entry,
  folder,
  pathway,
  renderTrace,
  heading = "Analytical commentary",
}: CommentaryGridProps) {
  const populated = sections.filter((item) => item.paragraphs.length > 0);
  if (populated.length === 0) return null;

  return (
    <section aria-label={heading} className="flex min-w-0 flex-col gap-3 lg:col-span-12">
      <h3 className="text-h4 font-semibold text-balance text-text-primary">{heading}</h3>
      <div className="grid min-w-0 grid-cols-1 gap-4 lg:grid-cols-2">
        {populated.map((item) => (
          <CommentaryCard
            key={item.section.line}
            item={item}
            entry={entry}
            folder={folder}
            pathway={pathway}
            renderTrace={renderTrace}
          />
        ))}
      </div>
    </section>
  );
}
