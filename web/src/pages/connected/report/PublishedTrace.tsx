import { FileSearch02 } from "@untitledui/icons";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { deskBands, ReportBands } from "@/utils/creditColour";
import { TraceButton } from "@/pages/library/parts/TraceControl";
import { TraceCitations, TraceMetadata, TraceNewsPack } from "@/pages/library/parts/TraceCitations";
import { LocalTrace, TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import {
  dedupeRecordedFields,
  localTrace,
  traceState,
  type SourcedTrace,
  type TraceNotes,
} from "@/pages/library/parts/TraceParts";
import { writtenEntry } from "../drawnNames";
import { handoffBlockAt, traceForLine } from "../ReportContent";
import { lineIsHidden } from "./evidenceDrawn";
import { citationsAt, lineTraceNotes } from "./traceCitations";
import type { TreeNode } from "@/pages/library/slice";
import {
  evidenceHref,
  publishedNewsPack,
  publishedRunForFolder,
  readerText,
  resolveEvidenceLocation,
  type NewsPackEvidence,
  type OutputEntry,
  type Snapshot,
} from "../publishedReport";

export type PublishedTraceContext = {
  heading: string;
  statement: string;
  details: { label: string; value: string | null }[];
  qualification?: string | null;
  notes?: TraceNotes;
  showWrittenRows?: boolean;
};

const cleanSheetWords = (text: string, isTable: boolean) =>
  text
    .replace(/\bHandoff line (\d+)\b/g, isTable ? "Source table row $1" : "Source line $1")
    .replace(/\bin this handoff\b/gi, "in this source record");

const readerNode = (
  node: TreeNode,
  pathway?: string | null,
  cleanSheet?: { isTable: boolean },
): TreeNode => {
  const format = (text: string) => {
    const read = readerText(text, pathway);
    return cleanSheet ? cleanSheetWords(read, cleanSheet.isTable) : read;
  };
  return {
    label: format(node.label),
    value: node.value === null ? null : format(node.value),
    note: node.note === null ? null : format(node.note),
    children: node.children.map((child) => readerNode(child, pathway, cleanSheet)),
  };
};

/**
 * The drawer's words as the reader sees them: a module is named, never shown by its code. A code
 * inside a stored file name stays, and so do citations, hashes and the Evidence address.
 */
export function readerTrace<T extends SourcedTrace>(
  trace: T,
  pathway?: string | null,
  options?: { cleanSheet?: boolean; isTable?: boolean },
): T {
  const cleanSheet = options?.cleanSheet
    ? {
        isTable:
          options.isTable ??
          trace.derivation.children.some(({ label }) => label === "Table source"),
      }
    : undefined;
  const format = (text: string) => {
    const read = readerText(text, pathway);
    return cleanSheet ? cleanSheetWords(read, cleanSheet.isTable) : read;
  };
  return {
    ...trace,
    title: format(trace.title),
    heading: format(trace.heading),
    subtitle: format(trace.subtitle),
    statement: format(trace.statement),
    qualification: trace.qualification === null ? null : format(trace.qualification),
    derivation: readerNode(trace.derivation, pathway, cleanSheet),
    notes: trace.notes && {
      ...trace.notes,
      gaps: trace.notes.gaps?.map((gap) =>
        typeof gap === "string"
          ? format(gap)
          : {
              label: format(gap.label),
              value: format(gap.value),
              rowLabel: gap.rowLabel && format(gap.rowLabel),
            },
      ),
      limitations: trace.notes.limitations?.map(format),
      basis: trace.notes.basis?.map(format),
      references: trace.notes.references?.map((reference) => readerText(reference, pathway)),
      recorded: trace.notes.recorded?.map(({ label, value }) => ({
        label: format(label),
        value: format(value),
      })),
      recordedRows: trace.notes.recordedRows?.map((row) =>
        row.map(({ label, value }) => ({ label: format(label), value: format(value) })),
      ),
    },
  };
}

type OpenTrace = (
  href: string,
  subject: string,
  context?: PublishedTraceContext,
) => { open: (openerId: string) => void; status: ReturnType<typeof traceState> } | null;
const TraceContext = createContext<OpenTrace | null>(null);
const PublishedTraceOpener = createContext<string | null>(null);

function addContext(trace: SourcedTrace, context?: PublishedTraceContext): SourcedTrace {
  if (!context) return trace;
  const { heading, statement, details, qualification, notes } = context;
  const contextDetailCount = (trace.notes?.contextDetailCount ?? 0) + details.length;
  return {
    ...trace,
    title: `Sources for ${heading}`,
    heading,
    statement: statement || trace.statement,
    notes: {
      ...trace.notes,
      gaps: [...(trace.notes?.gaps ?? []), ...(notes?.gaps ?? [])],
      limitations: [
        ...(trace.notes?.limitations ?? []),
        ...(notes?.limitations ?? []),
        ...(qualification ? [qualification] : []),
      ],
      basis: [...(trace.notes?.basis ?? []), ...(notes?.basis ?? [])],
      recorded: dedupeRecordedFields([
        ...(notes?.recorded ?? []),
        ...(trace.notes?.recorded ?? []),
      ]),
      references: [...(trace.notes?.references ?? []), ...(notes?.references ?? [])],
      ...(contextDetailCount ? { contextDetailCount } : {}),
    },
    derivation: {
      ...trace.derivation,
      children: [
        ...details.map((detail) => ({ ...detail, note: null, children: [] })),
        ...trace.derivation.children,
      ],
    },
  };
}

/** Marks documentElement while a TraceDrawer is open inside `.cs-root` so portal drawers receive clean-sheet framing. */
export function useCleanSheetDrawer(active: boolean) {
  const hostRef = useRef<HTMLSpanElement | null>(null);
  const [inCleanSheet, setInCleanSheet] = useState(false);
  const attachHost = useCallback((node: HTMLSpanElement | null) => {
    hostRef.current = node;
    setInCleanSheet(Boolean(node?.closest(".cs-root")));
  }, []);
  useEffect(() => {
    if (!active) return;
    if (!hostRef.current?.closest(".cs-root")) return;
    document.documentElement.dataset.csDrawer = "true";
    return () => {
      delete document.documentElement.dataset.csDrawer;
    };
  }, [active]);
  return { hostRef: attachHost, inCleanSheet };
}

export function PublishedTraceProvider({
  snapshot,
  folder,
  pathway,
  entries,
  route,
  newsPack,
  children,
}: {
  snapshot: Snapshot;
  folder: string;
  pathway?: string | null;
  entries: OutputEntry[];
  route: string;
  newsPack?: NewsPackEvidence | null;
  children: ReactNode;
}) {
  const resolvedNewsPack = useMemo(() => {
    if (newsPack !== undefined) return newsPack;
    const runs = (snapshot as { workspace?: Snapshot["workspace"] }).workspace?.runs;
    return publishedNewsPack(runs && publishedRunForFolder(runs, folder)?.[1]);
  }, [newsPack, snapshot, folder]);
  const [selection, setSelection] = useState<{
    route: string;
    trace: SourcedTrace;
    openerId: string;
  } | null>(null);
  if (selection && selection.route !== route) setSelection(null);
  const active = selection?.route === route ? selection.trace : null;
  const { hostRef, inCleanSheet } = useCleanSheetDrawer(Boolean(active));
  // Every report page is drawn inside this provider, so the report's temperature bands start here.
  const bands = useMemo(() => deskBands(snapshot.creditBands), [snapshot.creditBands]);
  const locate = useCallback(
    (item: string) => {
      const prefix = evidenceHref(folder, "");
      const token = item.startsWith(prefix) ? item.slice(prefix.length) : item;
      return findTraceLocation(entries, token);
    },
    [folder, entries],
  );
  const open = useCallback<OpenTrace>(
    (href, subject, context) => {
      if (!href.startsWith(evidenceHref(folder, ""))) return null;
      const at = locate(href);
      if (!at) return null;
      const { entry, index, line, found } = at;
      const citations = citationsAt(snapshot, entry, line);
      const prepare = (base: SourcedTrace) =>
        readerTrace(
          addContext(
            lineTraceNotes({ ...base, citations }, found, line, subject, context?.showWrittenRows),
            context,
          ),
          pathway,
          {
            cleanSheet: inCleanSheet,
            isTable: found.block.type === "table",
          },
        );
      // Icon state uses the same trace reader. Cross-section calculation trees are only needed
      // when the pane opens; the selected section retains its findings, basis and references.
      const preview = traceForLine(
        snapshot,
        { ...entry, sections: [found.section] },
        index,
        line,
        pathway,
      );
      if (!preview) return null;
      return {
        status: traceState(prepare(preview)),
        open: (openerId) => {
          const held = traceForLine(snapshot, entry, index, line, pathway);
          if (held) setSelection({ route, trace: prepare(held), openerId });
        },
      };
    },
    [folder, inCleanSheet, locate, snapshot, pathway, route],
  );
  const activeNewsPack =
    active && locate(active.evidenceItem)?.entry.output.module === "CP-NEWS"
      ? resolvedNewsPack
      : null;
  const citationsFor = useCallback(
    (item: string) => {
      const at = locate(item);
      return at && citationsAt(snapshot, at.entry, at.line);
    },
    [snapshot, locate],
  );
  const metadataFor = useCallback(
    (trace: SourcedTrace) => {
      const at = locate(trace.evidenceItem);
      return at ? readerTrace(lineTraceNotes(trace, at.found, at.line), pathway) : trace;
    },
    [locate, pathway],
  );
  return (
    <TraceContext.Provider value={open}>
      <TraceCitations.Provider value={citationsFor}>
        <TraceMetadata.Provider value={metadataFor}>
          <span ref={hostRef} className="hidden" aria-hidden="true" />
          <PublishedTraceOpener.Provider value={active ? (selection?.openerId ?? null) : null}>
            <ReportBands value={bands}>{children}</ReportBands>
          </PublishedTraceOpener.Provider>
          {active && (
            <TraceNewsPack.Provider value={activeNewsPack}>
              <TraceDrawer
                trace={active}
                evidenceHref={evidenceHref(folder, active.evidenceItem)}
                isOpen
                cleanSheet={inCleanSheet}
                onClose={() => {
                  setSelection(null);
                }}
              />
            </TraceNewsPack.Provider>
          )}
        </TraceMetadata.Provider>
      </TraceCitations.Provider>
    </TraceContext.Provider>
  );
}

function findTraceLocation(entries: OutputEntry[], token: string) {
  const at = resolveEvidenceLocation(entries, token);
  if (at?.line === undefined || lineIsHidden(at.entry, at.line)) return undefined;
  // The drawer reads the handoff as written, whichever form the page was handed.
  const entry = writtenEntry(at.entry);
  const found = handoffBlockAt(entry, at.line);
  return found ? { ...at, entry, line: at.line, found } : undefined;
}

export function PublishedSource({
  href,
  name,
  linkLabel,
  labelWithState,
  children,
  context,
}: {
  href: string;
  name: string;
  linkLabel?: string;
  labelWithState?: boolean;
  children: string;
  context?: PublishedTraceContext;
}) {
  const resolve = useContext(TraceContext);
  const opener = useContext(PublishedTraceOpener);
  const openerId = useId();
  const selection = useMemo(() => resolve?.(href, name, context), [resolve, href, name, context]);
  return selection ? (
    <TraceButton
      label={`Show sources for ${name}`}
      labelWithState={labelWithState ?? Boolean(context?.notes)}
      status={selection.status}
      expanded={opener === openerId}
      open={() => {
        selection.open(openerId);
      }}
    />
  ) : context?.notes ? (
    <LocalTrace
      trace={readerTrace(addContext(localTrace(context.heading, {}), context))}
      evidenceHref={href}
      label={labelWithState === false ? `Show sources for ${name}` : undefined}
    />
  ) : (
    <a
      href={href}
      aria-label={linkLabel ?? children}
      className="inline-flex size-8 flex-none items-center justify-center rounded-ds-sm border border-transparent text-text-tertiary transition-colors duration-150 hover:border-border-control hover:bg-action-subtle hover:text-pastel-blue-ink focus-visible:border-border-control focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2 motion-reduce:transition-none max-[480px]:size-11"
    >
      <FileSearch02 aria-hidden="true" className="size-4" />
    </a>
  );
}
