import { useId, useState } from "react";
import { Announcement02, ArrowRight, Calendar as CalendarIcon } from "@untitledui/icons";
import { InlineLimitation } from "@/clean-sheet/Limitations";
import { EmptyState } from "@/components/application/empty-state/empty-state";
import { Table as KitTable } from "@/components/application/table/table";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { TRACE_HOST } from "@/pages/library/parts/TraceControl";
import { moduleName } from "../api";
import { evidencePath, type OutputEntry, type PublishedRun } from "../publishedReport";
import type { ReportView } from "../reportView";
import {
  buildNewsModel,
  directionBadgeColor,
  newsParagraphParts,
  type NewsCatalystItem,
  type NewsCoverageLane,
  type NewsGapItem,
  type NewsTimelineEvent,
  type TextBlock,
} from "./newsModel";
import { moduleSlug } from "./Modules";
import { PublishedSource } from "./PublishedTrace";
import { Bento, Figure, GapNote, Tile } from "./overview/Tile";

function NewsTrace({
  run,
  entry,
  line,
  name,
}: {
  run: PublishedRun;
  entry: OutputEntry;
  line: number;
  name: string;
}) {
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

function PassageItem({
  block,
  run,
  entry,
  name,
  expandable = false,
  emphasized = false,
}: {
  block: TextBlock;
  run: PublishedRun;
  entry: OutputEntry;
  name: string;
  expandable?: boolean;
  emphasized?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const { lead, body, heldLead, heldBody } = newsParagraphParts(block, run.pathway);
  const href = evidencePath(run.folder, entry, block.line);
  if (!lead && !body && !heldLead && !heldBody) return null;

  const bodyNode =
    heldBody || heldLead ? (
      <Button href={href} color="link-gray" size="sm" iconTrailing={ArrowRight}>
        Read this passage in Evidence
      </Button>
    ) : body ? (
      <p className="reading-copy min-w-0 wrap-anywhere text-body text-text-secondary">{body}</p>
    ) : null;

  return (
    <div className={`${TRACE_HOST} flex min-w-0 items-start justify-between gap-3`}>
      <div className="grid min-w-0 flex-1 gap-1.5">
        {lead && (
          <p
            className={
              emphasized
                ? "reading-copy min-w-0 wrap-anywhere text-lead font-medium text-pretty text-text-primary"
                : "reading-copy min-w-0 wrap-anywhere text-body font-medium text-text-primary"
            }
          >
            {lead}
          </p>
        )}
        {expandable && lead && bodyNode ? (
          <>
            <button
              type="button"
              aria-expanded={open}
              aria-controls={panelId}
              onClick={() => {
                setOpen((was) => !was);
              }}
              className="min-h-8 w-fit cursor-pointer rounded-ds-xs text-small font-medium text-text-link focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus max-[480px]:min-h-11"
            >
              {open ? "Show less" : "Read more"}
            </button>
            <div id={panelId} hidden={!open}>
              {bodyNode}
            </div>
          </>
        ) : (
          bodyNode
        )}
      </div>
      <NewsTrace run={run} entry={entry} line={block.line} name={name} />
    </div>
  );
}

function laneStatusColor(status: string): "success" | "warning" | "gray" {
  const norm = status.trim().toLowerCase();
  if (norm === "searched") return "success";
  if (/not |unavailable|withheld|refus/.test(norm)) return "warning";
  return "gray";
}

function CoverageList({
  run,
  entry,
  lanes,
  gaps,
}: {
  run: PublishedRun;
  entry: OutputEntry;
  lanes: readonly NewsCoverageLane[];
  gaps: readonly NewsGapItem[];
}) {
  return (
    <div className="grid min-w-0 gap-4">
      {lanes.length > 0 ? (
        <ul className="min-w-0 divide-y divide-border-hairline" aria-label="News source coverage">
          {lanes.map((item) => (
            <li
              key={`${item.lane}-${String(item.line)}`}
              className={`${TRACE_HOST} flex min-w-0 items-start justify-between gap-3 py-2.5 first:pt-0 last:pb-0`}
            >
              <div className="grid min-w-0 flex-1 gap-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="min-w-0 wrap-anywhere text-small font-medium text-text-primary">
                    {item.lane}
                  </span>
                  <Badge size="sm" color={laneStatusColor(item.status)}>
                    {item.status}
                  </Badge>
                  <span className="text-caption text-text-small-strong">
                    {item.admitted ? (
                      <>
                        <Figure>{item.admitted}</Figure> admitted
                      </>
                    ) : (
                      "Admitted count not stated"
                    )}
                  </span>
                </div>
                <p className="min-w-0 wrap-anywhere text-caption text-text-secondary">
                  {item.notes}
                </p>
              </div>
              <NewsTrace run={run} entry={entry} line={item.line} name={`${item.lane} coverage`} />
            </li>
          ))}
        </ul>
      ) : (
        <GapNote>No source coverage table was recorded.</GapNote>
      )}
      {gaps.length > 0 && (
        <div className="min-w-0 border-t border-border-hairline pt-3">
          <p className="mb-2 text-caption font-medium text-text-small-strong">Recorded gaps</p>
          <ul className="grid min-w-0 gap-2">
            {gaps.map((gap) => (
              <li
                key={gap.line}
                className={`${TRACE_HOST} flex min-w-0 items-start justify-between gap-2 text-small`}
              >
                <div className="grid min-w-0 flex-1 gap-0.5">
                  <span className="min-w-0 wrap-anywhere font-medium text-text-primary">
                    {gap.gap}
                  </span>
                  {gap.impact && (
                    <span className="min-w-0 wrap-anywhere text-caption text-text-secondary">
                      {gap.impact}
                    </span>
                  )}
                </div>
                <NewsTrace
                  run={run}
                  entry={entry}
                  line={gap.line}
                  name={`coverage gap: ${gap.gap}`}
                />
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function StatedGaps({
  run,
  entry,
  gaps,
  name,
}: {
  run: PublishedRun;
  entry: OutputEntry;
  gaps: readonly { text: string; line: number }[];
  name: string;
}) {
  return gaps.map(({ text, line }) => (
    <GapNote key={`${String(line)}-${text}`}>
      <span
        className={`${TRACE_HOST} flex min-w-0 max-w-full flex-wrap items-start justify-between gap-2`}
      >
        <span className="min-w-0 flex-1 wrap-anywhere">{text}</span>
        <NewsTrace run={run} entry={entry} line={line} name={name} />
      </span>
    </GapNote>
  ));
}

function TimelineTable({
  run,
  entry,
  items,
}: {
  run: PublishedRun;
  entry: OutputEntry;
  items: readonly NewsTimelineEvent[];
}) {
  return (
    <KitTable aria-label="Credit event timeline" size="md">
      <KitTable.Header>
        <KitTable.Head id="date" isRowHeader label="Date" />
        <KitTable.Head id="pillar" label="Pillar" />
        <KitTable.Head id="event" label="Event" />
        <KitTable.Head id="direction" label="Direction" />
        <KitTable.Head id="corroboration" label="Corroboration" />
        <KitTable.Head id="trace">
          <span className="sr-only">Sources</span>
        </KitTable.Head>
      </KitTable.Header>
      <KitTable.Body items={items.map((item) => ({ ...item, id: String(item.line) }))}>
        {(item) => (
          <KitTable.Row id={String(item.line)}>
            <KitTable.Cell className="cs-num font-mono whitespace-nowrap text-text-primary tabular-nums">
              {item.dateLabel}
            </KitTable.Cell>
            <KitTable.Cell className="whitespace-nowrap text-text-primary">
              <Badge size="sm" color="gray">
                {item.pillar}
              </Badge>
            </KitTable.Cell>
            <KitTable.Cell className="min-w-64 text-text-primary">{item.event}</KitTable.Cell>
            <KitTable.Cell className="whitespace-nowrap">
              <Badge size="sm" color={directionBadgeColor(item.direction)}>
                {item.direction}
              </Badge>
            </KitTable.Cell>
            <KitTable.Cell className="whitespace-nowrap text-text-secondary">
              {item.corroboration}
            </KitTable.Cell>
            <KitTable.Cell>
              <NewsTrace
                run={run}
                entry={entry}
                line={item.line}
                name={`${item.event} on ${item.dateLabel}`}
              />
            </KitTable.Cell>
          </KitTable.Row>
        )}
      </KitTable.Body>
    </KitTable>
  );
}

function CatalystsList({
  run,
  entry,
  items,
}: {
  run: PublishedRun;
  entry: OutputEntry;
  items: readonly NewsCatalystItem[];
}) {
  return (
    <ul className="min-w-0 divide-y divide-border-hairline" aria-label="Forward news catalysts">
      {items.map((item) => (
        <li
          key={item.line}
          className={`${TRACE_HOST} flex min-w-0 items-start justify-between gap-3 py-2.5 first:pt-0`}
        >
          <div className="grid min-w-0 flex-1 gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="cs-num font-mono text-small font-medium text-text-primary tabular-nums">
                {item.dateLabel}
              </span>
              {item.relevance && (
                <Badge size="sm" color="sky">
                  {item.relevance}
                </Badge>
              )}
            </div>
            <p className="min-w-0 wrap-anywhere text-small font-medium text-text-primary">
              {item.event}
            </p>
            <p className="min-w-0 wrap-anywhere text-caption text-text-secondary">{item.status}</p>
          </div>
          <NewsTrace
            run={run}
            entry={entry}
            line={item.line}
            name={`${item.event} on ${item.dateLabel}`}
          />
        </li>
      ))}
    </ul>
  );
}

function NewsOmittedGap({ run }: { run: PublishedRun }) {
  const isCustom = run.pathway === "custom";
  return (
    <section aria-labelledby="news-title" className="grid min-w-0 gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="news-title" className="font-display text-h2 font-semibold text-text-primary">
          Issuer news
        </h2>
      </div>
      <Bento>
        <Tile span={12} label="Issuer news coverage status" tone="gap">
          <EmptyState className="py-4">
            <EmptyState.Header>
              <EmptyState.FeaturedIcon icon={Announcement02} />
            </EmptyState.Header>
            <EmptyState.Content>
              <EmptyState.Title as="h3">Issuer news was not included in this run</EmptyState.Title>
              <EmptyState.Description>
                {isCustom
                  ? "This custom assessment ran without the Issuer news module, so no news pack or external news synthesis was published."
                  : "This report predates or omits the Issuer news module."}
              </EmptyState.Description>
            </EmptyState.Content>
          </EmptyState>
          <InlineLimitation tone="scope" label="Coverage scope">
            No issuer news timeline, approved news pack window, or forward news catalysts were
            produced for this run.
          </InlineLimitation>
          <div className="flex flex-wrap gap-3">
            <Button
              href="#modules"
              color="link-gray"
              size="sm"
              iconTrailing={ArrowRight}
              className="min-h-8 max-[480px]:min-h-11"
            >
              Open Modules
            </Button>
            <Button
              href="#calendar"
              color="link-gray"
              size="sm"
              iconTrailing={ArrowRight}
              className="min-h-8 max-[480px]:min-h-11"
            >
              Open Issuer calendar
            </Button>
          </div>
        </Tile>
      </Bento>
    </section>
  );
}

export function ReportNews({ run, view }: { run: PublishedRun; view: ReportView }) {
  const model = buildNewsModel(run, view);
  if (!model) return <NewsOmittedGap run={run} />;

  const { entry, windowLabel, frozenDate, bottomLine, keyFindings, contrary, limitations } = model;
  if (entry.output.parseError) {
    return (
      <section aria-labelledby="news-title" className="grid min-w-0 gap-4">
        <h2 id="news-title" className="font-display text-h2 font-semibold text-text-primary">
          Issuer news
        </h2>
        <Bento>
          <Tile span={12} label="Issuer news">
            <GapNote>
              Issuer news output could not be read into sections.{" "}
              <Button href={evidencePath(run.folder, entry)} color="link-gray" size="sm">
                Open Evidence
              </Button>
            </GapNote>
          </Tile>
        </Bento>
      </section>
    );
  }

  const targetModule = moduleName(entry.output.module, run.pathway);
  return (
    <section aria-labelledby="news-title" className="grid min-w-0 gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h2 id="news-title" className="font-display text-h2 font-semibold text-text-primary">
            Issuer news
          </h2>
          {windowLabel && (
            <Badge size="md" color="brand">
              {windowLabel}
            </Badge>
          )}
          {frozenDate && (
            <span className="text-small text-text-small-strong">Frozen as of {frozenDate}</span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button
            href="#calendar"
            color="secondary"
            size="sm"
            iconLeading={CalendarIcon}
            className="min-h-8 max-[480px]:min-h-11"
          >
            View calendar catalysts
          </Button>
          <Button
            href={`#modules/${moduleSlug(targetModule)}`}
            color="link-gray"
            size="sm"
            iconTrailing={ArrowRight}
            className="min-h-8 max-[480px]:min-h-11"
          >
            {`Open ${targetModule} module`}
          </Button>
        </div>
      </div>

      <Bento>
        <Tile
          span={8}
          label="Bottom line"
          title="Bottom line"
          kicker={
            [windowLabel, frozenDate ? `Frozen as of ${frozenDate}` : null]
              .filter(Boolean)
              .join(" · ") || undefined
          }
        >
          {bottomLine.length > 0 ? (
            <div className="grid min-w-0 gap-3">
              {bottomLine.map((block, index) => (
                <PassageItem
                  key={block.line}
                  block={block}
                  run={run}
                  entry={entry}
                  name={
                    index === 0 ? "the news bottom line" : `news bottom line ${String(index + 1)}`
                  }
                  emphasized={index === 0}
                />
              ))}
            </div>
          ) : (
            <GapNote>No bottom line was recorded for Issuer news.</GapNote>
          )}
        </Tile>

        <Tile span={4} label="Source coverage and gaps" title="Source coverage & gaps" head="small">
          <CoverageList run={run} entry={entry} lanes={model.coverage} gaps={model.gaps} />
        </Tile>

        <Tile span={7} label="Key findings" title="Key findings" head="small">
          {keyFindings.length > 0 ? (
            <ol className="m-0 flex min-w-0 list-none flex-col gap-2 p-0" aria-label="Key findings">
              {keyFindings.map((block, index) => (
                <li
                  key={block.line}
                  className="flex min-w-0 items-start gap-3 rounded-ds-sm border border-border-hairline bg-surface-card px-3 py-2"
                >
                  <span className="font-mono text-small font-medium text-text-link tabular-nums">
                    {String(index + 1)}.
                  </span>
                  <div className="min-w-0 flex-1">
                    <PassageItem
                      block={block}
                      run={run}
                      entry={entry}
                      name={`news key finding ${String(index + 1)}`}
                      expandable
                    />
                  </div>
                </li>
              ))}
            </ol>
          ) : (
            <GapNote>No key findings were recorded for Issuer news.</GapNote>
          )}
        </Tile>

        <Tile
          span={5}
          label="Contrary evidence and what would change the view"
          title="Contrary evidence & what would change the view"
          head="small"
          tone={contrary.length > 0 ? "counter" : "plain"}
        >
          {contrary.length > 0 ? (
            <div className="grid min-w-0 gap-3">
              {contrary.map((block, index) => (
                <PassageItem
                  key={block.line}
                  block={block}
                  run={run}
                  entry={entry}
                  name={`news contrary evidence ${String(index + 1)}`}
                />
              ))}
            </div>
          ) : (
            <GapNote>No contrary evidence was recorded for Issuer news.</GapNote>
          )}
        </Tile>

        <Tile
          span={12}
          label="Credit event timeline"
          title="Credit event timeline"
          kicker={frozenDate ? `Dated credit events through ${frozenDate}` : undefined}
        >
          <StatedGaps
            run={run}
            entry={entry}
            gaps={model.timeline.statedGaps}
            name="timeline gap"
          />
          {model.timeline.items.length > 0 ? (
            <TimelineTable run={run} entry={entry} items={model.timeline.items} />
          ) : model.timeline.statedGaps.length === 0 ? (
            <GapNote>No dated credit news events were recorded for this window.</GapNote>
          ) : null}
        </Tile>

        <Tile span={7} label="Forward catalysts" title="Forward catalysts" head="small">
          <div className="grid min-w-0 gap-3">
            <StatedGaps
              run={run}
              entry={entry}
              gaps={model.catalysts.statedGaps}
              name="catalyst gap"
            />
            {model.catalysts.items.length > 0 ? (
              <CatalystsList run={run} entry={entry} items={model.catalysts.items} />
            ) : model.catalysts.statedGaps.length === 0 ? (
              <GapNote>No dated forward catalysts were recorded in this run.</GapNote>
            ) : null}
            <Button
              href="#calendar"
              color="link-gray"
              size="sm"
              iconTrailing={ArrowRight}
              className="w-fit min-h-8 max-[480px]:min-h-11"
            >
              Open Issuer calendar
            </Button>
          </div>
        </Tile>

        <Tile span={5} label="Limitations" title="Limitations" head="small">
          {limitations.length > 0 ? (
            <ul className="min-w-0 divide-y divide-border-hairline" aria-label="News limitations">
              {limitations.map((block, index) => (
                <li key={block.line} className="min-w-0 py-2.5 first:pt-0 last:pb-0">
                  <PassageItem
                    block={block}
                    run={run}
                    entry={entry}
                    name={`news limitation ${String(index + 1)}`}
                  />
                </li>
              ))}
            </ul>
          ) : (
            <GapNote>No limitations were recorded for Issuer news.</GapNote>
          )}
        </Tile>
      </Bento>
    </section>
  );
}
