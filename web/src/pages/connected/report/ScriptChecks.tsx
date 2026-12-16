import { useId, useState } from "react";
import { EmptyState } from "@/components/application/empty-state/empty-state";
import { ExpandingPanel } from "@/components/kit/Expanding";
import { StatsStrip } from "@/components/kit/StatsStrip";
import { ChevronDown, FileSearch02 } from "@untitledui/icons";
import { moduleName } from "../api";
import { evidencePath, type ScriptCheckOutcome, type ScriptCheckRecord } from "../publishedReport";
import type { untitledGapRows } from "./EvidenceGaps";
import { CheckingRecord } from "./CheckingRecord";
import { ModuleOutcomeTable } from "./ModuleOutcomeTable";
import { GapNote, Tile } from "./overview/Tile";
import { byAttention, CheckCard, CheckStatusMark, groupOutcomes, tally } from "./scriptCheckParts";

type ModuleOutcomes = readonly [string, readonly ScriptCheckOutcome[]];

/** At most this many agreed (or present) checks are drawn open; more are a closed group. */
const OPEN_AGREED = 20;

/** Each module holding a record, in record order, with all its outcomes. */
function byModule(records: readonly ScriptCheckRecord[]): ModuleOutcomes[] {
  const modules = new Map<string, ScriptCheckOutcome[]>();
  for (const { module, outcomes } of records)
    modules.set(module, [...(modules.get(module) ?? []), ...outcomes]);
  return [...modules];
}

/** The checks that recorded one status word, under their modules; merged only within a module. */
function OutcomeGroup({
  status,
  modules,
  count,
  defaultOpen,
  pathway,
}: {
  status: string;
  modules: readonly ModuleOutcomes[];
  count: number;
  defaultOpen: boolean;
  pathway?: string | null;
}) {
  const [expanded, setExpanded] = useState(defaultOpen);
  const panelId = useId();
  const triggerId = `${panelId}-trigger`;
  const hintId = status === "not checked" ? `${panelId}-hint` : undefined;
  const held = modules.flatMap(([id, outcomes]) => {
    const own = outcomes.filter((outcome) => outcome.status === status);
    return own.length > 0 ? [[id, own] as const] : [];
  });
  return (
    <section className="cs-mod-well min-w-0 rounded-ds-md border border-border-hairline">
      <div className="relative flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2">
        <h4 className="w-full">
          <button
            id={triggerId}
            type="button"
            aria-expanded={expanded}
            aria-controls={panelId}
            aria-describedby={hintId}
            onClick={() => {
              setExpanded((current) => !current);
            }}
            className="group flex min-h-8 w-full cursor-pointer items-center gap-3 rounded-ds-md text-left outline-focus-ring after:absolute after:inset-0 focus-visible:outline-2 focus-visible:outline-offset-2 max-[480px]:min-h-11"
          >
            <span className="cs-severity-ink text-h4 font-medium text-text-primary">
              <CheckStatusMark status={status} glyphOnly />
              <span>
                {status} · {count}
              </span>
            </span>
            <ChevronDown
              className="ml-auto size-4 shrink-0 text-text-tertiary group-aria-expanded:rotate-180"
              aria-hidden="true"
            />
          </button>
        </h4>
        {hintId && (
          <p id={hintId} className="pointer-events-none text-small text-text-secondary">
            {count === 1 ? "1 item" : `${String(count)} items`} without a completed script check;
            the reason for each is inside
          </p>
        )}
      </div>
      <ExpandingPanel
        id={panelId}
        open={expanded}
        onOpenChange={setExpanded}
        labelledBy={triggerId}
      >
        <div className="grid gap-5 px-4 pb-4">
          {held.map(([id, own]) => (
            <div className="grid min-w-0 gap-1" key={id}>
              <h5 className="pt-2 text-small font-medium text-text-secondary">
                {moduleName(id, pathway)}
              </h5>
              {groupOutcomes(own).map((group, index) => (
                <CheckCard group={group} key={index} />
              ))}
            </div>
          ))}
        </div>
      </ExpandingPanel>
    </section>
  );
}

function Outcomes({
  modules,
  pathway,
}: {
  modules: readonly ModuleOutcomes[];
  pathway?: string | null;
}) {
  const counts = tally(modules.flatMap(([, outcomes]) => outcomes));
  const statuses = counts.map(([status]) => status);
  if (counts.length === 0)
    return <GapNote>No check outcome is recorded for this selection.</GapNote>;
  return (
    <>
      <StatsStrip
        label="Script check outcomes"
        stats={counts.map(([status, n]) => ({ label: status, value: String(n) }))}
      />
      <ModuleOutcomeTable modules={modules} statuses={statuses} pathway={pathway} />
      {[...counts]
        .sort(([a], [b]) => byAttention(a, b))
        .map(([status, n]) => {
          const defaultOpen =
            status !== "not checked" &&
            ((status !== "agreed" && status !== "present") || n <= OPEN_AGREED);
          return (
            <OutcomeGroup
              key={`${status}:${String(defaultOpen)}`}
              status={status}
              modules={modules}
              count={n}
              defaultOpen={defaultOpen}
              pathway={pathway}
            />
          );
        })}
    </>
  );
}

function GapRowChecks({
  rows,
  folder,
  pathway,
}: {
  rows: ReturnType<typeof untitledGapRows>;
  folder: string;
  pathway?: string | null;
}) {
  if (!rows.length) return null;
  return (
    <section className="grid gap-2 border-t border-border-hairline pt-3">
      <h4 className="font-medium text-text-primary">Gap row checks</h4>
      <ul className="grid gap-1 text-small text-text-secondary">
        {rows.map(({ entry, line }) => (
          <li key={`${entry.output.id}:${String(line)}`}>
            Gap title missing · {moduleName(entry.output.module, pathway)} ·{" "}
            <a className="text-text-link underline" href={evidencePath(folder, entry, line)}>
              Handoff line {line}
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ScriptChecks({
  records,
  module,
  pathway,
  untitled = [],
  folder,
}: {
  records: ScriptCheckRecord[];
  module?: string;
  pathway?: string | null;
  untitled?: ReturnType<typeof untitledGapRows>;
  folder?: string;
}) {
  const selected = records.filter((record) => !module || record.module === module);
  const modules = byModule(selected);
  return (
    <Tile
      span={12}
      label="Script checks"
      kicker="Recorded figures and registers against recorded checking scripts"
      title="Script checks"
      className="cs-mod-card"
    >
      <p className="text-small text-text-secondary">
        A script check compares a recorded figure or register with the result of a recorded checking
        script.
      </p>
      <p className="text-small text-text-secondary">
        “Not checked” means no completed script check is recorded for that item; its reason states
        whether a script was unavailable or was not run.
      </p>
      {folder && <GapRowChecks rows={untitled} folder={folder} pathway={pathway} />}
      {selected.length ? (
        <>
          <Outcomes modules={modules} pathway={pathway} />
          <CheckingRecord records={selected} pathway={pathway} />
        </>
      ) : (
        <EmptyState className="py-5">
          <EmptyState.Header>
            <EmptyState.FeaturedIcon icon={FileSearch02} />
          </EmptyState.Header>
          <EmptyState.Content>
            <EmptyState.Title as="h3">No script checks recorded</EmptyState.Title>
            <EmptyState.Description>
              {module
                ? `No script-check record is held for ${moduleName(module, pathway)}.`
                : "No script-check record is held for this run."}
            </EmptyState.Description>
          </EmptyState.Content>
        </EmptyState>
      )}
    </Tile>
  );
}
