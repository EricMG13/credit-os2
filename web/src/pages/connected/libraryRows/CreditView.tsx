import { useEffect, useRef, useState, type ReactNode } from "react";
import { FileSearch02 } from "@untitledui/icons";
import { TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import type { SourcedTrace } from "@/pages/library/parts/TraceParts";
import { TextLink } from "../../run/TextLink";
import { moduleName, UNNAMED_MODULE } from "../api";
import {
  containsReference,
  evidenceHref,
  evidenceToken,
  outputEntries,
  publishedRunForFolder,
  readerText,
  resolveEvidenceLocation,
  type LibraryRun,
} from "../publishedReport";
import { traceForLine } from "../ReportContent";
import { readerTrace } from "../report/PublishedTrace";
import { citationsAt } from "../report/traceCitations";
import { buildReportView } from "../reportView";
import { plainText, richParts } from "../richText";
import { issuerPassageBody, leadIdentity, publishedLead } from "../issuerEntry";
import { asOfDate } from "../runFigures";
import { useReturnFocus, type LoadSnapshot } from "./rowSnapshot";

type CardFinding = { body: string; href: string; token: string; moduleId?: string; line: number };

/** The trace control as the row's figures draw it: one icon, the same everywhere. */
const TRACE_BUTTON =
  "flex size-9 min-h-9 min-w-9 flex-none cursor-pointer items-center justify-center rounded-ds-sm border border-transparent text-text-tertiary outline-focus-ring hover:border-border-control hover:bg-action-subtle hover:text-pastel-blue-ink focus-visible:outline-2 focus-visible:outline-offset-2 max-[480px]:size-11";

async function resolveCreditViewTrace(
  run: LibraryRun,
  { body, token, moduleId, line }: CardFinding,
  label: string,
  load: LoadSnapshot,
): Promise<SourcedTrace> {
  let snapshot = null;
  try {
    snapshot = await load(run.folder);
  } catch (error) {
    // Fail open to the verified lead summary so the drawer remains inspectable if snapshot fetch fails.
    console.warn("Could not load snapshot trace for credit view; using published summary.", error);
  }
  if (
    snapshot?.reportFolder === run.folder &&
    (snapshot.workspace as { outputs?: unknown }).outputs
  ) {
    const admitted = publishedRunForFolder(snapshot.workspace.runs, run.folder);
    if (admitted && (admitted[1] as { modules?: unknown }).modules) {
      const [routeKey, selected] = admitted;
      const entries = outputEntries(snapshot, selected, routeKey);
      const location = resolveEvidenceLocation(entries, token);
      if (location && location.line !== undefined) {
        const trace = traceForLine(
          snapshot,
          location.entry,
          location.index,
          location.line,
          run.pathway,
          true,
        );
        if (trace) {
          return readerTrace(
            { ...trace, citations: citationsAt(snapshot, location.entry, location.line) },
            run.pathway,
          );
        }
      }
    }
  }
  const resolvedModule = moduleId ? moduleName(moduleId, run.pathway) : "";
  const subtitleModule =
    !resolvedModule || resolvedModule === UNNAMED_MODULE ? "Credit summary" : resolvedModule;
  return readerTrace(
    {
      title: label,
      heading: "Credit view",
      subtitle: `${subtitleModule} · Source line ${String(line)}`,
      statement: readerText(plainText(body), run.pathway),
      qualification: null,
      excerpt: null,
      evidenceItem: token,
      derivation: {
        label: "Published narrative lead",
        value: "",
        note: "Open in Evidence to inspect the full passage and cited sources.",
        children: [],
      },
    },
    run.pathway,
  );
}

/** A finding as written, with its one sources button opening TraceDrawer in-place. */
function LinkedFinding({
  run,
  load,
  label,
  ...finding
}: CardFinding & { run: LibraryRun; load: LoadSnapshot; label: string }) {
  const [drawerTrace, setDrawerTrace] = useState<SourcedTrace | null>(null);
  const triggerRef = useReturnFocus(Boolean(drawerTrace));
  const requestSeq = useRef(0);
  useEffect(
    () => () => {
      requestSeq.current += 1;
      setDrawerTrace(null);
    },
    [run.folder, finding.token],
  );
  const openDrawer = async () => {
    const seq = ++requestSeq.current;
    const trace = await resolveCreditViewTrace(run, finding, label, load);
    if (requestSeq.current === seq) setDrawerTrace(trace);
  };
  return (
    <div className="flex items-start justify-start gap-2.5">
      <p className="reading-copy min-w-0 text-body text-text-secondary">
        {richParts(finding.body, (text) => readerText(text, run.pathway))}
      </p>
      <button
        type="button"
        aria-label={label}
        title="Show sources"
        className={TRACE_BUTTON}
        onClick={(event) => {
          triggerRef.current = event.currentTarget;
          void openDrawer();
        }}
      >
        <FileSearch02 aria-hidden="true" className="size-4" />
      </button>
      {drawerTrace && (
        <TraceDrawer
          trace={drawerTrace}
          evidenceHref={finding.href}
          isOpen
          cleanSheet
          onClose={() => {
            setDrawerTrace(null);
          }}
        />
      )}
    </div>
  );
}

const FINDING_FAILED = "The finding could not be loaded.";

const cardFindings = new Map<string, Promise<CardFinding | null>>();

/** One publication of one run: a republished folder or date is a different card. */
const cardKey = (run: LibraryRun, date: string) =>
  JSON.stringify([
    run.folder,
    date,
    run.pathway,
    run.issuerKey,
    run.publishedAt ?? null,
    run.lead?.sha256 ?? null,
  ]);

/** Test seam: the cache is module state. */
export function resetCardFindings() {
  cardFindings.clear();
}

/**
 * One reading per publication while it is in flight or has a finding; no finding is asked again.
 * The row's own loader is used, so the finding and the row's next event share one request.
 */
function cachedCardFinding(run: LibraryRun, date: string, load: LoadSnapshot) {
  const key = cardKey(run, date);
  const cached = cardFindings.get(key);
  if (cached) return cached;
  const pending = specialistCardFinding(run, date, load);
  cardFindings.set(key, pending);
  const evict = () => {
    if (cardFindings.get(key) === pending) cardFindings.delete(key);
  };
  pending.then((finding) => {
    if (!finding) evict();
  }, evict);
  return pending;
}

async function specialistCardFinding(
  run: LibraryRun,
  date: string,
  load: LoadSnapshot,
): Promise<CardFinding | null> {
  const snapshot = await load(run.folder);
  if (snapshot?.reportFolder !== run.folder) return null;
  const admitted = publishedRunForFolder(snapshot.workspace.runs, run.folder);
  if (!admitted) return null;
  const [key, selected] = admitted;
  if (
    selected.asOf !== date ||
    selected.pathway !== run.pathway ||
    selected.issuerKey !== run.issuerKey
  )
    return null;
  const { reportSpecialistOverview } = await import("../export/reportExport");
  const finding = reportSpecialistOverview(buildReportView(snapshot, key, selected), selected, key)
    ?.findings[0];
  if (!finding) return null;
  const token = evidenceToken({ output: finding.owner }, finding.line);
  return {
    body: finding.body,
    href: evidenceHref(run.folder, token),
    token,
    moduleId: (finding.owner as { module?: string }).module,
    line: finding.line,
  };
}

/** A relative value or portfolio run's first purpose finding, read when the row comes into view. */
function SpecialistCardFinding({
  run,
  date,
  label,
  unavailable,
  load,
}: {
  run: LibraryRun;
  date: string;
  label: string;
  unavailable: ReactNode;
  load: LoadSnapshot;
}) {
  const root = useRef<HTMLDivElement>(null);
  const [finding, setFinding] = useState<CardFinding | null | "failed">();
  useEffect(() => {
    const target = root.current;
    if (!target) return;
    const controller = new AbortController();
    const read = async () => {
      // A failed reading is its own state, logged; only a real absence reads as unavailable.
      const result = await cachedCardFinding(run, date, load).catch((error: unknown) => {
        console.error(FINDING_FAILED, error);
        return "failed" as const;
      });
      if (!controller.signal.aborted) setFinding(result);
    };
    const observer =
      typeof IntersectionObserver === "undefined"
        ? null
        : new IntersectionObserver((entries) => {
            if (!entries.some(({ isIntersecting }) => isIntersecting)) return;
            observer?.disconnect();
            void read();
          });
    if (observer) observer.observe(target);
    else void read();
    return () => {
      observer?.disconnect();
      controller.abort();
    };
  }, [date, run, load]);
  return (
    <div ref={root} className="min-h-px">
      {finding === "failed" ? (
        <p className="text-small text-gap-text">{FINDING_FAILED}</p>
      ) : finding === null ? (
        unavailable
      ) : (
        finding && <LinkedFinding {...finding} run={run} load={load} label={label} />
      )}
    </div>
  );
}

/**
 * The run's published credit view with its one sources control: only the lead of a verified
 * publication, never a committee or relative value passage; a paragraph that carries a source
 * reference is left to Evidence, and the page says so. A relative value or portfolio run shows
 * its first purpose finding instead.
 */
export function CreditView({
  run,
  date,
  issuer,
  pathway,
  showUnavailableFinding,
  load,
}: {
  run: LibraryRun | undefined;
  date: string;
  issuer?: string;
  pathway?: string;
  showUnavailableFinding: boolean;
  load: LoadSnapshot;
}) {
  const unavailable = showUnavailableFinding ? (
    <p className="text-small text-text-small-strong">
      A verified finding is unavailable for this report.
    </p>
  ) : null;
  const label = issuer
    ? `Show sources for credit view, ${issuer} (${pathway || "Credit report"}, ${asOfDate(date)})`
    : "Sources for this credit view";
  if (
    run?.publicationVerified === true &&
    (run.pathway === "relative_value" || run.pathway === "portfolio_decision")
  )
    return (
      <SpecialistCardFinding
        key={cardKey(run, date)}
        run={run}
        date={date}
        label={label}
        unavailable={unavailable}
        load={load}
      />
    );
  const lead = leadIdentity(run);
  if (!run || !lead) return unavailable;
  const token = evidenceToken({ output: { id: lead.output, sha256: lead.sha256 } }, lead.line);
  const href = evidenceHref(run.folder, token);
  const body = issuerPassageBody(lead.text);
  if (containsReference(plainText(body)))
    return <TextLink href={href}>Read this credit view in Evidence</TextLink>;
  if (!publishedLead(run)) return unavailable;
  return (
    <LinkedFinding
      body={body}
      href={href}
      token={token}
      moduleId={lead.module}
      line={lead.line}
      run={run}
      load={load}
      label={label}
    />
  );
}
