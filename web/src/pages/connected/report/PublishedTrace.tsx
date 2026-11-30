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
import { TraceCitations } from "@/pages/library/parts/TraceCitations";
import { TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import type { SourcedTrace } from "@/pages/library/parts/TraceParts";
import type { Trace } from "@/pages/library/slice";
import { handoffBlockAt, traceForLine } from "../ReportContent";
import { lineIsHidden } from "./evidenceDrawn";
import { citationsAt } from "./traceCitations";
import type { TreeNode } from "@/pages/library/slice";
import {
  evidenceHref,
  readerText,
  resolveEvidenceLocation,
  type OutputEntry,
  type Snapshot,
} from "../publishedReport";

export type PublishedTraceContext = {
  heading: string;
  statement: string;
  details: { label: string; value: string | null }[];
  qualification?: string | null;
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
export function readerTrace<T extends Trace>(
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
  };
}

type OpenTrace = (href: string, context?: PublishedTraceContext) => (() => void) | null;
const TraceContext = createContext<OpenTrace | null>(null);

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
    (href, context) => {
      const prefix = evidenceHref(folder, "");
      if (!href.startsWith(prefix)) return null;
      const location = resolveEvidenceLocation(entries, href.slice(prefix.length));
      const line = location?.line;
      const found =
        location && line !== undefined && !lineIsHidden(location.entry, line)
          ? handoffBlockAt(location.entry, line)
          : null;
      if (!location || line === undefined || !found) return null;
      return () => {
        const base = traceForLine(
          snapshot,
          location.entry,
          location.index,
          line,
          pathway,
          inCleanSheet,
        );
        const trace = base && { ...base, citations: citationsAt(snapshot, location.entry, line) };
        if (trace)
          setSelection({
            route,
            isTable: found.block.type === "table",
            trace: context
              ? {
                  ...trace,
                  title: `Sources for ${context.heading}`,
                  heading: context.heading,
                  statement: context.statement,
                  derivation: {
                    ...trace.derivation,
                    children: [
                      ...context.details.map(({ label, value }) => ({
                        label,
                        value,
                        note: null,
                        children: [],
                      })),
                      ...trace.derivation.children,
                    ],
                  },
                  qualification:
                    [...new Set([trace.qualification, context.qualification].filter(Boolean))].join(
                      " ",
                    ) || null,
                }
              : trace,
          });
      };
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
  return (
    <TraceContext.Provider value={open}>
      <TraceCitations.Provider value={citationsFor}>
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
  const open = useContext(TraceContext)?.(href, context);
  return open ? (
    <TraceButton label={`Show sources for ${name}`} open={open} />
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
