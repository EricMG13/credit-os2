import { ArrowRight, ChevronDown, ClockRewind } from "@untitledui/icons";
import { useId, useState, type ReactNode } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { ConfidenceGauge } from "@/components/kit/ConfidenceGauge";
import { StatusBadge } from "@/components/status/StatusBadge";
import { LegacyArchiveBadge, TrustStrip } from "@/components/TrustStrip";
import { cx } from "@/utils/cx";
import { moduleName } from "../../api";
import {
  CONFIDENCE_INPUTS,
  comparisonForRun,
  evidenceHref,
  evidencePath,
  evidenceToken,
  publishedRunForFolder,
  readerText,
  trustStripOf,
  type OutputEntry,
} from "../../publishedReport";
import { moduleBottomLines, moduleState, type ReportView } from "../../reportView";
import { TextLink } from "../../../run/TextLink";
import { PublishedSource } from "../PublishedTrace";
import { splitClaim } from "../claimSplit";
import { decisionActions, type Action, type SpecialistOverview } from "../frontPage";
import { reportSpecialistOverview } from "../../export/reportExportMeta";
import { plainText, richParts } from "../../richText";
import { problemSentence } from "../changes/model";
import { callBlocks, retainedPreviewLead } from "./decision";
import { readerReason } from "./reason";
import { entryOf, type Passage, type PassageTable, type RowProps } from "./read";
import { OverviewPassage } from "./OverviewPassage";
import { LimitationsLink } from "./LimitsRow";
import { GapNote, GapSentence, Tile } from "./Tile";

function Source({
  run,
  entry,
  line,
  name,
}: Pick<RowProps, "run"> & { entry: OutputEntry; line?: number; name: string }) {
  return (
    <PublishedSource
      href={evidencePath(run.folder, entry, line)}
      name={name}
      linkLabel={`Source for ${name}`}
    >
      View source
    </PublishedSource>
  );
}

/** One block of a module's bottom line: a paragraph, or a table the module wrote there. */
type Said = Passage | PassageTable;

function EvidenceLink({ href, children }: { href: string; children: string }) {
  return (
    <Button className={LINK} href={href} color="link-gray" size="sm" iconTrailing={ArrowRight}>
      {children}
    </Button>
  );
}

const LEDGER_POINTER = /; the specific evidence restrictions are recorded in the gaps ledger\./gi;

/**
 * One block of a bottom line in the module's words: a paragraph rendered via `OverviewPassage`
 * (`ShapedNarrative`), a link where it cites a source or carries an id the page cannot name, the
 * table it is said in, or the gap when there is none.
 */
function Sentence({
  run,
  entry,
  passage,
  of = "bottom line",
  clamp = 3,
  leadScale = false,
}: Pick<RowProps, "run"> & {
  entry: OutputEntry;
  passage: Said | undefined;
  /** The passage the block is from, in lower case. */
  of?: string;
  clamp?: boolean | 2 | 3;
  leadScale?: boolean;
}) {
  if (!passage)
    return <GapNote>Not established for this run. The module wrote no bottom line.</GapNote>;
  const href = evidencePath(run.folder, entry, passage.line);
  if ("table" in passage)
    return (
      <div className="flex flex-col items-start gap-1">
        <p className="text-small text-text-small-strong">{`The ${of} is a table.`}</p>
        <EvidenceLink href={href}>Read this table in Evidence</EvidenceLink>
      </div>
    );
  const words = passage.text === null ? null : readerReason(passage.text);
  if (words === null)
    return (
      <div className="flex flex-col items-start gap-1">
        {passage.cited && (
          <p className="text-small text-text-small-strong">
            {`The ${of} cites a source reference; read it in Evidence.`}
          </p>
        )}
        <EvidenceLink href={href}>Read this passage in Evidence</EvidenceLink>
      </div>
    );
  const markdown = passage.markdown?.replaceAll(LEDGER_POINTER, ".");
  const nextPassage: Passage = {
    ...passage,
    text: words,
    ...(markdown ? { markdown } : {}),
  };
  if (leadScale) {
    const split = splitClaim(markdown ?? words, passage.lead);
    const size = bottomLineSize(split.headline ?? words);
    return (
      <OverviewPassage
        passage={nextPassage}
        href={href}
        pathway={run.pathway}
        clamp={false}
        className="min-w-0 flex-1"
        {...(split.headline !== null
          ? {
              headlineClassName: cx(
                "max-w-[840px] font-semibold text-pretty text-text-primary",
                size,
              ),
              bodyClassName: "max-w-[840px]",
            }
          : {
              bodyClassName: cx("max-w-[840px] font-medium text-pretty text-text-primary", size),
            })}
      />
    );
  }
  return (
    <OverviewPassage
      passage={nextPassage}
      href={href}
      pathway={run.pathway}
      clamp={clamp}
      className="min-w-0 flex-1"
    />
  );
}

