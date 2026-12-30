import { ArrowRight } from "@untitledui/icons";
import { createElement, useMemo } from "react";
import { AskInResearchNotes, useHasIq } from "@/clean-sheet/CleanShell";
import { Button } from "@/components/base/buttons/button";
import { ReadingProgress } from "@/components/kit/ReadingProgress";
import { StageNav, type PageSection } from "@/pages/library/parts/ModuleNav";
import {
  FindingsTraceOpener,
  RunContext,
  useFindingsTrace,
} from "@/pages/library/parts/RunContext";
import { TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import type { Trace } from "@/pages/library/slice";
import { moduleName, moduleSlug } from "../api";
import { drawnView } from "../drawnNames";
import { sectionTraces, traceForConfidence, traceForLine } from "../ReportContent";
import {
  blocked,
  CONFIDENCE_INPUTS,
  evidenceHref,
  evidencePath,
  resolveEvidenceLocation,
  sectionContainsLine,
  type OutputEntry,
  type PublishedRun,
  type Snapshot,
} from "../publishedReport";
import { moduleState, traceKey, type ReportView } from "../reportView";
import { IssuerDraftLinks, SurfaceAsk, useSurfaceReturn } from "../selectionReturn";
import { CommentaryGrid } from "./CommentaryGrid";
import { CompanyProfile, companyProfileContent } from "./CompanyProfile";
import { ModuleConfidence } from "./Confidence";
import { leadFor } from "./leads";
import { unfilledSlotRows } from "./leads/kit/unfilledSlots";
import { readGaps } from "./gapReader";
import { gaugeGapRows } from "./overview/creditGaugeData";
import { BentoGrid } from "@/components/kit/Bento";
import type { LeadProps, ModuleSlot } from "./leads/types";
import { LeadEvidence } from "./leads/kit/LeadFrame";
import { framed, ModuleFigures, moduleFigures } from "./ModuleFigures";
import { CONTRARY, KEY_FINDINGS, moduleFrame, writtenLimitations } from "./moduleFrameModel";
import {
  ANCHOR,
  ModuleFindings,
  ModuleHeader,
  ModuleLimitations,
  ModuleNarrativeBand,
  NextModule,
  limitationsDrawn,
  chartGaps,
  type FrameModule,
} from "./ModuleFrame";
import { DrawingGapTile, FixedSlot, ProseTiles } from "./ModuleProse";
import { readModuleSlots, slotRowsBesideGauges } from "./moduleSlotRows";
import { ModuleDeliveryNotes } from "./ModuleDeliveryNotes";
import { ModuleRecords } from "./ModuleRecords";
import { ModuleStats } from "./ModuleStats";
import { moduleRecords } from "./moduleRecordsModel";
import { moduleCommentary, moduleNarrative } from "./narrativeModel";
import { Bento, GapNote, Tile } from "./overview/Tile";
import { filteredOut, useKindChange } from "./leads/foundation/periodKind";
import { readerTrace, useCleanSheetDrawer } from "./PublishedTrace";
import { byStage } from "./stages";

type ModuleItem = ReportView["modules"][number];

const CONFIDENCE_TRACE = "module-confidence";
const moduleHref = (id: string) => `#modules/${encodeURIComponent(id)}`;

function defaultOutput(outputs: OutputEntry[]) {
  return (
    outputs.find(({ selected }) => selected) ?? (outputs.length === 1 ? outputs[0] : undefined)
  );
}

function moduleOutput(current: ModuleItem, output: string | undefined) {
  if (output === undefined) return defaultOutput(current.outputs);
  return /^(?:0|[1-9]\d*)$/.test(output) ? current.outputs[Number(output)] : undefined;
}

function pageTraces(
  snapshot: Snapshot,
  entry: OutputEntry,
  index: number,
  pathway: string | null,
  confidence: Trace | undefined,
) {
  const traces: Record<string, Trace> = sectionTraces(snapshot, entry, entry.sections, pathway);
  const extra = [entry.output.summary?.line, ...chartGaps(entry).map(({ line }) => line)];
  for (const line of extra) {
    if (line === undefined) continue;
    const trace = traceForLine(snapshot, entry, index, line, pathway);
    if (trace) traces[traceKey(entry, line)] = trace;
  }
  if (confidence) traces[CONFIDENCE_TRACE] = confidence;
  return traces;
}

function nextModule(view: ReportView, id: string): FrameModule | undefined {
  const order = byStage(view.modules).flatMap(({ rows }) => rows);
  return order[order.findIndex((item) => item.id === id) + 1];
}

/**
 * The gap reader's rows for the module header's source icon: the module's own, with its unfilled
 * slots counted (never drawn).
 */
function headerGaps(
  entry: OutputEntry,
  pathway: string | null | undefined,
  unfilled: ReturnType<typeof unfilledSlotRows>,
) {
  const module = entry.output.module;
  return readGaps([entry], { module, unfilled, ownLimitations: { pathway } });
}

/** Everything the page draws for one module output, read once per render. */
function pageOf(props: LeadProps) {
  const { run, entry, snapshot } = props;
  const pathway = run.pathway;
  const figures = moduleFigures(entry, run);
  const Lead = leadFor(entry.output.module, pathway);
  const kinds = framed(Lead);
  const frame = moduleFrame(entry, {
    figureTableLines: figures.tableLines,
    typedTables: kinds.has("figures"),
    pathway,
  });
  const gaps = chartGaps(entry);
  const limitations = limitationsDrawn({
    section: frame.limitations,
    hollow: frame.hollow.Limitations,
    owed: frame.missing.includes("Limitations"),
    gaps,
  });
  const fixed = readModuleSlots(props, Lead);
  const confidenceTrace =
    entry.output.confidence && moduleState(entry) !== "Not assessable"
      ? traceForConfidence(snapshot, entry, pathway)
      : undefined;
  const narrative = fixed ? moduleNarrative(entry, pathway) : undefined;
  const slotConsumed = fixed
    ? new Set(fixed.flatMap(({ filled }) => filled?.sectionLines ?? []))
    : undefined;
  const drawingGaps =
    fixed && entry.output.module === "CP-2A" && !entry.output.parseError && !blocked(entry)
      ? frame.drawingGaps.filter((gap) => !slotConsumed?.has(gap.line))
      : [];
  const baseConsumed = fixed
    ? consumedSections(entry, fixed, frame, profileLines(entry, pathway), confidenceTrace)
    : undefined;
  const preCommentaryConsumed = baseConsumed
    ? new Set([
        ...baseConsumed,
        ...(narrative?.sectionLines ?? []),
        ...drawingGaps.map((gap) => gap.line),
      ])
    : undefined;
  // A finding section that still holds an unconsumed table stays prose-and-table together in
  // Statements and records so table notes never split away from closed tables.
  const commentary =
    fixed && preCommentaryConsumed
      ? moduleCommentary(entry, preCommentaryConsumed, pathway).filter(
          ({ section }) => !section.blocks.some((block) => block.type === "table"),
        )
      : [];
  const usedSections = preCommentaryConsumed
    ? new Set([...preCommentaryConsumed, ...commentary.map(({ section }) => section.line)])
    : undefined;
  const gapRows = fixed
    ? headerGaps(entry, run.pathway, [
        ...gaugeGapRows(entry),
        ...slotRowsBesideGauges(entry, fixed, run.pathway),
      ])
    : undefined;
  const unshownRows = fixed?.flatMap(({ filled }) => filled?.unshownRows ?? []);
  const records = fixed ? undefined : moduleRecords(entry, pathway);
  const hasRecords = Boolean(records?.tables.length || records?.evidence.length);
  const limitationNotes = fixed ? writtenLimitations(frame) : undefined;
  return {
    figures,
    Lead,
    kinds,
    frame,
    gaps,
    limitations,
    hasRecords,
    fixed,
    narrative,
    drawingGaps,
    commentary,
    usedSections,
    unshownRows,
    gapRows,
    limitationNotes,
    confidenceTrace,
  };
}

/** The exact fixed sections used when this module output is drawn. */
export function moduleConsumedSections(props: LeadProps) {
  const lead = leadFor(props.entry.output.module, props.run.pathway);
  return lead?.slots ? pageOf(props).usedSections : undefined;
}

function profileLines(entry: OutputEntry, pathway?: string | null) {
  if (entry.output.module !== "CP-1A") return [];
  const profile = companyProfileContent(entry, pathway);
  return profile.kind === "available" ? [profile.described?.line, profile.sector?.line] : [];
}

function consumedSections(
  entry: OutputEntry,
  slots: readonly { filled: ReturnType<ModuleSlot["read"]> }[],
  frame: ReturnType<typeof moduleFrame>,
  profile: readonly (number | undefined)[],
  confidenceTrace: Trace | undefined,
) {
  const selected = new Set(slots.flatMap(({ filled }) => filled?.sectionLines ?? []));
  const bottom = frame.bottomLine;
  const bottomLine = bottom?.kind === "passage" ? bottom.block.line : bottom?.line;
  const headerLines = [
    entry.output.parseError ? undefined : (bottomLine ?? frame.hollow["Bottom line"]?.line),
    frame.limitations?.line,
    frame.summaryLimitation?.line,
    frame.basis?.kind === "entity" ? frame.basis.line : undefined,
    ...profile,
  ].filter((line) => line !== undefined);
  const confidenceLine =
    confidenceTrace && resolveEvidenceLocation([entry], confidenceTrace.evidenceItem)?.line;
  for (const section of entry.sections) {
    const confidenceInputs =
      confidenceLine !== undefined &&
      section.heading === CONFIDENCE_INPUTS &&
      sectionContainsLine(section, confidenceLine);
    if (confidenceInputs || headerLines.some((line) => sectionContainsLine(section, line)))
      selected.add(section.line);
  }
  return selected;
}

function fixedSections(
  slots: readonly { slot: ModuleSlot; filled: ReturnType<ModuleSlot["read"]> }[],
  bottomPresent: boolean,
  limitCount: number,
  narrative?: ReturnType<typeof moduleNarrative>,
  commentaryCount = 0,
): PageSection[] {
  return [
    {
      id: ANCHOR.bottomLine,
      label: "Bottom line",
      indicator: bottomPresent ? undefined : "gap",
    },
    ...(narrative?.keyFindings.length ? [{ id: ANCHOR.findings, label: "Key findings" }] : []),
    ...(narrative?.counterSections.length ? [{ id: ANCHOR.contrary, label: "Counter-case" }] : []),
    // A slot nothing fills is not drawn, so it has no entry: its gap is counted on the source icon.
    ...slots.flatMap(({ slot, filled }) =>
      filled ? [{ id: ANCHOR.slot(slot.id), label: slot.label, indicator: filled.indicator }] : [],
    ),
    ...(commentaryCount > 0 ? [{ id: ANCHOR.commentary, label: "Commentary" }] : []),
    { id: ANCHOR.records, label: "Records", indicator: limitCount > 0 ? "limitation" : undefined },
  ];
}

type Page = ReturnType<typeof pageOf>;

/** The page's sections the navigator lists under this module, in page order. */
function pageSections({
  frame,
  limitations,
  hasRecords,
  fixed,
  narrative,
  commentary,
  limitationNotes,
}: Page): PageSection[] {
  if (fixed)
    return fixedSections(
      fixed,
      Boolean(frame.bottomLine && !frame.parseError),
      limitationNotes?.items.length ?? 0,
      narrative,
      commentary.length,
    );
  const has = (passage: string, section: unknown) =>
    Boolean(section) || frame.missing.includes(passage);
  return [
    ...(frame.bottomLine || frame.hollow["Bottom line"]
      ? [{ id: ANCHOR.bottomLine, label: "Bottom line" }]
      : []),
    ...(has(KEY_FINDINGS, frame.keyFindings ?? frame.hollow[KEY_FINDINGS])
      ? [{ id: ANCHOR.findings, label: KEY_FINDINGS }]
      : []),
    ...(has(CONTRARY, frame.contrary ?? frame.hollow[CONTRARY])
      ? [{ id: ANCHOR.contrary, label: "Contrary evidence" }]
      : []),
    ...(limitations ? [{ id: ANCHOR.limitations, label: "Limitations" }] : []),
    ...frame.prose.map(({ section, title }) => ({
      id: ANCHOR.section(section.line),
      label: title,
    })),
    ...(hasRecords ? [{ id: ANCHOR.records, label: "Statements and records" }] : []),
  ];
}

function EmptyHandoff({ run, entry }: { run: PublishedRun; entry: OutputEntry }) {
  return (
    <Tile span={12} label="Module output" className="cs-mod-card">
      <p className="text-text-secondary">
        This module wrote no findings in this report format.{" "}
        <Button href={evidencePath(run.folder, entry)} color="link-gray" size="sm">
          Open Evidence
        </Button>
      </p>
    </Tile>
  );
}

function isEmpty({ frame }: Page) {
  return (
    !frame.parseError &&
    !Object.keys(frame.hollow).length &&
    !frame.bottomLine &&
    !frame.keyFindings &&
    !frame.contrary &&
    !frame.limitations &&
    !frame.prose.length &&
    !frame.missing.length
  );
}

function drawingGapSpan(count: number, at: number): 6 | 12 {
  const paired = count > 1 && (at % 2 === 1 || at + 1 < count);
  return paired ? 6 : 12;
}

function headerAbout(
  moduleId: string,
  entry: OutputEntry,
  folder: string,
  pathway?: string | null,
) {
  if (moduleId === "CP-1A") {
    return <CompanyProfile entry={entry} folder={folder} pathway={pathway} />;
  }
  if (moduleId === "CP-NEWS") {
    return (
      <Button
        href="#news"
        color="link-gray"
        size="sm"
        iconTrailing={ArrowRight}
        className="min-h-8 w-fit max-[480px]:min-h-11"
      >
        Open News tab
      </Button>
    );
  }
  return undefined;
}

function ModulePage({
  snapshot,
  run,
  view,
  current,
  entry,
  page,
  records,
  table,
}: {
  snapshot: Snapshot;
  run: PublishedRun;
  view: ReportView;
  current: ModuleItem;
  entry: OutputEntry;
  page: Page;
  records: boolean;
  table?: string;
}) {
  const { figures, Lead, kinds, frame, gaps, fixed, usedSections } = page;
  const index = view.entries.indexOf(entry);
  const traces = useMemo(
    () => pageTraces(snapshot, entry, index, run.pathway, page.confidenceTrace),
    [snapshot, entry, index, run.pathway, page.confidenceTrace],
  );
  const { run: traceContext, trace: active, openerId, close } = useFindingsTrace(traces);
  const module = { ...current, state: moduleState(entry) };
  const next = nextModule(view, current.id);
  const { hostRef, inCleanSheet } = useCleanSheetDrawer();
  const content = (
    <>
      <span ref={hostRef} className="hidden" aria-hidden="true" />
      <Bento>
        <ModuleHeader
          module={module}
          entry={entry}
          bottomLine={frame.bottomLine}
          owed={frame.missing.includes("Bottom line")}
          hollow={frame.hollow["Bottom line"]}
          folder={run.folder}
          pathway={run.pathway}
          basis={frame.basis}
          limitations={page.limitationNotes}
          gapRows={page.gapRows}
          about={headerAbout(current.id, entry, run.folder, run.pathway)}
          confidence={
            // A module that is not assessable or unreadable made no assessment to be confident
            // in: its stored score stays in Evidence and is not drawn as a meter here.
            module.state === "Not assessable" ? undefined : (
              <ModuleConfidence
                confidence={entry.output.confidence}
                trace={traces[CONFIDENCE_TRACE] ? CONFIDENCE_TRACE : null}
              />
            )
          }
        />
        <ModuleDeliveryNotes
          notes={
            entry.selected
              ? (run.modules as PublishedRun["modules"] | undefined)?.[current.id]
              : undefined
          }
          pathway={run.pathway}
        />
        {fixed ? (
          <>
            {page.narrative && (
              <ModuleNarrativeBand
                narrative={page.narrative}
                entry={entry}
                folder={run.folder}
                pathway={run.pathway}
              />
            )}
            <LeadEvidence.Provider value={evidencePath(run.folder, entry)}>
              <div className="col-span-12 min-w-0 empty:hidden lg:col-span-12">
                <BentoGrid density="module">
                  {fixed.map(({ slot, filled }) => (
                    <FixedSlot key={slot.id} slot={slot} filled={filled} />
                  ))}
                </BentoGrid>
              </div>
            </LeadEvidence.Provider>
            {page.drawingGaps.map((gap, index) => (
              <DrawingGapTile
                key={gap.line}
                gap={gap}
                entry={entry}
                folder={run.folder}
                span={drawingGapSpan(page.drawingGaps.length, index)}
                pathway={run.pathway}
              />
            ))}
            {page.commentary.length > 0 && (
              <div
                id={ANCHOR.commentary}
                tabIndex={-1}
                className="min-w-0 scroll-mt-4 outline-focus-ring focus-visible:outline-2 lg:col-span-12"
              >
                <CommentaryGrid
                  sections={page.commentary}
                  entry={entry}
                  folder={run.folder}
                  pathway={run.pathway}
                />
              </div>
            )}
          </>
        ) : (
          <>
            {isEmpty(page) && <EmptyHandoff run={run} entry={entry} />}
            <ModuleStats entry={entry} catalogue={view.catalogue} folder={run.folder} />
            {Lead && (
              // A lead that draws nothing (a blocked or unreadable module) leaves no empty row behind.
              <div className="min-w-0 empty:hidden lg:col-span-12">
                <LeadEvidence.Provider value={evidencePath(run.folder, entry)}>
                  {/* leadFor returns a component defined once at module scope, never one made here. */}
                  {createElement(Lead, { snapshot, run, view, entry, entryIndex: index })}
                </LeadEvidence.Provider>
              </div>
            )}
            <ModuleFindings
              keyFindings={frame.keyFindings}
              contrary={frame.contrary}
              hollow={{
                findings: frame.hollow["Key findings"],
                contrary: frame.hollow[CONTRARY],
              }}
              missing={frame.missing}
              entry={entry}
              folder={run.folder}
              pathway={run.pathway}
            />
            <ModuleLimitations
              section={frame.limitations}
              hollow={frame.hollow.Limitations}
              owed={frame.missing.includes("Limitations")}
              gaps={gaps}
              entry={entry}
              folder={run.folder}
              span={12}
              pathway={run.pathway}
            />
            <ProseTiles
              prose={frame.prose}
              entry={entry}
              folder={run.folder}
              pathway={run.pathway}
            />
            <ModuleFigures
              entry={entry}
              run={run}
              view={view}
              figures={figures}
              kinds={kinds}
              gaps={frame.drawingGaps}
            />
          </>
        )}
        <ModuleRecords
          // A new address that names the records opens them on its table, as a first draw does.
          key={records ? `records:${table ?? ""}` : "page"}
          run={run}
          entry={entry}
          anchorId={ANCHOR.records}
          initiallyOpen={records}
          usedSections={usedSections}
          unshownRows={page.unshownRows}
          inlineTableLines={page.narrative?.inlineTableLines}
          initialTable={table}
        />
        <NextModule next={next} href={moduleHref} wide />
      </Bento>
    </>
  );
  return (
    <RunContext.Provider value={traceContext}>
      <FindingsTraceOpener.Provider value={openerId}>{content}</FindingsTraceOpener.Provider>
      <TraceDrawer
        trace={active ? readerTrace(active, run.pathway, { cleanSheet: inCleanSheet }) : null}
        evidenceHref={active ? evidenceHref(run.folder, active.evidenceItem) : undefined}
        isOpen={Boolean(active)}
        frameCleanSheet={inCleanSheet}
        onClose={close}
      />
    </RunContext.Provider>
  );
}

function SavedOutputs({ current, entry }: { current: ModuleItem; entry?: OutputEntry }) {
  return (
    current.outputs.length > 1 && (
      <nav aria-label="Saved outputs" className="flex flex-wrap gap-2">
        {current.outputs.map((item, at) => (
          <Button
            key={item.output.id}
            color="secondary"
            size="sm"
            href={`#modules/${encodeURIComponent(current.id)}/${String(at)}`}
            aria-current={item === entry ? "page" : undefined}
          >
            {item.selected ? "Output used in report" : `Saved output ${String(at + 1)}`}
          </Button>
        ))}
      </nav>
    )
  );
}

function UnavailableHandoff({
  current,
  next,
  slots,
}: {
  current: ModuleItem;
  next?: FrameModule;
  slots?: readonly ModuleSlot[];
}) {
  const count = current.outputs.length;
  return (
    <Bento>
      <ModuleHeader
        module={current}
        bottomLine={null}
        owed={false}
        folder=""
        limitations={slots ? { items: [], basis: [] } : undefined}
        gapRows={
          slots
            ? unfilledSlotRows(
                current.id,
                slots.map((slot) => ({ slot, filled: null })),
              )
            : undefined
        }
      />
      <Tile
        span={next ? 8 : 12}
        label="Module output unavailable"
        title="Module output unavailable"
        className="cs-mod-card"
      >
        <GapNote>
          {count > 1
            ? "Choose a saved output above."
            : count === 1
              ? "Choose this module again under Modules in this run."
              : "No output was saved for this module."}
        </GapNote>
        <Button
          href="#modules"
          color="link-gray"
          size="sm"
          iconTrailing={ArrowRight}
          className="w-fit min-h-8 max-[480px]:min-h-11"
        >
          Open Modules
        </Button>
      </Tile>
      {slots && (
        <Tile
          id={ANCHOR.records}
          span={12}
          label="Statements and records"
          title="Statements and records"
        >
          <p className="text-caption text-text-small-strong">No records in this run</p>
        </Tile>
      )}
      <NextModule next={next} href={moduleHref} wide={Boolean(slots)} />
    </Bento>
  );
}

function fixedRail(fixed: boolean) {
  return fixed
    ? "cs-mod-rail self-start lg:sticky lg:top-4 lg:max-h-[calc(100vh-2rem)] lg:overflow-y-auto"
    : "cs-mod-rail self-start";
}

export function Modules({
  snapshot,
  run,
  view: given,
  module,
  output,
  records = false,
  table,
}: {
  snapshot: Snapshot;
  run: PublishedRun;
  view: ReportView;
  module?: string;
  output?: string;
  /** The address asks for the module's records open (`#modules/<module>/records`). */
  records?: boolean;
  /** The records table the address names (`#modules/<module>/records/<table>`). */
  table?: string;
}) {
  // G-28: re-read which following cards the chip leaves empty after each choice.
  useKindChange();
  const hasIq = useHasIq();
  const { view: returnView } = useSurfaceReturn("report", hasIq);
  const view = drawnView(given);
  const current =
    module === undefined
      ? (view.modules.find(({ id }) => id === "CP-1") ?? view.modules[0])
      : (view.modules.find(({ id }) => id === module || id === module.toUpperCase()) ??
        (module ? view.modules.find(({ name }) => moduleSlug(name) === module) : undefined));
  if (!current)
    return (
      <Bento>
        <Tile span={12} label="Module unavailable">
          <GapNote>This module is unavailable in the published run.</GapNote>
        </Tile>
      </Bento>
    );
  const entry = moduleOutput(current, output);
  const read =
    entry && pageOf({ snapshot, run, view, entry, entryIndex: view.entries.indexOf(entry) });
  // A card the chip leaves empty is left out of the page and its navigator (§1.9.6); filtered
  // after the read, so it is neither moved to Records nor counted as a gap.
  const page = read && { ...read, fixed: read.fixed?.filter(({ filled }) => !filteredOut(filled)) };
  const emptySlots = entry ? undefined : leadFor(current.id, run.pathway)?.slots;
  const sections = page
    ? pageSections(page)
    : emptySlots &&
      fixedSections(
        emptySlots.map((slot) => ({ slot, filled: null })),
        false,
        0,
      );
  const fixed = Boolean(page?.fixed ?? emptySlots);
  const moduleTitle = moduleName(current.id, run.pathway);
  const savedOutputs = <SavedOutputs current={current} entry={entry} />;
  return (
    <div className="cs-mod-frame grid min-w-0 gap-4 lg:grid-cols-[232px_minmax(0,1fr)]">
      <ReadingProgress />
      <StageNav
        key={current.id}
        modules={view.modules}
        current={current.id}
        hrefFor={moduleHref}
        sections={sections}
        className={fixedRail(fixed)}
        trackSections
      />
      <div className="flex min-w-0 flex-col gap-4">
        {hasIq ? (
          <div className="flex flex-wrap items-center justify-end gap-2">
            {savedOutputs}
            <SurfaceAsk
              view={returnView}
              rowId={current.id}
              issuerId={run.issuerKey ?? undefined}
              defaultHash={moduleHref(current.id)}
              className="ml-auto flex flex-wrap items-center gap-2"
            >
              <AskInResearchNotes
                issuer={run.issuer}
                prompt={"Summarize the key findings in " + moduleTitle + " for " + run.issuer + "."}
              />
            </SurfaceAsk>
            <IssuerDraftLinks issuerId={run.issuerKey} />
          </div>
        ) : (
          savedOutputs
        )}
        {entry && page ? (
          <ModulePage
            key={entry.output.id}
            snapshot={snapshot}
            run={run}
            view={view}
            current={current}
            entry={entry}
            page={page}
            records={records}
            table={table}
          />
        ) : (
          <UnavailableHandoff
            current={current}
            next={nextModule(view, current.id)}
            slots={emptySlots}
          />
        )}
      </div>
    </div>
  );
}
