import { FileSearch02 } from "@untitledui/icons";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { TraceButton } from "@/pages/library/parts/TraceControl";
import { TraceCitations, TraceMetadata } from "@/pages/library/parts/TraceCitations";
import { LocalTrace, TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import type { SourcedTrace } from "@/pages/library/parts/TraceParts";
import { handoffBlockAt, traceDetails, traceForLine } from "../ReportContent";
import { lineIsHidden } from "./evidenceDrawn";
import { citationsAt, lineTraceNotes } from "./traceCitations";
import type { TreeNode } from "@/pages/library/slice";
import {
  evidenceHref,
  readerText,
  resolveEvidenceLocation,
  type OutputEntry,
  type Snapshot,
} from "../publishedReport";
import { localTrace, traceState, type TraceNotes } from "@/pages/library/parts/TraceParts";

export type PublishedTraceContext = {
  heading: string;
  statement: string;
  details: { label: string; value: string | null }[];
  qualification?: string | null;
  notes?: TraceNotes;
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
      gaps: trace.notes.gaps?.map(format),
      limitations: trace.notes.limitations?.map(format),
      basis: trace.notes.basis?.map(format),
      references: trace.notes.references?.map((reference) => readerText(reference, pathway)),
      recorded: trace.notes.recorded?.map(({ label, value }) => ({
        label: format(label),
        value: format(value),
      })),
    },
  };
}

type OpenTrace = (
  href: string,
  subject: string,
  context?: PublishedTraceContext,
) => { open: () => void; status: ReturnType<typeof traceState> } | null;
const TraceContext = createContext<OpenTrace | null>(null);

function addContext(trace: SourcedTrace, context?: PublishedTraceContext): SourcedTrace {
  if (!context) return trace;
  const { heading, statement, details, qualification, notes } = context;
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
      recorded: [...(notes?.recorded ?? []), ...(trace.notes?.recorded ?? [])],
      references: [...(trace.notes?.references ?? []), ...(notes?.references ?? [])],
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
  children,
}: {
  snapshot: Snapshot;
  folder: string;
  pathway?: string | null;
  entries: OutputEntry[];
  route: string;
  children: ReactNode;
}) {
  const [selection, setSelection] = useState<{
    route: string;
    trace: SourcedTrace | null;
    isTable: boolean;
  }>({
    route,
    trace: null,
    isTable: false,
  });
  if (selection.route !== route) setSelection({ route, trace: null, isTable: false });
  const active = selection.route === route ? selection.trace : null;
  const { hostRef, inCleanSheet } = useCleanSheetDrawer(Boolean(active));
  const open = useCallback<OpenTrace>(
    (href, subject, context) => {
      const prefix = evidenceHref(folder, "");
      if (!href.startsWith(prefix)) return null;
      const location = resolveEvidenceLocation(entries, href.slice(prefix.length));
      const line = location?.line;
      const found =
        location && line !== undefined && !lineIsHidden(location.entry, line)
          ? handoffBlockAt(location.entry, line)
          : null;
      if (!location || line === undefined || !found) return null;
      const details = traceDetails(snapshot, location.entry, found.section, found.block, line);
      const preview = localTrace(found.section.heading, {});
      const citations = citationsAt(snapshot, location.entry, line, details);
      const preliminary = lineTraceNotes(
        {
          ...preview,
          notes: { basis: details.basis ? details.basis.split("\n") : [] },
          statement: details.statement,
          citations,
        },
        found,
        line,
        subject,
      );
      const status = traceState(addContext(preliminary, context));
      const open = () => {
        const base = traceForLine(
          snapshot,
          location.entry,
          location.index,
          line,
          pathway,
          inCleanSheet,
        );
        const trace =
          base && addContext(lineTraceNotes({ ...base, citations }, found, line, subject), context);
        if (trace)
          setSelection({
            route,
            isTable: found.block.type === "table",
            trace,
          });
      };
      return { open, status };
    },
    [snapshot, folder, pathway, entries, route, inCleanSheet],
  );
  const citationsFor = useCallback(
    (item: string) => {
      const prefix = evidenceHref(folder, "");
      const location = resolveEvidenceLocation(
        entries,
        item.startsWith(prefix) ? item.slice(prefix.length) : item,
      );
      return location?.line === undefined || lineIsHidden(location.entry, location.line)
        ? undefined
        : citationsAt(snapshot, location.entry, location.line);
    },
    [snapshot, folder, entries],
  );
  const metadataFor = useCallback(
    (trace: SourcedTrace) => {
      const prefix = evidenceHref(folder, "");
      const item = trace.evidenceItem;
      const location = resolveEvidenceLocation(
        entries,
        item.startsWith(prefix) ? item.slice(prefix.length) : item,
      );
      if (!location?.line || lineIsHidden(location.entry, location.line)) return trace;
      const found = handoffBlockAt(location.entry, location.line);
      return found ? readerTrace(lineTraceNotes(trace, found, location.line), pathway) : trace;
    },
    [folder, entries, pathway],
  );
  return (
    <TraceContext.Provider value={open}>
      <TraceCitations.Provider value={citationsFor}>
        <TraceMetadata.Provider value={metadataFor}>
          <span ref={hostRef} className="hidden" aria-hidden="true" />
          {children}
          {active && (
            <TraceDrawer
              trace={readerTrace(active, pathway, {
                cleanSheet: inCleanSheet,
                isTable: selection.isTable,
              })}
              evidenceHref={evidenceHref(folder, active.evidenceItem)}
              isOpen
              cleanSheet={inCleanSheet}
              onClose={() => {
                setSelection({ route, trace: null, isTable: false });
              }}
            />
          )}
        </TraceMetadata.Provider>
      </TraceCitations.Provider>
    </TraceContext.Provider>
  );
}

export function PublishedSource({
  href,
  name,
  linkLabel,
  children,
  context,
}: {
  href: string;
  name: string;
  linkLabel?: string;
  children: string;
  context?: PublishedTraceContext;
}) {
  const resolve = useContext(TraceContext);
  const selection = resolve?.(href, name, context);
  return selection ? (
    <TraceButton
      label={`Show sources for ${name}`}
      labelWithState={Boolean(context?.notes)}
      {...selection}
    />
  ) : context?.notes ? (
    <LocalTrace
      trace={readerTrace(addContext(localTrace(context.heading, {}), context))}
      evidenceHref={href}
    />
  ) : (
    <a
      href={href}
      aria-label={linkLabel ?? children}
      className="inline-flex size-8 flex-none items-center justify-center rounded-ds-sm border border-transparent text-text-tertiary transition-colors duration-150 hover:border-border-control hover:bg-action-subtle hover:text-action focus-visible:border-border-control focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2 motion-reduce:transition-none max-[480px]:size-11"
    >
      <FileSearch02 aria-hidden="true" className="size-4" />
    </a>
  );
}