/** The modules of the run as the pipeline draws them: the lead, then every other but the changes module. */
function pipelineModules(run: RowProps["run"], view: ReportView) {
  const lead = view.lead
    ? [{ name: moduleName(view.lead.output.module, run.pathway), entry: view.lead }]
    : [];
  return [...lead, ...moduleBottomLines(view, run).map(({ name, entry }) => ({ name, entry }))];
}

/** A module's state in words; a handoff that could not be read says so, not "not assessable". */
const stateWord = (entry: OutputEntry) =>
  entry.output.parseError ? "could not be read" : moduleState(entry).toLowerCase();

function ModuleSummary({ run, view }: Pick<RowProps, "run" | "view">) {
  const [expanded, setExpanded] = useState(false);
  const listId = useId();
  const modules = pipelineModules(run, view);
  const groups = new Map<string, string[]>();
  for (const { name, entry } of modules) {
    const word = stateWord(entry);
    const names = groups.get(word);
    if (names) names.push(name);
    else groups.set(word, [name]);
  }
  const others = [...groups].filter(([word]) => word !== "delivered");
  const total = String(modules.length);
  if (others.length === 0) {
    return (
      <dl className="flex flex-wrap items-baseline gap-x-2">
        <dt className="text-caption text-text-small-strong">Modules</dt>
        <dd className="text-small text-text-primary">
          {modules.length === 0 ? "No module ran" : `${total} · all delivered`}
        </dd>
      </dl>
    );
  }
  const counts = [
    total,
    `${String(groups.get("delivered")?.length ?? 0)} delivered`,
    ...others.map(
      ([word, names]) => `${String(names.length)} ${word.replace("delivered with", "with")}`,
    ),
  ].join(" · ");
  return (
    <div className="min-w-0">
      <button
        type="button"
        aria-controls={listId}
        aria-expanded={expanded}
        className="inline-flex min-h-8 cursor-pointer items-center gap-2 rounded-ds-xs text-left text-small text-text-small-strong outline-focus-ring hover:underline focus-visible:outline-2 max-[480px]:min-h-11"
        onClick={() => {
          setExpanded((open) => !open);
        }}
      >
        <span className="font-medium">Modules</span>
        <span className="tabular-nums">{counts}</span>
        <ChevronDown
          aria-hidden="true"
          className={cx("size-4 shrink-0 text-text-link", expanded && "rotate-180")}
        />
      </button>
      <ul id={listId} hidden={!expanded} className="space-y-1 text-small text-text-small-strong">
        {others.map(([word, names]) => (
          <li key={word} className="first-letter:uppercase">{`${word}: ${names.join(", ")}`}</li>
        ))}
      </ul>
    </div>
  );
}

const LINK_CLASS = "inline-flex min-h-8 items-center max-[480px]:min-h-11";

/**
 * The foot of the call: how many modules ran, and the two places further down this page a decider
 * goes next. Pathway, as-of date and unit are the report header's, stated once there.
 */
function RunFacts({ run, view }: Pick<RowProps, "run" | "view">) {
  return (
    <div className="mt-auto flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-border-hairline pt-4">
      <ModuleSummary run={run} view={view} />
      <nav aria-label="On this page" className="flex flex-wrap gap-x-5 text-small">
        <LimitationsLink run={run} view={view} />
        <TextLink className={LINK_CLASS} href="#overview/dates">
          Dates to watch
        </TextLink>
      </nav>
    </div>
  );
}

/** A target-sized link inside a tile: 32 px, 44 px on a phone. */
const LINK = LINK_CLASS;

/** A pointer row of the trust column: what this page leaves to another page, and the way there. */
const POINTER = "flex min-w-0 flex-col gap-2 px-5 py-4 sm:px-6";

