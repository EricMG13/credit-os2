import { Button } from "@/components/base/buttons/button";
import {
  TraceBasis,
  TraceClaim,
  TraceReferences,
  withoutBasis,
  type SourcedTrace,
} from "@/pages/library/parts/TraceParts";
import { DerivationTree } from "@/pages/library/parts/DerivationTree";
import type { TreeNode } from "@/pages/library/slice";
import { ArrowRight } from "@untitledui/icons";
import { traceForLine } from "../ReportContent";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import { Tile } from "./overview/Tile";
import { readerTrace } from "./PublishedTrace";
import { lineIsHidden } from "./evidenceDrawn";
import { citationsAt, lineTraceNotes } from "./traceCitations";
import { handoffBlockAt } from "../ReportContent";
import { TraceLimitations } from "@/pages/library/parts/TraceParts";
import { TraceLegend } from "@/pages/library/parts/TraceControl";

function referencedText(node: TreeNode): string {
  return [node.label, node.value, node.note, ...node.children.map(referencedText)]
    .filter(Boolean)
    .join("\n");
}

function namesSource(references: string, name: string) {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return (
    Boolean(name) &&
    new RegExp(`(?:^|[^\\p{L}\\p{N}._/-])${escaped}(?![\\p{L}\\p{N}._/-])`, "u").test(references)
  );
}

/**
 * The trace asked for, at the top of Evidence: findings, limitations and basis on the left;
 * source references on the right. It draws the same trace the drawer draws.
 */
export function TraceSplit({
  snapshot,
  run,
  entry,
  index,
  line,
  claimId,
}: {
  snapshot: Snapshot;
  run: PublishedRun;
  entry: OutputEntry;
  index: number;
  line: number;
  /** The claim tile's address: where a trace address lands, the tile itself taking focus. */
  claimId?: string;
}) {
  if (lineIsHidden(entry, line)) return null;
  const found = handoffBlockAt(entry, line);
  const stored = traceForLine(snapshot, entry, index, line, run.pathway);
  if (!stored || !found) return null;
  // The words the drawer draws: a module is named, never shown by its code. The supplied files are
  // matched against the derivation as stored, where a file name keeps its own characters.
  const base = readerTrace(lineTraceNotes(stored, found, line), run.pathway);
  const sourced: SourcedTrace = { ...base, citations: citationsAt(snapshot, entry, line) };
  const references = referencedText(stored.derivation);
  const sources = [
    ...run.evidence.sources,
    ...run.evidence.unused,
    ...run.evidence.unrecorded,
  ].filter((source) => namesSource(references, source.name));
  return (
    <>
      <Tile
        id={claimId}
        span={7}
        label="The claim"
        kicker={base.subtitle}
        title={base.heading}
        className="cs-mod-card"
      >
        <TraceClaim trace={base} />
        <TraceLimitations trace={base} />
        <TraceBasis trace={base} />
        <div className="grid gap-2 border-t border-border-hairline pt-4">
          <h4 className="text-small font-medium text-text-primary">How it was derived</h4>
          <DerivationTree node={withoutBasis(base.derivation)} />
        </div>
      </Tile>
      <Tile
        span={5}
        label="The source"
        title="The source"
        kicker="What the claim rests on"
        className="cs-mod-card"
      >
        <TraceReferences trace={sourced} />
        <TraceLegend />
      </Tile>
      {sources.length > 0 && (
        <Tile span={12} label="Source records" title="Source records" className="cs-mod-card">
          <div className="cs-mod-well grid min-w-0 content-start gap-3 p-3.5">
            <ul className="divide-y divide-border-hairline">
              {sources.map(({ name, documentDate, type, sha256 }) => (
                <li key={name} className="grid gap-1 py-2">
                  <strong className="text-small wrap-anywhere">{name}</strong>
                  <p className="text-small text-text-secondary">{type || "Document type n.a."}</p>
                  <p className="text-small text-text-secondary">
                    {documentDate || "Document date n.a."}
                  </p>
                  {sha256 && (
                    <code className="font-mono text-mono wrap-anywhere text-text-tertiary">
                      {sha256}
                    </code>
                  )}
                </li>
              ))}
            </ul>
            <Button
              className="w-fit min-h-8 max-[480px]:min-h-11"
              href={`#evidence/sources/${encodeURIComponent(entry.output.module)}`}
              color="link-gray"
              size="sm"
              iconTrailing={ArrowRight}
            >
              Open Sources
            </Button>
          </div>
        </Tile>
      )}
    </>
  );
}
