import {
  evidencePath,
  readerText,
  type OutputEntry,
  type PublishedRun,
  type Snapshot,
} from "../publishedReport";
import { drawnSections } from "./evidenceDrawn";
import { handoffName } from "./evidenceLabels";
import { moduleRecords } from "./moduleRecordsModel";
import type { ReportView } from "../reportView";
import { Tile } from "./overview/Tile";

export type AuditScope = {
  run: PublishedRun;
  entries: OutputEntry[];
  snapshot: Snapshot;
  view?: ReportView;
  module?: string;
};

export function UnusedSectionsView({
  run,
  entries,
  module,
  consumedFor,
}: {
  run: PublishedRun;
  entries: OutputEntry[];
  module?: string;
  consumedFor?: (entry: OutputEntry, entryIndex: number) => Set<number> | undefined;
}) {
  const held = entries.flatMap((entry, entryIndex) => {
    if (module && entry.output.module !== module) return [];
    const used = consumedFor?.(entry, entryIndex);
    const { evidence } = moduleRecords(entry, run.pathway, used);
    const unused = new Set(evidence.map(({ line }) => line));
    const sections = drawnSections(entry).filter(
      ({ line }) => unused.has(line) && !used?.has(line),
    );
    return sections.length ? [{ entry, sections }] : [];
  });
  return (
    <Tile
      span={12}
      label="Unused handoff sections"
      title="Unused handoff sections"
      className="cs-mod-card"
    >
      {held.length ? (
        held.map(({ entry, sections }) => (
          <section
            key={entry.output.id}
            className="grid gap-1 border-t border-border-hairline pt-3"
          >
            <h4 className="font-medium text-text-primary">{handoffName(entry, run.pathway)}</h4>
            <ul className="grid gap-1 text-small">
              {sections.map(({ heading, line }) => (
                <li key={line}>
                  <a
                    href={evidencePath(run.folder, entry, line)}
                    className="text-text-link underline"
                  >
                    {readerText(heading, run.pathway)}
                  </a>
                </li>
              ))}
            </ul>
          </section>
        ))
      ) : (
        <p className="text-small text-text-secondary">
          No unused handoff sections recorded for this selection.
        </p>
      )}
    </Tile>
  );
}