/** A small tile's heading and its one trace control, as the mockup's 13 px tile head. */
function Head({ children, trace }: { children: ReactNode; trace?: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <h3 className="flex items-center gap-2 text-small font-medium text-text-small-strong">
        {children}
      </h3>
      {trace}
    </div>
  );
}

/**
 * The run's decisions as a summary page may show them: never the decision itself, which no run
 * records a clearance for; a recorded hold with its reason and its source, or why it is not shown.
 */
function Decisions({ run, decisions }: { run: RowProps["run"]; decisions: Action[] }) {
  if (!decisions.length) return null;
  return (
    <dl aria-label="Decisions" className="flex flex-col gap-2 border-t border-border-hairline pt-3">
      {decisions.map(({ module, label, status, reason, owner }) => (
        <div
          data-trace-item
          key={module}
          className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-start gap-x-3 gap-y-1 sm:grid-cols-[11rem_minmax(0,1fr)_auto]"
        >
          <dt className="text-small font-medium text-text-primary">{label}</dt>
          <dd className="col-start-1 row-start-2 flex min-w-0 flex-col items-start sm:col-start-2 sm:row-start-1">
            {status === "withheld" ? (
              <span className="text-small text-text-small-strong">{`Withheld: ${reason}`}</span>
            ) : status === "not shown" ? (
              <GapSentence>Bottom line not shown on Overview — no clearance recorded.</GapSentence>
            ) : (
              <GapSentence>{reason}</GapSentence>
            )}
            {status === "not shown" && (
              <EvidenceLink href={`#modules/${module}`}>
                {`Open ${moduleName(module)}`}
              </EvidenceLink>
            )}
          </dd>
          {owner && (
            <dd className="col-start-2 row-start-1 sm:col-start-3">
              <PublishedSource
                href={evidenceHref(run.folder, evidenceToken({ output: owner }))}
                name={label.toLowerCase()}
                linkLabel={`Source for the ${label.toLowerCase()} hold`}
              >
                View source
              </PublishedSource>
            </dd>
          )}
        </div>
      ))}
    </dl>
  );
}

/**
 * A relative value or portfolio run publishes no credit view: it leads with its purpose findings,
 * each as written with its own trace, and the restriction on its decision where one applies.
 */
function SpecialistCall({
  run,
  specialist,
  modelCaption,
}: Pick<RowProps, "run"> & { specialist: SpecialistOverview; modelCaption: ReactNode }) {
  const { title, findings, restriction } = specialist;
  const trace = (owner: { id: string; sha256: string }, line: number) =>
    evidenceHref(run.folder, evidenceToken({ output: owner }, line));
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h3 className="text-small font-medium text-text-small-strong">The call · {title}</h3>
        {modelCaption}
      </div>
      {findings.map((finding, index) => {
        const name =
          index === 0
            ? title.toLowerCase()
            : `${title.toLowerCase()}, finding ${String(index + 1)}`;
        return (
          <div
            data-trace-item
            key={`${finding.owner.id}:${String(finding.line)}`}
            className="flex items-start justify-between gap-3"
          >
            <p
              className={cx(
                "max-w-[840px] text-pretty text-text-primary",
                index === 0
                  ? cx("font-medium", bottomLineSize(plainText(finding.body)))
                  : "text-body",
              )}
            >
              {richParts(finding.body, readerText)}
            </p>
            <PublishedSource
              href={trace(finding.owner, finding.line)}
              name={`the ${name}`}
              linkLabel={`Source for the ${name}`}
            >
              View source
            </PublishedSource>
          </div>
        );
      })}
      {restriction && (
        <div data-trace-item className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          <p className="text-small font-medium text-text-primary">{restriction.label}</p>
          <p className="min-w-0 flex-1 text-small text-text-small-strong">
            {richParts(restriction.screenReason ?? restriction.reason, readerText)}
          </p>
          {restriction.source && (
            <PublishedSource
              href={trace(restriction.source.owner, restriction.source.line)}
              name={restriction.label.toLowerCase()}
              linkLabel={`Source for the ${restriction.label.toLowerCase()}`}
            >
              View source
            </PublishedSource>
          )}
        </div>
      )}
    </div>
  );
}

const runEvidence = (
  <PublishedSource href="#evidence" name="the run">
    Open run evidence
  </PublishedSource>
);

