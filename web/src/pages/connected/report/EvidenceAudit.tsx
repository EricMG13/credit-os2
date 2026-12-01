import { useState, type ReactNode } from "react";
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
import { moduleConsumedSections } from "./Modules";
import type { ReportView } from "../reportView";
import { Tile } from "./overview/Tile";

type AuditScope = {
  run: PublishedRun;
  entries: OutputEntry[];
  snapshot: Snapshot;
  view?: ReportView;
  module?: string;
};

function UnusedSections({ run, entries, snapshot, view, module }: AuditScope) {
  const held = entries.flatMap((entry, entryIndex) => {
    if (module && entry.output.module !== module) return [];
    const used = view
      ? moduleConsumedSections({ entry, entryIndex, run, snapshot, view })
      : undefined;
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

export function EvidenceAuditDetails({
  initiallyOpen,
  children,
  ...scope
}: AuditScope & {
  initiallyOpen: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(initiallyOpen);
  return (
    <details
      open={open}
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
      className="min-w-0 lg:col-span-12"
    >
      <summary className="cursor-pointer rounded-ds-lg border border-border-subtle bg-surface-card px-5 py-3 text-h4 font-medium text-text-primary focus-visible:outline-2 focus-visible:outline-focus">
        Audit records
      </summary>
      {open && (
        <div className="mt-4 grid min-w-0 gap-4">
          {children}
          <UnusedSections {...scope} />
        </div>
      )}
    </details>
  );
}