export function TrancheCalls({
  run,
}: {
  run: Pick<RowProps["run"], "publicationVerified" | "actionTreatment" | "tranche_proposals">;
}) {
  const proposals = run.tranche_proposals;
  if (!run.publicationVerified || run.actionTreatment?.["CP-3"] || !proposals?.length) return null;

  const badge = "bg-surface-subtle text-caption text-text-small-strong";
  return (
    <div className="grid gap-2 border-t border-border-hairline pt-3">
      <Head trace={runEvidence}>Tranche proposals</Head>
      <ul
        aria-label="Tranche proposals"
        className="divide-y divide-border-hairline text-small tabular-nums"
      >
        {proposals.map((proposal) => {
          const { credit_score: score, mandate_adjusted_call: adjusted, valuation } = proposal;
          const indicative = proposal.indicative_badge ?? valuation.indicative_badge;
          const provisionalScore = score.status === "Provisional";
          const scoreValue = score.composite_score ? ` · ${score.composite_score}` : "";
          const provisionalLabel = provisionalScore
            ? `Provisional credit score${scoreValue}`
            : "Provisional";
          return (
            <li key={proposal.instrument_id} className="grid min-w-0 gap-2 py-2">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <span className="min-w-0 font-medium wrap-break-word text-text-primary">
                  {proposal.instrument_id}
                </span>
                {provisionalScore || proposal.provisional ? (
                  <Badge size="sm" className={badge}>
                    {provisionalLabel}
                  </Badge>
                ) : null}
                {indicative ? (
                  <Badge size="sm" className={badge}>
                    {indicative}
                  </Badge>
                ) : null}
              </div>
              <dl className="flex flex-wrap gap-x-6 gap-y-1 text-text-small-strong">
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <dt>{adjusted ? "Uncapped call" : "Proposed call"}</dt>
                  <dd className="font-medium text-text-primary">{proposal.uncapped_call}</dd>
                </div>
                {adjusted ? (
                  <div className="flex flex-wrap items-baseline gap-x-2">
                    <dt>Mandate-adjusted call</dt>
                    <dd className="font-medium text-text-primary">{adjusted}</dd>
                  </div>
                ) : null}
              </dl>
              {proposal.mandate_cap_reason ? (
                <p className="text-caption text-text-small-strong">
                  Mandate cap: {proposal.mandate_cap_reason}
                </p>
              ) : null}
              {valuation.withheld_reason ? (
                <p className="text-caption text-text-small-strong">
                  Valuation withheld: {valuation.withheld_reason}
                </p>
              ) : null}
              {score.missing_core_factors?.length ? (
                <p className="text-caption text-text-small-strong">
                  Unscored core factors: {score.missing_core_factors.join(", ")}
                </p>
              ) : null}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

type CallRowProps = RowProps & { retainedPreview?: boolean; hasDeskView?: boolean };

function CallTile({
  snapshot,
  run,
  view,
  retainedPreview = false,
  hasDeskView = false,
}: CallRowProps) {
  const previewLead = retainedPreviewLead(view, run, retainedPreview);
  const lead = previewLead ?? view.lead;
  const callView = lead ? { ...view, lead } : view;
  const decisions = decisionActions(view, run);
  const { heading, blocks } = callBlocks(callView, run, Boolean(previewLead));
  const [first, ...rest] = blocks;
  const key = publishedRunForFolder(snapshot.workspace.runs, run.folder)?.[0];
  const specialist = key === undefined ? null : reportSpecialistOverview(view, run, key);
  const trancheCalls = <TrancheCalls run={run} />;
  const modelCaption = hasDeskView ? (
    <p className="text-caption text-text-small-strong">Model second opinion</p>
  ) : null;
  if (specialist)
    return (
      <Tile span={8} label="The call" className="gap-7 self-start">
        <SpecialistCall run={run} specialist={specialist} modelCaption={modelCaption} />
        {trancheCalls}
        <RunFacts run={run} view={view} />
      </Tile>
    );
  if (!lead || !first)
    return (
      <Tile span={8} label="The call" className="gap-6 self-start">
        <div className="flex flex-col gap-1">
          <Head>The call</Head>
          {modelCaption}
        </div>
        <GapNote>
          A verified credit view is unavailable for this run. Each module's findings are under
          Modules.
        </GapNote>
        {trancheCalls}
        <Decisions run={run} decisions={decisions} />
        <RunFacts run={run} view={view} />
      </Tile>
    );
  const name = moduleName(lead.output.module, run.pathway);
  return (
    // No `self-start`: a call shorter than the trust column ends level with it, its foot at the foot.
    <Tile span={8} label="The call" className="gap-7">
      <div className="flex flex-col gap-6">
        {previewLead && (
          <p className="text-caption text-gap-text">
            Retained fundamental credit assessment · Unverified test preview.
          </p>
        )}
        <div className="flex flex-col gap-3">
          <div data-trace-item className="flex flex-col gap-3">
            <div className="flex flex-col gap-1">
              {/* Keep the trace control beside the passage heading. */}
              <div className="flex items-center justify-between gap-3">
                <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1">
                  <h3 className="text-small font-medium text-text-small-strong">
                    The call · {name}
                  </h3>
                  <span className="text-caption text-text-small-strong">{heading}</span>
                </div>
                <Source
                  run={run}
                  entry={lead}
                  line={first.line}
                  name={`the ${heading.toLowerCase()}`}
                />
              </div>
              {modelCaption}
            </div>
            <Sentence
              run={run}
              entry={lead}
              passage={first}
              clamp={false}
              leadScale
              of={heading.toLowerCase()}
            />
          </div>
          <Continuation run={run} entry={lead} rest={rest} of={heading.toLowerCase()} />
        </div>
        {trancheCalls}
        <Decisions run={run} decisions={decisions} />
      </div>
      <RunFacts run={run} view={view} />
    </Tile>
  );
}

/**
 * Continuation paragraphs (2nd+): always rendered visibly inside an inset band with a 3-line
 * visual clamp guardrail (`More` / `Less`), never hidden behind `<details>Read on</details>`.
 */
function Continuation({
  run,
  entry,
  rest,
  of,
}: Pick<RowProps, "run"> & { entry: OutputEntry; rest: Said[]; of: string }) {
  if (rest.length === 0) return null;
  return (
    <div className="flex flex-col gap-3 rounded-ds-sm border border-border-hairline bg-surface-subtle/60 px-4 py-3">
      {rest.map((passage, at) => (
        <div key={passage.line} data-trace-item className="flex items-start justify-between gap-3">
          <Sentence run={run} entry={entry} passage={passage} clamp={3} of={of} />
          <Source
            run={run}
            entry={entry}
            line={passage.line}
            name={`paragraph ${String(at + 2)} of the call, from the ${of}`}
          />
        </div>
      ))}
    </div>
  );
}

/** Keep retained multi-sentence prose at reading size. Authored/split headlines take display size. */
function bottomLineSize(words: string) {
  return words.length <= 90 ? "text-h2 sm:text-h1 lg:text-display" : "text-lead";
}

type Score = { value: number; band: string };

/** The second module's score as a caption line, or its name when it recorded none. */
function SecondScore({ name, score }: { name: string; score: Score | null }) {
  return (
    <p className="text-caption text-text-small-strong">
      {score ? `${name} ${String(score.value)} · ${score.band}` : `${name}: no score recorded`}
    </p>
  );
}

const confidenceSection = (entry: OutputEntry | undefined) =>
  entry?.sections.find((section) => section.heading === CONFIDENCE_INPUTS);

/** The first block of the score's inputs, which the trace drawer opens; the section heading does not. */
const confidenceLine = (entry: OutputEntry) =>
  (confidenceSection(entry) ?? entry.output.confidenceTrace?.section)?.blocks[0]?.line;

const scoreOf = (entry: OutputEntry | undefined) => {
  const score = entry?.output.confidence;
  return score && "value" in score ? score : null;
};

function ConfidenceTile({ run, view }: Pick<RowProps, "run" | "view">) {
  const trustStrip = trustStripOf(run);
  if ("evidence" in trustStrip)
    return (
      <Tile span={12} label="Trust strip" className="gap-2">
        <Head trace={runEvidence}>Trust strip</Head>
        <TrustStrip key={run.folder} data={trustStrip} />
      </Tile>
    );

  const lead = view.lead;
  const score = scoreOf(lead);
  if (!lead || !score)
    return (
      <Tile span={12} label="Confidence">
        <Head>Confidence</Head>
        <GapNote>No confidence score was recorded for this credit view.</GapNote>
        <LegacyArchiveBadge />
      </Tile>
    );
  const selection = lead.output.module === "CP-3" ? undefined : entryOf(view, "CP-3");
  const second = scoreOf(selection);
  // The Evidence address requires a source line in the published report.
  const selectionLine = confidenceSection(selection)?.blocks[0]?.line;

  return (
    <Tile span={12} label="Confidence" className="gap-2">
      <div data-trace-item className="flex flex-col gap-2">
        <Head
          trace={
            <Source
              run={run}
              entry={lead}
              line={confidenceLine(lead)}
              name="the confidence score"
            />
          }
        >
          Confidence
        </Head>
        <ConfidenceGauge value={score.value} band={score.band} legacy={trustStrip.legacy} />
        <p className="text-caption text-text-small-strong">
          {moduleName(lead.output.module, run.pathway)}
        </p>
      </div>
      {selection && (
        <div data-trace-item className="flex items-center justify-between gap-3">
          <SecondScore name={moduleName(selection.output.module, run.pathway)} score={second} />
          {second && selectionLine !== undefined && (
            <Source
              run={run}
              entry={selection}
              line={selectionLine}
              name="the security selection confidence score"
            />
          )}
        </div>
      )}
    </Tile>
  );
}

/**
 * Evidence validation's bottom line can restate the decision, which no run records a clearance
 * for, so the Overview names the module and links its page; the page shows what it found.
 */
function ClearanceTile({ view }: Pick<RowProps, "view">) {
  const entry = entryOf(view, "CP-5");
  const name = moduleName("CP-5");
  if (!entry)
    return (
      <section aria-label="Evidence clearance" className={POINTER}>
        <Head>Evidence clearance</Head>
        <GapSentence>{name} is not part of this run.</GapSentence>
      </section>
    );
  return (
    <section aria-label="Evidence clearance" className={POINTER}>
      <Head>Evidence clearance</Head>
      {moduleState(entry) !== "Delivered" && (
        <StatusBadge set="Module state" state={moduleState(entry)} />
      )}
      <GapSentence>Bottom line held on module page — no clearance recorded.</GapSentence>
      <div>
        <Button
          className={LINK}
          color="link-gray"
          size="sm"
          href="#modules/CP-5"
          iconTrailing={ArrowRight}
        >
          {`Open ${name}`}
        </Button>
      </div>
    </section>
  );
}

function ChangesBody({ snapshot, run, view }: RowProps): ReactNode {
  const change = comparisonForRun(run, snapshot.workspace.runs);
  const entry = entryOf(view, "CP-8");
  if (change?.problem) return <GapSentence>{problemSentence(change.problem)}</GapSentence>;
  if (change?.pack && !entry)
    return <GapSentence>The changes module is not part of this run.</GapSentence>;
  if (!change?.pack || !entry)
    return (
      <GapSentence>
        {change?.first_run
          ? "No earlier run to compare."
          : "No comparison with an earlier run is shown for this run."}
      </GapSentence>
    );
  // The changes module's bottom line can restate a decision no clearance is recorded for, so it
  // stays on the Changes page, as the other decision passages stay on theirs.
  return (
    <p className="text-small text-text-small-strong">
      A comparison with the earlier run is on the Changes page.
    </p>
  );
}

function ChangesTile(props: RowProps) {
  return (
    <section aria-label="Since the earlier run" className={POINTER}>
      <Head>
        <ClockRewind aria-hidden="true" className="size-4" />
        Since the earlier run
      </Head>
      <ChangesBody {...props} />
      <div>
        <Button
          className={LINK}
          color="link-gray"
          size="sm"
          href="#changes"
          iconTrailing={ArrowRight}
        >
          Open Changes
        </Button>
      </div>
    </section>
  );
}

/**
 * Row 1: the call. The stance and bottom line take the widest tile; beside them, how far to trust
 * it (confidence, evidence clearance) and whether it moved since the earlier run.
 */
export function CallRow(props: CallRowProps) {
  return (
    <>
      <CallTile {...props} />
      <div className="flex min-w-0 flex-col gap-4 self-start lg:col-span-4">
        <ConfidenceTile run={props.run} view={props.view} />
        {/* Consolidated scope & history status card: clearance + prior-run comparison. */}
        <div className="cs-report-card flex min-w-0 flex-col divide-y divide-border-hairline rounded-ds-lg border border-border-subtle bg-surface-card">
          <div className="px-5 py-3 sm:px-6">
            <p className="text-caption font-medium text-text-small-strong">Scope &amp; history</p>
          </div>
          <ClearanceTile view={props.view} />
          <ChangesTile {...props} />
        </div>
      </div>
    </>
  );
}
